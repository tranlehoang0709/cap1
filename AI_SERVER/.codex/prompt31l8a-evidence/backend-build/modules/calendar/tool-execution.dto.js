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
exports.ToolSavedPlanCommitDto = exports.ToolSavedPlanPrepareDto = exports.ToolDeadlineReceiptDto = exports.ToolDeadlineConfigureDto = exports.ToolDeadlineQueryDto = exports.ToolTaskUpdateDto = exports.ToolTaskCommitDto = exports.ToolTaskCreateDto = exports.ToolTaskLookupQueryDto = exports.ToolReminderAttemptDto = exports.ToolReminderChangeCommitDto = exports.ToolReminderChangeDto = exports.ToolSeriesReminderPrepareDto = exports.ToolReminderPrepareDto = exports.ToolReminderEventQueryDto = exports.ToolReminderQueryDto = exports.ToolTaskReadQueryDto = exports.ToolAssistantQueryDto = exports.ToolDelegationQueryDto = exports.ToolDelegatedEventQueryDto = exports.ToolDelegatedDeleteDto = exports.ToolExecutionReceiptDto = exports.ToolDelegatedEventDto = void 0;
const class_transformer_1 = require("class-transformer");
const class_validator_1 = require("class-validator");
const personal_assistant_dto_1 = require("../personal-assistant/dto/personal-assistant.dto");
const class_validator_2 = require("class-validator");
class ToolDelegatedEventDto {
    expected_version;
    conflict_version;
    allow_conflict;
    title;
    description;
    location;
    edit_scope;
    occurrence_start;
    exceptions_policy;
    starts_at;
    ends_at;
    timezone;
    recurrence_rule;
    confirmed;
    idempotency_key;
    confirmation_proof;
}
exports.ToolDelegatedEventDto = ToolDelegatedEventDto;
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.Matches)(/^[a-f0-9]{64}$/),
    __metadata("design:type", String)
], ToolDelegatedEventDto.prototype, "expected_version", void 0);
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.Matches)(/^[a-f0-9]{64}$/),
    __metadata("design:type", String)
], ToolDelegatedEventDto.prototype, "conflict_version", void 0);
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.IsBoolean)(),
    __metadata("design:type", Boolean)
], ToolDelegatedEventDto.prototype, "allow_conflict", void 0);
__decorate([
    (0, class_validator_2.IsString)(),
    (0, class_validator_2.MinLength)(1),
    (0, class_validator_2.MaxLength)(255),
    __metadata("design:type", String)
], ToolDelegatedEventDto.prototype, "title", void 0);
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.IsString)(),
    (0, class_validator_2.MaxLength)(5000),
    __metadata("design:type", String)
], ToolDelegatedEventDto.prototype, "description", void 0);
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.IsString)(),
    (0, class_validator_2.MaxLength)(255),
    __metadata("design:type", String)
], ToolDelegatedEventDto.prototype, "location", void 0);
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.IsIn)(['single', 'series']),
    __metadata("design:type", String)
], ToolDelegatedEventDto.prototype, "edit_scope", void 0);
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.IsISO8601)(),
    __metadata("design:type", String)
], ToolDelegatedEventDto.prototype, "occurrence_start", void 0);
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.IsIn)(['keep', 'apply']),
    __metadata("design:type", String)
], ToolDelegatedEventDto.prototype, "exceptions_policy", void 0);
__decorate([
    (0, class_validator_2.IsDateString)(),
    __metadata("design:type", String)
], ToolDelegatedEventDto.prototype, "starts_at", void 0);
__decorate([
    (0, class_validator_2.IsDateString)(),
    __metadata("design:type", String)
], ToolDelegatedEventDto.prototype, "ends_at", void 0);
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.IsString)(),
    (0, class_validator_2.MaxLength)(64),
    __metadata("design:type", String)
], ToolDelegatedEventDto.prototype, "timezone", void 0);
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.IsString)(),
    (0, class_validator_2.MaxLength)(500),
    __metadata("design:type", String)
], ToolDelegatedEventDto.prototype, "recurrence_rule", void 0);
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.IsBoolean)(),
    __metadata("design:type", Boolean)
], ToolDelegatedEventDto.prototype, "confirmed", void 0);
__decorate([
    (0, class_validator_2.IsString)(),
    (0, class_validator_2.MinLength)(1),
    (0, class_validator_2.MaxLength)(128),
    __metadata("design:type", String)
], ToolDelegatedEventDto.prototype, "idempotency_key", void 0);
__decorate([
    (0, class_validator_2.IsString)(),
    (0, class_validator_2.MinLength)(32),
    (0, class_validator_2.MaxLength)(256),
    __metadata("design:type", String)
], ToolDelegatedEventDto.prototype, "confirmation_proof", void 0);
class ToolExecutionReceiptDto {
    scope;
    pending_id;
    arguments;
}
exports.ToolExecutionReceiptDto = ToolExecutionReceiptDto;
__decorate([
    (0, class_validator_2.IsIn)(['task.create', 'task.update', 'task.delete', 'reminder.create', 'reminder.update', 'reminder.delete',
        'deadline.configure', 'plan.update', 'planning.commit', 'event.create', 'event.update', 'event.delete']),
    __metadata("design:type", String)
], ToolExecutionReceiptDto.prototype, "scope", void 0);
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.IsUUID)(),
    __metadata("design:type", String)
], ToolExecutionReceiptDto.prototype, "pending_id", void 0);
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_1.IsObject)(),
    __metadata("design:type", Object)
], ToolExecutionReceiptDto.prototype, "arguments", void 0);
class ToolDelegatedDeleteDto {
    edit_scope;
    occurrence_start;
    title;
    starts_at;
    ends_at;
    timezone;
    expected_version;
    event_id;
    idempotency_key;
    confirmation_proof;
    confirmed;
}
exports.ToolDelegatedDeleteDto = ToolDelegatedDeleteDto;
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.IsIn)(['single', 'series']),
    __metadata("design:type", String)
], ToolDelegatedDeleteDto.prototype, "edit_scope", void 0);
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.IsISO8601)(),
    __metadata("design:type", String)
], ToolDelegatedDeleteDto.prototype, "occurrence_start", void 0);
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.IsString)(),
    (0, class_validator_2.MaxLength)(200),
    __metadata("design:type", String)
], ToolDelegatedDeleteDto.prototype, "title", void 0);
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.IsDateString)(),
    __metadata("design:type", String)
], ToolDelegatedDeleteDto.prototype, "starts_at", void 0);
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.IsDateString)(),
    __metadata("design:type", String)
], ToolDelegatedDeleteDto.prototype, "ends_at", void 0);
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.IsString)(),
    (0, class_validator_2.MaxLength)(64),
    __metadata("design:type", String)
], ToolDelegatedDeleteDto.prototype, "timezone", void 0);
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.Matches)(/^[a-f0-9]{64}$/),
    __metadata("design:type", String)
], ToolDelegatedDeleteDto.prototype, "expected_version", void 0);
__decorate([
    (0, class_validator_2.IsString)(),
    (0, class_validator_2.MinLength)(1),
    __metadata("design:type", String)
], ToolDelegatedDeleteDto.prototype, "event_id", void 0);
__decorate([
    (0, class_validator_2.IsString)(),
    (0, class_validator_2.MinLength)(1),
    (0, class_validator_2.MaxLength)(128),
    __metadata("design:type", String)
], ToolDelegatedDeleteDto.prototype, "idempotency_key", void 0);
__decorate([
    (0, class_validator_2.IsString)(),
    (0, class_validator_2.MinLength)(32),
    (0, class_validator_2.MaxLength)(256),
    __metadata("design:type", String)
], ToolDelegatedDeleteDto.prototype, "confirmation_proof", void 0);
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.IsBoolean)(),
    __metadata("design:type", Boolean)
], ToolDelegatedDeleteDto.prototype, "confirmed", void 0);
class ToolDelegatedEventQueryDto {
    session_id;
    device_id;
    from;
    to;
    event_id;
    scope;
}
exports.ToolDelegatedEventQueryDto = ToolDelegatedEventQueryDto;
__decorate([
    (0, class_validator_2.IsString)(),
    (0, class_validator_2.MinLength)(1),
    (0, class_validator_2.MaxLength)(128),
    __metadata("design:type", String)
], ToolDelegatedEventQueryDto.prototype, "session_id", void 0);
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.IsString)(),
    (0, class_validator_2.MinLength)(1),
    (0, class_validator_2.MaxLength)(128),
    __metadata("design:type", String)
], ToolDelegatedEventQueryDto.prototype, "device_id", void 0);
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.IsISO8601)(),
    __metadata("design:type", String)
], ToolDelegatedEventQueryDto.prototype, "from", void 0);
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.IsISO8601)(),
    __metadata("design:type", String)
], ToolDelegatedEventQueryDto.prototype, "to", void 0);
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.IsString)(),
    __metadata("design:type", String)
], ToolDelegatedEventQueryDto.prototype, "event_id", void 0);
__decorate([
    (0, class_validator_2.IsIn)(['event.query', 'event.check_conflict', 'event.create', 'event.update', 'event.delete']),
    __metadata("design:type", String)
], ToolDelegatedEventQueryDto.prototype, "scope", void 0);
class ToolDelegationQueryDto {
    session_id;
    device_id;
    from;
    to;
}
exports.ToolDelegationQueryDto = ToolDelegationQueryDto;
__decorate([
    (0, class_validator_2.IsString)(),
    (0, class_validator_2.MinLength)(1),
    (0, class_validator_2.MaxLength)(128),
    __metadata("design:type", String)
], ToolDelegationQueryDto.prototype, "session_id", void 0);
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.IsString)(),
    (0, class_validator_2.MinLength)(1),
    (0, class_validator_2.MaxLength)(128),
    __metadata("design:type", String)
], ToolDelegationQueryDto.prototype, "device_id", void 0);
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.IsISO8601)(),
    __metadata("design:type", String)
], ToolDelegationQueryDto.prototype, "from", void 0);
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.IsISO8601)(),
    __metadata("design:type", String)
], ToolDelegationQueryDto.prototype, "to", void 0);
class ToolAssistantQueryDto extends ToolDelegationQueryDto {
    mode;
    include_events;
    include_tasks;
}
exports.ToolAssistantQueryDto = ToolAssistantQueryDto;
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.IsIn)(['date', 'overdue', 'incomplete']),
    __metadata("design:type", String)
], ToolAssistantQueryDto.prototype, "mode", void 0);
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.IsBoolean)(),
    __metadata("design:type", Boolean)
], ToolAssistantQueryDto.prototype, "include_events", void 0);
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.IsBoolean)(),
    __metadata("design:type", Boolean)
], ToolAssistantQueryDto.prototype, "include_tasks", void 0);
class ToolTaskReadQueryDto {
    session_id;
    device_id;
}
exports.ToolTaskReadQueryDto = ToolTaskReadQueryDto;
__decorate([
    (0, class_validator_2.IsString)(),
    (0, class_validator_2.MinLength)(1),
    (0, class_validator_2.MaxLength)(128),
    __metadata("design:type", String)
], ToolTaskReadQueryDto.prototype, "session_id", void 0);
__decorate([
    (0, class_validator_2.IsString)(),
    (0, class_validator_2.MinLength)(1),
    (0, class_validator_2.MaxLength)(128),
    __metadata("design:type", String)
], ToolTaskReadQueryDto.prototype, "device_id", void 0);
class ToolReminderQueryDto extends ToolTaskReadQueryDto {
    event_id;
}
exports.ToolReminderQueryDto = ToolReminderQueryDto;
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.Matches)(/^[1-9]\d{0,18}$/),
    __metadata("design:type", String)
], ToolReminderQueryDto.prototype, "event_id", void 0);
class ToolReminderEventQueryDto extends ToolReminderQueryDto {
    occurrence_start;
    from;
    to;
}
exports.ToolReminderEventQueryDto = ToolReminderEventQueryDto;
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.IsISO8601)(),
    __metadata("design:type", String)
], ToolReminderEventQueryDto.prototype, "occurrence_start", void 0);
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.IsDateString)(),
    __metadata("design:type", String)
], ToolReminderEventQueryDto.prototype, "from", void 0);
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.IsDateString)(),
    __metadata("design:type", String)
], ToolReminderEventQueryDto.prototype, "to", void 0);
class ToolReminderPrepareDto {
    occurrence_start;
    event_id;
    expected_version;
    offset_minutes;
    immediate;
    both;
}
exports.ToolReminderPrepareDto = ToolReminderPrepareDto;
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.IsISO8601)(),
    __metadata("design:type", String)
], ToolReminderPrepareDto.prototype, "occurrence_start", void 0);
__decorate([
    (0, class_validator_2.Matches)(/^[1-9]\d{0,18}$/),
    __metadata("design:type", String)
], ToolReminderPrepareDto.prototype, "event_id", void 0);
__decorate([
    (0, class_validator_2.Matches)(/^[a-f0-9]{64}$/),
    __metadata("design:type", String)
], ToolReminderPrepareDto.prototype, "expected_version", void 0);
__decorate([
    (0, class_validator_2.IsInt)(),
    (0, class_validator_2.Min)(0),
    (0, class_validator_2.Max)(10080),
    __metadata("design:type", Number)
], ToolReminderPrepareDto.prototype, "offset_minutes", void 0);
__decorate([
    (0, class_validator_2.IsBoolean)(),
    __metadata("design:type", Boolean)
], ToolReminderPrepareDto.prototype, "immediate", void 0);
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.IsBoolean)(),
    __metadata("design:type", Boolean)
], ToolReminderPrepareDto.prototype, "both", void 0);
class ToolSeriesReminderPrepareDto {
    event_id;
    offset_minutes;
    both;
    from;
    to;
    occurrence_starts;
}
exports.ToolSeriesReminderPrepareDto = ToolSeriesReminderPrepareDto;
__decorate([
    (0, class_validator_2.Matches)(/^[1-9]\d{0,18}$/),
    __metadata("design:type", String)
], ToolSeriesReminderPrepareDto.prototype, "event_id", void 0);
__decorate([
    (0, class_validator_2.IsInt)(),
    (0, class_validator_2.Min)(0),
    (0, class_validator_2.Max)(10080),
    __metadata("design:type", Number)
], ToolSeriesReminderPrepareDto.prototype, "offset_minutes", void 0);
__decorate([
    (0, class_validator_2.IsBoolean)(),
    __metadata("design:type", Boolean)
], ToolSeriesReminderPrepareDto.prototype, "both", void 0);
__decorate([
    (0, class_validator_2.IsISO8601)(),
    __metadata("design:type", String)
], ToolSeriesReminderPrepareDto.prototype, "from", void 0);
__decorate([
    (0, class_validator_2.IsISO8601)(),
    __metadata("design:type", String)
], ToolSeriesReminderPrepareDto.prototype, "to", void 0);
__decorate([
    (0, class_validator_2.IsArray)(),
    (0, class_validator_2.ArrayMinSize)(1),
    (0, class_validator_2.ArrayMaxSize)(100),
    (0, class_validator_2.ArrayUnique)(),
    (0, class_validator_2.IsISO8601)({}, { each: true }),
    __metadata("design:type", Array)
], ToolSeriesReminderPrepareDto.prototype, "occurrence_starts", void 0);
class ToolReminderChangeDto {
    reminder_id;
    expected_revision;
    action;
    offset_minutes;
    remind_at;
    immediate;
}
exports.ToolReminderChangeDto = ToolReminderChangeDto;
__decorate([
    (0, class_validator_2.Matches)(/^[1-9]\d{0,18}$/),
    __metadata("design:type", String)
], ToolReminderChangeDto.prototype, "reminder_id", void 0);
__decorate([
    (0, class_validator_2.Matches)(/^[a-f0-9]{64}$/),
    __metadata("design:type", String)
], ToolReminderChangeDto.prototype, "expected_revision", void 0);
__decorate([
    (0, class_validator_2.IsIn)(['update', 'enable', 'disable', 'delete']),
    __metadata("design:type", String)
], ToolReminderChangeDto.prototype, "action", void 0);
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.IsInt)(),
    (0, class_validator_2.Min)(0),
    (0, class_validator_2.Max)(10080),
    __metadata("design:type", Number)
], ToolReminderChangeDto.prototype, "offset_minutes", void 0);
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.IsDateString)(),
    (0, class_validator_2.Matches)(/T.*(?:Z|[+-]\d{2}:\d{2})$/),
    __metadata("design:type", String)
], ToolReminderChangeDto.prototype, "remind_at", void 0);
__decorate([
    (0, class_validator_2.IsBoolean)(),
    __metadata("design:type", Boolean)
], ToolReminderChangeDto.prototype, "immediate", void 0);
class ToolReminderChangeCommitDto {
    pending_id;
    action;
}
exports.ToolReminderChangeCommitDto = ToolReminderChangeCommitDto;
__decorate([
    (0, class_validator_2.IsUUID)(),
    __metadata("design:type", String)
], ToolReminderChangeCommitDto.prototype, "pending_id", void 0);
__decorate([
    (0, class_validator_2.IsIn)(['update', 'enable', 'disable', 'delete']),
    __metadata("design:type", String)
], ToolReminderChangeCommitDto.prototype, "action", void 0);
class ToolReminderAttemptDto {
    grant;
}
exports.ToolReminderAttemptDto = ToolReminderAttemptDto;
__decorate([
    (0, class_validator_2.IsString)(),
    (0, class_validator_2.MaxLength)(2048),
    __metadata("design:type", String)
], ToolReminderAttemptDto.prototype, "grant", void 0);
class ToolTaskLookupQueryDto extends ToolTaskReadQueryDto {
    priority;
    task_id;
}
exports.ToolTaskLookupQueryDto = ToolTaskLookupQueryDto;
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.IsIn)(['LOW', 'MEDIUM', 'HIGH']),
    __metadata("design:type", String)
], ToolTaskLookupQueryDto.prototype, "priority", void 0);
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.IsString)(),
    (0, class_validator_2.Matches)(/^[1-9]\d{0,18}$/),
    __metadata("design:type", String)
], ToolTaskLookupQueryDto.prototype, "task_id", void 0);
class ToolTaskCreateDto {
    priority;
    title;
    due_at;
    description;
    parent_task_id;
}
exports.ToolTaskCreateDto = ToolTaskCreateDto;
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.IsIn)(['LOW', 'MEDIUM', 'HIGH']),
    __metadata("design:type", String)
], ToolTaskCreateDto.prototype, "priority", void 0);
__decorate([
    (0, class_validator_2.IsString)(),
    (0, class_validator_2.MinLength)(1),
    (0, class_validator_2.MaxLength)(500),
    __metadata("design:type", String)
], ToolTaskCreateDto.prototype, "title", void 0);
__decorate([
    (0, class_validator_2.IsISO8601)({ strict: true }),
    (0, class_validator_2.Matches)(/T.*(?:Z|[+-]\d{2}:\d{2})$/),
    __metadata("design:type", String)
], ToolTaskCreateDto.prototype, "due_at", void 0);
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.IsString)(),
    (0, class_validator_2.MaxLength)(4000),
    __metadata("design:type", String)
], ToolTaskCreateDto.prototype, "description", void 0);
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.IsString)(),
    (0, class_validator_2.Matches)(/^[1-9]\d{0,18}$/),
    __metadata("design:type", String)
], ToolTaskCreateDto.prototype, "parent_task_id", void 0);
class ToolTaskCommitDto {
    pending_id;
    action;
}
exports.ToolTaskCommitDto = ToolTaskCommitDto;
__decorate([
    (0, class_validator_2.Matches)(/^[0-9a-f-]{36}$/),
    __metadata("design:type", String)
], ToolTaskCommitDto.prototype, "pending_id", void 0);
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.IsIn)(['delete']),
    __metadata("design:type", String)
], ToolTaskCommitDto.prototype, "action", void 0);
class ToolTaskUpdateDto {
    priority;
    transition;
    action;
    task_id;
    expected_version;
    title;
    description;
    due_at;
}
exports.ToolTaskUpdateDto = ToolTaskUpdateDto;
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.IsIn)(['LOW', 'MEDIUM', 'HIGH']),
    __metadata("design:type", String)
], ToolTaskUpdateDto.prototype, "priority", void 0);
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.IsIn)(['complete', 'reopen', 'cancel']),
    __metadata("design:type", String)
], ToolTaskUpdateDto.prototype, "transition", void 0);
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.IsIn)(['delete']),
    __metadata("design:type", String)
], ToolTaskUpdateDto.prototype, "action", void 0);
__decorate([
    (0, class_validator_2.Matches)(/^[1-9]\d{0,18}$/),
    __metadata("design:type", String)
], ToolTaskUpdateDto.prototype, "task_id", void 0);
__decorate([
    (0, class_validator_2.Matches)(/^[0-9a-f]{64}$/),
    __metadata("design:type", String)
], ToolTaskUpdateDto.prototype, "expected_version", void 0);
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.IsString)(),
    (0, class_validator_2.MinLength)(1),
    (0, class_validator_2.MaxLength)(500),
    __metadata("design:type", String)
], ToolTaskUpdateDto.prototype, "title", void 0);
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.IsString)(),
    (0, class_validator_2.MaxLength)(4000),
    __metadata("design:type", String)
], ToolTaskUpdateDto.prototype, "description", void 0);
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.IsISO8601)({ strict: true }),
    (0, class_validator_2.Matches)(/T.*(?:Z|[+-]\d{2}:\d{2})$/),
    __metadata("design:type", String)
], ToolTaskUpdateDto.prototype, "due_at", void 0);
class ToolDeadlineQueryDto {
    task_id;
}
exports.ToolDeadlineQueryDto = ToolDeadlineQueryDto;
__decorate([
    (0, class_validator_2.Matches)(/^[1-9]\d{0,18}$/),
    __metadata("design:type", String)
], ToolDeadlineQueryDto.prototype, "task_id", void 0);
class ToolDeadlineConfigureDto extends ToolDeadlineQueryDto {
    expected_revision;
    timezone;
    enabled;
    minutes;
}
exports.ToolDeadlineConfigureDto = ToolDeadlineConfigureDto;
__decorate([
    (0, class_validator_2.Matches)(/^[a-f0-9]{64}$/),
    __metadata("design:type", String)
], ToolDeadlineConfigureDto.prototype, "expected_revision", void 0);
__decorate([
    (0, class_validator_2.IsTimeZone)(),
    __metadata("design:type", String)
], ToolDeadlineConfigureDto.prototype, "timezone", void 0);
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.IsBoolean)(),
    __metadata("design:type", Boolean)
], ToolDeadlineConfigureDto.prototype, "enabled", void 0);
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.IsArray)(),
    (0, class_validator_2.ArrayMinSize)(1),
    (0, class_validator_2.ArrayMaxSize)(8),
    (0, class_validator_2.ArrayUnique)(),
    (0, class_validator_2.IsInt)({ each: true }),
    (0, class_validator_2.Min)(1, { each: true }),
    (0, class_validator_2.Max)(525600, { each: true }),
    __metadata("design:type", Array)
], ToolDeadlineConfigureDto.prototype, "minutes", void 0);
class ToolDeadlineReceiptDto {
    reminder_id;
    delivery_id;
}
exports.ToolDeadlineReceiptDto = ToolDeadlineReceiptDto;
__decorate([
    (0, class_validator_2.Matches)(/^[1-9]\d{0,18}$/),
    __metadata("design:type", String)
], ToolDeadlineReceiptDto.prototype, "reminder_id", void 0);
__decorate([
    (0, class_validator_2.Matches)(/^[1-9]\d{0,18}$/),
    __metadata("design:type", String)
], ToolDeadlineReceiptDto.prototype, "delivery_id", void 0);
class ToolSavedPlanPrepareDto {
    cancel_scope;
    snapshot_only;
    source_version;
    slots;
    session_number;
    starts_at;
    ends_at;
    plan_id;
    reference;
    title;
    description;
    start_date;
    end_date;
}
exports.ToolSavedPlanPrepareDto = ToolSavedPlanPrepareDto;
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.IsIn)(['remaining', 'session']),
    __metadata("design:type", String)
], ToolSavedPlanPrepareDto.prototype, "cancel_scope", void 0);
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.IsBoolean)(),
    __metadata("design:type", Boolean)
], ToolSavedPlanPrepareDto.prototype, "snapshot_only", void 0);
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.Matches)(/^[a-f0-9]{64}$/),
    __metadata("design:type", String)
], ToolSavedPlanPrepareDto.prototype, "source_version", void 0);
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.IsArray)(),
    (0, class_validator_2.ArrayMinSize)(1),
    (0, class_validator_2.ArrayMaxSize)(365),
    (0, class_validator_1.ValidateNested)({ each: true }),
    (0, class_transformer_1.Type)(() => personal_assistant_dto_1.SavedPlanSlotDto),
    __metadata("design:type", Array)
], ToolSavedPlanPrepareDto.prototype, "slots", void 0);
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.IsInt)(),
    (0, class_validator_2.Min)(1),
    (0, class_validator_2.Max)(365),
    __metadata("design:type", Number)
], ToolSavedPlanPrepareDto.prototype, "session_number", void 0);
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.IsISO8601)(),
    __metadata("design:type", String)
], ToolSavedPlanPrepareDto.prototype, "starts_at", void 0);
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.IsISO8601)(),
    __metadata("design:type", String)
], ToolSavedPlanPrepareDto.prototype, "ends_at", void 0);
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.Matches)(/^[1-9]\d{0,18}$/),
    __metadata("design:type", String)
], ToolSavedPlanPrepareDto.prototype, "plan_id", void 0);
__decorate([
    (0, class_validator_2.IsString)(),
    (0, class_validator_2.MinLength)(1),
    (0, class_validator_2.MaxLength)(255),
    __metadata("design:type", String)
], ToolSavedPlanPrepareDto.prototype, "reference", void 0);
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.IsString)(),
    (0, class_validator_2.MinLength)(1),
    (0, class_validator_2.MaxLength)(255),
    __metadata("design:type", String)
], ToolSavedPlanPrepareDto.prototype, "title", void 0);
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.IsString)(),
    (0, class_validator_2.MaxLength)(4000),
    __metadata("design:type", String)
], ToolSavedPlanPrepareDto.prototype, "description", void 0);
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.Matches)(/^\d{4}-\d{2}-\d{2}$/),
    __metadata("design:type", String)
], ToolSavedPlanPrepareDto.prototype, "start_date", void 0);
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.Matches)(/^\d{4}-\d{2}-\d{2}$/),
    __metadata("design:type", String)
], ToolSavedPlanPrepareDto.prototype, "end_date", void 0);
class ToolSavedPlanCommitDto extends ToolTaskCommitDto {
    rejected;
    allow_conflict;
}
exports.ToolSavedPlanCommitDto = ToolSavedPlanCommitDto;
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.IsBoolean)(),
    __metadata("design:type", Boolean)
], ToolSavedPlanCommitDto.prototype, "rejected", void 0);
__decorate([
    (0, class_validator_2.IsOptional)(),
    (0, class_validator_2.IsBoolean)(),
    __metadata("design:type", Boolean)
], ToolSavedPlanCommitDto.prototype, "allow_conflict", void 0);
//# sourceMappingURL=tool-execution.dto.js.map