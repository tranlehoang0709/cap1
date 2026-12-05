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
exports.InternalMemoryUpdateController = exports.InternalDevicesController = exports.DashboardAccessController = exports.UserDevicesController = void 0;
const common_1 = require("@nestjs/common");
const user_pairing_guard_1 = require("../pairing/user-pairing.guard");
const internal_device_guard_1 = require("./internal-device.guard");
const ownership_service_1 = require("./ownership.service");
const public_decorator_1 = require("../../common/decorators/public.decorator");
let UserDevicesController = class UserDevicesController {
    ownership;
    constructor(ownership) {
        this.ownership = ownership;
    }
    list(req) { return this.ownership.getUserDevices(req.currentUser); }
    detail(req, id) { return this.ownership.verifyDeviceOwnership(req.currentUser, id); }
    rename(req, id, body) {
        return this.ownership.renameUserDevice(req.currentUser, id, body);
    }
};
exports.UserDevicesController = UserDevicesController;
__decorate([
    (0, common_1.Get)(),
    __param(0, (0, common_1.Req)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object]),
    __metadata("design:returntype", void 0)
], UserDevicesController.prototype, "list", null);
__decorate([
    (0, common_1.Get)(':id'),
    __param(0, (0, common_1.Req)()),
    __param(1, (0, common_1.Param)('id')),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, String]),
    __metadata("design:returntype", void 0)
], UserDevicesController.prototype, "detail", null);
__decorate([
    (0, common_1.Patch)(':id'),
    __param(0, (0, common_1.Req)()),
    __param(1, (0, common_1.Param)('id')),
    __param(2, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, String, Object]),
    __metadata("design:returntype", void 0)
], UserDevicesController.prototype, "rename", null);
exports.UserDevicesController = UserDevicesController = __decorate([
    (0, common_1.Controller)('user/devices'),
    (0, common_1.UseGuards)(user_pairing_guard_1.UserPairingGuard),
    __metadata("design:paramtypes", [ownership_service_1.OwnershipService])
], UserDevicesController);
let DashboardAccessController = class DashboardAccessController {
    ownership;
    constructor(ownership) {
        this.ownership = ownership;
    }
    access(req) { return this.ownership.canAccessDashboard(req.currentUser); }
};
exports.DashboardAccessController = DashboardAccessController;
__decorate([
    (0, common_1.Get)('access'),
    __param(0, (0, common_1.Req)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object]),
    __metadata("design:returntype", void 0)
], DashboardAccessController.prototype, "access", null);
exports.DashboardAccessController = DashboardAccessController = __decorate([
    (0, common_1.Controller)('user/dashboard'),
    (0, common_1.UseGuards)(user_pairing_guard_1.UserPairingGuard),
    __metadata("design:paramtypes", [ownership_service_1.OwnershipService])
], DashboardAccessController);
let InternalDevicesController = class InternalDevicesController {
    ownership;
    constructor(ownership) {
        this.ownership = ownership;
    }
    authorize(body) { return this.ownership.authorizeDeviceConnection(body); }
    personalMemory(body, req) {
        const headers = req.headers;
        const requestId = Array.isArray(headers['x-request-id']) ? headers['x-request-id'][0] : headers['x-request-id'];
        const sessionRef = Array.isArray(headers['x-session-ref']) ? headers['x-session-ref'][0] : headers['x-session-ref'];
        return this.ownership.personalMemory(body, { requestId, sessionRef });
    }
    deletePersonalMemory(body) { return this.ownership.selectiveMemoryDelete(body); }
    reminderReceipt(body) { return this.ownership.reminderReceipt(body); }
    heartbeat(body) { return this.ownership.recordDeviceHeartbeat(body); }
};
exports.InternalDevicesController = InternalDevicesController;
__decorate([
    (0, common_1.Post)('authorize'),
    (0, common_1.HttpCode)(200),
    __param(0, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object]),
    __metadata("design:returntype", void 0)
], InternalDevicesController.prototype, "authorize", null);
__decorate([
    (0, common_1.Post)('personal-memory'),
    (0, common_1.HttpCode)(200),
    (0, common_1.Header)('Cache-Control', 'no-store'),
    __param(0, (0, common_1.Body)()),
    __param(1, (0, common_1.Req)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, Object]),
    __metadata("design:returntype", void 0)
], InternalDevicesController.prototype, "personalMemory", null);
__decorate([
    (0, common_1.Post)('personal-memory/delete'),
    __param(0, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object]),
    __metadata("design:returntype", void 0)
], InternalDevicesController.prototype, "deletePersonalMemory", null);
__decorate([
    (0, common_1.Post)('reminder-receipt'),
    (0, common_1.HttpCode)(200),
    (0, common_1.Header)('Cache-Control', 'no-store'),
    __param(0, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object]),
    __metadata("design:returntype", void 0)
], InternalDevicesController.prototype, "reminderReceipt", null);
__decorate([
    (0, common_1.Post)('heartbeat'),
    (0, common_1.HttpCode)(200),
    __param(0, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object]),
    __metadata("design:returntype", void 0)
], InternalDevicesController.prototype, "heartbeat", null);
exports.InternalDevicesController = InternalDevicesController = __decorate([
    (0, common_1.Controller)('internal/devices'),
    (0, public_decorator_1.Public)(),
    (0, common_1.UseGuards)(internal_device_guard_1.InternalDeviceGuard),
    __metadata("design:paramtypes", [ownership_service_1.OwnershipService])
], InternalDevicesController);
let InternalMemoryUpdateController = class InternalMemoryUpdateController {
    ownership;
    constructor(ownership) {
        this.ownership = ownership;
    }
    update(body) {
        return this.ownership.selectiveMemoryUpdate(body);
    }
};
exports.InternalMemoryUpdateController = InternalMemoryUpdateController;
__decorate([
    (0, common_1.Post)('update'),
    (0, common_1.HttpCode)(200),
    (0, common_1.Header)('Cache-Control', 'no-store'),
    __param(0, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object]),
    __metadata("design:returntype", void 0)
], InternalMemoryUpdateController.prototype, "update", null);
exports.InternalMemoryUpdateController = InternalMemoryUpdateController = __decorate([
    (0, common_1.Controller)('internal/ai/memories'),
    (0, public_decorator_1.Public)(),
    (0, common_1.UseGuards)(internal_device_guard_1.InternalDeviceGuard),
    __metadata("design:paramtypes", [ownership_service_1.OwnershipService])
], InternalMemoryUpdateController);
//# sourceMappingURL=ownership.controller.js.map