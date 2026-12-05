import { CalendarRepository } from './calendar.repository';
import { AuthenticatedUser } from '../auth/auth.types';
export declare class CalendarService {
    private readonly repository;
    constructor(repository: CalendarRepository);
    private date;
    private validateRange;
    listEvents(user: AuthenticatedUser, from?: string, to?: string, voice?: boolean): Promise<{
        items: import("./calendar.repository").CalendarEventRow[];
    }>;
    getEvent(user: AuthenticatedUser, id: string): Promise<import("./calendar.repository").CalendarEventRow>;
    createEvent(user: AuthenticatedUser, dto: Record<string, unknown>, allowConflict?: boolean): Promise<import("./calendar.repository").CalendarEventRow | null>;
    checkConflict(user: AuthenticatedUser, dto: Record<string, unknown>): Promise<{
        has_conflict: boolean;
        conflicting_occurrences: number;
        total_occurrences: number;
        conflict_ratio: number;
        suggest_alternative: boolean;
        conflict_version: string;
    } | {
        has_conflict: boolean;
        starts_at: string;
        ends_at: string;
    }>;
    updateEvent(user: AuthenticatedUser, id: string, dto: Record<string, unknown>, allowConflict?: boolean): Promise<import("./calendar.repository").CalendarEventRow | null>;
    deleteEvent(user: AuthenticatedUser, id: string, scope?: 'single' | 'series', original?: string, version?: string): Promise<{
        id: string;
        success: true;
        scope: "single" | "series";
        occurrence_start: string | undefined;
        queued_deliveries: number;
    }>;
}
export declare class ReminderService {
    private readonly repository;
    constructor(repository: CalendarRepository);
    create(user: AuthenticatedUser, dto: Record<string, unknown>): Promise<import("./calendar.repository").ReminderRow | null>;
    list(user: AuthenticatedUser, status?: string): Promise<{
        items: import("./calendar.repository").ReminderRow[];
    }>;
    due(_limit?: number): Promise<void>;
    ack(_id: string, _result: 'delivered' | 'failed', _failureCode?: string): Promise<void>;
    confirmReceipt(user: AuthenticatedUser, reminderId: string, deliveryId: string): Promise<{
        reminderId: string;
        deliveryId: string;
        status: "acknowledged";
        acknowledgedAt: Date | null;
    }>;
}
