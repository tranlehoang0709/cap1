import { ApiProperty, ApiPropertyOptional } from '@nestjs/swagger';
import { Transform, Type } from 'class-transformer';
import {
  IsArray,
  ArrayMaxSize,
  IsObject,
  IsBoolean,
  IsIn,
  IsInt,
  IsISO8601,
  IsNumber,
  IsOptional,
  IsString,
  Matches,
  Max,
  MaxLength,
  Min,
  MinLength,
  ValidateNested,
} from 'class-validator';

export const ALLOWED_TASK_PRIORITIES = ['HIGH', 'MEDIUM', 'LOW'] as const;
export type TaskPriority = (typeof ALLOWED_TASK_PRIORITIES)[number];

export const ALLOWED_TASK_SORT_MODES = ['default', 'priority_desc', 'priority_asc'] as const;
export type TaskSortMode = (typeof ALLOWED_TASK_SORT_MODES)[number];

export const ALLOWED_TASK_STATUSES = [
  'pending',
  'in_progress',
  'partial',
  'completed',
  'cancelled',
] as const;
export type TaskStatus = (typeof ALLOWED_TASK_STATUSES)[number];

export const ALLOWED_PLAN_STATUSES = ['active', 'completed', 'paused', 'cancelled'] as const;
export type PlanStatus = (typeof ALLOWED_PLAN_STATUSES)[number];

export const ALLOWED_EVENT_STATUSES = ['scheduled', 'completed', 'cancelled'] as const;
export type EventStatus = (typeof ALLOWED_EVENT_STATUSES)[number];

export const ALLOWED_REMINDER_CHANNELS = ['VOICE', 'WEB', 'BOTH'] as const;
export type ReminderChannel = (typeof ALLOWED_REMINDER_CHANNELS)[number];

export const ALLOWED_REMINDER_STATUSES = [
  'pending',
  'disabled',
  'delivered',
  'acknowledged',
  'cancelled',
] as const;
export type ReminderStatus = (typeof ALLOWED_REMINDER_STATUSES)[number];

export class ListTasksQueryDto {
  @ApiPropertyOptional({ default: 1 })
  @IsOptional()
  @Type(() => Number)
  @IsInt()
  @Min(1)
  page: number = 1;

  @ApiPropertyOptional({ default: 20 })
  @IsOptional()
  @Type(() => Number)
  @IsInt()
  @Min(1)
  @Max(100)
  limit: number = 20;

  @ApiPropertyOptional()
  @IsOptional()
  @IsString()
  @MaxLength(200)
  search?: string;

  @ApiPropertyOptional({ enum: ALLOWED_TASK_STATUSES })
  @IsOptional()
  @IsIn(ALLOWED_TASK_STATUSES)
  status?: TaskStatus;

  @ApiPropertyOptional({ enum: ALLOWED_TASK_PRIORITIES })
  @IsOptional()
  @IsIn(ALLOWED_TASK_PRIORITIES)
  priority?: TaskPriority;

  @ApiPropertyOptional()
  @IsOptional()
  @Matches(/^[1-9]\d{0,18}$/)
  plan_id?: string;

  @ApiPropertyOptional()
  @IsOptional()
  @Matches(/^[1-9]\d{0,18}$/)
  parent_task_id?: string;

  @ApiPropertyOptional({ enum: ALLOWED_TASK_SORT_MODES, default: 'default' })
  @IsOptional()
  @IsIn(ALLOWED_TASK_SORT_MODES)
  sort_by?: TaskSortMode;
}

export class CreateTaskDto {
  @ApiProperty({ maxLength: 500 })
  @IsString()
  @MinLength(1)
  @MaxLength(500)
  title!: string;

  @ApiPropertyOptional({ maxLength: 4000 })
  @IsOptional()
  @IsString()
  @MaxLength(4000)
  description?: string | null;

  @ApiPropertyOptional()
  @IsOptional()
  @IsString()
  @MaxLength(64)
  due_at?: string | null;

  @ApiPropertyOptional({ enum: ALLOWED_TASK_PRIORITIES, default: 'MEDIUM' })
  @IsOptional()
  @IsIn(ALLOWED_TASK_PRIORITIES)
  priority?: TaskPriority;

  @ApiPropertyOptional()
  @IsOptional()
  @Matches(/^[1-9]\d{0,18}$/)
  plan_id?: string | null;

