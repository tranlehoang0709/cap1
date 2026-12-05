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
exports.InternalResetController = exports.RecoveryController = void 0;
const common_1 = require("@nestjs/common");
const admin_device_guard_1 = require("../devices/admin-device.guard");
const recovery_service_1 = require("./recovery.service");
const reset_source_guard_1 = require("./reset-source.guard");
const public_decorator_1 = require("../../common/decorators/public.decorator");
let RecoveryController = class RecoveryController {
    recovery;
    constructor(recovery) {
        this.recovery = recovery;
    }
    revoke(req, id, body, key) { return this.recovery.revokeDeviceAssignment(req.currentUser, id, body, key); }
    recoveryMetadata(req, id) { return this.recovery.getRecovery(req.currentUser, id); }
    status(req, id) { return this.recovery.getResetStatus(req.currentUser, id); }
    restore(req, id) { return this.recovery.restoreDeviceAssignment(req.currentUser, id); }
};
exports.RecoveryController = RecoveryController;
__decorate([
    (0, common_1.Post)('devices/:id/revoke'),
    (0, common_1.HttpCode)(202),
    __param(0, (0, common_1.Req)()),
    __param(1, (0, common_1.Param)('id')),
    __param(2, (0, common_1.Body)()),
    __param(3, (0, common_1.Headers)('idempotency-key')),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, String, Object, Object]),
    __metadata("design:returntype", void 0)
], RecoveryController.prototype, "revoke", null);
__decorate([
    (0, common_1.Get)('devices/:id/recovery'),
    __param(0, (0, common_1.Req)()),
    __param(1, (0, common_1.Param)('id')),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, String]),
    __metadata("design:returntype", void 0)
], RecoveryController.prototype, "recoveryMetadata", null);
__decorate([
    (0, common_1.Get)('devices/:id/reset-status'),
    __param(0, (0, common_1.Req)()),
    __param(1, (0, common_1.Param)('id')),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, String]),
    __metadata("design:returntype", void 0)
], RecoveryController.prototype, "status", null);
__decorate([
    (0, common_1.Post)('device-recovery/:backupId/restore'),
    (0, common_1.HttpCode)(200),
    __param(0, (0, common_1.Req)()),
    __param(1, (0, common_1.Param)('backupId')),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, String]),
    __metadata("design:returntype", void 0)
], RecoveryController.prototype, "restore", null);
exports.RecoveryController = RecoveryController = __decorate([
    (0, common_1.Controller)('admin'),
    (0, common_1.UseGuards)(admin_device_guard_1.AdminDeviceGuard),
    __metadata("design:paramtypes", [recovery_service_1.RecoveryService])
], RecoveryController);
let InternalResetController = class InternalResetController {
    recovery;
    constructor(recovery) {
        this.recovery = recovery;
    }
    claim(body) { return this.recovery.requestDeviceReset(body); }
    acknowledge(id, body) { return this.recovery.processResetAcknowledgment(id, body); }
};
exports.InternalResetController = InternalResetController;
__decorate([
    (0, common_1.Post)('claim'),
    (0, common_1.HttpCode)(200),
    __param(0, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object]),
    __metadata("design:returntype", void 0)
], InternalResetController.prototype, "claim", null);
__decorate([
    (0, common_1.Post)(':id/ack'),
    (0, common_1.HttpCode)(200),
    __param(0, (0, common_1.Param)('id')),
    __param(1, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [String, Object]),
    __metadata("design:returntype", void 0)
], InternalResetController.prototype, "acknowledge", null);
exports.InternalResetController = InternalResetController = __decorate([
    (0, common_1.Controller)('internal/device-reset-jobs'),
    (0, public_decorator_1.Public)(),
    (0, common_1.UseGuards)(reset_source_guard_1.ResetSourceGuard),
    __metadata("design:paramtypes", [recovery_service_1.RecoveryService])
], InternalResetController);
//# sourceMappingURL=recovery.controller.js.map