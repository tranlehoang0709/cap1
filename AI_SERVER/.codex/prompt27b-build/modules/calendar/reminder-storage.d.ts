import { PoolConnection } from 'mysql2/promise';
import { EventSeriesRow } from '../personal-assistant/recurrence';
export declare const reminderBindingSql = "(e.recurrence_rule IS NULL OR JSON_CONTAINS(\n  JSON_EXTRACT(e.recurrence_exceptions,CONCAT(CONCAT('$.bindings.\"',CAST(r.id AS CHAR),'\"'),'.delivery_ids')),JSON_QUOTE(CAST(d.id AS CHAR)))=1)";
export declare const reminderOccurrenceActiveSql = "(e.recurrence_rule IS NULL OR COALESCE(JSON_UNQUOTE(\n  JSON_EXTRACT(e.recurrence_exceptions,CONCAT('$.overrides.\"',JSON_UNQUOTE(JSON_EXTRACT(e.recurrence_exceptions,CONCAT(CONCAT('$.bindings.\"',CAST(r.id AS CHAR),'\"'),'.original_start_at'))),'\".cancelled'))),'false')<>'true')";
export declare const reminderStartSql: string;
export declare function boundReminderEvent(event: Record<string, any>, reminderId: string, deliveryId?: string): Record<string, any>;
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
    occurrence_start?: string;
}
export declare function hasEquivalentReminder(conn: PoolConnection, input: ReminderInsert, excludeId?: string): Promise<boolean>;
export declare function insertScheduledReminder(conn: PoolConnection, input: ReminderInsert): Promise<string>;
export declare function eventReminderChanges(conn: Pick<PoolConnection, 'execute'>, userId: string, eventId: string, start: Date, changed: boolean, lock?: boolean, apply?: boolean, scope?: {
    event: EventSeriesRow;
    projected: EventSeriesRow;
    original?: string;
}, preserveFinished?: boolean): Promise<string>;
export declare function cancelEventReminders(conn: Pick<PoolConnection, 'execute'>, userId: string, event: EventSeriesRow | null, original?: string, apply?: boolean, taskId?: string): Promise<{
    queued_deliveries: number;
    reminder_ids: string[];
    delivery_version: string;
}>;
export {};
