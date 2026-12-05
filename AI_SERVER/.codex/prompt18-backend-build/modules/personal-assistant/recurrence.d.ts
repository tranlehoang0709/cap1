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
}
export interface ExpandedEventOccurrence extends EventSeriesRow {
    occurrence_id: string;
    is_recurring: boolean;
    occurrence_start_at: string;
    occurrence_end_at: string | null;
}
export declare function normalizeTimezone(tz?: string | null): string;
export declare function parseRecurrenceRule(raw: unknown): RecurrenceRule | null;
export declare function generateOccurrenceStartMs(masterStartMs: number, rule: RecurrenceRule, rangeEndMs: number, fallbackTimezone?: string): Array<{
    index: number;
    startMs: number;
}>;
export declare function expandRecurringEvents(rows: EventSeriesRow[], from: Date, to: Date): ExpandedEventOccurrence[];
