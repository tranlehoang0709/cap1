import { commitPlanningDraft, readPlanningReceipt } from '../src/modules/calendar/planning-commit';
import { localDate } from '../src/modules/personal-assistant/recurrence';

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
        return [[{title:draft.title,goal:draft.goal,status:'active',
          start_date:localDate(draft.period_start),
          end_date:localDate(new Date(draft.period_end).getTime()-1)}]];
      if (sql.includes('AS linked_event'))
        return [[{step:1,title:draft.sessions[0].title,due_at:draft.sessions[0].ends_at,status:'pending',linked_event:'9'}]];
      if (sql.startsWith('SELECT id,title,start_at,end_at,status'))
        return [[{id:'9',title:draft.sessions[0].title,start_at:draft.sessions[0].starts_at,
          end_at:draft.sessions[0].ends_at,status:'scheduled'}]];
      if(sql.startsWith('SELECT * FROM personal_reminders'))return [[]];
      if (sql.includes('INSERT INTO audit_logs')) {
        staged = { entity_id: args[1], metadata: { fingerprint: args[3],events:JSON.parse(String(args[5])),
          event_ids:JSON.parse(String(args[4])),binding:JSON.parse(String(args[6])) } };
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
    const events=[{id:'9',title:draft.sessions[0].title,starts_at:draft.sessions[0].starts_at,
                   ends_at:draft.sessions[0].ends_at}];
    await expect(commit()).resolves.toEqual({ plan_id: '9', replay: false,events });
    await expect(commit()).resolves.toEqual({ plan_id: '9', replay: true,events });
    expect(read).toHaveBeenCalledTimes(1);
    expect(read).toHaveBeenCalledWith('7', new Date(draft.period_start), new Date(draft.period_end), connection);
    const inserts = connection.execute.mock.calls.filter(([sql]) => sql.startsWith('INSERT'));
    expect(inserts).toHaveLength(4);
    expect(inserts[2][0]).toContain('event_id');
    expect(inserts[2][1]).toContain('9');
    await expect(commit({ ...draft, goal: 'Mục tiêu khác' })).rejects.toMatchObject({ status: 409 });
  });

  it('reconciles the durable bound receipt with readback, without a second commit',async()=>{
    const f=setup();const binding={deviceId:'42',sessionId:'s'};
    await commitPlanningDraft(f.pool as never,f.read,'7',draft,{binding});
    const writes=f.connection.execute.mock.calls.filter(([sql])=>sql.startsWith('INSERT')).length;
    expect(await readPlanningReceipt(f.pool as never,'7',draft,binding)).toMatchObject({status:'SUCCESS',data:{plan_id:'9'}});
    expect(await readPlanningReceipt(f.pool as never,'7',draft,{...binding,sessionId:'other'})).toMatchObject({status:'UNKNOWN'});
    expect(await readPlanningReceipt(f.pool as never,'7',{...draft,title:'Changed'},binding)).toMatchObject({status:'UNKNOWN'});
    expect(f.connection.execute.mock.calls.filter(([sql])=>sql.startsWith('INSERT'))).toHaveLength(writes);
    expect(f.connection.commit).toHaveBeenCalledTimes(1);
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

  it('rolls back if plan master dates differ from the confirmed period',async()=>{
    const f=setup();const original=f.connection.execute.getMockImplementation()!;
    f.connection.execute.mockImplementation(async(sql,args)=>sql.startsWith('SELECT title,goal,status')
      ? [[{title:draft.title,goal:draft.goal,status:'active',start_date:'1900-01-01',end_date:'1900-01-01'}]] as any
      : original(sql,args));
    await expect(f.commit()).rejects.toThrow('readback mismatch');
    expect(f.connection.commit).not.toHaveBeenCalled();
    expect(f.connection.rollback).toHaveBeenCalled();
  });

  it('preserves literal DATE values when the MySQL driver returns Date objects',async()=>{
    const f=setup();const original=f.connection.execute.getMockImplementation()!;
    f.connection.execute.mockImplementation(async(sql,args)=>sql.startsWith('SELECT title,goal,status')
      ? [[{title:draft.title,goal:draft.goal,status:'active',
        start_date:new Date(localDate(draft.period_start)+'T00:00:00Z'),
        end_date:new Date(localDate(+new Date(draft.period_end)-1)+'T00:00:00Z')}]] as any
      : original(sql,args));
    await expect(f.commit()).resolves.toMatchObject({plan_id:'9',replay:false});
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
    await expect(commit()).resolves.toMatchObject({ plan_id: '9', replay: false });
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
  it.each([0,1,2,3,4])('conflict snapshot counts each of ten sessions once: %i',async count=>{
    const f=setup();
    const sessions=Array.from({length:10},(_,i)=>({title:'Session',starts_at:future(2+i*10),ends_at:future(7+i*10)}));
    f.context.occurrences=sessions.slice(0,count).flatMap((slot,i)=>[
      {key:'busy'+i,starts_at:slot.starts_at,ends_at:slot.ends_at},
      {key:'duplicate'+i,starts_at:slot.starts_at,ends_at:slot.ends_at},
    ]);
    const body={...draft,sessions};
    const snapshot=await commitPlanningDraft(f.pool as never,f.read,'7',body,{preview:true});
    expect(snapshot).toMatchObject({conflicting_sessions:count,total_sessions:10});
    expect(f.connection.execute.mock.calls.some(([sql])=>sql.startsWith('INSERT'))).toBe(false);
    if(count) await expect(f.commit(body)).rejects.toThrow('overlaps');
    const authorizeConflict=jest.fn(()=>{throw new Error('verified gate reached');});
    if(count) {
      await expect(commitPlanningDraft(f.pool as never,f.read,'7',{
        ...body,conflict_pending_id:'11111111-1111-4111-8111-111111111111',
      },{binding:{deviceId:'42',sessionId:'s'},authorizeConflict})).rejects.toThrow('verified gate reached');
      expect(authorizeConflict).toHaveBeenCalledTimes(1);
      expect(f.connection.rollback).toHaveBeenCalled();
    }
  });

  it('commits an authorized conflict and replays without consuming confirmation twice',async()=>{
    const f=setup();
    f.context.occurrences=[{key:'busy',starts_at:draft.sessions[0].starts_at,ends_at:draft.sessions[0].ends_at}];
    const body={...draft,conflict_pending_id:'11111111-1111-4111-8111-111111111111'};
    const authorizeConflict=jest.fn();
    const options={binding:{deviceId:'42',sessionId:'s'},authorizeConflict};
    expect(await commitPlanningDraft(f.pool as never,f.read,'7',body,options)).toMatchObject({plan_id:'9',replay:false});
    expect(await commitPlanningDraft(f.pool as never,f.read,'7',body,options)).toMatchObject({plan_id:'9',replay:true});
    expect(authorizeConflict).toHaveBeenCalledTimes(1);
  });

});
