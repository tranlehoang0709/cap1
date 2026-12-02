import { PersonalAssistantRepository } from '../src/modules/personal-assistant/personal-assistant.repository';

describe('PA-15 getMissedPlanSessions consecutive 3-session detection', () => {
  const now = new Date('2026-12-02T10:00:00Z');
  const past = new Date('2026-12-01T10:00:00Z');

  function makeRepo(rows: Array<Record<string, unknown>>) {
    const pool = {
      execute: jest.fn().mockResolvedValue([rows]),
    } as any;
    return new PersonalAssistantRepository(pool);
  }

  it('does not warn for 1 or 2 missed sessions, or 3 non-consecutive sessions', async () => {
    const repo2 = makeRepo([
      { id: 1, plan_id: 10, session_number: 1, status: 'pending', due_at: past },
      { id: 2, plan_id: 10, session_number: 2, status: 'in_progress', due_at: past },
    ]);
    expect(await repo2.getMissedPlanSessions('42', now)).toEqual([]);

    const repoGap = makeRepo([
      { id: 1, plan_id: 10, session_number: 1, status: 'pending', due_at: past },
      { id: 2, plan_id: 10, session_number: 2, status: 'completed', due_at: past },
      { id: 3, plan_id: 10, session_number: 3, status: 'pending', due_at: past },
      { id: 4, plan_id: 10, session_number: 4, status: 'pending', due_at: past },
    ]);
    expect(await repoGap.getMissedPlanSessions('42', now)).toEqual([]);
  });

  it('detects 3 consecutive missed sessions and keeps warning even if session 4 is completed', async () => {
    const repo = makeRepo([
      { id: 11, plan_id: 10, session_number: 1, status: 'pending', due_at: past },
      { id: 12, plan_id: 10, session_number: 2, status: 'in_progress', due_at: past },
      { id: 13, plan_id: 10, session_number: 3, status: 'partial', due_at: past },
      { id: 14, plan_id: 10, session_number: 4, status: 'completed', due_at: past },
    ]);
    const warnings = await repo.getMissedPlanSessions('42', now);
    expect(warnings).toEqual([
      { plan_id: '10', consecutive_missed_sessions: 3, first_missed_task_id: '11', missed_sessions: [1, 2, 3] },
    ]);
  });

  it('does not double-count multiple tasks in the same session or combine across plans', async () => {
    const repo = makeRepo([
      { id: 21, plan_id: 10, session_number: 1, status: 'pending', due_at: past },
      { id: 22, plan_id: 10, session_number: 1, status: 'pending', due_at: past },
      { id: 23, plan_id: 10, session_number: 2, status: 'pending', due_at: past },
      { id: 24, plan_id: 20, session_number: 3, status: 'pending', due_at: past },
    ]);
    expect(await repo.getMissedPlanSessions('42', now)).toEqual([]);
  });

  it('does not treat cancelled sessions as missed', async () => {
    const repo = makeRepo([
      { id: 31, plan_id: 10, session_number: 1, status: 'pending', due_at: past },
      { id: 32, plan_id: 10, session_number: 2, status: 'cancelled', due_at: past },
      { id: 33, plan_id: 10, session_number: 3, status: 'pending', due_at: past },
    ]);
    expect(await repo.getMissedPlanSessions('42', now)).toEqual([]);
  });
});