  @ApiPropertyOptional()
  @IsOptional()
  @Matches(/^[1-9]\d{0,18}$/)
  event_id?: string | null;

  @ApiPropertyOptional()
  @IsOptional()
  @Matches(/^[1-9]\d{0,18}$/)
  parent_task_id?: string | null;

  @ApiPropertyOptional()
  @IsOptional()
  @Type(() => Number)
  @IsInt()
  @Min(1)
  @Max(10000)
  session_number?: number | null;
}

export class UpdateTaskDto {
  @ApiPropertyOptional({ maxLength: 500 })
  @IsOptional()
  @IsString()
  @MinLength(1)
  @MaxLength(500)
  title?: string;

  @ApiPropertyOptional({ maxLength: 4000, nullable: true })
  @IsOptional()
  @IsString()
  @MaxLength(4000)
  description?: string | null;

  @ApiPropertyOptional({ nullable: true })
  @IsOptional()
  @IsString()
  @MaxLength(64)
  due_at?: string | null;

  @ApiPropertyOptional({ enum: ALLOWED_TASK_PRIORITIES })
  @IsOptional()
  @IsIn(ALLOWED_TASK_PRIORITIES)
  priority?: TaskPriority;

  @ApiPropertyOptional({ enum: ['pending'] })
  @IsOptional()
  @IsIn(['pending'])
  status?: 'pending';

  @ApiPropertyOptional({ minimum: 0, maximum: 0 })
  @IsOptional()
  @Type(() => Number)
  @IsInt()
  @Min(0)
  @Max(0)
  progress_percent?: number;

  @ApiPropertyOptional({ nullable: true })
  @IsOptional()
  @Matches(/^[1-9]\d{0,18}$/)
  plan_id?: string | null;

  @ApiPropertyOptional({ nullable: true })
  @IsOptional()
  @Matches(/^[1-9]\d{0,18}$/)
  event_id?: string | null;

  @ApiPropertyOptional({ nullable: true })
  @IsOptional()
  @Matches(/^[1-9]\d{0,18}$/)
  parent_task_id?: string | null;

  @ApiPropertyOptional({ nullable: true })
  @IsOptional()
  @Type(() => Number)
  @IsInt()
  @Min(1)
  @Max(10000)
  session_number?: number | null;

  @ApiPropertyOptional()
  @IsOptional()
  @IsString()
  @MaxLength(64)
  expected_updated_at?: string;
}

export class UpdateTaskPriorityDto {
  @ApiProperty({ enum: ALLOWED_TASK_PRIORITIES })
  @IsIn(ALLOWED_TASK_PRIORITIES)
  priority!: TaskPriority;

  @ApiPropertyOptional()
  @IsOptional()
  @IsString()
  @MaxLength(64)
  expected_updated_at?: string;

  @ApiPropertyOptional({ maxLength: 500 })
  @IsOptional()
  @IsString()
  @MaxLength(500)
  title?: string;

  @ApiPropertyOptional({ maxLength: 4000, nullable: true })
  @IsOptional()
  @IsString()
  @MaxLength(4000)
  description?: string | null;

  @ApiPropertyOptional({ nullable: true })
  @IsOptional()
  @IsString()
  @MaxLength(64)
  due_at?: string | null;

  @ApiPropertyOptional({ nullable: true })
  @IsOptional()
  @Matches(/^[1-9]\d{0,18}$/)
  plan_id?: string | null;

  @ApiPropertyOptional({ nullable: true })
  @IsOptional()
  @Type(() => Number)
  @IsInt()
  @Min(1)
  @Max(10000)
  session_number?: number | null;
}

export class CompleteActionDto {
  @ApiPropertyOptional()
  @IsOptional()
  @IsString()
  @MaxLength(64)
  expected_updated_at?: string;
}

export class ReopenTaskDto {
  @ApiPropertyOptional({ enum: ['pending'], default: 'pending' })
  @IsOptional()
  @IsIn(['pending'])
  status?: 'pending';

  @ApiPropertyOptional({ minimum: 0, maximum: 0 })
  @IsOptional()
  @Type(() => Number)
  @IsInt()
  @Min(0)
  @Max(0)
  progress_percent?: number;

