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
export declare function readPlanningReceipt(pool: Pool, userId: string, input: Record<string, unknown>, binding: {
    deviceId: string;
    sessionId: string;
}): Promise<{
    status: string;
    execution_id?: undefined;
    data?: undefined;
} | {
    status: string;
    execution_id: string;
    data: {
        plan_id: string;
        replay: boolean;
        events: {
            id: string;
            title: string;
            starts_at: string;
            ends_at: string;
        }[];
    };
}>;
export {};
