import { Pool } from 'mysql2/promise';
import type { CalendarRepository } from './calendar.repository';
type ReadContext = CalendarRepository['listPlanningContext'];
export declare function commitPlanningDraft(pool: Pool, readContext: ReadContext, userId: string, input: unknown): Promise<{
    plan_id: string;
    replay: boolean;
}>;
export {};
