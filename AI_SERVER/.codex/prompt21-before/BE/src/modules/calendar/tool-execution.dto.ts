import { IsBoolean, IsDateString, IsISO8601, IsIn, IsInt, IsOptional, IsString, IsUUID, Matches, Max, MaxLength, Min, MinLength } from 'class-validator';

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

export class ToolReminderPrepareDto {
  @IsOptional() @IsISO8601() occurrence_start?: string;
  @Matches(/^[1-9]\d{0,18}$/)
  event_id!: string;
  @Matches(/^[a-f0-9]{64}$/)
  expected_version!: string;
  @IsInt() @Min(0) @Max(10080)
  offset_minutes!: number;
  @IsBoolean()
  immediate!: boolean;
  @IsOptional() @IsBoolean()
  both?: boolean;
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
  @IsOptional() @IsString() @Matches(/^[1-9]\d{0,18}$/)
  task_id?: string;
}

export class ToolTaskCreateDto {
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
}

export class ToolTaskUpdateDto {
  @Matches(/^[1-9]\d{0,18}$/) task_id!: string;
  @Matches(/^[0-9a-f]{64}$/) expected_version!: string;
  @IsOptional() @IsString() @MinLength(1) @MaxLength(500) title?: string;
  @IsOptional() @IsString() @MaxLength(4000) description?: string;
  @IsOptional() @IsISO8601({ strict: true }) @Matches(/T.*(?:Z|[+-]\d{2}:\d{2})$/) due_at?: string;
}
