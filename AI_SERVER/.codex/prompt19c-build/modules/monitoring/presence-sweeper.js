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
var PresenceSweeper_1;
Object.defineProperty(exports, "__esModule", { value: true });
exports.PresenceSweeper = void 0;
const common_1 = require("@nestjs/common");
const config_1 = require("@nestjs/config");
const monitoring_repository_1 = require("./monitoring.repository");
let PresenceSweeper = PresenceSweeper_1 = class PresenceSweeper {
    monitoring;
    config;
    timer;
    running = null;
    logger = new common_1.Logger(PresenceSweeper_1.name);
    constructor(monitoring, config) {
        this.monitoring = monitoring;
        this.config = config;
    }
    onApplicationBootstrap() {
        if (this.config.get('HEARTBEAT_SWEEPER_ENABLED') === 'false')
            return;
        const interval = 120 * 1000;
        this.timer = setInterval(() => {
            if (!this.running)
                this.running = this.monitoring.sweepStaleDevices()
                    .catch(() => { this.logger.error('Presence sweep failed; will retry next interval'); }).finally(() => { this.running = null; });
        }, interval);
        this.timer.unref();
    }
    async onApplicationShutdown() { if (this.timer)
        clearInterval(this.timer); if (this.running)
        await this.running; }
};
exports.PresenceSweeper = PresenceSweeper;
exports.PresenceSweeper = PresenceSweeper = PresenceSweeper_1 = __decorate([
    (0, common_1.Injectable)(),
    __metadata("design:paramtypes", [monitoring_repository_1.MonitoringRepository, config_1.ConfigService])
], PresenceSweeper);
//# sourceMappingURL=presence-sweeper.js.map