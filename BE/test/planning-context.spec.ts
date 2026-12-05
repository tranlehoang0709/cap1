import { CalendarRepository } from '../src/modules/calendar/calendar.repository';
import { ToolExecutionController } from '../src/modules/calendar/tool-execution.controller';
import { planningOccurrences } from '../src/modules/calendar/planning-occurrences';

describe('PA-06 planning context', () => {
  it('uses only owner-bound reads, preserves exception rows and includes a content version', async () => {
    const to = new Date('2026-12-05T00:00:00Z');
    const from = new Date('2026-12-01T00:00:00Z');
    const rows = [
      { id: '1', user_id: '7', start_at: new Date('2026-12-03T08:00:00Z'), plan_id: '9' },
      { id: '2', user_id: '7', start_at: new Date('2026-12-08T08:00:00Z'),
        series_id: 'series', recurrence_exception: 1, recurrence_index: 2 },
      { id: '3', user_id: '7', start_at: new Date('2026-12-08T08:00:00Z') },
    ];
    const execute = jest.fn((sql: string, _values: string[]) => Promise.resolve([
      sql.includes('personal_events') ? rows : sql.includes('personal_tasks')
        ? [{ id: '17', user_id: '7', event_id: '1' }]
        : [{ id: '9', user_id: '7', title: 'Luyện đàn' }],
    ]));
    const repository = new CalendarRepository({ execute } as never);
    const first = await repository.listPlanningContext('7', from, to);
    expect(first.events.map(event => event.id)).toEqual(['1', '2']);
    expect(first.events[1]).toMatchObject({ recurrence_exception: 1, recurrence_index: 2 });
    expect(first.tasks[0]).toMatchObject({ event_id: '1' });
    expect(first.version).toMatch(/^[0-9a-f]{64}$/);
    for (const [sql, values] of execute.mock.calls) {
      expect(sql).toMatch(/^SELECT .*?\buser_id = \?/s);
      expect(values).toEqual(['7']);
    }
    expect((await repository.listPlanningContext('7', from, to)).version).toBe(first.version);
    rows[0].start_at = new Date('2026-12-03T09:00:00Z');
    expect((await repository.listPlanningContext('7', from, to)).version).not.toBe(first.version);
  });

  it('derives the owner from delegation and rejects cross-session and cross-device requests', async () => {
    const verifyAsync = jest.fn().mockResolvedValue({
      sub: '7', typ: 'tool_delegation', scope: 'schedule.query', sid: 'session', did: '42',
    });
    const config = { get: jest.fn().mockReturnValue('fixture'), getOrThrow: jest.fn() };
    const users = {
      getUserById: jest.fn().mockResolvedValue({ id: '7', status: 'active', email_verified_at: new Date() }),
      getUserRole: jest.fn().mockResolvedValue('USER'),
    };
    const devices = { getOwned: jest.fn() };
    const repository = { listPlanningContext: jest.fn() };
    const controller = new ToolExecutionController({ verifyAsync } as never, config as never,
      users as never, {} as never, devices as never, repository as never);
    const query = { session_id: 'session', device_id: '42', from: '2026-12-01T00:00:00Z',
      to: '2026-12-05T00:00:00Z' };
    await expect(controller.planningContext('Bearer token', 'fixture',
      { ...query, session_id: 'other' })).rejects.toMatchObject({ status: 401 });
    await expect(controller.planningContext('Bearer token', 'fixture',
      { ...query, device_id: '43' })).rejects.toMatchObject({ status: 401 });
    expect(repository.listPlanningContext).not.toHaveBeenCalled();
    await controller.planningContext('Bearer token', 'fixture', query);
    expect(devices.getOwned).toHaveBeenCalledWith('7', '42');
    expect(repository.listPlanningContext).toHaveBeenCalledWith('7', new Date(query.from), new Date(query.to));
  });

  it('expands recurring time and applies cancelled and rescheduled exceptions', () => {
    const from = new Date('2026-12-02T00:00:00Z');
    const to = new Date('2026-12-06T00:00:00Z');
    const start = '2026-12-01T11:00:00Z';
    const master = { id: '1', starts_at: start, ends_at: '2026-12-01T12:00:00Z',
      timezone: 'Asia/Ho_Chi_Minh', recurrence_rule: 'FREQ=DAILY;COUNT=4',
      series_id: 'series', recurrence_index: 0 };
    const deleted = { id: '2', starts_at: start, status: 'cancelled', series_id: 'series',
      recurrence_index: 1, recurrence_exception: true };
    const moved = { id: '3', starts_at: '2026-12-05T06:00:00Z', ends_at: '2026-12-05T07:00:00Z',
      series_id: 'series', recurrence_index: 2, recurrence_exception: true };
    const result = planningOccurrences([master, deleted, moved], from, to);
    expect(result.blockers).toEqual([]);
    expect(result.occurrences.map(row => [row.key, row.starts_at])).toEqual([
      ['1:3', '2026-12-04T11:00:00.000Z'], ['3', '2026-12-05T06:00:00.000Z'],
    ]);
    expect(planningOccurrences([{ ...master, recurrence_rule: 'FREQ=MONTHLY;BYDAY=FR' }],
      from, to).blockers).toEqual(['calendar_occurrences_and_exceptions']);
  });

  it('requires a dedicated device-bound delegation for a commit', async () => {
    const principal = { sub: '7', typ: 'tool_delegation', scope: 'schedule.query', sid: 'session', did: '42' };
    const verifyAsync = jest.fn().mockResolvedValue(principal);
    const config = { get: jest.fn().mockReturnValue('fixture'), getOrThrow: jest.fn() };
    const users = {
      getUserById: jest.fn().mockResolvedValue({ id: '7', status: 'active', email_verified_at: new Date() }),
      getUserRole: jest.fn().mockResolvedValue('USER'),
    };
    const devices = { getOwned: jest.fn() };
    const repository = { commitPlanningDraft: jest.fn() };
    const controller = new ToolExecutionController({ verifyAsync } as never, config as never,
      users as never, {} as never, devices as never, repository as never);
    const query = { session_id: 'session', device_id: '42' };
    const body = { confirmed: true };
    await expect(controller.planningCommit('Bearer token', 'fixture', query, body))
      .rejects.toMatchObject({ status: 401 });
    verifyAsync.mockResolvedValue({ ...principal, scope: 'planning.commit', did: undefined });
    await expect(controller.planningCommit('Bearer token', 'fixture', query, body))
      .rejects.toMatchObject({ status: 403 });
    expect(repository.commitPlanningDraft).not.toHaveBeenCalled();
    verifyAsync.mockResolvedValue({ ...principal, scope: 'planning.commit' });
    await controller.planningCommit('Bearer token', 'fixture', query, body);
    expect(repository.commitPlanningDraft).toHaveBeenCalledWith('7', body, expect.objectContaining({binding:{deviceId:'42',sessionId:'session'},authorizeConflict:expect.any(Function)}));
  });
});
