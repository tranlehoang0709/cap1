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
var UsageReportSweeper_1;
Object.defineProperty(exports, "__esModule", { value: true });
exports.UsageReportSweeper = void 0;
const common_1 = require("@nestjs/common");
const config_1 = require("@nestjs/config");
const quotas_service_1 = require("./quotas.service");
let UsageReportSweeper = UsageReportSweeper_1 = class UsageReportSweeper {
    quotas;
    config;
    timer;
    running = null;
    logger = new common_1.Logger(UsageReportSweeper_1.name);
    constructor(quotas, config) {
        this.quotas = quotas;
        this.config = config;
    }
    onApplicationBootstrap() {
        if (this.config.get('AI_USAGE_REPORT_SWEEPER_ENABLED') !== 'true')
            return;
        const interval = this.quotas.reportTimeoutSeconds() * 1000;
        this.timer = setInterval(() => {
            if (!this.running)
                this.running = this.quotas.markMissingReports().catch(() => this.logger.error('Usage report sweep failed; retained reservations will be retried'))
                    .finally(() => { this.running = null; });
        }, interval);
        this.timer.unref();
    }
    async onApplicationShutdown() { if (this.timer)
        clearInterval(this.timer); if (this.running)
        await this.running; }
};
exports.UsageReportSweeper = UsageReportSweeper;
exports.UsageReportSweeper = UsageReportSweeper = UsageReportSweeper_1 = __decorate([
    (0, common_1.Injectable)(),
    __metadata("design:paramtypes", [quotas_service_1.QuotasService, config_1.ConfigService])
], UsageReportSweeper);
//# sourceMappingURL=usage-report-sweeper.js.map