  @ApiPropertyOptional()
  @IsOptional()
  @IsString()
  @MaxLength(64)
  expected_updated_at?: string;
}

export class TaskResultDto extends CompleteActionDto {
  @ApiProperty()
  @IsBoolean()
  completed!: boolean;
}

export class CancelTaskDto {
  @ApiPropertyOptional({ maxLength: 500 })
  @IsOptional()
  @IsString()
  @MinLength(1)
  @MaxLength(500)
  reason?: string;

  @ApiPropertyOptional()
  @IsOptional()
  @IsString()
  @MaxLength(64)
  expected_updated_at?: string;
}

export class ResolveTaskReferenceDto {
  @ApiProperty({ maxLength: 500 })
  @IsString()
  @MinLength(1)
  @MaxLength(500)
  reference!: string;
  @IsOptional() @IsISO8601({strict:true})
  @Matches(/T.*(?:Z|[+-]\d{2}:\d{2})$/)
  start_at?: string;
  @IsOptional() @IsISO8601({strict:true})
  @Matches(/T.*(?:Z|[+-]\d{2}:\d{2})$/)
  end_at?: string;
  @IsOptional() @Matches(/^(?:[01]\d|2[0-3]):[0-5]\d$/)
  start_time?: string;
  @IsOptional() @Type(()=>Number) @IsInt() @Min(1) @Max(365)
  session_number?:number;
}

export class ListPlansQueryDto {
  @ApiPropertyOptional({ default: 1 })
  @IsOptional()
  @Type(() => Number)
  @IsInt()
  @Min(1)
  page: number = 1;

  @ApiPropertyOptional({ default: 20 })
  @IsOptional()
  @Type(() => Number)
  @IsInt()
  @Min(1)
  @Max(100)
  limit: number = 20;

  @ApiPropertyOptional({ enum: ALLOWED_PLAN_STATUSES })
  @IsOptional()
  @IsIn(ALLOWED_PLAN_STATUSES)
  status?: PlanStatus;
}

export class CreatePlanSessionSeedDto {
  @ApiPropertyOptional()
  @IsOptional()
  @Type(() => Number)
  @IsInt()
  @Min(1)
  @Max(365)
  session_number?: number;

  @ApiProperty({ maxLength: 500 })
  @IsString()
  @MinLength(1)
  @MaxLength(500)
  title!: string;

  @ApiPropertyOptional({ maxLength: 4000 })
  @IsOptional()
  @IsString()
  @MaxLength(4000)
  description?: string | null;

  @ApiPropertyOptional({ enum: ALLOWED_TASK_PRIORITIES })
  @IsOptional()
  @IsIn(ALLOWED_TASK_PRIORITIES)
  priority?: TaskPriority;

  @ApiPropertyOptional()
  @IsOptional()
  @IsString()
  @MaxLength(64)
  due_at?: string | null;
}

export class CreatePlanDto {
  @ApiPropertyOptional({ description: 'Explicit confirmation for a plan with supplied steps' })
  @IsOptional()
  @IsBoolean()
  confirmed?: boolean;

  @ApiProperty({ maxLength: 255 })
  @IsString()
  @MinLength(1)
  @MaxLength(255)
  title!: string;

  @ApiPropertyOptional({ maxLength: 4000 })
  @IsOptional()
  @IsString()
  @MaxLength(4000)
  description?: string | null;

  @ApiPropertyOptional({ maxLength: 500 })
  @IsOptional()
  @IsString()
  @MaxLength(500)
  goal?: string | null;

  @ApiProperty({ minimum: 1, maximum: 365, default: 10 })
  @Type(() => Number)
  @IsInt()
  @Min(1)
  @Max(365)
  total_sessions!: number;

  @ApiPropertyOptional()
  @IsOptional()
  @IsString()
  @MaxLength(32)
  start_date?: string | null;

  @ApiPropertyOptional()
  @IsOptional()
  @IsString()
  @MaxLength(32)
  end_date?: string | null;

  @ApiPropertyOptional({ type: [CreatePlanSessionSeedDto] })
  @IsOptional()
  @IsArray()
  @ValidateNested({ each: true })
  @Type(() => CreatePlanSessionSeedDto)
  sessions?: CreatePlanSessionSeedDto[];
}

export class AdditionalPlanSessionDto {
  @IsString() @MinLength(1) @MaxLength(255) title!: string;
  @IsISO8601() starts_at!: string;
  @IsISO8601() ends_at!: string;
}

