import { ToolDeadlineQueryDto, ToolDeadlineConfigureDto, ToolDeadlineReceiptDto, ToolSavedPlanPrepareDto, ToolSavedPlanCommitDto } from './tool-execution.dto';
import { ConfigService } from '@nestjs/config';
import { JwtService } from '@nestjs/jwt';
import { UsersService } from '../users/users.service';
import { CalendarService } from './calendar.service';
import { CalendarRepository } from './calendar.repository';
import { ToolDelegatedEventDto, ToolDelegatedDeleteDto, ToolDelegatedEventQueryDto, ToolDelegationQueryDto, ToolAssistantQueryDto, ToolTaskLookupQueryDto, ToolTaskReadQueryDto, ToolTaskCreateDto, ToolTaskCommitDto } from './tool-execution.dto';
import { ResolveTaskReferenceDto } from '../personal-assistant/dto/personal-assistant.dto';
import { PersonalAssistantService } from '../personal-assistant/personal-assistant.service';
import { ToolReminderAttemptDto, ToolReminderChangeDto, ToolReminderChangeCommitDto, ToolReminderEventQueryDto, ToolReminderPrepareDto, ToolSeriesReminderPrepareDto, ToolReminderQueryDto, ToolTaskUpdateDto } from './tool-execution.dto';
import { DevicesService } from '../devices/devices.service';
import { CalendarConfirmationService } from './confirmation.service';
import { ToolExecutionReceiptDto } from './tool-execution.dto';
export declare class ToolExecutionController {
    private readonly jwt;
    private readonly config;
    private readonly users;
    private readonly calendar;
    private readonly devices;
    private readonly repository?;
    private readonly confirmations?;
    private readonly personalAssistant?;
    constructor(jwt: JwtService, config: ConfigService, users: UsersService, calendar: CalendarService, devices: DevicesService, repository?: CalendarRepository | undefined, confirmations?: CalendarConfirmationService | undefined, personalAssistant?: PersonalAssistantService | undefined);
    executionReceipt(authorization: string | undefined, serviceToken: string | undefined, query: ToolTaskReadQueryDto, body: ToolExecutionReceiptDto): Promise<{
        status: string;
    } | {
        user_id: string;
        device_id: string;
        session_id: string;
        scope: string;
        status: string;
        execution_id?: undefined;
        data?: undefined;
    } | {
        user_id: string;
        device_id: string;
        session_id: string;
        scope: string;
        status: string;
        execution_id: string;
        data: {
            id: string;
            replay: boolean;
        };
    } | {
        user_id: string;
        device_id: string;
        session_id: string;
        scope: string;
        status: string;
        execution_id: string;
        data: {
            plan_id: string;
            replay: boolean;
            events: {
                id: string;
                title: string;
                starts_at: string;
                ends_at: string;
            }[];
        };
    } | {
        user_id: string;
        device_id: string;
        session_id: string;
        scope: string;
        status: "SUCCESS";
        execution_id: string;
        data: any;
    }>;
    readReminders(authorization: string | undefined, serviceToken: string | undefined, query: ToolReminderQueryDto): Promise<{
        page: number;
        limit: number;
        total_pages: number;
        items: import("../personal-assistant/personal-assistant.repository").PersonalReminderRecord[];
        total: number;
    }>;
    readReminderEvents(authorization: string | undefined, serviceToken: string | undefined, query: ToolReminderEventQueryDto): Promise<{
        items: import("mysql2").RowDataPacket[];
    }>;
    prepareReminder(authorization: string | undefined, serviceToken: string | undefined, query: ToolTaskReadQueryDto, body: ToolReminderPrepareDto): Promise<{
        pending_id: `${string}-${string}-${string}-${string}-${string}`;
        payload_hash: string;
        expires_at: string;
    }>;
    confirmReminder(authorization: string | undefined, serviceToken: string | undefined, query: ToolTaskReadQueryDto, body: ToolTaskCommitDto): Promise<any>;
    prepareSeriesReminder(authorization: string | undefined, serviceToken: string | undefined, query: ToolTaskReadQueryDto, body: ToolSeriesReminderPrepareDto): Promise<{
        slots: {
            original_start_at: any;
            starts_at: any;
            ends_at: any;
            title: any;
            timezone: any;
            recurrence_rule: any;
            remind_at: string;
        }[];
        pending_id: `${string}-${string}-${string}-${string}-${string}`;
        payload_hash: string;
        expires_at: string;
    }>;
    rejectSeriesReminder(authorization: string | undefined, serviceToken: string | undefined, query: ToolTaskReadQueryDto, body: ToolTaskCommitDto): Promise<{
        rejected: boolean;
    }>;
    confirmSeriesReminder(authorization: string | undefined, serviceToken: string | undefined, query: ToolTaskReadQueryDto, body: ToolTaskCommitDto): Promise<any>;
    prepareReminderChange(authorization: string | undefined, serviceToken: string | undefined, query: ToolTaskReadQueryDto, body: ToolReminderChangeDto): Promise<{
        preview: import("../personal-assistant/personal-assistant.repository").PersonalReminderRecord;
        pending_id: `${string}-${string}-${string}-${string}-${string}`;
        payload_hash: string;
        expires_at: string;
    }>;
    confirmReminderChange(authorization: string | undefined, serviceToken: string | undefined, query: ToolTaskReadQueryDto, body: ToolReminderChangeCommitDto): Promise<any>;
    rejectReminderChange(authorization: string | undefined, serviceToken: string | undefined, query: ToolTaskReadQueryDto, body: ToolReminderChangeCommitDto): Promise<{
        rejected: boolean;
    }>;
    claimVoiceReminder(authorization: string | undefined, serviceToken: string | undefined, query: ToolTaskReadQueryDto): Promise<{
        item: null;
        grant?: undefined;
    } | {
        item: {
            delivery_id: any;
            reminder_id: any;
            title: string;
            message: string | undefined;
            kind: any;
            timezone: any;
            starts_at: string | null;
            checked_at: string | null;
        };
        grant: string;
    }>;
    readyVoiceReminder(authorization: string | undefined, serviceToken: string | undefined, query: ToolTaskReadQueryDto, body: ToolReminderAttemptDto): Promise<{
        item: {
            delivery_id: any;
            reminder_id: any;
            title: string;
            message: string | undefined;
            kind: any;
            timezone: any;
            starts_at: string | null;
            checked_at: string | null;
        } | null;
    }>;
    completeVoiceReminder(authorization: string | undefined, serviceToken: string | undefined, query: ToolTaskReadQueryDto, body: ToolReminderAttemptDto): Promise<{
        changed: boolean;
    }>;
    private voiceGrant;
    deadlineReceipts(authorization: string | undefined, serviceToken: string | undefined, query: ToolTaskReadQueryDto): Promise<{
        truncated: boolean;
        items: {
            reminder_id: any;
            delivery_id: any;
            due_at: string | undefined;
            title: string;
            minutes: any;
        }[];
    }>;
    acknowledgeDeadline(authorization: string | undefined, serviceToken: string | undefined, query: ToolTaskReadQueryDto, body: ToolDeadlineReceiptDto): Promise<{
        reminderId: string;
        deliveryId: string;
        status: "acknowledged";
        acknowledgedAt: Date | null;
    }>;
    readDeadlineConfig(authorization: string | undefined, serviceToken: string | undefined, query: ToolTaskReadQueryDto, body: ToolDeadlineQueryDto): Promise<{
        revision: string;
        enabled: boolean;
        minutes: number[];
        timezone: string;
        id: string;
        user_id: string;
        title: any;
        due_at: string | null;
    }>;
    prepareDeadlineConfig(authorization: string | undefined, serviceToken: string | undefined, query: ToolTaskReadQueryDto, body: ToolDeadlineConfigureDto): Promise<{
        pending_id: `${string}-${string}-${string}-${string}-${string}`;
        payload_hash: string;
        expires_at: string;
    }>;
    rejectDeadlineConfig(authorization: string | undefined, serviceToken: string | undefined, query: ToolTaskReadQueryDto, body: ToolTaskCommitDto): Promise<{
        rejected: boolean;
    }>;
    confirmDeadlineConfig(authorization: string | undefined, serviceToken: string | undefined, query: ToolTaskReadQueryDto, body: ToolTaskCommitDto): Promise<any>;
    prepareTaskCreate(authorization: string | undefined, serviceToken: string | undefined, query: ToolTaskReadQueryDto, body: ToolTaskCreateDto): Promise<{
        pending_id: `${string}-${string}-${string}-${string}-${string}`;
        payload_hash: string;
        expires_at: string;
    }>;
    confirmTaskCreate(authorization: string | undefined, serviceToken: string | undefined, query: ToolTaskReadQueryDto, body: ToolTaskCommitDto): Promise<any>;
    readTasks(authorization: string | undefined, serviceToken: string | undefined, query: ToolTaskLookupQueryDto): Promise<{
        page: number;
        limit: number;
        total_pages: number;
        allowed_priorities: ("HIGH" | "MEDIUM" | "LOW")[];
        items: import("../personal-assistant/personal-assistant.repository").PersonalTaskRecord[];
        total: number;
        summary: import("../personal-assistant/personal-assistant.repository").TaskSummaryRecord;
    } | {
        items: {
            version: string;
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
            status: import("../personal-assistant/dto/personal-assistant.dto").TaskStatus;
            priority: import("../personal-assistant/dto/personal-assistant.dto").TaskPriority;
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
            subtasks?: import("../personal-assistant/personal-assistant.repository").PersonalTaskRecord[];
            created_at: string;
            updated_at: string;
            already_completed?: boolean;
            already_reopened?: boolean;
        }[];
        total: number;
    }>;
    prepareTaskUpdate(authorization: string | undefined, serviceToken: string | undefined, query: ToolTaskReadQueryDto, body: ToolTaskUpdateDto): Promise<{
        pending_id: `${string}-${string}-${string}-${string}-${string}`;
        payload_hash: string;
        expires_at: string;
    }>;
    confirmTaskUpdate(authorization: string | undefined, serviceToken: string | undefined, query: ToolTaskReadQueryDto, body: ToolTaskCommitDto): Promise<any>;
    resolveTask(authorization: string | undefined, serviceToken: string | undefined, query: ToolTaskReadQueryDto, body: ResolveTaskReferenceDto): Promise<{
        items: import("../personal-assistant/personal-assistant.repository").PersonalTaskRecord[];
        total: number;
        error?: undefined;
        candidates?: undefined;
    } | {
        error: string;
        candidates: any[];
        items?: undefined;
        total?: undefined;
    }>;
    eventPrepare(authorization: string | undefined, serviceToken: string | undefined, query: ToolDelegatedEventQueryDto, body: any): Promise<{
        delete_preview?: {
            id: string;
            success: true;
            scope: "series" | "single";
            occurrence_start: string | undefined;
            queued_deliveries: number;
        } | undefined;
        pending_id: `${string}-${string}-${string}-${string}-${string}`;
        payload_hash: string;
        expires_at: string;
    }>;
    eventConfirm(authorization: string | undefined, serviceToken: string | undefined, query: ToolDelegatedEventQueryDto, body: any): Promise<{
        confirmation_proof: string;
        payload_hash: string;
    }>;
    schedule(authorization: string | undefined, serviceToken: string | undefined, query: ToolDelegationQueryDto): Promise<{
        items: import("./calendar.repository").CalendarEventRow[];
    }>;
    eventQuery(authorization: string | undefined, serviceToken: string | undefined, query: ToolDelegatedEventQueryDto): Promise<{
        items: import("./calendar.repository").CalendarEventRow[];
    } | {
        items: import("mysql2").RowDataPacket[];
        target: import("mysql2").RowDataPacket;
    }>;
    assistantSummary(authorization: string | undefined, serviceToken: string | undefined, query: ToolAssistantQueryDto): Promise<{
        missed_plans?: {
            plan_id: string;
            consecutive_missed_sessions: number;
            first_missed_task_id: string;
        }[] | undefined;
        events: import("./calendar.repository").CalendarEventRow[];
        tasks: import("mysql2").RowDataPacket[];
    }>;
    assistantReport(authorization: string | undefined, serviceToken: string | undefined, query: ToolDelegationQueryDto): Promise<{
        items: {
            id: string;
            user_id: string;
            constructor: {
                name: "RowDataPacket";
            };
        }[];
        total_tasks: number;
        completed_tasks: number;
        incomplete_tasks: number;
        completion_percent: number;
    }>;
    planningContext(authorization: string | undefined, serviceToken: string | undefined, query: ToolDelegationQueryDto): Promise<{
        version: string;
        occurrences: {
            key: string;
            starts_at: string;
            ends_at: string;
        }[];
        blockers: string[];
        events: {
            id: string;
            user_id: string;
            plan_id: string | null;
            starts_at: any;
            ends_at: any;
            timezone: any;
            status: any;
            deleted_at: any;
            recurrence_rule: any;
            series_id: any;
            recurrence_index: any;
            recurrence_exception: any;
            recurrence_exceptions: any;
        }[];
        tasks: {
            id: string;
            user_id: string;
            title: any;
            plan_id: string | null;
            event_id: string | null;
            priority: any;
            status: any;
            progress_percent: any;
            due_at: any;
            remaining_minutes: any;
        }[];
        plans: {
            id: string;
            user_id: string;
            title: any;
            goal: any;
            status: any;
            start_at: any;
            target_end_at: any;
        }[];
    }>;
    prepareSavedPlan(authorization: string | undefined, serviceToken: string | undefined, query: ToolTaskReadQueryDto, body: ToolSavedPlanPrepareDto): Promise<{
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
    } | {
        matches: {
            id: any;
            title: any;
            start_date: string | null;
            end_date: string | null;
        }[];
        unchanged?: undefined;
    } | {
        unchanged: {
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
            sessions: import("../personal-assistant/personal-assistant.repository").PersonalPlanSessionRecord[];
            already_completed?: boolean;
        };
        matches?: undefined;
    } | {
        preview: {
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
        };
        pending_id: `${string}-${string}-${string}-${string}-${string}`;
        payload_hash: string;
        expires_at: string;
        matches?: undefined;
        unchanged?: undefined;
    } | {
        preview: {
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
        };
        pending_id: `${string}-${string}-${string}-${string}-${string}`;
        payload_hash: string;
        expires_at: string;
        matches?: undefined;
        unchanged?: undefined;
    }>;
    confirmSavedPlan(authorization: string | undefined, serviceToken: string | undefined, query: ToolTaskReadQueryDto, body: ToolSavedPlanCommitDto): Promise<any>;
    preparePlanningConflict(authorization: string | undefined, serviceToken: string | undefined, query: ToolTaskReadQueryDto, body: unknown): Promise<import("./planning-commit").PlanningConflictSnapshot>;
    planningCommit(authorization: string | undefined, serviceToken: string | undefined, query: ToolDelegationQueryDto, body: unknown): Promise<import("./planning-commit").PlanningConflictSnapshot | {
        plan_id: string;
        replay: boolean;
        events: any;
    }>;
    assistantPlanProgress(authorization: string | undefined, serviceToken: string | undefined, query: ToolDelegationQueryDto): Promise<{
        plans: {
            id: string;
            user_id: string;
            total_sessions: number;
            completed_sessions: number;
            remaining_sessions: number;
            progress_percent: number;
            constructor: {
                name: "RowDataPacket";
            };
        }[];
    }>;
    eventConflict(authorization: string | undefined, serviceToken: string | undefined, query: ToolDelegatedEventQueryDto, body: Record<string, unknown>): Promise<{
        has_conflict: boolean;
        conflicting_occurrences: number;
        total_occurrences: number;
        conflict_ratio: number;
        suggest_alternative: boolean;
        conflict_version: string;
    } | {
        has_conflict: boolean;
        starts_at: string;
        ends_at: string;
    }>;
    eventCreate(authorization: string | undefined, serviceToken: string | undefined, query: ToolDelegatedEventQueryDto, body: ToolDelegatedEventDto): Promise<{
        queued_deliveries?: any;
        id: string;
        replay: boolean;
    }>;
    eventUpdate(authorization: string | undefined, serviceToken: string | undefined, query: ToolDelegatedEventQueryDto, body: ToolDelegatedEventDto): Promise<{
        queued_deliveries?: any;
        id: string;
        replay: boolean;
    }>;
    eventDelete(authorization: string | undefined, serviceToken: string | undefined, query: ToolDelegatedEventQueryDto, body: ToolDelegatedDeleteDto): Promise<{
        queued_deliveries?: any;
        id: string;
        replay: boolean;
    }>;
    private authorize;
    private assertCalendarWriteAllowed;
}
