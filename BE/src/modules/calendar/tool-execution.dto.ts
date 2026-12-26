import { Type } from 'class-transformer';
import { IsObject, ValidateNested } from 'class-validator';
import { SavedPlanSlotDto, AdditionalPlanSessionDto } from '../personal-assistant/dto/personal-assistant.dto';
import { IsArray, ArrayMinSize, ArrayMaxSize, ArrayUnique, IsTimeZone, IsBoolean, IsDateString, IsISO8601, IsIn, IsInt, IsOptional, IsString, IsUUID, Matches, Max, MaxLength, Min, MinLength } from 'class-validator';

export class ToolDelegatedEventDto {
  @IsOptional() @Matches(/^[a-f0-9]{64}$/) expected_version?: string;
  @IsOptional() @Matches(/^[a-f0-9]{64}$/) conflict_version?: string;
  @IsOptional() @IsBoolean() allow_conflict?: boolean;
  @IsString() @MinLength(1) @MaxLength(255) title!: string;
  @IsOptional() @IsString() @MaxLength(5000) description?: string;
  @IsOptional() @IsString() @MaxLength(255) location?: string;
  @IsOptional() @IsIn(['single','series']) edit_scope?: 'single'|'series';
  @IsOptional() @IsISO8601() occurrence_start?: string;
  @IsOptional() @IsIn(['keep','apply']) exceptions_policy?: 'keep'|'apply';
  @IsDateString() starts_at!: string;
  @IsDateString() ends_at!: string;
  @IsOptional() @IsString() @MaxLength(64) timezone?: string;
  @IsOptional() @IsString() @MaxLength(500) recurrence_rule?: string;
  @IsOptional() @IsBoolean() confirmed?: boolean;
  @IsString() @MinLength(1) @MaxLength(128) idempotency_key!: string;
  @IsString() @MinLength(32) @MaxLength(256) confirmation_proof!: string;
}
export class ToolExecutionReceiptDto {
  @IsIn(['task.create','task.update','task.delete','reminder.create','reminder.update','reminder.delete',
    'deadline.configure','plan.update','planning.commit','event.create','event.update','event.delete']) scope!:string;
  @IsOptional() @IsUUID() pending_id?:string;
  @IsOptional() @IsObject() arguments?:Record<string,unknown>;
}
export class ToolDelegatedDeleteDto {
  @IsOptional() @IsIn(['single','series']) edit_scope?:'single'|'series';
  @IsOptional() @IsISO8601() occurrence_start?:string;
  @IsOptional() @IsString() @MaxLength(200) title?:string;
  @IsOptional() @IsDateString() starts_at?:string;
  @IsOptional() @IsDateString() ends_at?:string;
  @IsOptional() @IsString() @MaxLength(64) timezone?:string;
  @IsOptional() @Matches(/^[a-f0-9]{64}$/) expected_version?: string;
  @IsString() @MinLength(1) event_id!: string;
  @IsString() @MinLength(1) @MaxLength(128) idempotency_key!: string;
  @IsString() @MinLength(32) @MaxLength(256) confirmation_proof!: string;
  @IsOptional() @IsBoolean() confirmed?: boolean;
}

export class ToolDelegatedEventQueryDto {
  @IsString() @MinLength(1) @MaxLength(128) session_id!: string;
  @IsOptional() @IsString() @MinLength(1) @MaxLength(128) device_id?: string;
  @IsOptional() @IsISO8601() from?: string;
  @IsOptional() @IsISO8601() to?: string;
  @IsOptional() @IsString() event_id?: string;
  @IsIn(['event.query', 'event.check_conflict', 'event.create', 'event.update', 'event.delete'])
  scope!: 'event.query' | 'event.check_conflict' | 'event.create' | 'event.update' | 'event.delete';
}

export class ToolDelegationQueryDto {
  @IsOptional() @IsBoolean() include_sessions?: boolean;
  @IsOptional() @IsString() @MinLength(1) @MaxLength(255) reference?: string;
  @IsString() @MinLength(1) @MaxLength(128)
  session_id!: string;
  @IsOptional() @IsString() @MinLength(1) @MaxLength(128)
  device_id?: string;
  @IsOptional() @IsISO8601()
  from?: string;
  @IsOptional() @IsISO8601()
  to?: string;
}