export class SavedPlanSlotDto {
  @Matches(/^[1-9]\d{0,18}$/)
  task_id!: string;

  @IsISO8601()
  starts_at!: string;

  @IsISO8601()
  ends_at!: string;
}

export class UpdatePlanDto {
  @IsOptional() @IsArray() @ArrayMaxSize(365)
  @ValidateNested({each:true}) @Type(()=>AdditionalPlanSessionDto)
  additional_sessions?: AdditionalPlanSessionDto[];
  @IsOptional() @IsArray() @ArrayMaxSize(365) @IsString({each:true})
  remove_session_ids?: string[];
  @IsOptional() @Matches(/^[a-f0-9]{64}$/) source_version?: string;
  @IsOptional()
  @Matches(/^[a-f0-9]{64}$/)
  expected_version?: string;

  @IsOptional()
  @IsBoolean()
  allow_conflict?: boolean;

  @IsOptional()
  @IsArray()
  @ValidateNested({ each: true })
  @Type(() => SavedPlanSlotDto)
  slots?: SavedPlanSlotDto[];


  @ApiPropertyOptional({ description: 'Explicit confirmation for a plan with supplied steps' })
  @IsOptional()
  @IsBoolean()
  confirmed?: boolean;

  @ApiPropertyOptional({ maxLength: 255 })
  @IsOptional()
  @IsString()
  @MinLength(1)
  @MaxLength(255)
  title?: string;

  @ApiPropertyOptional({ maxLength: 4000, nullable: true })
  @IsOptional()
  @IsString()
  @MaxLength(4000)
  description?: string | null;

  @ApiPropertyOptional({ maxLength: 500, nullable: true })
  @IsOptional()
  @IsString()
  @MaxLength(500)
  goal?: string | null;

  @ApiPropertyOptional({ minimum: 1, maximum: 365 })
  @IsOptional()
  @Type(() => Number)
  @IsInt()
  @Min(1)
  @Max(365)
  total_sessions?: number;

  @ApiPropertyOptional({ enum: ALLOWED_PLAN_STATUSES })
  @IsOptional()
  @IsIn(ALLOWED_PLAN_STATUSES)
  status?: PlanStatus;

  @ApiPropertyOptional({ nullable: true })
  @IsOptional()
  @IsString()
  @MaxLength(32)
  start_date?: string | null;

  @ApiPropertyOptional({ nullable: true })
  @IsOptional()
  @IsString()
  @MaxLength(32)
  end_date?: string | null;

  @ApiPropertyOptional({ type: [CreatePlanSessionSeedDto] })
  @IsOptional()
  @IsArray()
  @ValidateNested({ each: true })
  @Type(() => CreatePlanSessionSeedDto)
  sessions?: CreatePlanSessionSeedDto[];
}

export class ListEventsQueryDto {
  @ApiPropertyOptional({ default: 1 })
  @IsOptional()
  @Type(() => Number)
  @IsInt()
  @Min(1)
  page: number = 1;

  @ApiPropertyOptional({ default: 20 })
  @IsOptional()
  @Type(() => Number)
  @IsInt()
  @Min(1)
  @Max(100)
  limit: number = 20;

  @ApiPropertyOptional()
  @IsOptional()
  @IsString()
  @MaxLength(200)
  search?: string;

  @ApiPropertyOptional({ enum: ALLOWED_EVENT_STATUSES })
  @IsOptional()
  @IsIn(ALLOWED_EVENT_STATUSES)
  status?: EventStatus;

  @ApiPropertyOptional()
  @IsOptional()
  @Matches(/^[1-9]\d{0,18}$/)
  plan_id?: string;

  @ApiPropertyOptional()
  @IsOptional()
  @IsString()
  @MaxLength(64)
  from?: string;

  @ApiPropertyOptional()
  @IsOptional()
  @IsString()
  @MaxLength(64)
  to?: string;
}

export const ALLOWED_RECURRENCE_FREQS = ['DAILY', 'WEEKLY', 'MONTHLY', 'YEARLY'] as const;
export const ALLOWED_WEEKDAYS = ['MO', 'TU', 'WE', 'TH', 'FR', 'SA', 'SU'] as const;
export const ALLOWED_EVENT_EDIT_SCOPES = ['single', 'series', 'future'] as const;
export type EventEditScope = (typeof ALLOWED_EVENT_EDIT_SCOPES)[number];

