import { Pool } from 'mysql2/promise';
import type { CalendarRepository } from './calendar.repository';
type ReadContext = CalendarRepository['listPlanningContext'];
export type PlanningConflictSnapshot = {
    fingerprint: string;
    conflict_version: string;
    conflicting_sessions: number;
    total_sessions: number;
};
export type PlanningCommitOptions = {
    preview?: boolean;
    binding?: {
        deviceId: string;
        sessionId: string;
    };
    authorizeConflict?: (pendingId: string, snapshot: PlanningConflictSnapshot) => void;
};
export declare function commitPlanningDraft(pool: Pool, readContext: ReadContext, userId: string, input: unknown, options?: PlanningCommitOptions): Promise<PlanningConflictSnapshot | {
    plan_id: string;
    replay: boolean;
    events: any;
}>;
export {};
