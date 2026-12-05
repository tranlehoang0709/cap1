import { SavedPlanCancellationDto } from './dto/personal-assistant.dto';
import { AuthenticatedUser } from '../auth/auth.types';
import { AcknowledgeReminderDto, CancelTaskDto, CompleteActionDto, CreateEventDto, CreateMemoryDto, CreatePlanDto, CreateReminderDto, CreateTaskDto, ListEventsQueryDto, ListMemoriesQueryDto, ListPlansQueryDto, ListRemindersQueryDto, ListTasksQueryDto, ReopenTaskDto, ResolveTaskReferenceDto, UpdateEventDto, UpdateMemoryDto, UpdatePlanDto, UpdateReminderDto, UpdateTaskDto, UpdateTaskPriorityDto } from './dto/personal-assistant.dto';
import { PersonalAssistantService } from './personal-assistant.service';
export declare class PersonalAssistantController {
    private readonly pa;
    constructor(pa: PersonalAssistantService);
    listTasks(user: AuthenticatedUser, query: ListTasksQueryDto): Promise<{
        page: number;
        limit: number;
        total_pages: number;
        allowed_priorities: ("LOW" | "MEDIUM" | "HIGH")[];
        items: import("./personal-assistant.repository").PersonalTaskRecord[];
        total: number;
        summary: import("./personal-assistant.repository").TaskSummaryRecord;
    }>;
    listIncompleteTasks(user: AuthenticatedUser, query: ListTasksQueryDto): Promise<{
        page: number;
        limit: number;
        total_pages: number;
        missed_plans: {
            plan_id: string;
            consecutive_missed_sessions: number;
            first_missed_task_id: string;
        }[];
        items: import("./personal-assistant.repository").PersonalTaskRecord[];
        total: number;
    }>;
    taskReport(user: AuthenticatedUser, period: string, date: string, timezone?: string): Promise<{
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
    taskDeadlines(user: AuthenticatedUser): Promise<{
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
        status: import("./dto/personal-assistant.dto").TaskStatus;
        priority: import("./dto/personal-assistant.dto").TaskPriority;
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
        subtasks?: import("./personal-assistant.repository").PersonalTaskRecord[];
        created_at: string;
        updated_at: string;
        already_completed?: boolean;
        already_reopened?: boolean;
    }[]>;
    resolveTask(user: AuthenticatedUser, dto: ResolveTaskReferenceDto): Promise<import("./personal-assistant.repository").PersonalTaskRecord>;
    getTask(user: AuthenticatedUser, id: string): Promise<import("./personal-assistant.repository").PersonalTaskRecord>;
    createTask(user: AuthenticatedUser, dto: CreateTaskDto): Promise<import("./personal-assistant.repository").PersonalTaskRecord>;
    updateTask(user: AuthenticatedUser, id: string, dto: UpdateTaskDto): Promise<import("./personal-assistant.repository").PersonalTaskRecord>;
    updatePriority(user: AuthenticatedUser, id: string, dto: UpdateTaskPriorityDto): Promise<import("./personal-assistant.repository").PersonalTaskRecord>;
    completeTask(user: AuthenticatedUser, id: string, dto: CompleteActionDto): Promise<import("./personal-assistant.repository").PersonalTaskRecord>;
    reopenTask(user: AuthenticatedUser, id: string, dto: ReopenTaskDto): Promise<import("./personal-assistant.repository").PersonalTaskRecord>;
    cancelTask(user: AuthenticatedUser, id: string, dto: CancelTaskDto): Promise<import("./personal-assistant.repository").PersonalTaskRecord>;
    deleteTask(user: AuthenticatedUser, id: string): Promise<{
        success: true;
        id: string;
    }>;
    listPlans(user: AuthenticatedUser, query: ListPlansQueryDto): Promise<{
        page: number;
        limit: number;
        total_pages: number;
        items: import("./personal-assistant.repository").PersonalPlanRecord[];
        total: number;
    }>;
    getPlan(user: AuthenticatedUser, id: string): Promise<import("./personal-assistant.repository").PersonalPlanRecord>;
    createPlan(user: AuthenticatedUser, dto: CreatePlanDto): Promise<import("./personal-assistant.repository").PersonalPlanRecord>;
    previewPlanUpdate(user: AuthenticatedUser, id: string, dto: UpdatePlanDto): Promise<import("./personal-assistant.repository").PersonalPlanRecord | {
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
    updatePlan(user: AuthenticatedUser, id: string, dto: UpdatePlanDto): Promise<import("./personal-assistant.repository").PersonalPlanRecord | {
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
    completePlanSession(user: AuthenticatedUser, id: string, sessionId: string, dto: CompleteActionDto): Promise<import("./personal-assistant.repository").PersonalPlanRecord>;
    cancelPlan(user: AuthenticatedUser, id: string, body: SavedPlanCancellationDto): Promise<{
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
    listEvents(user: AuthenticatedUser, query: ListEventsQueryDto): Promise<{
        page: number;
        limit: number;
        total_pages: number;
        items: import("./personal-assistant.repository").PersonalEventRecord[];
        total: number;
    }>;
    getEvent(user: AuthenticatedUser, id: string): Promise<import("./personal-assistant.repository").PersonalEventRecord>;
    createEvent(user: AuthenticatedUser, dto: CreateEventDto): Promise<import("./personal-assistant.repository").PersonalEventRecord>;
    updateEvent(user: AuthenticatedUser, id: string, dto: UpdateEventDto): Promise<import("./personal-assistant.repository").PersonalEventRecord>;
    deleteEvent(user: AuthenticatedUser, id: string, scope?: 'single' | 'series' | 'future', original?: string, version?: string): Promise<{
        id: string;
        success: true;
        scope: "single" | "series";
        occurrence_start: string | undefined;
        queued_deliveries: number;
    }>;
    listReminders(user: AuthenticatedUser, query: ListRemindersQueryDto): Promise<{
        page: number;
        limit: number;
        total_pages: number;
        items: import("./personal-assistant.repository").PersonalReminderRecord[];
        total: number;
    }>;
    claimWebReminderDeliveries(user: AuthenticatedUser): Promise<{
        items: {
            id: any;
            delivery_id: any;
            message: string;
            kind: any;
            timezone: any;
            starts_at: string | null;
        }[];
    }>;
    markWebReminderDisplayed(user: AuthenticatedUser, id: string): Promise<{
        status: string;
    }>;
    acknowledgeWebReminderDelivery(user: AuthenticatedUser, id: string): Promise<{
        status: string;
    }>;
    getReminder(user: AuthenticatedUser, id: string): Promise<import("./personal-assistant.repository").PersonalReminderRecord>;
    createReminder(user: AuthenticatedUser, dto: CreateReminderDto): Promise<import("./personal-assistant.repository").PersonalReminderRecord>;
    updateReminder(user: AuthenticatedUser, id: string, dto: UpdateReminderDto): Promise<import("./personal-assistant.repository").PersonalReminderRecord>;
    acknowledgeReminder(user: AuthenticatedUser, id: string, dto: AcknowledgeReminderDto): Promise<import("./personal-assistant.repository").PersonalReminderRecord>;
    deleteReminder(user: AuthenticatedUser, id: string): Promise<{
        success: true;
        id: string;
    }>;
    listMemories(user: AuthenticatedUser, query: ListMemoriesQueryDto): Promise<{
        page: number;
        limit: number;
        total_pages: number;
        items: import("./personal-assistant.repository").PersonalMemoryRecord[];
        total: number;
    }>;
    getMemory(user: AuthenticatedUser, id: string): Promise<import("./personal-assistant.repository").PersonalMemoryRecord>;
    createMemory(user: AuthenticatedUser, dto: CreateMemoryDto): Promise<import("./personal-assistant.repository").PersonalMemoryRecord>;
    updateMemory(user: AuthenticatedUser, id: string, dto: UpdateMemoryDto): Promise<import("./personal-assistant.repository").PersonalMemoryRecord>;
    deleteMemory(user: AuthenticatedUser, id: string): Promise<{
        success: true;
        id: string;
    }>;
}