export class RecurrenceRuleDto {
  @ApiProperty({ enum: ALLOWED_RECURRENCE_FREQS })
  @IsIn(ALLOWED_RECURRENCE_FREQS)
  freq!: 'DAILY' | 'WEEKLY' | 'MONTHLY' | 'YEARLY';

  @ApiPropertyOptional({ default: 1 })
  @IsOptional()
  @Type(() => Number)
  @IsInt()
  @Min(1)
  @Max(365)
  interval?: number;

  @ApiPropertyOptional({ type: [String], enum: ALLOWED_WEEKDAYS })
  @IsOptional()
  @IsArray()
  @IsIn(ALLOWED_WEEKDAYS, { each: true })
  byweekday?: Array<'MO' | 'TU' | 'WE' | 'TH' | 'FR' | 'SA' | 'SU'>;

  @ApiPropertyOptional({ nullable: true })
  @IsOptional()
  @IsString()
  @MaxLength(64)
  until?: string | null;

  @ApiPropertyOptional({ nullable: true })
  @IsOptional()
  @Type(() => Number)
  @IsInt()
  @Min(1)
  @Max(500)
  count?: number | null;

  @ApiPropertyOptional({ nullable: true })
  @IsOptional()
  @IsString()
  @MaxLength(64)
  timezone?: string;
}

export class CreateEventDto {
  @ApiProperty({ maxLength: 255 })
  @IsString()
  @MinLength(1)
  @MaxLength(255)
  title!: string;

  @ApiPropertyOptional({ maxLength: 4000, nullable: true })
  @IsOptional()
  @IsString()
  @MaxLength(4000)
  description?: string | null;

  @ApiPropertyOptional({ maxLength: 255, nullable: true })
  @IsOptional()
  @IsString()
  @MaxLength(255)
  location?: string | null;

  @ApiProperty()
  @IsString()
  @MinLength(1)
  @MaxLength(64)
  start_at!: string;

  @ApiPropertyOptional({ nullable: true })
  @IsOptional()
  @IsString()
  @MaxLength(64)
  end_at?: string | null;

  @ApiPropertyOptional({ nullable: true })
  @IsOptional()
  @Matches(/^[1-9]\d{0,18}$/)
  plan_id?: string | null;

  @ApiPropertyOptional({ default: 'Asia/Ho_Chi_Minh' })
  @IsOptional()
  @IsString()
  @MaxLength(64)
  timezone?: string;

  @ApiPropertyOptional({ type: RecurrenceRuleDto, nullable: true })
  @IsOptional()
  @ValidateNested()
  @Type(() => RecurrenceRuleDto)
  recurrence_rule?: RecurrenceRuleDto | null;
}

export class UpdateEventDto {
  @ApiPropertyOptional({ maxLength: 255 })
  @IsOptional()
  @IsString()
  @MinLength(1)
  @MaxLength(255)
  title?: string;

  @ApiPropertyOptional({ maxLength: 4000, nullable: true })
  @IsOptional()
  @IsString()
  @MaxLength(4000)
  description?: string | null;

  @ApiPropertyOptional({ maxLength: 255, nullable: true })
  @IsOptional()
  @IsString()
  @MaxLength(255)
  location?: string | null;

  @ApiPropertyOptional()
  @IsOptional()
  @IsString()
  @MaxLength(64)
  start_at?: string;

  @ApiPropertyOptional({ nullable: true })
  @IsOptional()
  @IsString()
  @MaxLength(64)
  end_at?: string | null;

  @ApiPropertyOptional({ enum: ALLOWED_EVENT_STATUSES })
  @IsOptional()
  @IsIn(ALLOWED_EVENT_STATUSES)
  status?: EventStatus;

  @ApiPropertyOptional({ nullable: true })
  @IsOptional()
  @Matches(/^[1-9]\d{0,18}$/)
  plan_id?: string | null;

  @ApiPropertyOptional()
  @IsOptional()
  @IsString()
  @MaxLength(64)
  timezone?: string;

  @ApiPropertyOptional({ type: RecurrenceRuleDto, nullable: true })
  @IsOptional()
  @ValidateNested()
  @Type(() => RecurrenceRuleDto)
  recurrence_rule?: RecurrenceRuleDto | null;

