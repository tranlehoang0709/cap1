"use strict";
var __decorate = (this && this.__decorate) || function (decorators, target, key, desc) {
    var c = arguments.length, r = c < 3 ? target : desc === null ? desc = Object.getOwnPropertyDescriptor(target, key) : desc, d;
    if (typeof Reflect === "object" && typeof Reflect.decorate === "function") r = Reflect.decorate(decorators, target, key, desc);
    else for (var i = decorators.length - 1; i >= 0; i--) if (d = decorators[i]) r = (c < 3 ? d(r) : c > 3 ? d(target, key, r) : d(target, key)) || r;
    return c > 3 && r && Object.defineProperty(target, key, r), r;
};
Object.defineProperty(exports, "__esModule", { value: true });
exports.PersonalAssistantModule = void 0;
const common_1 = require("@nestjs/common");
const database_module_1 = require("../../database/database.module");
const personal_assistant_controller_1 = require("./personal-assistant.controller");
const personal_assistant_repository_1 = require("./personal-assistant.repository");
const personal_assistant_service_1 = require("./personal-assistant.service");
const reminder_scheduler_service_1 = require("./reminder-scheduler.service");
let PersonalAssistantModule = class PersonalAssistantModule {
};
exports.PersonalAssistantModule = PersonalAssistantModule;
exports.PersonalAssistantModule = PersonalAssistantModule = __decorate([
    (0, common_1.Module)({
        imports: [database_module_1.DatabaseModule],
        controllers: [personal_assistant_controller_1.PersonalAssistantController],
        providers: [personal_assistant_repository_1.PersonalAssistantRepository, personal_assistant_service_1.PersonalAssistantService, reminder_scheduler_service_1.ReminderSchedulerService],
        exports: [personal_assistant_service_1.PersonalAssistantService],
    })
], PersonalAssistantModule);
//# sourceMappingURL=personal-assistant.module.js.map