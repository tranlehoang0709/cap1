import { Pool, PoolConnection, RowDataPacket } from 'mysql2/promise';
import { SeriesChanges } from '../personal-assistant/recurrence';
export interface CalendarEventRow extends RowDataPacket {
    id: string;
    user_id: string;
    title: string;
    description: string | null;
    starts_at: Date;
    ends_at: Date | null;
    timezone: string;
    recurrence_rule: string | null;
    created_at: Date;
    updated_at: Date;
}
export interface ReminderRow extends RowDataPacket {
    id: string;
    delivery_id?: string;
    user_id: string;
    calendar_event_id: string | null;
    device_id: string | null;
    message: string;
    remind_at: Date;
    timezone: string;
    status: string;
    attempt_count: number;
    next_attempt_at: Date | null;
    acknowledged_at: Date | null;
    last_error: string | null;
    created_at: Date;
    updated_at: Date;
}
export declare class CalendarRepository {
    private readonly pool;
    deleteScoped(userId: string, id: string, scope?: 'single' | 'series', original?: string, version?: string, preview?: boolean): Promise<{
        id: string;
        success: true;
        scope: "series" | "single";
        occurrence_start: string | undefined;
        queued_deliveries: number;
    }>;
    constructor(pool: Pool);
    executionReceipt(userId: string, deviceId: string, sessionId: string, scope: string, args: Record<string, unknown>): Promise<{
        status: string;
        execution_id?: undefined;
        data?: undefined;
    } | {
        status: string;
        execution_id: string;
        data: {
            id: string;
            replay: boolean;
        };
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
    executeVoiceMutation(input: import('./voice-mutation').SavedVoiceMutation): Promise<{
        queued_deliveries?: any;
        id: string;
        replay: boolean;
    }>;
    overlaps(userId: string, startsAt: Date, endsAt: Date, excludeId?: string): Promise<boolean>;
    voiceEventState(userId: string, id: string): Promise<RowDataPacket>;
    voiceUpdateConflict(userId: string, id: string, start: Date, end: Date, scope?: string, original?: string, changes?: SeriesChanges): Promise<{
        has_conflict: boolean;
        conflicting_occurrences: number;
        total_occurrences: number;
        conflict_ratio: number;
        suggest_alternative: boolean;
        conflict_version: string;
    }>;
    voiceCreateConflict(userId: string, start: Date, end: Date, recurrenceRule?: string, timezone?: string): Promise<{
        has_conflict: boolean;
        conflicting_occurrences: number;
        total_occurrences: number;
        conflict_ratio: number;
        suggest_alternative: boolean;
        conflict_version: string;
    }>;
    listEvents(userId: string, from?: Date, to?: Date, voice?: boolean): Promise<CalendarEventRow[]>;
    listAssistantTasks(userId: string, mode: 'date' | 'overdue' | 'incomplete', from?: Date, to?: Date): Promise<RowDataPacket[]>;
    getAssistantTaskReport(userId: string, from: Date, to: Date): Promise<{
        items: {
            id: string;
            user_id: string;
            constructor: {
                name: "RowDataPacket";
            };
        }[];
        total_tasks: number;
        completed_tasks: number;
        incomplete_tasks: number;
        completion_percent: number;
    }>;
    listAssistantPlanProgress(userId: string): Promise<{
        id: string;
        user_id: string;
        total_sessions: number;
        completed_sessions: number;
        remaining_sessions: number;
        progress_percent: number;
        constructor: {
            name: "RowDataPacket";
        };
    }[]>;
    listPlanningContext(userId: string, from: Date, to: Date, connection?: PoolConnection): Promise<{
        version: string;
        occurrences: {
            key: string;
            starts_at: string;
            ends_at: string;
        }[];
        blockers: string[];
        events: {
            id: string;
            user_id: string;
            plan_id: string | null;
            starts_at: any;
            ends_at: any;
            timezone: any;
            status: any;
            deleted_at: any;
            recurrence_rule: any;
            series_id: any;
            recurrence_index: any;
            recurrence_exception: any;
            recurrence_exceptions: any;
        }[];
        tasks: {
            id: string;
            user_id: string;
            title: any;
            plan_id: string | null;
            event_id: string | null;
            priority: any;
            status: any;
            progress_percent: any;
            due_at: any;
            remaining_minutes: any;
        }[];
        plans: {
            id: string;
            user_id: string;
            title: any;
            goal: any;
            status: any;
            start_at: any;
            target_end_at: any;
        }[];
    }>;
    commitPlanningDraft(userId: string, input: unknown, options?: import('./planning-commit').PlanningCommitOptions): Promise<import("./planning-commit").PlanningConflictSnapshot | {
        plan_id: string;
        replay: boolean;
        events: any;
    }>;
    findEvent(userId: string, id: string): Promise<CalendarEventRow | null>;
    createEvent(userId: string, data: Record<string, unknown>): Promise<string>;
    createEventAtomic(userId: string, data: Record<string, unknown>): Promise<string>;
    updateEvent(userId: string, id: string, data: Record<string, unknown>): Promise<void>;
    ownsDevice(userId: string, deviceId: string): Promise<boolean>;
    createReminder(userId: string, data: Record<string, unknown>): Promise<string>;
    private readonly reminderProjection;
    listReminders(userId: string, status?: string): Promise<ReminderRow[]>;
    findReminder(id: string): Promise<ReminderRow | null>;
    confirmReceipt(userId: string, reminderId: string, deliveryId: string): Promise<{
        reminderId: string;
        deliveryId: string;
        status: "acknowledged";
        acknowledgedAt: Date | null;
    }>;
}