  @ApiPropertyOptional({ enum: ALLOWED_EVENT_EDIT_SCOPES, default: 'single' })
  @IsOptional()
  @IsIn(ALLOWED_EVENT_EDIT_SCOPES)
  edit_scope?: EventEditScope;

  @ApiPropertyOptional()
  @IsOptional()
  @Type(() => Number)
  @IsInt()
  @Min(0)
  occurrence_index?: number;

  @ApiPropertyOptional({ default: false })
  @IsOptional()
  @IsBoolean()
  update_reminders?: boolean;
}

export class ListRemindersQueryDto {
  @ApiPropertyOptional({ default: 1 })
  @IsOptional()
  @Type(() => Number)
  @IsInt()
  @Min(1)
  page: number = 1;

  @ApiPropertyOptional({ default: 20 })
  @IsOptional()
  @Type(() => Number)
  @IsInt()
  @Min(1)
  @Max(100)
  limit: number = 20;

  @ApiPropertyOptional({ enum: ALLOWED_REMINDER_STATUSES })
  @IsOptional()
  @IsIn(ALLOWED_REMINDER_STATUSES)
  status?: ReminderStatus;

  @ApiPropertyOptional({ enum: ALLOWED_REMINDER_CHANNELS })
  @IsOptional()
  @IsIn(ALLOWED_REMINDER_CHANNELS)
  channel?: ReminderChannel;

  @ApiPropertyOptional()
  @IsOptional()
  @Matches(/^[1-9]\d{0,18}$/)
  task_id?: string;

  @ApiPropertyOptional()
  @IsOptional()
  @Matches(/^[1-9]\d{0,18}$/)
  event_id?: string;

  @ApiPropertyOptional({ enum: ['true', 'false'] })
  @IsOptional()
  @IsIn(['true', 'false'])
  overdue?: 'true' | 'false';
}

export class CreateReminderDto {
  @IsOptional() @IsISO8601() occurrence_start?: string;
  @ApiProperty({ maxLength: 200 })
  @IsString()
  @MinLength(1)
  @MaxLength(200)
  message!: string;

  @ApiPropertyOptional()
  @IsOptional()
  @IsString()
  @MaxLength(64)
  remind_at?: string;

  @ApiPropertyOptional({ description: 'Minutes before linked event start_at' })
  @IsOptional()
  @Type(() => Number)
  @IsInt()
  @Min(0)
  @Max(10080)
  offset_minutes?: number;

  @ApiPropertyOptional({ default: 'Asia/Ho_Chi_Minh' })
  @IsOptional()
  @IsString()
  @MaxLength(64)
  timezone?: string;

  @ApiPropertyOptional({ enum: ALLOWED_REMINDER_CHANNELS, default: 'VOICE' })
  @IsOptional()
  @IsIn(ALLOWED_REMINDER_CHANNELS)
  channel?: ReminderChannel;

  @ApiPropertyOptional({ nullable: true })
  @IsOptional()
  @Matches(/^[1-9]\d{0,18}$/)
  task_id?: string | null;

  @ApiPropertyOptional({ nullable: true })
  @IsOptional()
  @Matches(/^[1-9]\d{0,18}$/)
  event_id?: string | null;

  @ApiPropertyOptional({ nullable: true })
  @IsOptional()
  @Matches(/^[1-9]\d{0,18}$/)
  device_id?: string | null;
}

export class UpdateReminderDto {
  @IsOptional() @Matches(/^[a-f0-9]{64}$/)
  expected_revision?: string;
  @IsOptional() @IsInt() @Min(0) @Max(10080)
  offset_minutes?: number;
  @IsOptional() @IsBoolean()
  immediate?: boolean;

  @ApiPropertyOptional({ maxLength: 200 })
  @IsOptional()
  @IsString()
  @MinLength(1)
  @MaxLength(200)
  message?: string;

  @ApiPropertyOptional()
  @IsOptional()
  @IsString()
  @MaxLength(64)
  remind_at?: string;

  @ApiPropertyOptional()
  @IsOptional()
  @IsString()
  @MaxLength(64)
  timezone?: string;

