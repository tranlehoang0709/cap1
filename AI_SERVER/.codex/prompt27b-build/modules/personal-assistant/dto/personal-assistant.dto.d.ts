export declare const ALLOWED_TASK_PRIORITIES: readonly ["HIGH", "MEDIUM", "LOW"];
export type TaskPriority = (typeof ALLOWED_TASK_PRIORITIES)[number];
export declare const ALLOWED_TASK_SORT_MODES: readonly ["default", "priority_desc", "priority_asc"];
export type TaskSortMode = (typeof ALLOWED_TASK_SORT_MODES)[number];
export declare const ALLOWED_TASK_STATUSES: readonly ["pending", "in_progress", "partial", "completed", "cancelled"];
export type TaskStatus = (typeof ALLOWED_TASK_STATUSES)[number];
export declare const ALLOWED_PLAN_STATUSES: readonly ["active", "completed", "paused", "cancelled"];
export type PlanStatus = (typeof ALLOWED_PLAN_STATUSES)[number];
export declare const ALLOWED_EVENT_STATUSES: readonly ["scheduled", "completed", "cancelled"];
export type EventStatus = (typeof ALLOWED_EVENT_STATUSES)[number];
export declare const ALLOWED_REMINDER_CHANNELS: readonly ["VOICE", "WEB", "BOTH"];
export type ReminderChannel = (typeof ALLOWED_REMINDER_CHANNELS)[number];
export declare const ALLOWED_REMINDER_STATUSES: readonly ["pending", "disabled", "delivered", "acknowledged", "cancelled"];
export type ReminderStatus = (typeof ALLOWED_REMINDER_STATUSES)[number];
export declare class ListTasksQueryDto {
    page: number;
    limit: number;
    search?: string;
    status?: TaskStatus;
    priority?: TaskPriority;
    plan_id?: string;
    parent_task_id?: string;
    sort_by?: TaskSortMode;
}
export declare class CreateTaskDto {
    title: string;
    description?: string | null;
    due_at?: string | null;
    priority?: TaskPriority;
    plan_id?: string | null;
    event_id?: string | null;
    parent_task_id?: string | null;
    session_number?: number | null;
}
export declare class UpdateTaskDto {
    title?: string;
    description?: string | null;
    due_at?: string | null;
    priority?: TaskPriority;
    status?: 'pending' | 'in_progress' | 'partial';
    progress_percent?: number;
    plan_id?: string | null;
    event_id?: string | null;
    parent_task_id?: string | null;
    session_number?: number | null;
    expected_updated_at?: string;
}
export declare class UpdateTaskPriorityDto {
    priority: TaskPriority;
    expected_updated_at?: string;
    title?: string;
    description?: string | null;
    due_at?: string | null;
    plan_id?: string | null;
    session_number?: number | null;
}
export declare class CompleteActionDto {
    expected_updated_at?: string;
}
export declare class ReopenTaskDto {
    status?: 'pending' | 'in_progress';
    progress_percent?: number;
    expected_updated_at?: string;
}
export declare class CancelTaskDto {
    reason?: string;
    expected_updated_at?: string;
}
export declare class ResolveTaskReferenceDto {
    reference: string;
}
export declare class ListPlansQueryDto {
    page: number;
    limit: number;
    status?: PlanStatus;
}
export declare class CreatePlanSessionSeedDto {
    session_number?: number;
    title: string;
    description?: string | null;
    priority?: TaskPriority;
    due_at?: string | null;
}
export declare class CreatePlanDto {
    confirmed?: boolean;
    title: string;
    description?: string | null;
    goal?: string | null;
    total_sessions: number;
    start_date?: string | null;
    end_date?: string | null;
    sessions?: CreatePlanSessionSeedDto[];
}
export declare class SavedPlanSlotDto {
    task_id: string;
    starts_at: string;
    ends_at: string;
}
export declare class UpdatePlanDto {
    source_version?: string;
    expected_version?: string;
    allow_conflict?: boolean;
    slots?: SavedPlanSlotDto[];
    confirmed?: boolean;
    title?: string;
    description?: string | null;
    goal?: string | null;
    total_sessions?: number;
    status?: PlanStatus;
    start_date?: string | null;
    end_date?: string | null;
    sessions?: CreatePlanSessionSeedDto[];
}
export declare class ListEventsQueryDto {
    page: number;
    limit: number;
    search?: string;
    status?: EventStatus;
    plan_id?: string;
    from?: string;
    to?: string;
}
export declare const ALLOWED_RECURRENCE_FREQS: readonly ["DAILY", "WEEKLY", "MONTHLY", "YEARLY"];
export declare const ALLOWED_WEEKDAYS: readonly ["MO", "TU", "WE", "TH", "FR", "SA", "SU"];
export declare const ALLOWED_EVENT_EDIT_SCOPES: readonly ["single", "series", "future"];
export type EventEditScope = (typeof ALLOWED_EVENT_EDIT_SCOPES)[number];
export declare class RecurrenceRuleDto {
    freq: 'DAILY' | 'WEEKLY' | 'MONTHLY' | 'YEARLY';
    interval?: number;
    byweekday?: Array<'MO' | 'TU' | 'WE' | 'TH' | 'FR' | 'SA' | 'SU'>;
    until?: string | null;
    count?: number | null;
    timezone?: string;
}
export declare class CreateEventDto {
    title: string;
    description?: string | null;
    location?: string | null;
    start_at: string;
    end_at?: string | null;
    plan_id?: string | null;
    timezone?: string;
    recurrence_rule?: RecurrenceRuleDto | null;
}
export declare class UpdateEventDto {
    title?: string;
    description?: string | null;
    location?: string | null;
    start_at?: string;
    end_at?: string | null;
    status?: EventStatus;
    plan_id?: string | null;
    timezone?: string;
    recurrence_rule?: RecurrenceRuleDto | null;
    edit_scope?: EventEditScope;
    occurrence_index?: number;
    update_reminders?: boolean;
}
export declare class ListRemindersQueryDto {
    page: number;
    limit: number;
    status?: ReminderStatus;
    channel?: ReminderChannel;
    task_id?: string;
    event_id?: string;
    overdue?: 'true' | 'false';
}
export declare class CreateReminderDto {
    occurrence_start?: string;
    message: string;
    remind_at?: string;
    offset_minutes?: number;
    timezone?: string;
    channel?: ReminderChannel;
    task_id?: string | null;
    event_id?: string | null;
    device_id?: string | null;
}
export declare class UpdateReminderDto {
    expected_revision?: string;
    offset_minutes?: number;
    immediate?: boolean;
    message?: string;
    remind_at?: string;
    timezone?: string;
    channel?: ReminderChannel;
    status?: ReminderStatus;
    task_id?: string | null;
    event_id?: string | null;
}
export declare class AcknowledgeReminderDto {
    device_id?: string | null;
    channel?: ReminderChannel;
}
export declare class ListMemoriesQueryDto {
    page: number;
    limit: number;
    search?: string;
    category?: string;
}
export declare class CreateMemoryDto {
    consent: boolean;
    memory_key: string;
    memory_value: string;
    category?: string | null;
    confidence?: number | null;
    source_conversation_id?: string | null;
}
export declare class UpdateMemoryDto {
    expected_revision?: string;
    consent: boolean;
    memory_key?: string;
    memory_value?: string;
    category?: string | null;
    confidence?: number | null;
}
export declare class SavedPlanCancellationDto {
    scope: 'remaining' | 'session';
    session_number?: number;
    expected_version?: string;
}
