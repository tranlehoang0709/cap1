import { PoolConnection, RowDataPacket } from 'mysql2/promise';
export declare const DEADLINE_CONFIG = "[PA-22:config:v1]";
export declare const DEADLINE_ALERT = "[PA-22:";
export type DeadlineConfig = {
    enabled: boolean;
    minutes: number[];
    revision: number;
    timezone: string;
};
export declare function deadlineMinutes(value: unknown): number[];
export declare function deadlineConfig(conn: Pick<PoolConnection, 'execute'>, user: string, task: string, _lock?: boolean): Promise<{
    row: RowDataPacket;
    config: DeadlineConfig;
}>;
export declare function deadlineRevision(task: Record<string, any>, config: DeadlineConfig): string;
export declare function deadlineSchedule(task: Record<string, any>, config: DeadlineConfig, now: Date): {
    minutes: number;
    at: Date;
}[];
export declare function deadlineTag(due: Date, minutes: number): string;
export declare function syncDeadlineWarnings(conn: PoolConnection, user: string, task: Record<string, any>, now: Date): Promise<void>;
export declare function saveDeadlineConfig(conn: PoolConnection, user: string, task: Record<string, any>, expected: string, change: {
    enabled?: boolean;
    minutes?: number[];
    timezone: string;
}, now: Date): Promise<{
    revision: string;
    enabled: boolean;
    minutes: number[];
    timezone: string;
    id: string;
    user_id: string;
    title: any;
    due_at: string | null;
}>;
export declare const deadlineDeliverySql: string;
export declare function deadlineMessage(title: string, due: string | Date, zone: string, now?: Date): string;
