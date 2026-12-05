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
exports.InternalReminderController = exports.ReminderController = exports.CalendarController = void 0;
const common_1 = require("@nestjs/common");
const swagger_1 = require("@nestjs/swagger");
const current_user_decorator_1 = require("../../common/decorators/current-user.decorator");
const roles_decorator_1 = require("../../common/decorators/roles.decorator");
const calendar_dto_1 = require("./calendar.dto");
const calendar_service_1 = require("./calendar.service");
let CalendarController = class CalendarController {
    calendar;
    constructor(calendar) {
        this.calendar = calendar;
    }
    list(user, q) { return this.calendar.listEvents(user, q.from, q.to); }
    create(user, dto) { return this.calendar.createEvent(user, dto, dto.confirm_conflict === true); }
    get(user, id) { return this.calendar.getEvent(user, id); }
    update(user, id, dto) { return this.calendar.updateEvent(user, id, dto, dto.confirm_conflict === true); }
    remove(user, id, scope, original, version) {
        return this.calendar.deleteEvent(user, id, scope, original, version);
    }
};
exports.CalendarController = CalendarController;
__decorate([
    (0, common_1.Get)('events'),
    (0, swagger_1.ApiOperation)({ summary: 'List calendar events owned by the current User' }),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Query)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, calendar_dto_1.CalendarEventQueryDto]),
    __metadata("design:returntype", void 0)
], CalendarController.prototype, "list", null);
__decorate([
    (0, common_1.Post)('events'),
    (0, swagger_1.ApiOperation)({ summary: 'Create a personal calendar event; set confirm_conflict=true to accept overlap' }),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, calendar_dto_1.CreateCalendarEventDto]),
    __metadata("design:returntype", void 0)
], CalendarController.prototype, "create", null);
__decorate([
    (0, common_1.Get)('events/:id'),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Param)('id')),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, String]),
    __metadata("design:returntype", void 0)
], CalendarController.prototype, "get", null);
__decorate([
    (0, common_1.Patch)('events/:id'),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Param)('id')),
    __param(2, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, String, calendar_dto_1.UpdateCalendarEventDto]),
    __metadata("design:returntype", void 0)
], CalendarController.prototype, "update", null);
__decorate([
    (0, common_1.Delete)('events/:id'),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Param)('id')),
    __param(2, (0, common_1.Query)('scope')),
    __param(3, (0, common_1.Query)('original_start_at')),
    __param(4, (0, common_1.Query)('expected_version')),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, String, String, String, String]),
    __metadata("design:returntype", void 0)
], CalendarController.prototype, "remove", null);
exports.CalendarController = CalendarController = __decorate([
    (0, swagger_1.ApiTags)('calendar'),
    (0, swagger_1.ApiBearerAuth)(),
    (0, common_1.Controller)('user/calendar'),
    __metadata("design:paramtypes", [calendar_service_1.CalendarService])
], CalendarController);
let ReminderController = class ReminderController {
    reminders;
    constructor(reminders) {
        this.reminders = reminders;
    }
    list(user, q) { return this.reminders.list(user, q.status); }
    create(user, dto) { return this.reminders.create(user, dto); }
    confirmReceipt(user, id, deliveryId) {
        return this.reminders.confirmReceipt(user, id, deliveryId);
    }
};
exports.ReminderController = ReminderController;
__decorate([
    (0, common_1.Get)(),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Query)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, calendar_dto_1.ReminderQueryDto]),
    __metadata("design:returntype", void 0)
], ReminderController.prototype, "list", null);
__decorate([
    (0, common_1.Post)(),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, calendar_dto_1.CreateReminderDto]),
    __metadata("design:returntype", void 0)
], ReminderController.prototype, "create", null);
__decorate([
    (0, common_1.Post)(':id/deliveries/:deliveryId/acknowledge'),
    (0, common_1.HttpCode)(200),
    (0, roles_decorator_1.Roles)('USER'),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Param)('id')),
    __param(2, (0, common_1.Param)('deliveryId')),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, String, String]),
    __metadata("design:returntype", void 0)
], ReminderController.prototype, "confirmReceipt", null);
exports.ReminderController = ReminderController = __decorate([
    (0, swagger_1.ApiTags)('reminders'),
    (0, swagger_1.ApiBearerAuth)(),
    (0, common_1.Controller)('user/calendar/reminders'),
    __metadata("design:paramtypes", [calendar_service_1.ReminderService])
], ReminderController);
let InternalReminderController = class InternalReminderController {
    reminders;
    constructor(reminders) {
        this.reminders = reminders;
    }
    due(q) { return this.reminders.due(q.limit); }
    ack(id, dto) { return this.reminders.ack(id, dto.result, dto.failure_code); }
};
exports.InternalReminderController = InternalReminderController;
__decorate([
    (0, common_1.Get)('due'),
    __param(0, (0, common_1.Query)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [calendar_dto_1.DueReminderQueryDto]),
    __metadata("design:returntype", void 0)
], InternalReminderController.prototype, "due", null);
__decorate([
    (0, common_1.Post)(':id/ack'),
    __param(0, (0, common_1.Param)('id')),
    __param(1, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [String, calendar_dto_1.ReminderAckDto]),
    __metadata("design:returntype", void 0)
], InternalReminderController.prototype, "ack", null);
exports.InternalReminderController = InternalReminderController = __decorate([
    (0, swagger_1.ApiTags)('internal-reminders'),
    (0, swagger_1.ApiBearerAuth)(),
    (0, common_1.Controller)('internal/reminders'),
    (0, roles_decorator_1.Roles)('ADMIN'),
    __metadata("design:paramtypes", [calendar_service_1.ReminderService])
], InternalReminderController);
//# sourceMappingURL=calendar.controller.js.map