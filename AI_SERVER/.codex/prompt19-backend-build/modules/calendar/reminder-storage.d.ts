import { PoolConnection } from 'mysql2/promise';
type Channel = 'WEB' | 'VOICE' | 'BOTH';
export declare function reminderTitle(value: string): string;
export declare function reminderChannels(channel: Channel): ('WEB' | 'VOICE')[];
export interface ReminderInsert {
    user_id: string;
    task_id: string | null;
    event_id: string | null;
    remind_at: Date;
    timezone: string;
    message: string;
    channel: Channel;
    device_id?: string | null;
    advance_minutes?: number;
}
export declare function hasEquivalentReminder(conn: PoolConnection, input: ReminderInsert, excludeId?: string): Promise<boolean>;
export declare function insertScheduledReminder(conn: PoolConnection, input: ReminderInsert): Promise<string>;
export declare function eventReminderChanges(conn: Pick<PoolConnection, 'execute'>, userId: string, eventId: string, start: Date, changed: boolean, lock?: boolean, apply?: boolean): Promise<string>;
export {};
