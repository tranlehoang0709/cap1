import { AuthenticatedUser } from '../auth/auth.types';
import { CalendarEventQueryDto, CreateCalendarEventDto, CreateReminderDto, DueReminderQueryDto, ReminderAckDto, ReminderQueryDto, UpdateCalendarEventDto } from './calendar.dto';
import { CalendarService, ReminderService } from './calendar.service';
export declare class CalendarController {
    private readonly calendar;
    constructor(calendar: CalendarService);
    list(user: AuthenticatedUser, q: CalendarEventQueryDto): Promise<{
        items: import("./calendar.repository").CalendarEventRow[];
    }>;
    create(user: AuthenticatedUser, dto: CreateCalendarEventDto): Promise<import("./calendar.repository").CalendarEventRow | null>;
    get(user: AuthenticatedUser, id: string): Promise<import("./calendar.repository").CalendarEventRow>;
    update(user: AuthenticatedUser, id: string, dto: UpdateCalendarEventDto): Promise<import("./calendar.repository").CalendarEventRow | null>;
    remove(user: AuthenticatedUser, id: string, scope?: 'single' | 'series', original?: string, version?: string): Promise<{
        id: string;
        success: true;
        scope: "single" | "series";
        occurrence_start: string | undefined;
        queued_deliveries: number;
    }>;
}
export declare class ReminderController {
    private readonly reminders;
    constructor(reminders: ReminderService);
    list(user: AuthenticatedUser, q: ReminderQueryDto): Promise<{
        items: import("./calendar.repository").ReminderRow[];
    }>;
    create(user: AuthenticatedUser, dto: CreateReminderDto): Promise<import("./calendar.repository").ReminderRow | null>;
    confirmReceipt(user: AuthenticatedUser, id: string, deliveryId: string): Promise<{
        reminderId: string;
        deliveryId: string;
        status: "acknowledged";
        acknowledgedAt: Date | null;
    }>;
}
export declare class InternalReminderController {
    private readonly reminders;
    constructor(reminders: ReminderService);
    due(q: DueReminderQueryDto): Promise<void>;
    ack(id: string, dto: ReminderAckDto): Promise<void>;
}
