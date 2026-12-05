type EventRow = {
    id: string;
    starts_at: Date | string;
    ends_at?: Date | string | null;
    timezone?: string;
    status?: string;
    deleted_at?: unknown;
    recurrence_rule?: unknown;
    series_id?: string;
    recurrence_index?: number;
    recurrence_exception?: boolean | number;
    recurrence_exceptions?: unknown;
};
export declare function planningOccurrences(rows: EventRow[], from: Date, to: Date): {
    occurrences: {
        key: string;
        starts_at: string;
        ends_at: string;
    }[];
    blockers: string[];
};
export {};
