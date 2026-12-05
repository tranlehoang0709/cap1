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
var __param = (this && this.__param) || function (paramIndex, decorator) {
    return function (target, key) { decorator(target, key, paramIndex); }
};
Object.defineProperty(exports, "__esModule", { value: true });
exports.PersonalAssistantController = void 0;
const personal_assistant_dto_1 = require("./dto/personal-assistant.dto");
const common_1 = require("@nestjs/common");
const swagger_1 = require("@nestjs/swagger");
const current_user_decorator_1 = require("../../common/decorators/current-user.decorator");
const roles_decorator_1 = require("../../common/decorators/roles.decorator");
const personal_assistant_dto_2 = require("./dto/personal-assistant.dto");
const personal_assistant_service_1 = require("./personal-assistant.service");
let PersonalAssistantController = class PersonalAssistantController {
    pa;
    constructor(pa) {
        this.pa = pa;
    }
    listTasks(user, query) {
        return this.pa.listTasks(user.id, query);
    }
    listIncompleteTasks(user, query) {
        return this.pa.listIncompleteTasks(user.id, query);
    }
    taskReport(user, period, date, timezone = 'UTC') {
        return this.pa.taskReport(user.id, period, date, timezone);
    }
    taskDeadlines(user) {
        return this.pa.taskDeadlines(user.id);
    }
    resolveTask(user, dto) {
        return this.pa.resolveTaskReference(user.id, dto.reference);
    }
    getTask(user, id) {
        return this.pa.getTask(user.id, id);
    }
    createTask(user, dto) {
        return this.pa.createTask(user.id, dto);
    }
    updateTask(user, id, dto) {
        return this.pa.updateTask(user.id, id, dto);
    }
    updatePriority(user, id, dto) {
        return this.pa.updateTaskPriority(user.id, id, dto);
    }
    completeTask(user, id, dto) {
        return this.pa.completeTask(user.id, id, dto);
    }
    reopenTask(user, id, dto) {
        return this.pa.reopenTask(user.id, id, dto);
    }
    cancelTask(user, id, dto) {
        return this.pa.cancelTask(user.id, id, dto);
    }
    deleteTask(user, id) {
        return this.pa.deleteTask(user.id, id);
    }
    listPlans(user, query) {
        return this.pa.listPlans(user.id, query);
    }
    getPlan(user, id) {
        return this.pa.getPlan(user.id, id);
    }
    createPlan(user, dto) {
        return this.pa.createPlan(user.id, dto);
    }
    previewPlanUpdate(user, id, dto) {
        return this.pa.updatePlan(user.id, id, dto, true);
    }
    updatePlan(user, id, dto) {
        return this.pa.updatePlan(user.id, id, dto);
    }
    completePlanSession(user, id, sessionId, dto) {
        return this.pa.completePlanSession(user.id, id, sessionId, dto);
    }
    cancelPlan(user, id, body) {
        return this.pa.cancelSavedPlan(user.id, id, body.scope, body.session_number, body.expected_version);
    }
    listEvents(user, query) {
        return this.pa.listEvents(user.id, query);
    }
    getEvent(user, id) {
        return this.pa.getEvent(user.id, id);
    }
    createEvent(user, dto) {
        return this.pa.createEvent(user.id, dto);
    }
    updateEvent(user, id, dto) {
        return this.pa.updateEvent(user.id, id, dto);
    }
    deleteEvent(user, id, scope, original, version) { return this.pa.deleteEvent(user.id, id, scope, original, version); }
    listReminders(user, query) {
        return this.pa.listReminders(user.id, query);
    }
    claimWebReminderDeliveries(user) {
        return this.pa.claimWebReminderDeliveries(user.id);
    }
    markWebReminderDisplayed(user, id) {
        return this.pa.markWebReminderDisplayed(user.id, id);
    }
    acknowledgeWebReminderDelivery(user, id) {
        return this.pa.acknowledgeWebReminderDelivery(user.id, id);
    }
    getReminder(user, id) {
        return this.pa.getReminder(user.id, id);
    }
    createReminder(user, dto) {
        return this.pa.createReminder(user.id, dto);
    }
    updateReminder(user, id, dto) {
        return this.pa.updateReminder(user.id, id, dto);
    }
    acknowledgeReminder(user, id, dto) {
        return this.pa.acknowledgeReminder(user.id, id, dto);
    }
    deleteReminder(user, id) {
        return this.pa.deleteReminder(user.id, id);
    }
    listMemories(user, query) {
        return this.pa.listMemories(user.id, query);
    }
    getMemory(user, id) {
        return this.pa.getMemory(user.id, id);
    }
    createMemory(user, dto) {
        return this.pa.createMemory(user.id, dto);
    }
    updateMemory(user, id, dto) {
        return this.pa.updateMemory(user.id, id, dto);
    }
    deleteMemory(user, id) {
        return this.pa.deleteMemory(user.id, id);
    }
};
exports.PersonalAssistantController = PersonalAssistantController;
__decorate([
    (0, common_1.Get)('user/tasks'),
    (0, roles_decorator_1.Roles)('USER'),
    (0, swagger_1.ApiOperation)({ summary: 'List personal tasks with priority ordering and task progress summary (PA-10, PA-11, PA-12)' }),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Query)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, personal_assistant_dto_2.ListTasksQueryDto]),
    __metadata("design:returntype", void 0)
], PersonalAssistantController.prototype, "listTasks", null);
__decorate([
    (0, common_1.Get)('user/tasks/incomplete'),
    (0, roles_decorator_1.Roles)('USER'),
    (0, swagger_1.ApiOperation)({ summary: 'List unfinished personal tasks (PA-15)' }),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Query)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, personal_assistant_dto_2.ListTasksQueryDto]),
    __metadata("design:returntype", void 0)
], PersonalAssistantController.prototype, "listIncompleteTasks", null);
__decorate([
    (0, common_1.Get)('user/tasks/report'),
    (0, roles_decorator_1.Roles)('USER'),
    (0, swagger_1.ApiOperation)({ summary: 'Report personal task completion by day, week or month (PA-18)' }),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Query)('period')),
    __param(2, (0, common_1.Query)('date')),
    __param(3, (0, common_1.Query)('timezone')),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, String, String, Object]),
    __metadata("design:returntype", void 0)
], PersonalAssistantController.prototype, "taskReport", null);
__decorate([
    (0, common_1.Get)('user/tasks/deadlines'),
    (0, roles_decorator_1.Roles)('USER'),
    (0, swagger_1.ApiOperation)({ summary: 'List upcoming and overdue unfinished tasks (PA-22)' }),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object]),
    __metadata("design:returntype", void 0)
], PersonalAssistantController.prototype, "taskDeadlines", null);
__decorate([
    (0, common_1.Post)('user/tasks/resolve'),
    (0, roles_decorator_1.Roles)('USER'),
    (0, common_1.HttpCode)(common_1.HttpStatus.OK),
    (0, swagger_1.ApiOperation)({ summary: 'Resolve a personal task by ID or title reference, detecting ambiguity (PA-10)' }),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, personal_assistant_dto_2.ResolveTaskReferenceDto]),
    __metadata("design:returntype", void 0)
], PersonalAssistantController.prototype, "resolveTask", null);
__decorate([
    (0, common_1.Get)('user/tasks/:id'),
    (0, roles_decorator_1.Roles)('USER'),
    (0, swagger_1.ApiOperation)({ summary: 'Retrieve personal task details (PA-10)' }),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Param)('id')),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, String]),
    __metadata("design:returntype", void 0)
], PersonalAssistantController.prototype, "getTask", null);
__decorate([
    (0, common_1.Post)('user/tasks'),
    (0, roles_decorator_1.Roles)('USER'),
    (0, swagger_1.ApiOperation)({ summary: 'Create a new personal task (PA-10)' }),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, personal_assistant_dto_2.CreateTaskDto]),
    __metadata("design:returntype", void 0)
], PersonalAssistantController.prototype, "createTask", null);
__decorate([
    (0, common_1.Patch)('user/tasks/:id'),
    (0, roles_decorator_1.Roles)('USER'),
    (0, swagger_1.ApiOperation)({ summary: 'Edit an existing personal task (PA-10)' }),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Param)('id')),
    __param(2, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, String, personal_assistant_dto_2.UpdateTaskDto]),
    __metadata("design:returntype", void 0)
], PersonalAssistantController.prototype, "updateTask", null);
__decorate([
    (0, common_1.Patch)('user/tasks/:id/priority'),
    (0, roles_decorator_1.Roles)('USER'),
    (0, swagger_1.ApiOperation)({ summary: 'Update task priority while preserving other task fields (PA-11)' }),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Param)('id')),
    __param(2, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, String, personal_assistant_dto_2.UpdateTaskPriorityDto]),
    __metadata("design:returntype", void 0)
], PersonalAssistantController.prototype, "updatePriority", null);
__decorate([
    (0, common_1.Post)('user/tasks/:id/complete'),
    (0, roles_decorator_1.Roles)('USER'),
    (0, common_1.HttpCode)(common_1.HttpStatus.OK),
    (0, swagger_1.ApiOperation)({ summary: 'Mark personal task completed idempotently (PA-10, PA-12)' }),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Param)('id')),
    __param(2, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, String, personal_assistant_dto_2.CompleteActionDto]),
    __metadata("design:returntype", void 0)
], PersonalAssistantController.prototype, "completeTask", null);
__decorate([
    (0, common_1.Post)('user/tasks/:id/reopen'),
    (0, roles_decorator_1.Roles)('USER'),
    (0, common_1.HttpCode)(common_1.HttpStatus.OK),
    (0, swagger_1.ApiOperation)({ summary: 'Reopen a completed personal task back to pending or in_progress (PA-10)' }),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Param)('id')),
    __param(2, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, String, personal_assistant_dto_2.ReopenTaskDto]),
    __metadata("design:returntype", void 0)
], PersonalAssistantController.prototype, "reopenTask", null);
__decorate([
    (0, common_1.Post)('user/tasks/:id/cancel'),
    (0, roles_decorator_1.Roles)('USER'),
    (0, common_1.HttpCode)(common_1.HttpStatus.OK),
    (0, swagger_1.ApiOperation)({ summary: 'Cancel personal task (PA-10)' }),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Param)('id')),
    __param(2, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, String, personal_assistant_dto_2.CancelTaskDto]),
    __metadata("design:returntype", void 0)
], PersonalAssistantController.prototype, "cancelTask", null);
__decorate([
    (0, common_1.Delete)('user/tasks/:id'),
    (0, roles_decorator_1.Roles)('USER'),
    (0, common_1.HttpCode)(common_1.HttpStatus.OK),
    (0, swagger_1.ApiOperation)({ summary: 'Delete personal task (PA-10)' }),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Param)('id')),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, String]),
    __metadata("design:returntype", void 0)
], PersonalAssistantController.prototype, "deleteTask", null);
__decorate([
    (0, common_1.Get)('user/plans'),
    (0, roles_decorator_1.Roles)('USER'),
    (0, swagger_1.ApiOperation)({ summary: 'List personal multi-session plans and authoritative progress (PA-12)' }),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Query)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, personal_assistant_dto_2.ListPlansQueryDto]),
    __metadata("design:returntype", void 0)
], PersonalAssistantController.prototype, "listPlans", null);
__decorate([
    (0, common_1.Get)('user/plans/:id'),
    (0, roles_decorator_1.Roles)('USER'),
    (0, swagger_1.ApiOperation)({ summary: 'Retrieve personal plan details and session progress (PA-12)' }),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Param)('id')),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, String]),
    __metadata("design:returntype", void 0)
], PersonalAssistantController.prototype, "getPlan", null);
__decorate([
    (0, common_1.Post)('user/plans'),
    (0, roles_decorator_1.Roles)('USER'),
    (0, swagger_1.ApiOperation)({ summary: 'Create a multi-session personal plan (PA-12)' }),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, personal_assistant_dto_2.CreatePlanDto]),
    __metadata("design:returntype", void 0)
], PersonalAssistantController.prototype, "createPlan", null);
__decorate([
    (0, common_1.Post)('user/plans/:id/update-preview'),
    (0, roles_decorator_1.Roles)('USER'),
    (0, common_1.HttpCode)(common_1.HttpStatus.OK),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Param)('id')),
    __param(2, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, String, personal_assistant_dto_2.UpdatePlanDto]),
    __metadata("design:returntype", void 0)
], PersonalAssistantController.prototype, "previewPlanUpdate", null);
__decorate([
    (0, common_1.Patch)('user/plans/:id'),
    (0, roles_decorator_1.Roles)('USER'),
    (0, swagger_1.ApiOperation)({ summary: 'Update an existing multi-session personal plan (PA-06, PA-12)' }),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Param)('id')),
    __param(2, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, String, personal_assistant_dto_2.UpdatePlanDto]),
    __metadata("design:returntype", void 0)
], PersonalAssistantController.prototype, "updatePlan", null);
__decorate([
    (0, common_1.Post)('user/plans/:id/sessions/:sessionId/complete'),
    (0, roles_decorator_1.Roles)('USER'),
    (0, common_1.HttpCode)(common_1.HttpStatus.OK),
    (0, swagger_1.ApiOperation)({ summary: 'Complete a session in a personal plan idempotently (PA-12)' }),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Param)('id')),
    __param(2, (0, common_1.Param)('sessionId')),
    __param(3, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, String, String, personal_assistant_dto_2.CompleteActionDto]),
    __metadata("design:returntype", void 0)
], PersonalAssistantController.prototype, "completePlanSession", null);
__decorate([
    (0, common_1.Post)('user/plans/:id/cancel'),
    (0, common_1.HttpCode)(common_1.HttpStatus.OK),
    (0, roles_decorator_1.Roles)('USER'),
    (0, common_1.HttpCode)(common_1.HttpStatus.OK),
    (0, swagger_1.ApiOperation)({ summary: 'Delete an owned personal plan and its session tasks' }),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Param)('id')),
    __param(2, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, String, personal_assistant_dto_1.SavedPlanCancellationDto]),
    __metadata("design:returntype", void 0)
], PersonalAssistantController.prototype, "cancelPlan", null);
__decorate([
    (0, common_1.Get)('user/events'),
    (0, roles_decorator_1.Roles)('USER'),
    (0, swagger_1.ApiOperation)({ summary: 'List personal schedule events with conflict detection' }),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Query)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, personal_assistant_dto_2.ListEventsQueryDto]),
    __metadata("design:returntype", void 0)
], PersonalAssistantController.prototype, "listEvents", null);
__decorate([
    (0, common_1.Get)('user/events/:id'),
    (0, roles_decorator_1.Roles)('USER'),
    (0, swagger_1.ApiOperation)({ summary: 'Retrieve personal schedule event details' }),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Param)('id')),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, String]),
    __metadata("design:returntype", void 0)
], PersonalAssistantController.prototype, "getEvent", null);
__decorate([
    (0, common_1.Post)('user/events'),
    (0, roles_decorator_1.Roles)('USER'),
    (0, swagger_1.ApiOperation)({ summary: 'Create a new personal schedule event' }),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, personal_assistant_dto_2.CreateEventDto]),
    __metadata("design:returntype", void 0)
], PersonalAssistantController.prototype, "createEvent", null);
__decorate([
    (0, common_1.Patch)('user/events/:id'),
    (0, roles_decorator_1.Roles)('USER'),
    (0, swagger_1.ApiOperation)({ summary: 'Update an existing personal schedule event' }),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Param)('id')),
    __param(2, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, String, personal_assistant_dto_2.UpdateEventDto]),
    __metadata("design:returntype", void 0)
], PersonalAssistantController.prototype, "updateEvent", null);
__decorate([
    (0, common_1.Delete)('user/events/:id'),
    (0, roles_decorator_1.Roles)('USER'),
    (0, common_1.HttpCode)(common_1.HttpStatus.OK),
    (0, swagger_1.ApiOperation)({ summary: 'Delete a personal schedule event' }),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Param)('id')),
    __param(2, (0, common_1.Query)('scope')),
    __param(3, (0, common_1.Query)('original_start_at')),
    __param(4, (0, common_1.Query)('expected_version')),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, String, String, String, String]),
    __metadata("design:returntype", void 0)
], PersonalAssistantController.prototype, "deleteEvent", null);
__decorate([
    (0, common_1.Get)('user/reminders'),
    (0, roles_decorator_1.Roles)('USER'),
    (0, swagger_1.ApiOperation)({ summary: 'List personal reminders and delivery tracking' }),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Query)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, personal_assistant_dto_2.ListRemindersQueryDto]),
    __metadata("design:returntype", void 0)
], PersonalAssistantController.prototype, "listReminders", null);
__decorate([
    (0, common_1.Post)('user/reminders/web-deliveries/claim'),
    (0, roles_decorator_1.Roles)('USER'),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object]),
    __metadata("design:returntype", void 0)
], PersonalAssistantController.prototype, "claimWebReminderDeliveries", null);
__decorate([
    (0, common_1.Post)('user/reminders/web-deliveries/:id/displayed'),
    (0, roles_decorator_1.Roles)('USER'),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Param)('id')),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, String]),
    __metadata("design:returntype", void 0)
], PersonalAssistantController.prototype, "markWebReminderDisplayed", null);
__decorate([
    (0, common_1.Post)('user/reminders/web-deliveries/:id/acknowledge'),
    (0, roles_decorator_1.Roles)('USER'),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Param)('id')),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, String]),
    __metadata("design:returntype", void 0)
], PersonalAssistantController.prototype, "acknowledgeWebReminderDelivery", null);
__decorate([
    (0, common_1.Get)('user/reminders/:id'),
    (0, roles_decorator_1.Roles)('USER'),
    (0, swagger_1.ApiOperation)({ summary: 'Retrieve personal reminder details and deliveries' }),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Param)('id')),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, String]),
    __metadata("design:returntype", void 0)
], PersonalAssistantController.prototype, "getReminder", null);
__decorate([
    (0, common_1.Post)('user/reminders'),
    (0, roles_decorator_1.Roles)('USER'),
    (0, swagger_1.ApiOperation)({ summary: 'Create a personal reminder' }),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, personal_assistant_dto_2.CreateReminderDto]),
    __metadata("design:returntype", void 0)
], PersonalAssistantController.prototype, "createReminder", null);
__decorate([
    (0, common_1.Patch)('user/reminders/:id'),
    (0, roles_decorator_1.Roles)('USER'),
    (0, swagger_1.ApiOperation)({ summary: 'Update a personal reminder' }),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Param)('id')),
    __param(2, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, String, personal_assistant_dto_2.UpdateReminderDto]),
    __metadata("design:returntype", void 0)
], PersonalAssistantController.prototype, "updateReminder", null);
__decorate([
    (0, common_1.Post)('user/reminders/:id/acknowledge'),
    (0, roles_decorator_1.Roles)('USER'),
    (0, common_1.HttpCode)(common_1.HttpStatus.OK),
    (0, swagger_1.ApiOperation)({ summary: 'Acknowledge a personal reminder and record delivery acknowledgment' }),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Param)('id')),
    __param(2, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, String, personal_assistant_dto_2.AcknowledgeReminderDto]),
    __metadata("design:returntype", void 0)
], PersonalAssistantController.prototype, "acknowledgeReminder", null);
__decorate([
    (0, common_1.Delete)('user/reminders/:id'),
    (0, roles_decorator_1.Roles)('USER'),
    (0, common_1.HttpCode)(common_1.HttpStatus.OK),
    (0, swagger_1.ApiOperation)({ summary: 'Cancel a personal reminder while preserving delivery history' }),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Param)('id')),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, String]),
    __metadata("design:returntype", void 0)
], PersonalAssistantController.prototype, "deleteReminder", null);
__decorate([
    (0, common_1.Get)('user/memories'),
    (0, roles_decorator_1.Roles)('USER'),
    (0, swagger_1.ApiOperation)({ summary: 'List personal memories for the authenticated user' }),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Query)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, personal_assistant_dto_2.ListMemoriesQueryDto]),
    __metadata("design:returntype", void 0)
], PersonalAssistantController.prototype, "listMemories", null);
__decorate([
    (0, common_1.Get)('user/memories/:id'),
    (0, roles_decorator_1.Roles)('USER'),
    (0, swagger_1.ApiOperation)({ summary: 'Retrieve personal memory details' }),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Param)('id')),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, String]),
    __metadata("design:returntype", void 0)
], PersonalAssistantController.prototype, "getMemory", null);
__decorate([
    (0, common_1.Post)('user/memories'),
    (0, roles_decorator_1.Roles)('USER'),
    (0, swagger_1.ApiOperation)({ summary: 'Create or upsert a personal memory by memory_key' }),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, personal_assistant_dto_2.CreateMemoryDto]),
    __metadata("design:returntype", void 0)
], PersonalAssistantController.prototype, "createMemory", null);
__decorate([
    (0, common_1.Patch)('user/memories/:id'),
    (0, roles_decorator_1.Roles)('USER'),
    (0, swagger_1.ApiOperation)({ summary: 'Update an existing personal memory' }),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Param)('id')),
    __param(2, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, String, personal_assistant_dto_2.UpdateMemoryDto]),
    __metadata("design:returntype", void 0)
], PersonalAssistantController.prototype, "updateMemory", null);
__decorate([
    (0, common_1.Delete)('user/memories/:id'),
    (0, roles_decorator_1.Roles)('USER'),
    (0, common_1.HttpCode)(common_1.HttpStatus.OK),
    (0, swagger_1.ApiOperation)({ summary: 'Delete a personal memory' }),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Param)('id')),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, String]),
    __metadata("design:returntype", void 0)
], PersonalAssistantController.prototype, "deleteMemory", null);
exports.PersonalAssistantController = PersonalAssistantController = __decorate([
    (0, swagger_1.ApiTags)('personal-assistant'),
    (0, swagger_1.ApiBearerAuth)(),
    (0, common_1.Controller)(),
    __metadata("design:paramtypes", [personal_assistant_service_1.PersonalAssistantService])
], PersonalAssistantController);
//# sourceMappingURL=personal-assistant.controller.js.map