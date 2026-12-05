import { Pool, PoolConnection, RowDataPacket } from 'mysql2/promise';
import { EventStatus, ReminderChannel, ReminderStatus, TaskPriority, TaskSortMode, TaskStatus } from './dto/personal-assistant.dto';
import { RecurrenceRule } from './recurrence';
export interface PersonalTaskRecord {
    id: string;
    user_id: string;
    plan_id: string | null;
    plan_title: string | null;
    event_id: string | null;
    event_title?: string | null;
    parent_task_id: string | null;
    parent_task_title: string | null;
    session_number: number | null;
    title: string;
    description: string | null;
    status: TaskStatus;
    priority: TaskPriority;
    progress_percent: number;
    aggregated_progress_percent?: number | null;
    effective_progress_percent?: number;
    active_subtask_count?: number;
    due_at: string | null;
    completed_at: string | null;
    cancelled_at: string | null;
    cancel_reason: string | null;
    can_cancel: boolean;
    can_delete: boolean;
    subtask_count?: number;
    subtasks?: PersonalTaskRecord[];
    created_at: string;
    updated_at: string;
    already_completed?: boolean;
    already_reopened?: boolean;
}
export interface PersonalPlanSessionRecord {
    id: string;
    task_id: string;
    session_number: number;
    title: string;
    description: string | null;
    status: TaskStatus;
    priority: TaskPriority;
    progress_percent: number;
    completed_at: string | null;
    updated_at: string;
}
export interface PersonalPlanRecord {
    id: string;
    user_id: string;
    title: string;
    description: string | null;
    goal: string | null;
    status: string;
    total_sessions: number;
    completed_sessions: number;
    remaining_sessions: number;
    cancelled_sessions?: number;
    progress_percent: number;
    start_date: string | null;
    end_date: string | null;
    created_at: string;
    updated_at: string;
    sessions: PersonalPlanSessionRecord[];
    already_completed?: boolean;
}
export interface TaskSummaryRecord {
    completed_tasks: number;
    pending_tasks: number;
    cancelled_tasks: number;
    total_tasks: number;
    completion_percent: number;
}
export interface PersonalEventRecord {
    id: string;
    user_id: string;
    plan_id: string | null;
    plan_title: string | null;
    title: string;
    description: string | null;
    location: string | null;
    start_at: string;
    end_at: string | null;
    status: EventStatus;
    timezone: string;
    series_id: string | null;
    recurrence_rule: RecurrenceRule | null;
    recurrence_index: number | null;
    recurrence_exception: boolean;
    occurrence_id?: string;
    original_start_at?: string;
    version?: string;
    is_recurring?: boolean;
    has_conflict: boolean;
    conflicting_event_ids: string[];
    created_at: string;
    updated_at: string;
}
export interface ReminderDeliveryRecord {
    id: string;
    reminder_id: string;
    device_id: string | null;
    channel: string;
    status: string;
    attempt_count: number;
    next_retry_at: string | null;
    delivered_at: string | null;
    acknowledged_at: string | null;
    error_message: string | null;
    created_at: string;
}
export interface PersonalReminderRecord {
    original_start_at?: string;
    id: string;
    user_id: string;
    task_id: string | null;
    task_title: string | null;
    event_id: string | null;
    event_title: string | null;
    remind_at: string;
    timezone: string;
    is_overdue: boolean;
    revision?: string;
    advance_minutes?: number | null;
    event_version?: string;
    event_starts_at?: string | null;
    immediate?: boolean;
    message: string;
    channel: ReminderChannel;
    status: ReminderStatus;
    deliveries: ReminderDeliveryRecord[];
    created_at: string;
    updated_at: string;
}
export interface PersonalMemoryRecord {
    revision: string;
    id: string;
    user_id: string;
    memory_key: string;
    memory_value: string;
    category: string | null;
    confidence: number | null;
    source_conversation_id: string | null;
    created_at: string;
    updated_at: string;
}
export declare class PersonalAssistantRepository {
    private readonly pool;
    constructor(pool: Pool);
    withTransaction<T>(work: (conn: PoolConnection) => Promise<T>): Promise<T>;
    findTaskByIdRaw(taskId: string, conn?: PoolConnection, forUpdate?: boolean): Promise<(PersonalTaskRecord & {
        deleted_at: string | null;
    }) | null>;
    findSubtasksByParentId(userId: string, parentTaskId: string, conn?: PoolConnection): Promise<PersonalTaskRecord[]>;
    listTasks(userId: string, filters: {
        page: number;
        limit: number;
        search?: string;
        status?: string;
        priority?: string;
        plan_id?: string;
        parent_task_id?: string;
        sort_by?: TaskSortMode;
    }): Promise<{
        items: PersonalTaskRecord[];
        total: number;
        summary: TaskSummaryRecord;
    }>;
    getUserTaskSummary(userId: string, conn?: PoolConnection): Promise<TaskSummaryRecord>;
    listIncompleteTasks(userId: string, page: number, limit: number): Promise<{
        items: PersonalTaskRecord[];
        total: number;
    }>;
    getMissedPlanSessions(userId: string, now: Date, conn?: PoolConnection): Promise<{
        plan_id: string;
        consecutive_missed_sessions: number;
        first_missed_task_id: string;
    }[]>;
    getTaskReport(userId: string, start: Date, end: Date): Promise<{
        total_tasks: number;
        completed_tasks: number;
        cancelled_tasks: number;
        incomplete_tasks: number;
        completion_percent: number;
    }>;
    getTaskDeadlines(userId: string, now: Date): Promise<{
        deadline_state: string;
        id: string;
        user_id: string;
        plan_id: string | null;
        plan_title: string | null;
        event_id: string | null;
        event_title?: string | null;
        parent_task_id: string | null;
        parent_task_title: string | null;
        session_number: number | null;
        title: string;
        description: string | null;
        status: TaskStatus;
        priority: TaskPriority;
        progress_percent: number;
        aggregated_progress_percent?: number | null;
        effective_progress_percent?: number;
        active_subtask_count?: number;
        due_at: string | null;
        completed_at: string | null;
        cancelled_at: string | null;
        cancel_reason: string | null;
        can_cancel: boolean;
        can_delete: boolean;
        subtask_count?: number;
        subtasks?: PersonalTaskRecord[];
        created_at: string;
        updated_at: string;
        already_completed?: boolean;
        already_reopened?: boolean;
    }[]>;
    taskWarningConfiguration(userId: string, taskId: string, change?: {
        expected_revision: string;
        enabled?: boolean;
        minutes?: number[];
        timezone: string;
    }): Promise<{
        revision: string;
        enabled: boolean;
        minutes: number[];
        timezone: string;
        id: string;
        user_id: string;
        title: any;
        due_at: string | null;
    }>;
    sweepTaskAlerts(now: Date): Promise<void>;
    private insertTaskAlertIfAbsent;
    findPlanByIdRaw(planId: string, conn?: PoolConnection, forUpdate?: boolean): Promise<RowDataPacket | null>;
    private taskPlanSchemaPromise?;
    private taskPlanSchema;
    findSessionTaskByPlanAndNumber(planId: string, sessionNumber: number, conn?: PoolConnection, forUpdate?: boolean): Promise<PersonalTaskRecord | null>;
    insertTask(conn: PoolConnection, input: {
        user_id: string;
        plan_id: string | null;
        session_number: number | null;
        title: string;
        description: string | null;
        status: TaskStatus;
        priority: TaskPriority;
        progress_percent: number;
        due_at: Date | null;
        completed_at?: Date | null;
        event_id?: string | null;
        parent_task_id?: string | null;
    }): Promise<PersonalTaskRecord>;
    updateTaskFields(conn: PoolConnection, taskId: string, fields: {
        event_id: string | null;
        parent_task_id: string | null;
        title: string;
        description: string | null;
        due_at: Date | null;
        priority: TaskPriority;
        status: TaskStatus;
        progress_percent: number;
        plan_id: string | null;
        session_number: number | null;
    }): Promise<PersonalTaskRecord>;
    updateTaskPriorityOnly(conn: PoolConnection, taskId: string, priority: TaskPriority): Promise<PersonalTaskRecord>;
    markTaskCompleted(conn: PoolConnection, taskId: string): Promise<PersonalTaskRecord>;
    markTaskReopened(conn: PoolConnection, taskId: string, status: 'pending' | 'in_progress', progressPercent: number): Promise<PersonalTaskRecord>;
    detachSubtasksOnParentDelete(conn: PoolConnection, userId: string, parentTaskId: string): Promise<void>;
    markTaskCancelled(conn: PoolConnection, taskId: string, reason: string | null): Promise<PersonalTaskRecord>;
    softDeleteTask(conn: PoolConnection, userId: string, taskId: string): Promise<void>;
    findTasksByTitleReference(userId: string, reference: string): Promise<PersonalTaskRecord[]>;
    buildPlanRecord(planRow: RowDataPacket, conn?: PoolConnection): Promise<PersonalPlanRecord>;
    listPlans(userId: string, filters: {
        page: number;
        limit: number;
        status?: string;
    }): Promise<{
        items: PersonalPlanRecord[];
        total: number;
    }>;
    insertPlan(conn: PoolConnection, input: {
        user_id: string;
        title: string;
        description: string | null;
        goal: string | null;
        total_sessions: number;
        start_date: string | null;
        end_date: string | null;
    }): Promise<string>;
    updatePlanFields(conn: PoolConnection, planId: string, userId: string, fields: {
        title: string;
        description: string | null;
        goal: string | null;
        total_sessions: number;
        status: string;
        start_date: string | Date | null;
        end_date: string | Date | null;
    }): Promise<void>;
    resolveSavedPlan(userId: string, reference: string): Promise<{
        id: any;
        title: any;
        start_date: string | null;
        end_date: string | null;
    }[]>;
    savedPlanSchedule(conn: PoolConnection, userId: string, planId: string): Promise<{
        tasks: RowDataPacket[];
        events: RowDataPacket[];
        eventIds: any;
    }>;
    applySavedPlanSlot(conn: PoolConnection, userId: string, task: RowDataPacket, event: RowDataPacket, start: Date, end: Date, due: Date | null): Promise<void>;
    updateSavedPlanTask(conn: PoolConnection, userId: string, task: RowDataPacket, due: Date | null): Promise<void>;
    markSavedPlanCancelled(conn: PoolConnection, userId: string, planId: string): Promise<void>;
    planCancellationTasks(conn: PoolConnection, userId: string, planId: string, roots: string[]): Promise<RowDataPacket[]>;
    syncPlanCompletionStatus(conn: PoolConnection, planId: string): Promise<void>;
    private eventColumns;
    deleteEventScope(userId: string, id: string, scope?: 'single' | 'series', original?: string, version?: string): Promise<{
        id: string;
        success: true;
        scope: "single" | "series";
        occurrence_start: string | undefined;
        queued_deliveries: number;
    }>;
    private mapEventRow;
    findConflictingEventIds(userId: string, startAt: Date, endAt: Date | null, excludeEventId?: string, conn?: PoolConnection): Promise<string[]>;
    findEventByIdRaw(eventId: string, conn?: PoolConnection, forUpdate?: boolean): Promise<PersonalEventRecord | null>;
    listEvents(userId: string, filters: {
        page: number;
        limit: number;
        search?: string;
        status?: string;
        plan_id?: string;
        from?: Date | null;
        to?: Date | null;
    }): Promise<{
        items: PersonalEventRecord[];
        total: number;
    }>;
    insertEvent(conn: PoolConnection, input: {
        user_id: string;
        plan_id: string | null;
        title: string;
        description: string | null;
        location: string | null;
        start_at: Date;
        end_at: Date | null;
        timezone?: string;
        series_id?: string | null;
        recurrence_rule?: RecurrenceRule | null;
        recurrence_index?: number | null;
        recurrence_exception?: boolean;
        status?: EventStatus;
    }): Promise<PersonalEventRecord>;
    findSeriesException(conn: PoolConnection, seriesId: string, occurrenceIndex: number): Promise<RowDataPacket | null>;
    updateEventFields(conn: PoolConnection, eventId: string, fields: {
        title: string;
        description: string | null;
        location: string | null;
        start_at: Date;
        end_at: Date | null;
        status: EventStatus;
        plan_id: string | null;
        timezone?: string;
        recurrence_rule?: RecurrenceRule | null;
    }): Promise<PersonalEventRecord>;
    softDeleteFutureExceptions(conn: PoolConnection, userId: string, seriesId: string, fromIndex: number): Promise<void>;
    private mapDeliveryRow;
    private mapReminderRow;
    listDeliveriesForReminder(reminderId: string, conn?: PoolConnection, forUpdate?: boolean): Promise<ReminderDeliveryRecord[]>;
    findReminderByIdRaw(reminderId: string, conn?: PoolConnection, forUpdate?: boolean, ownerId?: string): Promise<PersonalReminderRecord | null>;
    listReminders(userId: string, filters: {
        page: number;
        limit: number;
        status?: string;
        channel?: string;
        task_id?: string;
        event_id?: string;
        overdue?: string;
    }): Promise<{
        items: PersonalReminderRecord[];
        total: number;
    }>;
    buildReminderIdempotencyKey(input: {
        user_id: string;
        task_id: string | null;
        event_id: string | null;
        remind_at: Date;
        message: string;
        channel: ReminderChannel;
    }): string;
    findDuplicateActiveReminder(conn: PoolConnection, userId: string, input: {
        task_id: string | null;
        event_id: string | null;
        remind_at: Date;
        message: string;
        channel: ReminderChannel;
        exclude_id?: string;
        occurrence_start?: string;
    }): Promise<boolean>;
    reminderEvents(userId: string, filters: {
        event_id?: string;
        from?: Date;
        to?: Date;
        occurrence_start?: string;
    }, conn?: PoolConnection): Promise<RowDataPacket[]>;
    insertReminder(conn: PoolConnection, input: {
        user_id: string;
        task_id: string | null;
        event_id: string | null;
        remind_at: Date;
        timezone?: string;
        message: string;
        channel: ReminderChannel;
        device_id?: string | null;
        idempotency_key?: string;
        advance_minutes?: number;
        occurrence_start?: string;
    }): Promise<PersonalReminderRecord>;
    updateReminderFields(conn: PoolConnection, reminderId: string, fields: {
        user_id: string;
        message: string;
        remind_at: Date;
        timezone: string;
        status: ReminderStatus;
        advance_minutes: number | null;
        reset_delivery: boolean;
    }): Promise<PersonalReminderRecord>;
    claimWebReminderDeliveries(userId: string): Promise<{
        id: any;
        delivery_id: any;
        message: string;
        kind: any;
        timezone: any;
        starts_at: string | null;
    }[]>;
    voiceReminderDelivery(userId: string, deviceId: string, attempt?: {
        delivery: string;
        reminder: string;
    }): Promise<{
        delivery_id: any;
        reminder_id: any;
        title: string;
        message: string | undefined;
        kind: any;
        timezone: any;
        starts_at: string | null;
        checked_at: string | null;
    } | null>;
    completeVoiceReminderDelivery(userId: string, deviceId: string, delivery: string, reminder: string): Promise<boolean>;
    markWebReminderDisplayed(userId: string, deliveryId: string): Promise<boolean>;
    acknowledgeWebReminderDelivery(userId: string, deliveryId: string): Promise<boolean>;
    deadlineReceiptTargets(userId: string, deviceId: string): Promise<{
        truncated: boolean;
        items: {
            reminder_id: any;
            delivery_id: any;
            due_at: string | undefined;
            title: string;
            minutes: any;
        }[];
    }>;
    acknowledgeDeadlineWarning(userId: string, deviceId: string, reminderId: string, deliveryId: string): Promise<{
        reminderId: string;
        deliveryId: string;
        status: "acknowledged";
        acknowledgedAt: Date | null;
    }>;
    processDueWebReminders(_limit?: number): Promise<{
        processed: number;
        delivered: number;
        retried: number;
    }>;
    acknowledgeReminder(conn: PoolConnection, reminderId: string, channel: string, deviceId: string | null): Promise<PersonalReminderRecord>;
    private memorySchemaPromise?;
    private memorySchema;
    private mapMemoryRow;
    findMemoryByIdRaw(memoryId: string, conn?: PoolConnection, forUpdate?: boolean): Promise<PersonalMemoryRecord | null>;
    findMemoryByKey(userId: string, memoryKey: string, conn?: PoolConnection, forUpdate?: boolean): Promise<PersonalMemoryRecord | null>;
    listMemories(userId: string, filters: {
        page: number;
        limit: number;
        search?: string;
        category?: string;
    }): Promise<{
        items: PersonalMemoryRecord[];
        total: number;
    }>;
    upsertMemory(conn: PoolConnection, input: {
        user_id: string;
        memory_key: string;
        memory_value: string;
        category: string | null;
        confidence: number | null;
        source_conversation_id: string | null;
    }): Promise<PersonalMemoryRecord>;
    updateMemoryFields(conn: PoolConnection, memoryId: string, fields: {
        memory_key: string;
        memory_value: string;
        category: string | null;
        confidence: number | null;
    }): Promise<PersonalMemoryRecord>;
    deleteMemoryById(conn: PoolConnection, memoryId: string): Promise<void>;
    verifyUserDeviceOwnership(userId: string, deviceId: string, conn?: PoolConnection): Promise<boolean>;
    verifyUserConversationOwnership(userId: string, conversationId: string, conn?: PoolConnection): Promise<boolean>;
}
