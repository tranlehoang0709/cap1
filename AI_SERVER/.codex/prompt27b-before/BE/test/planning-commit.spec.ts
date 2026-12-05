import { commitPlanningDraft } from '../src/modules/calendar/planning-commit';

describe('PA-06 commit transaction', () => {
  const now = Date.now();
  const future = (minutes: number) => new Date(Math.floor(now / 1000) * 1000 + minutes * 60_000).toISOString();
  const draft = {
    confirmed: true,
    operation_id: 'a'.repeat(32) + '-1', revision: 1, context_version: 'b'.repeat(64),
    title: 'Luyện đàn', goal: 'Tập bản nhạc', timezone: 'Asia/Ho_Chi_Minh',
    period_start: future(1), period_end: future(120),
    sessions: [{ title: 'Luyện đàn', starts_at: future(10), ends_at: future(40) }],
  };

  function setup() {
    let staged: object | undefined;
    let saved: object | undefined;
    const execute = jest.fn(async (sql: string, args: unknown[]) => {
      if (sql.startsWith('SELECT id FROM users')) return [[{ id: '7' }]];
      if (sql.includes('SELECT entity_id')) return [saved ? [saved] : []];
      if (sql.startsWith('SELECT title,goal,status'))
        return [[{title:draft.title,goal:draft.goal,status:'active'}]];
      if (sql.includes('AS linked_event'))
        return [[{step:1,title:draft.sessions[0].title,due_at:draft.sessions[0].ends_at,status:'pending',linked_event:'9'}]];
      if (sql.startsWith('SELECT id,title,start_at,end_at,status'))
        return [[{id:'9',title:draft.sessions[0].title,start_at:draft.sessions[0].starts_at,
          end_at:draft.sessions[0].ends_at,status:'scheduled'}]];
      if (sql.includes('INSERT INTO audit_logs')) {
        staged = { entity_id: args[1], metadata: { fingerprint: args[3] } };
      }
      return [{ insertId: 9 }];
    });
    const connection = {
      beginTransaction: jest.fn(), execute, release: jest.fn(),
      commit: jest.fn(async () => { if (staged) saved = staged; staged = undefined; }),
      rollback: jest.fn(async () => { staged = undefined; }),
      query: jest.fn().mockResolvedValue([[...[
        ['personal_plans', 'start_date'], ['personal_plans', 'end_date'],
        ['personal_plans', 'total_sessions'], ['personal_tasks', 'session_number'],
        ['personal_tasks', 'event_id'],
      ].map(([table_name, column_name]) => ({ table_name, column_name }))]]),
    };
    const pool = { getConnection: jest.fn().mockResolvedValue(connection) };
    const context = { version: draft.context_version, events: [], plans: [], tasks: [],
      occurrences: [] as { key: string; starts_at: string; ends_at: string }[], blockers: [] };
    const read = jest.fn().mockResolvedValue(context);
    const commit = (body: unknown = draft) => commitPlanningDraft(pool as never, read, '7', body);
    return { commit, pool, connection, read, context };
  }

  it('commits a plan, linked event and task, then replays the durable receipt', async () => {
    const { commit, connection, read } = setup();
    await expect(commit()).resolves.toEqual({ plan_id: '9', replay: false });
    await expect(commit()).resolves.toEqual({ plan_id: '9', replay: true });
    expect(read).toHaveBeenCalledTimes(1);
    expect(read).toHaveBeenCalledWith('7', new Date(draft.period_start), new Date(draft.period_end), connection);
    const inserts = connection.execute.mock.calls.filter(([sql]) => sql.startsWith('INSERT'));
    expect(inserts).toHaveLength(4);
    expect(inserts[2][0]).toContain('event_id');
    expect(inserts[2][1]).toContain('9');
    await expect(commit({ ...draft, goal: 'Mục tiêu khác' })).rejects.toMatchObject({ status: 409 });
  });

  it('rejects an unconfirmed plan and a changed context before any write', async () => {
    const fixture = setup();
    await expect(fixture.commit({ ...draft, confirmed: false })).rejects.toMatchObject({ status: 400 });
    expect(fixture.pool.getConnection).not.toHaveBeenCalled();
    fixture.context.version = 'c'.repeat(64);
    await expect(fixture.commit()).rejects.toMatchObject({ status: 409 });
    expect(fixture.connection.rollback).toHaveBeenCalled();
    expect(fixture.connection.execute.mock.calls.some(([sql]) => sql.startsWith('INSERT'))).toBe(false);
  });

  it('rolls back on a database error and leaves no replay receipt', async () => {
    const { commit, connection } = setup();
    const original = connection.execute.getMockImplementation()!;
    connection.execute.mockImplementation(async (sql, args) => {
      if (sql.includes('INSERT INTO personal_tasks')) throw new Error('connection lost');
      return original(sql, args);
    });
    await expect(commit()).rejects.toThrow('connection lost');
    expect(connection.rollback).toHaveBeenCalledTimes(1);
    expect(connection.commit).not.toHaveBeenCalled();
    connection.execute.mockImplementation(original);
    await expect(commit()).resolves.toEqual({ plan_id: '9', replay: false });
  });

  it('checks effective occurrences, including recurrences, at commit time', async () => {
    const fixture = setup();
    fixture.context.occurrences.push({ key: 'series:4', starts_at: future(20), ends_at: future(25) });
    await expect(fixture.commit()).rejects.toMatchObject({ status: 409 });
    expect(fixture.connection.execute.mock.calls.some(([sql]) => sql.startsWith('INSERT'))).toBe(false);
    fixture.context.occurrences[0] = { key: 'series:4', starts_at: future(40), ends_at: future(50) };
    await expect(fixture.commit()).resolves.toMatchObject({ plan_id: '9' });
  });

  it('rolls back when the saved event cannot be read back for the owner', async () => {
    const {commit,connection}=setup();
    const original=connection.execute.getMockImplementation()!;
    connection.execute.mockImplementation(async (sql,args)=>
      sql.startsWith('SELECT id,title,start_at,end_at,status') ? [[]] : original(sql,args));
    await expect(commit()).rejects.toThrow('readback mismatch');
    expect(connection.rollback).toHaveBeenCalledTimes(1);
    expect(connection.commit).not.toHaveBeenCalled();
    expect(connection.execute.mock.calls.some(([sql])=>sql.includes('INSERT INTO audit_logs'))).toBe(false);
  });
});
