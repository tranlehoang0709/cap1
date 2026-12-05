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
exports.MonitoringController = void 0;
const common_1 = require("@nestjs/common");
const swagger_1 = require("@nestjs/swagger");
const class_validator_1 = require("class-validator");
const roles_decorator_1 = require("../../common/decorators/roles.decorator");
const monitoring_service_1 = require("./monitoring.service");
class HeartbeatDto {
    instance_code;
    status;
    started_at;
}
__decorate([
    (0, class_validator_1.IsString)(),
    __metadata("design:type", String)
], HeartbeatDto.prototype, "instance_code", void 0);
__decorate([
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsIn)(['online', 'offline', 'degraded', 'starting', 'stopped']),
    __metadata("design:type", String)
], HeartbeatDto.prototype, "status", void 0);
__decorate([
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsString)(),
    __metadata("design:type", String)
], HeartbeatDto.prototype, "started_at", void 0);
class MetricsDto {
    cpu_percent;
    memory_percent;
    gpu_percent;
    gpu_memory_percent;
    active_sessions;
    recorded_at;
}
__decorate([
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsNumber)(),
    __metadata("design:type", Number)
], MetricsDto.prototype, "cpu_percent", void 0);
__decorate([
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsNumber)(),
    __metadata("design:type", Number)
], MetricsDto.prototype, "memory_percent", void 0);
__decorate([
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsNumber)(),
    __metadata("design:type", Number)
], MetricsDto.prototype, "gpu_percent", void 0);
__decorate([
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsNumber)(),
    __metadata("design:type", Number)
], MetricsDto.prototype, "gpu_memory_percent", void 0);
__decorate([
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsInt)(),
    (0, class_validator_1.Min)(0),
    __metadata("design:type", Number)
], MetricsDto.prototype, "active_sessions", void 0);
__decorate([
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsString)(),
    __metadata("design:type", String)
], MetricsDto.prototype, "recorded_at", void 0);
let MonitoringController = class MonitoringController {
    service;
    constructor(service) {
        this.service = service;
    }
    dashboard() { return this.service.dashboard(); }
    instances() { return this.service.instances(); }
    instanceMetrics(id, limit) {
        if (!/^[1-9][0-9]{0,18}$/.test(id))
            throw new common_1.BadRequestException('Invalid instance ID');
        const parsedLimit = limit === undefined ? 20 : Number(limit);
        if (!Number.isInteger(parsedLimit) || parsedLimit < 1 || parsedLimit > 100)
            throw new common_1.BadRequestException('Invalid limit');
        return this.service.instanceMetrics(id, parsedLimit);
    }
    heartbeat(dto) { return this.service.heartbeat(dto); }
    metrics(id, dto) { return this.service.metrics(id, dto); }
};
exports.MonitoringController = MonitoringController;
__decorate([
    (0, common_1.Get)('dashboard'),
    (0, roles_decorator_1.Roles)('ADMIN'),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", []),
    __metadata("design:returntype", void 0)
], MonitoringController.prototype, "dashboard", null);
__decorate([
    (0, common_1.Get)('monitoring/instances'),
    (0, roles_decorator_1.Roles)('ADMIN'),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", []),
    __metadata("design:returntype", void 0)
], MonitoringController.prototype, "instances", null);
__decorate([
    (0, common_1.Get)('monitoring/instances/:id/metrics'),
    (0, roles_decorator_1.Roles)('ADMIN'),
    __param(0, (0, common_1.Param)('id')),
    __param(1, (0, common_1.Query)('limit')),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [String, String]),
    __metadata("design:returntype", void 0)
], MonitoringController.prototype, "instanceMetrics", null);
__decorate([
    (0, common_1.Post)('monitoring/instances/heartbeat'),
    (0, roles_decorator_1.Roles)('ADMIN'),
    __param(0, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [HeartbeatDto]),
    __metadata("design:returntype", void 0)
], MonitoringController.prototype, "heartbeat", null);
__decorate([
    (0, common_1.Post)('monitoring/instances/:id/metrics'),
    (0, roles_decorator_1.Roles)('ADMIN'),
    __param(0, (0, common_1.Param)('id')),
    __param(1, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [String, MetricsDto]),
    __metadata("design:returntype", void 0)
], MonitoringController.prototype, "metrics", null);
exports.MonitoringController = MonitoringController = __decorate([
    (0, swagger_1.ApiTags)('monitoring'),
    (0, common_1.Controller)('admin'),
    __metadata("design:paramtypes", [monitoring_service_1.MonitoringService])
], MonitoringController);
//# sourceMappingURL=monitoring.controller.js.map