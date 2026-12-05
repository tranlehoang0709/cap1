import type { RowDataPacket } from 'mysql2';
import { OnApplicationBootstrap, OnApplicationShutdown } from '@nestjs/common';
import { AcknowledgeReminderDto, CancelTaskDto, CompleteActionDto, CreateEventDto, CreateMemoryDto, CreatePlanDto, CreateReminderDto, CreateTaskDto, ListEventsQueryDto, ListMemoriesQueryDto, ListPlansQueryDto, ListRemindersQueryDto, ListTasksQueryDto, ReopenTaskDto, TaskPriority, TaskStatus, UpdateEventDto, UpdateMemoryDto, UpdatePlanDto, UpdateReminderDto, UpdateTaskDto, UpdateTaskPriorityDto } from './dto/personal-assistant.dto';
import { PersonalAssistantRepository, PersonalEventRecord, PersonalMemoryRecord, PersonalPlanRecord, PersonalReminderRecord, PersonalTaskRecord } from './personal-assistant.repository';
export declare class PersonalAssistantService implements OnApplicationBootstrap, OnApplicationShutdown {
    private readonly repo;
    constructor(repo: PersonalAssistantRepository);
    private timer?;
    private running;
    private readonly logger;
    onApplicationBootstrap(): void;
    onApplicationShutdown(): Promise<void>;
    listTasks(userId: string, query: ListTasksQueryDto): Promise<{
        page: number;
        limit: number;
        total_pages: number;
        allowed_priorities: ("HIGH" | "MEDIUM" | "LOW")[];
        items: PersonalTaskRecord[];
        total: number;
        summary: import("./personal-assistant.repository").TaskSummaryRecord;
    }>;
    listIncompleteTasks(userId: string, query: ListTasksQueryDto): Promise<{
        page: number;
        limit: number;
        total_pages: number;
        missed_plans: {
            plan_id: string;
            consecutive_missed_sessions: number;
            first_missed_task_id: string;
        }[];
        items: PersonalTaskRecord[];
        total: number;
    }>;
    missedPlanSessions(userId: string): Promise<{
        plan_id: string;
        consecutive_missed_sessions: number;
        first_missed_task_id: string;
    }[]>;
    taskDeletionReceipt(userId: string, taskId: string): Promise<{
        id: string;
        deleted: boolean;
    }>;
    taskReport(userId: string, period: string, date: string, timezone?: string): Promise<{
        total_tasks: number;
        completed_tasks: number;
        cancelled_tasks: number;
        incomplete_tasks: number;
        completion_percent: number;
        period: string;
        timezone: string;
        start_at: string;
        end_at: string;
    }>;
    taskDeadlines(userId: string): Promise<{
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
    private resolveValidParentTaskId;
    getTask(userId: string, taskId: string): Promise<PersonalTaskRecord>;
    createTask(userId: string, dto: CreateTaskDto): Promise<PersonalTaskRecord>;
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
    taskVersion(task: PersonalTaskRecord): string;
    updateTask(userId: string, taskId: string, dto: UpdateTaskDto, expectedVersion?: string): Promise<PersonalTaskRecord>;
    updateTaskPriority(userId: string, taskId: string, dto: UpdateTaskPriorityDto, expectedVersion?: string): Promise<PersonalTaskRecord>;
    completeTask(userId: string, taskId: string, dto?: CompleteActionDto, expectedVersion?: string): Promise<PersonalTaskRecord>;
    reopenTask(userId: string, taskId: string, dto?: ReopenTaskDto, expectedVersion?: string): Promise<PersonalTaskRecord>;
    cancelTask(userId: string, taskId: string, dto?: CancelTaskDto, expectedVersion?: string): Promise<PersonalTaskRecord>;
    deleteTask(userId: string, taskId: string, expectedVersion?: string): Promise<{
        success: true;
        id: string;
    }>;
    resolveTaskReference(userId: string, reference: string, titleOnly?: boolean): Promise<PersonalTaskRecord>;
    listPlans(userId: string, query: ListPlansQueryDto): Promise<{
        page: number;
        limit: number;
        total_pages: number;
        items: PersonalPlanRecord[];
        total: number;
    }>;
    getPlan(userId: string, planId: string): Promise<PersonalPlanRecord>;
    createPlan(userId: string, dto: CreatePlanDto): Promise<PersonalPlanRecord>;
    resolveSavedPlan(userId: string, reference: string): Promise<{
        id: any;
        title: any;
        start_date: string | null;
        end_date: string | null;
    }[]>;
    private savedPlanSourceVersion;
    reschedulingSnapshot(userId: string, planId: string): Promise<{
        id: string;
        title: any;
        description: any;
        goal: any;
        start: any;
        end: any;
        inclusive_end: boolean;
        sessions: {
            task_id: string;
            title: any;
            status: any;
            number: number;
            due_at: any;
            event: {
                id: string;
                start_at: any;
                end_at: any;
                timezone: any;
            } | null;
        }[];
        version: string;
    }>;
    updatePlan(userId: string, planId: string, dto: UpdatePlanDto, preview?: boolean): Promise<PersonalPlanRecord | {
        id: string;
        version: string;
        title: string;
        description: string | null;
        start_date: string | null;
        end_date: string | null;
        moved_sessions: number;
        moved_tasks: number;
        conflicting_sessions: string[];
        conflict_ratio: number;
        suggest_alternative: boolean;
    }>;
    completePlanSession(userId: string, planId: string, sessionId: string, dto?: CompleteActionDto): Promise<PersonalPlanRecord>;
    cancelSavedPlan(userId: string, planId: string, scope: 'remaining' | 'session', sessionNumber?: number, version?: string): Promise<{
        id: string;
        title: string;
        scope: "remaining" | "session";
        status: string;
        version: string;
        completed_sessions: number;
        cancelling_sessions: number;
        tasks: number;
        events: number;
        reminders: number;
        queued_deliveries: number;
    } | {
        id: string;
        title: any;
        status: any;
        unchanged: boolean;
    } | {
        queued_deliveries: number;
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
        sessions: import("./personal-assistant.repository").PersonalPlanSessionRecord[];
        already_completed?: boolean;
    }>;
    listEvents(userId: string, query: ListEventsQueryDto): Promise<{
        page: number;
        limit: number;
        total_pages: number;
        items: PersonalEventRecord[];
        total: number;
    }>;
    getEvent(userId: string, eventId: string): Promise<PersonalEventRecord>;
    createEvent(userId: string, dto: CreateEventDto): Promise<PersonalEventRecord>;
    updateEvent(userId: string, eventId: string, dto: UpdateEventDto): Promise<PersonalEventRecord>;
    deleteEvent(userId: string, eventId: string, scope?: 'single' | 'series' | 'future', original?: string, version?: string): Promise<{
        id: string;
        success: true;
        scope: "series" | "single";
        occurrence_start: string | undefined;
        queued_deliveries: number;
    }>;
    listReminders(userId: string, query: ListRemindersQueryDto): Promise<{
        page: number;
        limit: number;
        total_pages: number;
        items: PersonalReminderRecord[];
        total: number;
    }>;
    claimWebReminderDeliveries(userId: string): Promise<{
        items: {
            id: any;
            delivery_id: any;
            message: string;
            kind: any;
            timezone: any;
            starts_at: string | null;
        }[];
    }>;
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
    completeVoiceReminderDelivery(userId: string, deviceId: string, delivery: string, reminder: string): Promise<{
        changed: boolean;
    }>;
    readReminderEvents(userId: string, eventId?: string, from?: string, to?: string, original?: string): Promise<{
        items: RowDataPacket[];
    }>;
    markWebReminderDisplayed(userId: string, deliveryId: string): Promise<{
        status: string;
    }>;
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
    acknowledgeWebReminderDelivery(userId: string, deliveryId: string): Promise<{
        status: string;
    }>;
    getReminder(userId: string, reminderId: string): Promise<PersonalReminderRecord>;
    createReminder(userId: string, dto: CreateReminderDto, voice?: {
        expectedVersion: string;
        immediate: boolean;
    }): Promise<PersonalReminderRecord>;
    updateReminder(userId: string, reminderId: string, dto: UpdateReminderDto, voice?: {
        action: 'update' | 'enable' | 'disable' | 'delete';
        expectedRevision: string;
        expectedEventVersion?: string;
        deviceId: string;
        preview?: boolean;
    }): Promise<PersonalReminderRecord>;
    acknowledgeReminder(userId: string, reminderId: string, dto?: AcknowledgeReminderDto): Promise<PersonalReminderRecord>;
    deleteReminder(userId: string, reminderId: string): Promise<{
        success: true;
        id: string;
    }>;
    listMemories(userId: string, query: ListMemoriesQueryDto): Promise<{
        page: number;
        limit: number;
        total_pages: number;
        items: PersonalMemoryRecord[];
        total: number;
    }>;
    getMemory(userId: string, memoryId: string): Promise<PersonalMemoryRecord>;
    createMemory(userId: string, dto: CreateMemoryDto): Promise<PersonalMemoryRecord>;
    updateMemory(userId: string, memoryId: string, dto: UpdateMemoryDto): Promise<PersonalMemoryRecord>;
    deleteMemory(userId: string, memoryId: string): Promise<{
        success: true;
        id: string;
    }>;
}