export class ToolAssistantQueryDto extends ToolDelegationQueryDto {
  @IsOptional() @IsIn(['date', 'overdue', 'incomplete'])
  mode?: 'date' | 'overdue' | 'incomplete';
  @IsOptional() @IsBoolean()
  include_events?: boolean;
  @IsOptional() @IsBoolean()
  include_tasks?: boolean;
}

export class ToolTaskReadQueryDto {
  @IsString() @MinLength(1) @MaxLength(128)
  session_id!: string;
  @IsString() @MinLength(1) @MaxLength(128)
  device_id!: string;
}

export class ToolReminderQueryDto extends ToolTaskReadQueryDto {
  @IsOptional() @Type(() => Number) @IsInt() @Min(1) @Max(100)
  page?: number;
  @IsOptional() @Matches(/^[1-9]\d{0,18}$/)
  event_id?: string;
}

export class ToolReminderEventQueryDto extends ToolReminderQueryDto {
  @IsOptional() @IsISO8601() occurrence_start?:string;
  @IsOptional() @IsDateString()
  from?: string;
  @IsOptional() @IsDateString()
  to?: string;
}

export class ToolStandaloneReminderPrepareDto {
  @IsString() @MinLength(1) @MaxLength(200)
  message!: string;
  @IsISO8601()
  remind_at!: string;
  @IsOptional() @IsString() @MaxLength(64)
  timezone?: string;
  @IsOptional() @IsBoolean()
  both?: boolean;
  // Sent by the current AI_SERVER for the older shared DTO; accepted and ignored.
  @IsOptional() @IsInt() @Min(0) @Max(10080)
  offset_minutes?: number;
  @IsOptional() @IsBoolean()
  immediate?: boolean;
}

export class ToolReminderPrepareDto {
  @IsOptional() @IsISO8601() occurrence_start?: string;
  @IsOptional() @Matches(/^[1-9]\d{0,18}$/)
  event_id?: string;
  @IsOptional() @Matches(/^[a-f0-9]{64}$/)
  expected_version?: string;
  @IsInt() @Min(0) @Max(10080)
  offset_minutes!: number;
  @IsBoolean()
  immediate!: boolean;
  @IsOptional() @IsBoolean()
  both?: boolean;
  @IsOptional() @IsString() @MaxLength(200)
  message?: string;
  @IsOptional() @IsISO8601()
  remind_at?: string;
  @IsOptional() @IsString() @MaxLength(64)
  timezone?: string;
}

export class ToolSeriesReminderPrepareDto {
  @Matches(/^[1-9]\d{0,18}$/) event_id!: string;
  @IsInt() @Min(0) @Max(10080) offset_minutes!: number;
  @IsBoolean() both!: boolean;
  @IsISO8601() from!: string;
  @IsISO8601() to!: string;
  @IsArray() @ArrayMinSize(1) @ArrayMaxSize(100) @ArrayUnique() @IsISO8601({}, {each:true})
  occurrence_starts!: string[];
}

export class ToolReminderChangeDto {
  @Matches(/^[1-9]\d{0,18}$/) reminder_id!: string;
  @Matches(/^[a-f0-9]{64}$/) expected_revision!: string;
  @IsIn(['update','enable','disable','delete']) action!: 'update'|'enable'|'disable'|'delete';
  @IsOptional() @IsInt() @Min(0) @Max(10080) offset_minutes?: number;
  @IsOptional() @IsDateString() @Matches(/T.*(?:Z|[+-]\d{2}:\d{2})$/) remind_at?: string;
  @IsBoolean() immediate!: boolean;
}

export class ToolReminderChangeCommitDto {
  @IsUUID() pending_id!: string;
  @IsIn(['update','enable','disable','delete']) action!: 'update'|'enable'|'disable'|'delete';
}

export class ToolReminderAttemptDto {
  @IsString() @MaxLength(2048)
  grant!: string;
}

export class ToolTaskLookupQueryDto extends ToolTaskReadQueryDto {
  @IsOptional() @IsIn(['LOW','MEDIUM','HIGH']) priority?: 'LOW'|'MEDIUM'|'HIGH';
  @IsOptional() @IsString() @Matches(/^[1-9]\d{0,18}$/)
  task_id?: string;
}

