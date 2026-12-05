"use strict";
var __decorate = (this && this.__decorate) || function (decorators, target, key, desc) {
    var c = arguments.length, r = c < 3 ? target : desc === null ? desc = Object.getOwnPropertyDescriptor(target, key) : desc, d;
    if (typeof Reflect === "object" && typeof Reflect.decorate === "function") r = Reflect.decorate(decorators, target, key, desc);
    else for (var i = decorators.length - 1; i >= 0; i--) if (d = decorators[i]) r = (c < 3 ? d(r) : c > 3 ? d(target, key, r) : d(target, key)) || r;
    return c > 3 && r && Object.defineProperty(target, key, r), r;
};
var __metadata = (this && this.__metadata) || function (k, v) {
    if (typeof Reflect === "object" && typeof Reflect.metadata === "function") return Reflect.metadata(k, v);
};
Object.defineProperty(exports, "__esModule", { value: true });
exports.SavedPlanCancellationDto = exports.UpdateMemoryDto = exports.CreateMemoryDto = exports.ListMemoriesQueryDto = exports.AcknowledgeReminderDto = exports.UpdateReminderDto = exports.CreateReminderDto = exports.ListRemindersQueryDto = exports.UpdateEventDto = exports.CreateEventDto = exports.RecurrenceRuleDto = exports.ALLOWED_EVENT_EDIT_SCOPES = exports.ALLOWED_WEEKDAYS = exports.ALLOWED_RECURRENCE_FREQS = exports.ListEventsQueryDto = exports.UpdatePlanDto = exports.SavedPlanSlotDto = exports.CreatePlanDto = exports.CreatePlanSessionSeedDto = exports.ListPlansQueryDto = exports.ResolveTaskReferenceDto = exports.CancelTaskDto = exports.ReopenTaskDto = exports.CompleteActionDto = exports.UpdateTaskPriorityDto = exports.UpdateTaskDto = exports.CreateTaskDto = exports.ListTasksQueryDto = exports.ALLOWED_REMINDER_STATUSES = exports.ALLOWED_REMINDER_CHANNELS = exports.ALLOWED_EVENT_STATUSES = exports.ALLOWED_PLAN_STATUSES = exports.ALLOWED_TASK_STATUSES = exports.ALLOWED_TASK_SORT_MODES = exports.ALLOWED_TASK_PRIORITIES = void 0;
const swagger_1 = require("@nestjs/swagger");
const class_transformer_1 = require("class-transformer");
const class_validator_1 = require("class-validator");
exports.ALLOWED_TASK_PRIORITIES = ['HIGH', 'MEDIUM', 'LOW'];
exports.ALLOWED_TASK_SORT_MODES = ['default', 'priority_desc', 'priority_asc'];
exports.ALLOWED_TASK_STATUSES = [
    'pending',
    'in_progress',
    'partial',
    'completed',
    'cancelled',
];
exports.ALLOWED_PLAN_STATUSES = ['active', 'completed', 'paused', 'cancelled'];
exports.ALLOWED_EVENT_STATUSES = ['scheduled', 'completed', 'cancelled'];
exports.ALLOWED_REMINDER_CHANNELS = ['VOICE', 'WEB', 'BOTH'];
exports.ALLOWED_REMINDER_STATUSES = [
    'pending',
    'disabled',
    'delivered',
    'acknowledged',
    'cancelled',
];
class ListTasksQueryDto {
    page = 1;
    limit = 20;
    search;
    status;
    priority;
    plan_id;
    parent_task_id;
    sort_by;
}
exports.ListTasksQueryDto = ListTasksQueryDto;
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ default: 1 }),
    (0, class_validator_1.IsOptional)(),
    (0, class_transformer_1.Type)(() => Number),
    (0, class_validator_1.IsInt)(),
    (0, class_validator_1.Min)(1),
    __metadata("design:type", Number)
], ListTasksQueryDto.prototype, "page", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ default: 20 }),
    (0, class_validator_1.IsOptional)(),
    (0, class_transformer_1.Type)(() => Number),
    (0, class_validator_1.IsInt)(),
    (0, class_validator_1.Min)(1),
    (0, class_validator_1.Max)(100),
    __metadata("design:type", Number)
], ListTasksQueryDto.prototype, "limit", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)(),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MaxLength)(200),
    __metadata("design:type", String)
], ListTasksQueryDto.prototype, "search", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ enum: exports.ALLOWED_TASK_STATUSES }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsIn)(exports.ALLOWED_TASK_STATUSES),
    __metadata("design:type", String)
], ListTasksQueryDto.prototype, "status", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ enum: exports.ALLOWED_TASK_PRIORITIES }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsIn)(exports.ALLOWED_TASK_PRIORITIES),
    __metadata("design:type", String)
], ListTasksQueryDto.prototype, "priority", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)(),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.Matches)(/^[1-9]\d{0,18}$/),
    __metadata("design:type", String)
], ListTasksQueryDto.prototype, "plan_id", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)(),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.Matches)(/^[1-9]\d{0,18}$/),
    __metadata("design:type", String)
], ListTasksQueryDto.prototype, "parent_task_id", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ enum: exports.ALLOWED_TASK_SORT_MODES, default: 'default' }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsIn)(exports.ALLOWED_TASK_SORT_MODES),
    __metadata("design:type", String)
], ListTasksQueryDto.prototype, "sort_by", void 0);
class CreateTaskDto {
    title;
    description;
    due_at;
    priority;
    plan_id;
    event_id;
    parent_task_id;
    session_number;
}
exports.CreateTaskDto = CreateTaskDto;
__decorate([
    (0, swagger_1.ApiProperty)({ maxLength: 500 }),
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MinLength)(1),
    (0, class_validator_1.MaxLength)(500),
    __metadata("design:type", String)
], CreateTaskDto.prototype, "title", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ maxLength: 4000 }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MaxLength)(4000),
    __metadata("design:type", Object)
], CreateTaskDto.prototype, "description", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)(),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MaxLength)(64),
    __metadata("design:type", Object)
], CreateTaskDto.prototype, "due_at", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ enum: exports.ALLOWED_TASK_PRIORITIES, default: 'MEDIUM' }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsIn)(exports.ALLOWED_TASK_PRIORITIES),
    __metadata("design:type", String)
], CreateTaskDto.prototype, "priority", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)(),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.Matches)(/^[1-9]\d{0,18}$/),
    __metadata("design:type", Object)
], CreateTaskDto.prototype, "plan_id", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)(),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.Matches)(/^[1-9]\d{0,18}$/),
    __metadata("design:type", Object)
], CreateTaskDto.prototype, "event_id", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)(),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.Matches)(/^[1-9]\d{0,18}$/),
    __metadata("design:type", Object)
], CreateTaskDto.prototype, "parent_task_id", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)(),
    (0, class_validator_1.IsOptional)(),
    (0, class_transformer_1.Type)(() => Number),
    (0, class_validator_1.IsInt)(),
    (0, class_validator_1.Min)(1),
    (0, class_validator_1.Max)(10000),
    __metadata("design:type", Object)
], CreateTaskDto.prototype, "session_number", void 0);
class UpdateTaskDto {
    title;
    description;
    due_at;
    priority;
    status;
    progress_percent;
    plan_id;
    event_id;
    parent_task_id;
    session_number;
    expected_updated_at;
}
exports.UpdateTaskDto = UpdateTaskDto;
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ maxLength: 500 }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MinLength)(1),
    (0, class_validator_1.MaxLength)(500),
    __metadata("design:type", String)
], UpdateTaskDto.prototype, "title", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ maxLength: 4000, nullable: true }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MaxLength)(4000),
    __metadata("design:type", Object)
], UpdateTaskDto.prototype, "description", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ nullable: true }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MaxLength)(64),
    __metadata("design:type", Object)
], UpdateTaskDto.prototype, "due_at", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ enum: exports.ALLOWED_TASK_PRIORITIES }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsIn)(exports.ALLOWED_TASK_PRIORITIES),
    __metadata("design:type", String)
], UpdateTaskDto.prototype, "priority", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ enum: ['pending', 'in_progress', 'partial'] }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsIn)(['pending', 'in_progress', 'partial']),
    __metadata("design:type", String)
], UpdateTaskDto.prototype, "status", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ minimum: 0, maximum: 99 }),
    (0, class_validator_1.IsOptional)(),
    (0, class_transformer_1.Type)(() => Number),
    (0, class_validator_1.IsInt)(),
    (0, class_validator_1.Min)(0),
    (0, class_validator_1.Max)(99),
    __metadata("design:type", Number)
], UpdateTaskDto.prototype, "progress_percent", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ nullable: true }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.Matches)(/^[1-9]\d{0,18}$/),
    __metadata("design:type", Object)
], UpdateTaskDto.prototype, "plan_id", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ nullable: true }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.Matches)(/^[1-9]\d{0,18}$/),
    __metadata("design:type", Object)
], UpdateTaskDto.prototype, "event_id", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ nullable: true }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.Matches)(/^[1-9]\d{0,18}$/),
    __metadata("design:type", Object)
], UpdateTaskDto.prototype, "parent_task_id", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ nullable: true }),
    (0, class_validator_1.IsOptional)(),
    (0, class_transformer_1.Type)(() => Number),
    (0, class_validator_1.IsInt)(),
    (0, class_validator_1.Min)(1),
    (0, class_validator_1.Max)(10000),
    __metadata("design:type", Object)
], UpdateTaskDto.prototype, "session_number", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)(),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MaxLength)(64),
    __metadata("design:type", String)
], UpdateTaskDto.prototype, "expected_updated_at", void 0);
class UpdateTaskPriorityDto {
    priority;
    expected_updated_at;
    title;
    description;
    due_at;
    plan_id;
    session_number;
}
exports.UpdateTaskPriorityDto = UpdateTaskPriorityDto;
__decorate([
    (0, swagger_1.ApiProperty)({ enum: exports.ALLOWED_TASK_PRIORITIES }),
    (0, class_validator_1.IsIn)(exports.ALLOWED_TASK_PRIORITIES),
    __metadata("design:type", String)
], UpdateTaskPriorityDto.prototype, "priority", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)(),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MaxLength)(64),
    __metadata("design:type", String)
], UpdateTaskPriorityDto.prototype, "expected_updated_at", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ maxLength: 500 }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MaxLength)(500),
    __metadata("design:type", String)
], UpdateTaskPriorityDto.prototype, "title", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ maxLength: 4000, nullable: true }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MaxLength)(4000),
    __metadata("design:type", Object)
], UpdateTaskPriorityDto.prototype, "description", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ nullable: true }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MaxLength)(64),
    __metadata("design:type", Object)
], UpdateTaskPriorityDto.prototype, "due_at", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ nullable: true }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.Matches)(/^[1-9]\d{0,18}$/),
    __metadata("design:type", Object)
], UpdateTaskPriorityDto.prototype, "plan_id", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ nullable: true }),
    (0, class_validator_1.IsOptional)(),
    (0, class_transformer_1.Type)(() => Number),
    (0, class_validator_1.IsInt)(),
    (0, class_validator_1.Min)(1),
    (0, class_validator_1.Max)(10000),
    __metadata("design:type", Object)
], UpdateTaskPriorityDto.prototype, "session_number", void 0);
class CompleteActionDto {
    expected_updated_at;
}
exports.CompleteActionDto = CompleteActionDto;
__decorate([
    (0, swagger_1.ApiPropertyOptional)(),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MaxLength)(64),
    __metadata("design:type", String)
], CompleteActionDto.prototype, "expected_updated_at", void 0);
class ReopenTaskDto {
    status;
    progress_percent;
    expected_updated_at;
}
exports.ReopenTaskDto = ReopenTaskDto;
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ enum: ['pending', 'in_progress'], default: 'pending' }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsIn)(['pending', 'in_progress']),
    __metadata("design:type", String)
], ReopenTaskDto.prototype, "status", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ minimum: 0, maximum: 99 }),
    (0, class_validator_1.IsOptional)(),
    (0, class_transformer_1.Type)(() => Number),
    (0, class_validator_1.IsInt)(),
    (0, class_validator_1.Min)(0),
    (0, class_validator_1.Max)(99),
    __metadata("design:type", Number)
], ReopenTaskDto.prototype, "progress_percent", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)(),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MaxLength)(64),
    __metadata("design:type", String)
], ReopenTaskDto.prototype, "expected_updated_at", void 0);
class CancelTaskDto {
    reason;
    expected_updated_at;
}
exports.CancelTaskDto = CancelTaskDto;
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ maxLength: 500 }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MinLength)(1),
    (0, class_validator_1.MaxLength)(500),
    __metadata("design:type", String)
], CancelTaskDto.prototype, "reason", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)(),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MaxLength)(64),
    __metadata("design:type", String)
], CancelTaskDto.prototype, "expected_updated_at", void 0);
class ResolveTaskReferenceDto {
    reference;
}
exports.ResolveTaskReferenceDto = ResolveTaskReferenceDto;
__decorate([
    (0, swagger_1.ApiProperty)({ maxLength: 500 }),
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MinLength)(1),
    (0, class_validator_1.MaxLength)(500),
    __metadata("design:type", String)
], ResolveTaskReferenceDto.prototype, "reference", void 0);
class ListPlansQueryDto {
    page = 1;
    limit = 20;
    status;
}
exports.ListPlansQueryDto = ListPlansQueryDto;
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ default: 1 }),
    (0, class_validator_1.IsOptional)(),
    (0, class_transformer_1.Type)(() => Number),
    (0, class_validator_1.IsInt)(),
    (0, class_validator_1.Min)(1),
    __metadata("design:type", Number)
], ListPlansQueryDto.prototype, "page", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ default: 20 }),
    (0, class_validator_1.IsOptional)(),
    (0, class_transformer_1.Type)(() => Number),
    (0, class_validator_1.IsInt)(),
    (0, class_validator_1.Min)(1),
    (0, class_validator_1.Max)(100),
    __metadata("design:type", Number)
], ListPlansQueryDto.prototype, "limit", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ enum: exports.ALLOWED_PLAN_STATUSES }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsIn)(exports.ALLOWED_PLAN_STATUSES),
    __metadata("design:type", String)
], ListPlansQueryDto.prototype, "status", void 0);
class CreatePlanSessionSeedDto {
    session_number;
    title;
    description;
    priority;
    due_at;
}
exports.CreatePlanSessionSeedDto = CreatePlanSessionSeedDto;
__decorate([
    (0, swagger_1.ApiPropertyOptional)(),
    (0, class_validator_1.IsOptional)(),
    (0, class_transformer_1.Type)(() => Number),
    (0, class_validator_1.IsInt)(),
    (0, class_validator_1.Min)(1),
    (0, class_validator_1.Max)(365),
    __metadata("design:type", Number)
], CreatePlanSessionSeedDto.prototype, "session_number", void 0);
__decorate([
    (0, swagger_1.ApiProperty)({ maxLength: 500 }),
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MinLength)(1),
    (0, class_validator_1.MaxLength)(500),
    __metadata("design:type", String)
], CreatePlanSessionSeedDto.prototype, "title", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ maxLength: 4000 }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MaxLength)(4000),
    __metadata("design:type", Object)
], CreatePlanSessionSeedDto.prototype, "description", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ enum: exports.ALLOWED_TASK_PRIORITIES }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsIn)(exports.ALLOWED_TASK_PRIORITIES),
    __metadata("design:type", String)
], CreatePlanSessionSeedDto.prototype, "priority", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)(),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MaxLength)(64),
    __metadata("design:type", Object)
], CreatePlanSessionSeedDto.prototype, "due_at", void 0);
class CreatePlanDto {
    confirmed;
    title;
    description;
    goal;
    total_sessions;
    start_date;
    end_date;
    sessions;
}
exports.CreatePlanDto = CreatePlanDto;
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ description: 'Explicit confirmation for a plan with supplied steps' }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsBoolean)(),
    __metadata("design:type", Boolean)
], CreatePlanDto.prototype, "confirmed", void 0);
__decorate([
    (0, swagger_1.ApiProperty)({ maxLength: 255 }),
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MinLength)(1),
    (0, class_validator_1.MaxLength)(255),
    __metadata("design:type", String)
], CreatePlanDto.prototype, "title", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ maxLength: 4000 }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MaxLength)(4000),
    __metadata("design:type", Object)
], CreatePlanDto.prototype, "description", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ maxLength: 500 }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MaxLength)(500),
    __metadata("design:type", Object)
], CreatePlanDto.prototype, "goal", void 0);
__decorate([
    (0, swagger_1.ApiProperty)({ minimum: 1, maximum: 365, default: 10 }),
    (0, class_transformer_1.Type)(() => Number),
    (0, class_validator_1.IsInt)(),
    (0, class_validator_1.Min)(1),
    (0, class_validator_1.Max)(365),
    __metadata("design:type", Number)
], CreatePlanDto.prototype, "total_sessions", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)(),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MaxLength)(32),
    __metadata("design:type", Object)
], CreatePlanDto.prototype, "start_date", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)(),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MaxLength)(32),
    __metadata("design:type", Object)
], CreatePlanDto.prototype, "end_date", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ type: [CreatePlanSessionSeedDto] }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsArray)(),
    (0, class_validator_1.ValidateNested)({ each: true }),
    (0, class_transformer_1.Type)(() => CreatePlanSessionSeedDto),
    __metadata("design:type", Array)
], CreatePlanDto.prototype, "sessions", void 0);
class SavedPlanSlotDto {
    task_id;
    starts_at;
    ends_at;
}
exports.SavedPlanSlotDto = SavedPlanSlotDto;
__decorate([
    (0, class_validator_1.Matches)(/^[1-9]\d{0,18}$/),
    __metadata("design:type", String)
], SavedPlanSlotDto.prototype, "task_id", void 0);
__decorate([
    (0, class_validator_1.IsISO8601)(),
    __metadata("design:type", String)
], SavedPlanSlotDto.prototype, "starts_at", void 0);
__decorate([
    (0, class_validator_1.IsISO8601)(),
    __metadata("design:type", String)
], SavedPlanSlotDto.prototype, "ends_at", void 0);
class UpdatePlanDto {
    source_version;
    expected_version;
    allow_conflict;
    slots;
    confirmed;
    title;
    description;
    goal;
    total_sessions;
    status;
    start_date;
    end_date;
    sessions;
}
exports.UpdatePlanDto = UpdatePlanDto;
__decorate([
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.Matches)(/^[a-f0-9]{64}$/),
    __metadata("design:type", String)
], UpdatePlanDto.prototype, "source_version", void 0);
__decorate([
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.Matches)(/^[a-f0-9]{64}$/),
    __metadata("design:type", String)
], UpdatePlanDto.prototype, "expected_version", void 0);
__decorate([
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsBoolean)(),
    __metadata("design:type", Boolean)
], UpdatePlanDto.prototype, "allow_conflict", void 0);
__decorate([
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsArray)(),
    (0, class_validator_1.ValidateNested)({ each: true }),
    (0, class_transformer_1.Type)(() => SavedPlanSlotDto),
    __metadata("design:type", Array)
], UpdatePlanDto.prototype, "slots", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ description: 'Explicit confirmation for a plan with supplied steps' }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsBoolean)(),
    __metadata("design:type", Boolean)
], UpdatePlanDto.prototype, "confirmed", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ maxLength: 255 }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MinLength)(1),
    (0, class_validator_1.MaxLength)(255),
    __metadata("design:type", String)
], UpdatePlanDto.prototype, "title", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ maxLength: 4000, nullable: true }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MaxLength)(4000),
    __metadata("design:type", Object)
], UpdatePlanDto.prototype, "description", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ maxLength: 500, nullable: true }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MaxLength)(500),
    __metadata("design:type", Object)
], UpdatePlanDto.prototype, "goal", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ minimum: 1, maximum: 365 }),
    (0, class_validator_1.IsOptional)(),
    (0, class_transformer_1.Type)(() => Number),
    (0, class_validator_1.IsInt)(),
    (0, class_validator_1.Min)(1),
    (0, class_validator_1.Max)(365),
    __metadata("design:type", Number)
], UpdatePlanDto.prototype, "total_sessions", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ enum: exports.ALLOWED_PLAN_STATUSES }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsIn)(exports.ALLOWED_PLAN_STATUSES),
    __metadata("design:type", String)
], UpdatePlanDto.prototype, "status", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ nullable: true }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MaxLength)(32),
    __metadata("design:type", Object)
], UpdatePlanDto.prototype, "start_date", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ nullable: true }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MaxLength)(32),
    __metadata("design:type", Object)
], UpdatePlanDto.prototype, "end_date", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ type: [CreatePlanSessionSeedDto] }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsArray)(),
    (0, class_validator_1.ValidateNested)({ each: true }),
    (0, class_transformer_1.Type)(() => CreatePlanSessionSeedDto),
    __metadata("design:type", Array)
], UpdatePlanDto.prototype, "sessions", void 0);
class ListEventsQueryDto {
    page = 1;
    limit = 20;
    search;
    status;
    plan_id;
    from;
    to;
}
exports.ListEventsQueryDto = ListEventsQueryDto;
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ default: 1 }),
    (0, class_validator_1.IsOptional)(),
    (0, class_transformer_1.Type)(() => Number),
    (0, class_validator_1.IsInt)(),
    (0, class_validator_1.Min)(1),
    __metadata("design:type", Number)
], ListEventsQueryDto.prototype, "page", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ default: 20 }),
    (0, class_validator_1.IsOptional)(),
    (0, class_transformer_1.Type)(() => Number),
    (0, class_validator_1.IsInt)(),
    (0, class_validator_1.Min)(1),
    (0, class_validator_1.Max)(100),
    __metadata("design:type", Number)
], ListEventsQueryDto.prototype, "limit", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)(),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MaxLength)(200),
    __metadata("design:type", String)
], ListEventsQueryDto.prototype, "search", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ enum: exports.ALLOWED_EVENT_STATUSES }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsIn)(exports.ALLOWED_EVENT_STATUSES),
    __metadata("design:type", String)
], ListEventsQueryDto.prototype, "status", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)(),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.Matches)(/^[1-9]\d{0,18}$/),
    __metadata("design:type", String)
], ListEventsQueryDto.prototype, "plan_id", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)(),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MaxLength)(64),
    __metadata("design:type", String)
], ListEventsQueryDto.prototype, "from", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)(),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MaxLength)(64),
    __metadata("design:type", String)
], ListEventsQueryDto.prototype, "to", void 0);
exports.ALLOWED_RECURRENCE_FREQS = ['DAILY', 'WEEKLY', 'MONTHLY', 'YEARLY'];
exports.ALLOWED_WEEKDAYS = ['MO', 'TU', 'WE', 'TH', 'FR', 'SA', 'SU'];
exports.ALLOWED_EVENT_EDIT_SCOPES = ['single', 'series', 'future'];
class RecurrenceRuleDto {
    freq;
    interval;
    byweekday;
    until;
    count;
    timezone;
}
exports.RecurrenceRuleDto = RecurrenceRuleDto;
__decorate([
    (0, swagger_1.ApiProperty)({ enum: exports.ALLOWED_RECURRENCE_FREQS }),
    (0, class_validator_1.IsIn)(exports.ALLOWED_RECURRENCE_FREQS),
    __metadata("design:type", String)
], RecurrenceRuleDto.prototype, "freq", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ default: 1 }),
    (0, class_validator_1.IsOptional)(),
    (0, class_transformer_1.Type)(() => Number),
    (0, class_validator_1.IsInt)(),
    (0, class_validator_1.Min)(1),
    (0, class_validator_1.Max)(365),
    __metadata("design:type", Number)
], RecurrenceRuleDto.prototype, "interval", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ type: [String], enum: exports.ALLOWED_WEEKDAYS }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsArray)(),
    (0, class_validator_1.IsIn)(exports.ALLOWED_WEEKDAYS, { each: true }),
    __metadata("design:type", Array)
], RecurrenceRuleDto.prototype, "byweekday", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ nullable: true }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MaxLength)(64),
    __metadata("design:type", Object)
], RecurrenceRuleDto.prototype, "until", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ nullable: true }),
    (0, class_validator_1.IsOptional)(),
    (0, class_transformer_1.Type)(() => Number),
    (0, class_validator_1.IsInt)(),
    (0, class_validator_1.Min)(1),
    (0, class_validator_1.Max)(500),
    __metadata("design:type", Object)
], RecurrenceRuleDto.prototype, "count", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ nullable: true }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MaxLength)(64),
    __metadata("design:type", String)
], RecurrenceRuleDto.prototype, "timezone", void 0);
class CreateEventDto {
    title;
    description;
    location;
    start_at;
    end_at;
    plan_id;
    timezone;
    recurrence_rule;
}
exports.CreateEventDto = CreateEventDto;
__decorate([
    (0, swagger_1.ApiProperty)({ maxLength: 255 }),
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MinLength)(1),
    (0, class_validator_1.MaxLength)(255),
    __metadata("design:type", String)
], CreateEventDto.prototype, "title", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ maxLength: 4000, nullable: true }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MaxLength)(4000),
    __metadata("design:type", Object)
], CreateEventDto.prototype, "description", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ maxLength: 255, nullable: true }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MaxLength)(255),
    __metadata("design:type", Object)
], CreateEventDto.prototype, "location", void 0);
__decorate([
    (0, swagger_1.ApiProperty)(),
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MinLength)(1),
    (0, class_validator_1.MaxLength)(64),
    __metadata("design:type", String)
], CreateEventDto.prototype, "start_at", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ nullable: true }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MaxLength)(64),
    __metadata("design:type", Object)
], CreateEventDto.prototype, "end_at", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ nullable: true }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.Matches)(/^[1-9]\d{0,18}$/),
    __metadata("design:type", Object)
], CreateEventDto.prototype, "plan_id", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ default: 'Asia/Ho_Chi_Minh' }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MaxLength)(64),
    __metadata("design:type", String)
], CreateEventDto.prototype, "timezone", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ type: RecurrenceRuleDto, nullable: true }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.ValidateNested)(),
    (0, class_transformer_1.Type)(() => RecurrenceRuleDto),
    __metadata("design:type", Object)
], CreateEventDto.prototype, "recurrence_rule", void 0);
class UpdateEventDto {
    title;
    description;
    location;
    start_at;
    end_at;
    status;
    plan_id;
    timezone;
    recurrence_rule;
    edit_scope;
    occurrence_index;
    update_reminders;
}
exports.UpdateEventDto = UpdateEventDto;
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ maxLength: 255 }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MinLength)(1),
    (0, class_validator_1.MaxLength)(255),
    __metadata("design:type", String)
], UpdateEventDto.prototype, "title", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ maxLength: 4000, nullable: true }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MaxLength)(4000),
    __metadata("design:type", Object)
], UpdateEventDto.prototype, "description", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ maxLength: 255, nullable: true }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MaxLength)(255),
    __metadata("design:type", Object)
], UpdateEventDto.prototype, "location", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)(),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MaxLength)(64),
    __metadata("design:type", String)
], UpdateEventDto.prototype, "start_at", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ nullable: true }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MaxLength)(64),
    __metadata("design:type", Object)
], UpdateEventDto.prototype, "end_at", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ enum: exports.ALLOWED_EVENT_STATUSES }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsIn)(exports.ALLOWED_EVENT_STATUSES),
    __metadata("design:type", String)
], UpdateEventDto.prototype, "status", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ nullable: true }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.Matches)(/^[1-9]\d{0,18}$/),
    __metadata("design:type", Object)
], UpdateEventDto.prototype, "plan_id", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)(),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MaxLength)(64),
    __metadata("design:type", String)
], UpdateEventDto.prototype, "timezone", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ type: RecurrenceRuleDto, nullable: true }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.ValidateNested)(),
    (0, class_transformer_1.Type)(() => RecurrenceRuleDto),
    __metadata("design:type", Object)
], UpdateEventDto.prototype, "recurrence_rule", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ enum: exports.ALLOWED_EVENT_EDIT_SCOPES, default: 'single' }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsIn)(exports.ALLOWED_EVENT_EDIT_SCOPES),
    __metadata("design:type", String)
], UpdateEventDto.prototype, "edit_scope", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)(),
    (0, class_validator_1.IsOptional)(),
    (0, class_transformer_1.Type)(() => Number),
    (0, class_validator_1.IsInt)(),
    (0, class_validator_1.Min)(0),
    __metadata("design:type", Number)
], UpdateEventDto.prototype, "occurrence_index", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ default: false }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsBoolean)(),
    __metadata("design:type", Boolean)
], UpdateEventDto.prototype, "update_reminders", void 0);
class ListRemindersQueryDto {
    page = 1;
    limit = 20;
    status;
    channel;
    task_id;
    event_id;
    overdue;
}
exports.ListRemindersQueryDto = ListRemindersQueryDto;
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ default: 1 }),
    (0, class_validator_1.IsOptional)(),
    (0, class_transformer_1.Type)(() => Number),
    (0, class_validator_1.IsInt)(),
    (0, class_validator_1.Min)(1),
    __metadata("design:type", Number)
], ListRemindersQueryDto.prototype, "page", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ default: 20 }),
    (0, class_validator_1.IsOptional)(),
    (0, class_transformer_1.Type)(() => Number),
    (0, class_validator_1.IsInt)(),
    (0, class_validator_1.Min)(1),
    (0, class_validator_1.Max)(100),
    __metadata("design:type", Number)
], ListRemindersQueryDto.prototype, "limit", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ enum: exports.ALLOWED_REMINDER_STATUSES }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsIn)(exports.ALLOWED_REMINDER_STATUSES),
    __metadata("design:type", String)
], ListRemindersQueryDto.prototype, "status", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ enum: exports.ALLOWED_REMINDER_CHANNELS }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsIn)(exports.ALLOWED_REMINDER_CHANNELS),
    __metadata("design:type", String)
], ListRemindersQueryDto.prototype, "channel", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)(),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.Matches)(/^[1-9]\d{0,18}$/),
    __metadata("design:type", String)
], ListRemindersQueryDto.prototype, "task_id", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)(),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.Matches)(/^[1-9]\d{0,18}$/),
    __metadata("design:type", String)
], ListRemindersQueryDto.prototype, "event_id", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ enum: ['true', 'false'] }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsIn)(['true', 'false']),
    __metadata("design:type", String)
], ListRemindersQueryDto.prototype, "overdue", void 0);
class CreateReminderDto {
    occurrence_start;
    message;
    remind_at;
    offset_minutes;
    timezone;
    channel;
    task_id;
    event_id;
    device_id;
}
exports.CreateReminderDto = CreateReminderDto;
__decorate([
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsISO8601)(),
    __metadata("design:type", String)
], CreateReminderDto.prototype, "occurrence_start", void 0);
__decorate([
    (0, swagger_1.ApiProperty)({ maxLength: 200 }),
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MinLength)(1),
    (0, class_validator_1.MaxLength)(200),
    __metadata("design:type", String)
], CreateReminderDto.prototype, "message", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)(),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MaxLength)(64),
    __metadata("design:type", String)
], CreateReminderDto.prototype, "remind_at", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ description: 'Minutes before linked event start_at' }),
    (0, class_validator_1.IsOptional)(),
    (0, class_transformer_1.Type)(() => Number),
    (0, class_validator_1.IsInt)(),
    (0, class_validator_1.Min)(0),
    (0, class_validator_1.Max)(10080),
    __metadata("design:type", Number)
], CreateReminderDto.prototype, "offset_minutes", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ default: 'Asia/Ho_Chi_Minh' }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MaxLength)(64),
    __metadata("design:type", String)
], CreateReminderDto.prototype, "timezone", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ enum: exports.ALLOWED_REMINDER_CHANNELS, default: 'VOICE' }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsIn)(exports.ALLOWED_REMINDER_CHANNELS),
    __metadata("design:type", String)
], CreateReminderDto.prototype, "channel", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ nullable: true }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.Matches)(/^[1-9]\d{0,18}$/),
    __metadata("design:type", Object)
], CreateReminderDto.prototype, "task_id", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ nullable: true }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.Matches)(/^[1-9]\d{0,18}$/),
    __metadata("design:type", Object)
], CreateReminderDto.prototype, "event_id", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ nullable: true }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.Matches)(/^[1-9]\d{0,18}$/),
    __metadata("design:type", Object)
], CreateReminderDto.prototype, "device_id", void 0);
class UpdateReminderDto {
    expected_revision;
    offset_minutes;
    immediate;
    message;
    remind_at;
    timezone;
    channel;
    status;
    task_id;
    event_id;
}
exports.UpdateReminderDto = UpdateReminderDto;
__decorate([
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.Matches)(/^[a-f0-9]{64}$/),
    __metadata("design:type", String)
], UpdateReminderDto.prototype, "expected_revision", void 0);
__decorate([
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsInt)(),
    (0, class_validator_1.Min)(0),
    (0, class_validator_1.Max)(10080),
    __metadata("design:type", Number)
], UpdateReminderDto.prototype, "offset_minutes", void 0);
__decorate([
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsBoolean)(),
    __metadata("design:type", Boolean)
], UpdateReminderDto.prototype, "immediate", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ maxLength: 200 }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MinLength)(1),
    (0, class_validator_1.MaxLength)(200),
    __metadata("design:type", String)
], UpdateReminderDto.prototype, "message", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)(),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MaxLength)(64),
    __metadata("design:type", String)
], UpdateReminderDto.prototype, "remind_at", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)(),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MaxLength)(64),
    __metadata("design:type", String)
], UpdateReminderDto.prototype, "timezone", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ enum: exports.ALLOWED_REMINDER_CHANNELS }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsIn)(exports.ALLOWED_REMINDER_CHANNELS),
    __metadata("design:type", String)
], UpdateReminderDto.prototype, "channel", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ enum: exports.ALLOWED_REMINDER_STATUSES }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsIn)(exports.ALLOWED_REMINDER_STATUSES),
    __metadata("design:type", String)
], UpdateReminderDto.prototype, "status", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ nullable: true }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.Matches)(/^[1-9]\d{0,18}$/),
    __metadata("design:type", Object)
], UpdateReminderDto.prototype, "task_id", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ nullable: true }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.Matches)(/^[1-9]\d{0,18}$/),
    __metadata("design:type", Object)
], UpdateReminderDto.prototype, "event_id", void 0);
class AcknowledgeReminderDto {
    device_id;
    channel;
}
exports.AcknowledgeReminderDto = AcknowledgeReminderDto;
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ nullable: true }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.Matches)(/^[1-9]\d{0,18}$/),
    __metadata("design:type", Object)
], AcknowledgeReminderDto.prototype, "device_id", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ enum: exports.ALLOWED_REMINDER_CHANNELS }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsIn)(exports.ALLOWED_REMINDER_CHANNELS),
    __metadata("design:type", String)
], AcknowledgeReminderDto.prototype, "channel", void 0);
class ListMemoriesQueryDto {
    page = 1;
    limit = 20;
    search;
    category;
}
exports.ListMemoriesQueryDto = ListMemoriesQueryDto;
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ default: 1 }),
    (0, class_validator_1.IsOptional)(),
    (0, class_transformer_1.Type)(() => Number),
    (0, class_validator_1.IsInt)(),
    (0, class_validator_1.Min)(1),
    __metadata("design:type", Number)
], ListMemoriesQueryDto.prototype, "page", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ default: 20 }),
    (0, class_validator_1.IsOptional)(),
    (0, class_transformer_1.Type)(() => Number),
    (0, class_validator_1.IsInt)(),
    (0, class_validator_1.Min)(1),
    (0, class_validator_1.Max)(100),
    __metadata("design:type", Number)
], ListMemoriesQueryDto.prototype, "limit", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)(),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MaxLength)(200),
    __metadata("design:type", String)
], ListMemoriesQueryDto.prototype, "search", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)(),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MaxLength)(60),
    __metadata("design:type", String)
], ListMemoriesQueryDto.prototype, "category", void 0);
class CreateMemoryDto {
    consent;
    memory_key;
    memory_value;
    category;
    confidence;
    source_conversation_id;
}
exports.CreateMemoryDto = CreateMemoryDto;
__decorate([
    (0, swagger_1.ApiProperty)({ description: 'Explicit consent to store this memory' }),
    (0, class_transformer_1.Transform)(({ obj, key }) => obj[key]),
    (0, class_validator_1.IsBoolean)(),
    __metadata("design:type", Boolean)
], CreateMemoryDto.prototype, "consent", void 0);
__decorate([
    (0, swagger_1.ApiProperty)({ maxLength: 120 }),
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MinLength)(1),
    (0, class_validator_1.MaxLength)(120),
    __metadata("design:type", String)
], CreateMemoryDto.prototype, "memory_key", void 0);
__decorate([
    (0, swagger_1.ApiProperty)({ maxLength: 4000 }),
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MinLength)(1),
    (0, class_validator_1.MaxLength)(4000),
    __metadata("design:type", String)
], CreateMemoryDto.prototype, "memory_value", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ maxLength: 60, nullable: true }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MaxLength)(60),
    __metadata("design:type", Object)
], CreateMemoryDto.prototype, "category", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ minimum: 0, maximum: 1, nullable: true }),
    (0, class_validator_1.IsOptional)(),
    (0, class_transformer_1.Type)(() => Number),
    (0, class_validator_1.IsNumber)(),
    (0, class_validator_1.Min)(0),
    (0, class_validator_1.Max)(1),
    __metadata("design:type", Object)
], CreateMemoryDto.prototype, "confidence", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ nullable: true }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.Matches)(/^[1-9]\d{0,18}$/),
    __metadata("design:type", Object)
], CreateMemoryDto.prototype, "source_conversation_id", void 0);
class UpdateMemoryDto {
    expected_revision;
    consent;
    memory_key;
    memory_value;
    category;
    confidence;
}
exports.UpdateMemoryDto = UpdateMemoryDto;
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ description: 'Revision read before editing this memory' }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.Matches)(/^[a-f0-9]{64}$/),
    __metadata("design:type", String)
], UpdateMemoryDto.prototype, "expected_revision", void 0);
__decorate([
    (0, swagger_1.ApiProperty)({ description: 'Explicit consent to store the updated memory' }),
    (0, class_transformer_1.Transform)(({ obj, key }) => obj[key]),
    (0, class_validator_1.IsBoolean)(),
    __metadata("design:type", Boolean)
], UpdateMemoryDto.prototype, "consent", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ maxLength: 120 }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MinLength)(1),
    (0, class_validator_1.MaxLength)(120),
    __metadata("design:type", String)
], UpdateMemoryDto.prototype, "memory_key", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ maxLength: 4000 }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MinLength)(1),
    (0, class_validator_1.MaxLength)(4000),
    __metadata("design:type", String)
], UpdateMemoryDto.prototype, "memory_value", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ maxLength: 60, nullable: true }),
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MaxLength)(60),
    __metadata("design:type", Object)
], UpdateMemoryDto.prototype, "category", void 0);
__decorate([
    (0, swagger_1.ApiPropertyOptional)({ minimum: 0, maximum: 1, nullable: true }),
    (0, class_validator_1.IsOptional)(),
    (0, class_transformer_1.Type)(() => Number),
    (0, class_validator_1.IsNumber)(),
    (0, class_validator_1.Min)(0),
    (0, class_validator_1.Max)(1),
    __metadata("design:type", Object)
], UpdateMemoryDto.prototype, "confidence", void 0);
class SavedPlanCancellationDto {
    scope;
    session_number;
    expected_version;
}
exports.SavedPlanCancellationDto = SavedPlanCancellationDto;
__decorate([
    (0, class_validator_1.IsIn)(['remaining', 'session']),
    __metadata("design:type", String)
], SavedPlanCancellationDto.prototype, "scope", void 0);
__decorate([
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsInt)(),
    (0, class_validator_1.Min)(1),
    (0, class_validator_1.Max)(365),
    __metadata("design:type", Number)
], SavedPlanCancellationDto.prototype, "session_number", void 0);
__decorate([
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.Matches)(/^[a-f0-9]{64}$/),
    __metadata("design:type", String)
], SavedPlanCancellationDto.prototype, "expected_version", void 0);
//# sourceMappingURL=personal-assistant.dto.js.map