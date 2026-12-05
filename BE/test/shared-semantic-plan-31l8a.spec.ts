import { PersonalAssistantRepository } from '../src/modules/personal-assistant/personal-assistant.repository';

describe('Shared semantic saved-plan lookup', () => {
  it.each([false, true])('scopes PA-15 missed-session query with existing mapping: %s', async (hasDeletedAt) => {
    const pool = { execute: jest.fn(async (sql: string, params: unknown[]) => {
      expect(sql.includes('p.deleted_at IS NULL')).toBe(hasDeletedAt);
      expect(sql).toContain('p.user_id = t.user_id');
      expect(params[0]).toBe('9');
      return [[]];
    })};
    const repo = new PersonalAssistantRepository(pool as any);
    (repo as any).taskPlanSchema = async () => ({planHasDeletedAt:hasDeletedAt,taskOrderCol:'step_order'});
    expect(await repo.getMissedPlanSessions('9',new Date())).toEqual([]);
  });
  it.each([false, true])('respects existing deleted_at mapping: %s', async (hasDeletedAt) => {
    const pool = { execute: jest.fn(async (sql: string, params: unknown[]) => {
      expect(sql).toContain('user_id=?');
      expect(params).toEqual(['9', 'Fixture plan']);
      expect(sql.includes('deleted_at IS NULL')).toBe(hasDeletedAt);
      return [[{id:'7', title:'Fixture plan', start_at:'2032-01-01', target_end_at:'2032-01-03'}]];
    })};
    const repo = new PersonalAssistantRepository(pool as any);
    (repo as any).taskPlanSchema = async () => ({planHasDeletedAt:hasDeletedAt});
    const result = await repo.resolveSavedPlan('9', 'Fixture plan');
    expect(result[0].id).toBe('7');
  });
});
