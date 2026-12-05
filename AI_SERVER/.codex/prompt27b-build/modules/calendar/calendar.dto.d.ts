export declare class CreateCalendarEventDto {
    title: string;
    description?: string;
    starts_at: string;
    ends_at: string;
    timezone?: string;
    recurrence_rule?: string;
    confirm_conflict?: boolean;
}
declare const UpdateCalendarEventDto_base: import("@nestjs/common").Type<Partial<CreateCalendarEventDto>>;
export declare class UpdateCalendarEventDto extends UpdateCalendarEventDto_base {
}
export declare class CalendarEventQueryDto {
    from?: string;
    to?: string;
}
export declare class CreateReminderDto {
    occurrence_start?: string;
    message: string;
    remind_at: string;
    timezone?: string;
    calendar_event_id?: string;
    device_id?: string;
}
export declare class ReminderQueryDto {
    status?: string;
}
export declare class ReminderAckDto {
    result: 'delivered' | 'failed';
    failure_code?: string;
}
export declare class DueReminderQueryDto {
    limit?: number;
}
export {};
