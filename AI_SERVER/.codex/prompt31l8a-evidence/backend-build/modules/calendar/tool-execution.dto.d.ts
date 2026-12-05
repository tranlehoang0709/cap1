import { SavedPlanSlotDto } from '../personal-assistant/dto/personal-assistant.dto';
export declare class ToolDelegatedEventDto {
    expected_version?: string;
    conflict_version?: string;
    allow_conflict?: boolean;
    title: string;
    description?: string;
    location?: string;
    edit_scope?: 'single' | 'series';
    occurrence_start?: string;
    exceptions_policy?: 'keep' | 'apply';
    starts_at: string;
    ends_at: string;
    timezone?: string;
    recurrence_rule?: string;
    confirmed?: boolean;
    idempotency_key: string;
    confirmation_proof: string;
}
export declare class ToolExecutionReceiptDto {
    scope: string;
    pending_id?: string;
    arguments?: Record<string, unknown>;
}
export declare class ToolDelegatedDeleteDto {
    edit_scope?: 'single' | 'series';
    occurrence_start?: string;
    title?: string;
    starts_at?: string;
    ends_at?: string;
    timezone?: string;
    expected_version?: string;
    event_id: string;
    idempotency_key: string;
    confirmation_proof: string;
    confirmed?: boolean;
}
export declare class ToolDelegatedEventQueryDto {
    session_id: string;
    device_id?: string;
    from?: string;
    to?: string;
    event_id?: string;
    scope: 'event.query' | 'event.check_conflict' | 'event.create' | 'event.update' | 'event.delete';
}
export declare class ToolDelegationQueryDto {
    session_id: string;
    device_id?: string;
    from?: string;
    to?: string;
}
export declare class ToolAssistantQueryDto extends ToolDelegationQueryDto {
    mode?: 'date' | 'overdue' | 'incomplete';
    include_events?: boolean;
    include_tasks?: boolean;
}
export declare class ToolTaskReadQueryDto {
    session_id: string;
    device_id: string;
}
export declare class ToolReminderQueryDto extends ToolTaskReadQueryDto {
    event_id?: string;
}
export declare class ToolReminderEventQueryDto extends ToolReminderQueryDto {
    occurrence_start?: string;
    from?: string;
    to?: string;
}
export declare class ToolReminderPrepareDto {
    occurrence_start?: string;
    event_id: string;
    expected_version: string;
    offset_minutes: number;
    immediate: boolean;
    both?: boolean;
}
export declare class ToolSeriesReminderPrepareDto {
    event_id: string;
    offset_minutes: number;
    both: boolean;
    from: string;
    to: string;
    occurrence_starts: string[];
}
export declare class ToolReminderChangeDto {
    reminder_id: string;
    expected_revision: string;
    action: 'update' | 'enable' | 'disable' | 'delete';
    offset_minutes?: number;
    remind_at?: string;
    immediate: boolean;
}
export declare class ToolReminderChangeCommitDto {
    pending_id: string;
    action: 'update' | 'enable' | 'disable' | 'delete';
}
export declare class ToolReminderAttemptDto {
    grant: string;
}
export declare class ToolTaskLookupQueryDto extends ToolTaskReadQueryDto {
    priority?: 'LOW' | 'MEDIUM' | 'HIGH';
    task_id?: string;
}
export declare class ToolTaskCreateDto {
    priority?: 'LOW' | 'MEDIUM' | 'HIGH';
    title: string;
    due_at: string;
    description?: string;
    parent_task_id?: string;
}
export declare class ToolTaskCommitDto {
    pending_id: string;
    action?: 'delete';
}
export declare class ToolTaskUpdateDto {
    priority?: 'LOW' | 'MEDIUM' | 'HIGH';
    transition?: 'complete' | 'reopen' | 'cancel';
    action?: 'delete';
    task_id: string;
    expected_version: string;
    title?: string;
    description?: string;
    due_at?: string;
}
export declare class ToolDeadlineQueryDto {
    task_id: string;
}
export declare class ToolDeadlineConfigureDto extends ToolDeadlineQueryDto {
    expected_revision: string;
    timezone: string;
    enabled?: boolean;
    minutes?: number[];
}
export declare class ToolDeadlineReceiptDto {
    reminder_id: string;
    delivery_id: string;
}
export declare class ToolSavedPlanPrepareDto {
    cancel_scope?: 'remaining' | 'session';
    snapshot_only?: boolean;
    source_version?: string;
    slots?: SavedPlanSlotDto[];
    session_number?: number;
    starts_at?: string;
    ends_at?: string;
    plan_id?: string;
    reference: string;
    title?: string;
    description?: string;
    start_date?: string;
    end_date?: string;
}
export declare class ToolSavedPlanCommitDto extends ToolTaskCommitDto {
    rejected?: boolean;
    allow_conflict?: boolean;
}