export class ToolTaskCreateDto {
  @IsOptional() @IsIn(['LOW','MEDIUM','HIGH']) priority?: 'LOW'|'MEDIUM'|'HIGH';
  @IsString() @MinLength(1) @MaxLength(500)
  title!: string;
  @IsISO8601({ strict: true }) @Matches(/T.*(?:Z|[+-]\d{2}:\d{2})$/)
  due_at!: string;
  @IsOptional() @IsString() @MaxLength(4000)
  description?: string;
  @IsOptional() @IsString() @Matches(/^[1-9]\d{0,18}$/)
  parent_task_id?: string;
}

export class ToolTaskCommitDto {
  @Matches(/^[0-9a-f-]{36}$/)
  pending_id!: string;
  @IsOptional() @IsIn(['delete']) action?: 'delete';
}

export class ToolTaskUpdateDto {
  @IsOptional() @IsIn(['LOW','MEDIUM','HIGH']) priority?: 'LOW'|'MEDIUM'|'HIGH';
  @IsOptional() @IsIn(['complete','not_completed','reopen','cancel']) transition?: 'complete'|'not_completed'|'reopen'|'cancel';
  @IsOptional() @IsIn(['delete']) action?: 'delete';
  @Matches(/^[1-9]\d{0,18}$/) task_id!: string;
  @Matches(/^[0-9a-f]{64}$/) expected_version!: string;
  @IsOptional() @IsString() @MinLength(1) @MaxLength(500) title?: string;
  @IsOptional() @IsString() @MaxLength(4000) description?: string;
  @IsOptional() @IsISO8601({ strict: true }) @Matches(/T.*(?:Z|[+-]\d{2}:\d{2})$/) due_at?: string;
}

export class ToolDeadlineQueryDto {
  @Matches(/^[1-9]\d{0,18}$/) task_id!:string;
}
export class ToolDeadlineConfigureDto extends ToolDeadlineQueryDto {
  @Matches(/^[a-f0-9]{64}$/) expected_revision!:string;
  @IsTimeZone() timezone!:string;
  @IsOptional() @IsBoolean() enabled?:boolean;
  @IsOptional() @IsArray() @ArrayMinSize(1) @ArrayMaxSize(8) @ArrayUnique()
  @IsInt({each:true}) @Min(1,{each:true}) @Max(525600,{each:true}) minutes?:number[];
}

export class ToolDeadlineReceiptDto {
  @Matches(/^[1-9]\d{0,18}$/) reminder_id!: string;
  @Matches(/^[1-9]\d{0,18}$/) delivery_id!: string;
}

export class ToolSavedPlanPrepareDto {
  @IsOptional() @IsInt() @Min(1) @Max(365) total_sessions?: number;
  @IsOptional() @IsArray() @ArrayMaxSize(365) @ValidateNested({each:true}) @Type(()=>AdditionalPlanSessionDto)
  additional_sessions?: AdditionalPlanSessionDto[];
  @IsOptional() @IsArray() @ArrayMaxSize(365) @IsString({each:true}) remove_session_ids?: string[];
  @IsOptional() @IsIn(['remaining','session']) cancel_scope?: 'remaining'|'session';
  @IsOptional() @IsBoolean() snapshot_only?: boolean;
  @IsOptional() @Matches(/^[a-f0-9]{64}$/) source_version?: string;
  @IsOptional() @IsArray() @ArrayMinSize(1) @ArrayMaxSize(365)
  @ValidateNested({each:true}) @Type(()=>SavedPlanSlotDto) slots?: SavedPlanSlotDto[];

  @IsOptional() @IsInt() @Min(1) @Max(365) session_number?: number;
  @IsOptional() @IsISO8601() starts_at?: string;
  @IsOptional() @IsISO8601() ends_at?: string;
  @IsOptional() @Matches(/^[1-9]\d{0,18}$/) plan_id?: string;
  @IsString() @MinLength(1) @MaxLength(255) reference!: string;
  @IsOptional() @IsString() @MinLength(1) @MaxLength(255) title?: string;
  @IsOptional() @IsString() @MaxLength(4000) description?: string;
  @IsOptional() @Matches(/^\d{4}-\d{2}-\d{2}$/) start_date?: string;
  @IsOptional() @Matches(/^\d{4}-\d{2}-\d{2}$/) end_date?: string;
}

export class ToolSavedPlanCommitDto extends ToolTaskCommitDto {
  @IsOptional() @IsBoolean() rejected?: boolean;
  @IsOptional() @IsBoolean() allow_conflict?: boolean;
}
