"use strict";
var __decorate = (this && this.__decorate) || function (decorators, target, key, desc) {
    var c = arguments.length, r = c < 3 ? target : desc === null ? desc = Object.getOwnPropertyDescriptor(target, key) : desc, d;
    if (typeof Reflect === "object" && typeof Reflect.decorate === "function") r = Reflect.decorate(decorators, target, key, desc);
    else for (var i = decorators.length - 1; i >= 0; i--) if (d = decorators[i]) r = (c < 3 ? d(r) : c > 3 ? d(target, key, r) : d(target, key)) || r;
    return c > 3 && r && Object.defineProperty(target, key, r), r;
};
Object.defineProperty(exports, "__esModule", { value: true });
exports.CalendarModule = void 0;
const common_1 = require("@nestjs/common");
const database_module_1 = require("../../database/database.module");
const calendar_controller_1 = require("./calendar.controller");
const calendar_repository_1 = require("./calendar.repository");
const calendar_service_1 = require("./calendar.service");
const tool_execution_controller_1 = require("./tool-execution.controller");
const confirmation_service_1 = require("./confirmation.service");
const auth_module_1 = require("../auth/auth.module");
const users_module_1 = require("../users/users.module");
const devices_module_1 = require("../devices/devices.module");
const personal_assistant_module_1 = require("../personal-assistant/personal-assistant.module");
let CalendarModule = class CalendarModule {
};
exports.CalendarModule = CalendarModule;
exports.CalendarModule = CalendarModule = __decorate([
    (0, common_1.Module)({ imports: [database_module_1.DatabaseModule, auth_module_1.AuthModule, users_module_1.UsersModule, devices_module_1.DevicesModule, personal_assistant_module_1.PersonalAssistantModule], controllers: [calendar_controller_1.CalendarController, calendar_controller_1.ReminderController, calendar_controller_1.InternalReminderController, tool_execution_controller_1.ToolExecutionController], providers: [calendar_repository_1.CalendarRepository, calendar_service_1.CalendarService, calendar_service_1.ReminderService, confirmation_service_1.CalendarConfirmationService] })
], CalendarModule);
//# sourceMappingURL=calendar.module.js.map