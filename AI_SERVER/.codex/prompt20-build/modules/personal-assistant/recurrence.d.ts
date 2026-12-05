export type RecurrenceFreq = 'DAILY' | 'WEEKLY' | 'MONTHLY' | 'YEARLY';
export type WeekdayCode = 'MO' | 'TU' | 'WE' | 'TH' | 'FR' | 'SA' | 'SU';
export interface RecurrenceRule {
    freq: RecurrenceFreq;
    interval: number;
    byweekday?: WeekdayCode[];
    until?: string | null;
    count?: number | null;
    timezone?: string;
}
export interface EventSeriesRow {
    id: string;
    user_id: string;
    plan_id: string | null;
    plan_title: string | null;
    title: string;
    description: string | null;
    location: string | null;
    start_at: string;
    end_at: string | null;
    status: 'scheduled' | 'completed' | 'cancelled';
    timezone: string;
    series_id: string | null;
    recurrence_rule: RecurrenceRule | null;
    recurrence_index: number | null;
    recurrence_exception: boolean;
    deleted_at: string | null;
    created_at: string;
    updated_at: string;
    recurrence_exceptions?: unknown;
}
export interface ExpandedEventOccurrence extends EventSeriesRow {
    occurrence_id: string;
    is_recurring: boolean;
    occurrence_start_at: string;
    occurrence_end_at: string | null;
    original_start_at?: string;
}
export type OccurrenceOverride = ({
    start_at: string;
    end_at: string;
    cancelled?: never;
} | {
    cancelled: true;
    start_at?: string;
    end_at?: string;
}) & {
    title?: string;
    description?: string | null;
    location?: string | null;
};
export type OccurrenceExceptions = {
    version: 1;
    overrides: Record<string, OccurrenceOverride>;
    series?: {
        start_at: string;
        end_at: string;
    };
    bindings?: Record<string, {
        original_start_at: string;
        delivery_ids: string[];
    }>;
};
export type SeriesChanges = {
    title?: string;
    description?: string;
    location?: string;
    exceptionsPolicy?: 'keep' | 'apply';
};
export declare function occurrenceExceptions(raw: unknown): OccurrenceExceptions;
export declare function eventSeriesRow(row: Record<string, any>): EventSeriesRow;
export declare function originalOccurrence(row: EventSeriesRow, original: string): {
    original_start_at: string;
    start_at: string;
    status: "cancelled" | "scheduled" | "completed";
    end_at: string | null;
    cancelled?: never;
    title: string;
    description: string | null;
    location: string | null;
    id: string;
    user_id: string;
    plan_id: string | null;
    plan_title: string | null;
    timezone: string;
    series_id: string | null;
    recurrence_rule: RecurrenceRule | null;
    recurrence_index: number | null;
    recurrence_exception: boolean;
    deleted_at: string | null;
    created_at: string;
    updated_at: string;
    recurrence_exceptions?: unknown;
} | {
    original_start_at: string;
    start_at: string;
    status: "cancelled" | "scheduled" | "completed";
    end_at: string | null;
    cancelled: true;
    title: string;
    description: string | null;
    location: string | null;
    id: string;
    user_id: string;
    plan_id: string | null;
    plan_title: string | null;
    timezone: string;
    series_id: string | null;
    recurrence_rule: RecurrenceRule | null;
    recurrence_index: number | null;
    recurrence_exception: boolean;
    deleted_at: string | null;
    created_at: string;
    updated_at: string;
    recurrence_exceptions?: unknown;
};
export declare function seriesTimes(row: EventSeriesRow): {
    start_at: string;
    end_at: string;
};
export declare function projectSeries(row: EventSeriesRow, start: Date, end: Date, changes?: SeriesChanges): {
    recurrence_exceptions: OccurrenceExceptions;
    location: string | null;
    description: string | null;
    title: string;
    id: string;
    user_id: string;
    plan_id: string | null;
    plan_title: string | null;
    start_at: string;
    end_at: string | null;
    status: "scheduled" | "completed" | "cancelled";
    timezone: string;
    series_id: string | null;
    recurrence_rule: RecurrenceRule | null;
    recurrence_index: number | null;
    recurrence_exception: boolean;
    deleted_at: string | null;
    created_at: string;
    updated_at: string;
};
export declare function overlappingOccurrences(rows: Record<string, any>[], from: Date, to: Date, excludeEventId?: string): ExpandedEventOccurrence[];
export declare function normalizeTimezone(tz?: string | null): string;
export declare function parseRecurrenceRule(raw: unknown): RecurrenceRule | null;
export declare function generateOccurrenceStartMs(masterStartMs: number, rule: RecurrenceRule, rangeEndMs: number, fallbackTimezone?: string): Array<{
    index: number;
    startMs: number;
}>;
export declare function expandRecurringEvents(rows: EventSeriesRow[], from: Date, to: Date): ExpandedEventOccurrence[];