  @ApiPropertyOptional({ enum: ALLOWED_REMINDER_CHANNELS })
  @IsOptional()
  @IsIn(ALLOWED_REMINDER_CHANNELS)
  channel?: ReminderChannel;

  @ApiPropertyOptional({ enum: ALLOWED_REMINDER_STATUSES })
  @IsOptional()
  @IsIn(ALLOWED_REMINDER_STATUSES)
  status?: ReminderStatus;

  @ApiPropertyOptional({ nullable: true })
  @IsOptional()
  @Matches(/^[1-9]\d{0,18}$/)
  task_id?: string | null;

  @ApiPropertyOptional({ nullable: true })
  @IsOptional()
  @Matches(/^[1-9]\d{0,18}$/)
  event_id?: string | null;
}

export class AcknowledgeReminderDto {
  @ApiPropertyOptional({ nullable: true })
  @IsOptional()
  @Matches(/^[1-9]\d{0,18}$/)
  device_id?: string | null;

  @ApiPropertyOptional({ enum: ALLOWED_REMINDER_CHANNELS })
  @IsOptional()
  @IsIn(ALLOWED_REMINDER_CHANNELS)
  channel?: ReminderChannel;
}

export class ListMemoriesQueryDto {
  @ApiPropertyOptional({ default: 1 })
  @IsOptional()
  @Type(() => Number)
  @IsInt()
  @Min(1)
  page: number = 1;

  @ApiPropertyOptional({ default: 20 })
  @IsOptional()
  @Type(() => Number)
  @IsInt()
  @Min(1)
  @Max(100)
  limit: number = 20;

  @ApiPropertyOptional()
  @IsOptional()
  @IsString()
  @MaxLength(200)
  search?: string;

  @ApiPropertyOptional()
  @IsOptional()
  @IsString()
  @MaxLength(60)
  category?: string;
}

export class CreateMemoryDto {
  @ApiProperty({ description: 'Explicit consent to store this memory' })
  @Transform(({ obj, key }) => obj[key])
  @IsBoolean()
  consent!: boolean;

  @ApiProperty({ maxLength: 120 })
  @IsString()
  @MinLength(1)
  @MaxLength(120)
  memory_key!: string;

  @ApiProperty({ maxLength: 4000 })
  @IsString()
  @MinLength(1)
  @MaxLength(4000)
  memory_value!: string;

  @ApiPropertyOptional({ maxLength: 60, nullable: true })
  @IsOptional()
  @IsString()
  @MaxLength(60)
  category?: string | null;

  @ApiPropertyOptional({ minimum: 0, maximum: 1, nullable: true })
  @IsOptional()
  @Type(() => Number)
  @IsNumber()
  @Min(0)
  @Max(1)
  confidence?: number | null;

  @ApiPropertyOptional({ nullable: true })
  @IsOptional()
  @Matches(/^[1-9]\d{0,18}$/)
  source_conversation_id?: string | null;
}

export class UpdateMemoryDto {
  @ApiPropertyOptional({ description: 'Revision read before editing this memory' })
  @IsOptional()
  @IsString()
  @Matches(/^[a-f0-9]{64}$/)
  expected_revision?: string;

  @ApiProperty({ description: 'Explicit consent to store the updated memory' })
  @Transform(({ obj, key }) => obj[key])
  @IsBoolean()
  consent!: boolean;

  @ApiPropertyOptional({ maxLength: 120 })
  @IsOptional()
  @IsString()
  @MinLength(1)
  @MaxLength(120)
  memory_key?: string;

  @ApiPropertyOptional({ maxLength: 4000 })
  @IsOptional()
  @IsString()
  @MinLength(1)
  @MaxLength(4000)
  memory_value?: string;

  @ApiPropertyOptional({ maxLength: 60, nullable: true })
  @IsOptional()
  @IsString()
  @MaxLength(60)
  category?: string | null;

  @ApiPropertyOptional({ minimum: 0, maximum: 1, nullable: true })
  @IsOptional()
  @Type(() => Number)
  @IsNumber()
  @Min(0)
  @Max(1)
  confidence?: number | null;
}

export class SavedPlanCancellationDto {
  @IsIn(['remaining','session']) scope!: 'remaining'|'session';
  @IsOptional() @IsInt() @Min(1) @Max(365) session_number?: number;
  @IsOptional() @Matches(/^[a-f0-9]{64}$/) expected_version?: string;
}
