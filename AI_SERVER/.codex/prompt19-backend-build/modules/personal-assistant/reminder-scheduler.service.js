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
var ReminderSchedulerService_1;
Object.defineProperty(exports, "__esModule", { value: true });
exports.ReminderSchedulerService = void 0;
const common_1 = require("@nestjs/common");
const personal_assistant_repository_1 = require("./personal-assistant.repository");
let ReminderSchedulerService = ReminderSchedulerService_1 = class ReminderSchedulerService {
    repo;
    logger = new common_1.Logger(ReminderSchedulerService_1.name);
    timer = null;
    running = false;
    constructor(repo) {
        this.repo = repo;
    }
    onModuleInit() {
        if (process.env.NODE_ENV === 'test' || process.env.REMINDER_SCHEDULER_DISABLED === 'true') {
            return;
        }
        this.timer = setInterval(() => {
            void this.tick();
        }, 30_000);
        this.timer.unref();
        const initial = setTimeout(() => {
            void this.tick();
        }, 2_000);
        initial.unref();
    }
    onModuleDestroy() {
        if (this.timer) {
            clearInterval(this.timer);
            this.timer = null;
        }
    }
    async tick(limit = 50) {
        if (this.running) {
            return { processed: 0, delivered: 0, retried: 0 };
        }
        this.running = true;
        try {
            return await this.repo.processDueWebReminders(limit);
        }
        catch (error) {
            this.logger.warn(`Reminder scheduler tick failed: ${error instanceof Error ? error.message : String(error)}`);
            return { processed: 0, delivered: 0, retried: 0 };
        }
        finally {
            this.running = false;
        }
    }
};
exports.ReminderSchedulerService = ReminderSchedulerService;
exports.ReminderSchedulerService = ReminderSchedulerService = ReminderSchedulerService_1 = __decorate([
    (0, common_1.Injectable)(),
    __metadata("design:paramtypes", [personal_assistant_repository_1.PersonalAssistantRepository])
], ReminderSchedulerService);
//# sourceMappingURL=reminder-scheduler.service.js.map