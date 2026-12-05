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
exports.DevicesController = void 0;
const common_1 = require("@nestjs/common");
const swagger_1 = require("@nestjs/swagger");
const current_user_decorator_1 = require("../../common/decorators/current-user.decorator");
const device_auth_decorator_1 = require("../../common/decorators/device-auth.decorator");
const device_principal_decorator_1 = require("../../common/decorators/device-principal.decorator");
const roles_decorator_1 = require("../../common/decorators/roles.decorator");
const devices_service_1 = require("./devices.service");
const devices_dto_1 = require("./dto/devices.dto");
let DevicesController = class DevicesController {
    devices;
    constructor(devices) {
        this.devices = devices;
    }
    async listMine(user, query) {
        return this.page(await this.devices.list(user.id, query.page, query.limit), query);
    }
    getMine(user, id) { return this.devices.getOwned(user.id, id); }
    rename(user, id, dto) { return this.devices.rename(user.id, id, dto.display_name); }
    unlink(user, id) { return this.devices.unlink(user.id, id); }
    requestPairing(user, dto) { return this.devices.requestPairing(user.id, dto.pairing_code); }
    async pairingRequests(user, query) { return this.page(await this.devices.listRequests(user.id, query.page, query.limit), query); }
    register(admin, dto) { return this.devices.register(dto.device_uid, dto.display_name, dto.hardware_model, admin.id); }
    async listAll(query) { return this.page(await this.devices.list(null, query.page, query.limit), query); }
    code(admin, id, dto) { return this.devices.createPairingCode(admin.id, id, dto.ttl_minutes); }
    credential(admin, id) { return this.devices.issueCredential(admin.id, id); }
    async listPairingRequests(query) { return this.page(await this.devices.listRequests(null, query.page, query.limit), query); }
    approve(admin, id, dto) { return this.devices.reviewPairing(admin.id, id, true, dto.note); }
    reject(admin, id, dto) { return this.devices.reviewPairing(admin.id, id, false, dto.note); }
    me(device) { return { device_id: device.deviceId, device_uid: device.deviceUid }; }
    heartbeat(device, dto) { return this.devices.heartbeat(device, dto.battery_percent, dto.wifi_rssi, dto.free_heap_bytes); }
    page(result, query) { return { ...result, page: query.page, limit: query.limit, total_pages: Math.ceil(result.total / query.limit) }; }
};
exports.DevicesController = DevicesController;
__decorate([
    (0, common_1.Get)(),
    (0, swagger_1.ApiOperation)({ summary: 'List caller-owned devices; Admin uses /devices/admin/all' }),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Query)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, devices_dto_1.PageQueryDto]),
    __metadata("design:returntype", Promise)
], DevicesController.prototype, "listMine", null);
__decorate([
    (0, common_1.Get)(':id'),
    (0, swagger_1.ApiOperation)({ summary: 'Read one caller-owned device' }),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Param)('id')),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, String]),
    __metadata("design:returntype", void 0)
], DevicesController.prototype, "getMine", null);
__decorate([
    (0, common_1.Patch)(':id'),
    (0, swagger_1.ApiOperation)({ summary: 'Rename caller-owned device' }),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Param)('id')),
    __param(2, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, String, devices_dto_1.RenameDeviceDto]),
    __metadata("design:returntype", void 0)
], DevicesController.prototype, "rename", null);
__decorate([
    (0, common_1.Delete)(':id/assignment'),
    (0, common_1.HttpCode)(common_1.HttpStatus.OK),
    (0, swagger_1.ApiOperation)({ summary: 'Direct unlink is disabled; use Admin recovery' }),
    (0, swagger_1.ApiForbiddenResponse)({ description: 'ADMIN_RECOVERY_REQUIRED: use POST /admin/devices/{id}/revoke; direct unlink never mutates ownership.' }),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Param)('id')),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, String]),
    __metadata("design:returntype", void 0)
], DevicesController.prototype, "unlink", null);
__decorate([
    (0, common_1.Post)('pairing-requests'),
    (0, swagger_1.ApiOperation)({ summary: 'Create a pairing request from one-time pairing code' }),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, devices_dto_1.PairDeviceDto]),
    __metadata("design:returntype", void 0)
], DevicesController.prototype, "requestPairing", null);
__decorate([
    (0, common_1.Get)('pairing-requests/mine'),
    (0, swagger_1.ApiOperation)({ summary: 'List caller pairing requests' }),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Query)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, devices_dto_1.PageQueryDto]),
    __metadata("design:returntype", Promise)
], DevicesController.prototype, "pairingRequests", null);
__decorate([
    (0, common_1.Post)('admin'),
    (0, roles_decorator_1.Roles)('ADMIN'),
    (0, swagger_1.ApiOperation)({ summary: 'Register a physical device (Admin)' }),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, devices_dto_1.RegisterDeviceDto]),
    __metadata("design:returntype", void 0)
], DevicesController.prototype, "register", null);
__decorate([
    (0, common_1.Get)('admin/all'),
    (0, roles_decorator_1.Roles)('ADMIN'),
    (0, swagger_1.ApiOperation)({ summary: 'List all devices (Admin)' }),
    __param(0, (0, common_1.Query)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [devices_dto_1.PageQueryDto]),
    __metadata("design:returntype", Promise)
], DevicesController.prototype, "listAll", null);
__decorate([
    (0, common_1.Post)('admin/:id/pairing-codes'),
    (0, roles_decorator_1.Roles)('ADMIN'),
    (0, swagger_1.ApiOperation)({ summary: 'Issue a one-time pairing code (Admin); plaintext is returned once' }),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Param)('id')),
    __param(2, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, String, devices_dto_1.PairingCodeDto]),
    __metadata("design:returntype", void 0)
], DevicesController.prototype, "code", null);
__decorate([
    (0, common_1.Post)('admin/:id/credential'),
    (0, roles_decorator_1.Roles)('ADMIN'),
    (0, swagger_1.ApiOperation)({ summary: 'Issue and rotate device credential (Admin); plaintext is returned once' }),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Param)('id')),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, String]),
    __metadata("design:returntype", void 0)
], DevicesController.prototype, "credential", null);
__decorate([
    (0, common_1.Get)('admin/pairing-requests'),
    (0, roles_decorator_1.Roles)('ADMIN'),
    (0, swagger_1.ApiOperation)({ summary: 'List all pairing requests (Admin)' }),
    __param(0, (0, common_1.Query)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [devices_dto_1.PageQueryDto]),
    __metadata("design:returntype", Promise)
], DevicesController.prototype, "listPairingRequests", null);
__decorate([
    (0, common_1.Post)('admin/pairing-requests/:id/approve'),
    (0, roles_decorator_1.Roles)('ADMIN'),
    (0, swagger_1.ApiOperation)({ summary: 'Approve pairing request and assign device (Admin)' }),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Param)('id')),
    __param(2, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, String, devices_dto_1.ReviewPairingDto]),
    __metadata("design:returntype", void 0)
], DevicesController.prototype, "approve", null);
__decorate([
    (0, common_1.Post)('admin/pairing-requests/:id/reject'),
    (0, roles_decorator_1.Roles)('ADMIN'),
    (0, swagger_1.ApiOperation)({ summary: 'Reject pairing request (Admin)' }),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Param)('id')),
    __param(2, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, String, devices_dto_1.ReviewPairingDto]),
    __metadata("design:returntype", void 0)
], DevicesController.prototype, "reject", null);
__decorate([
    (0, device_auth_decorator_1.DeviceAuth)(),
    (0, common_1.Get)('device/me'),
    (0, swagger_1.ApiOperation)({ summary: 'Verify device credential and return device identity' }),
    __param(0, (0, device_principal_decorator_1.DevicePrincipal)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object]),
    __metadata("design:returntype", void 0)
], DevicesController.prototype, "me", null);
__decorate([
    (0, device_auth_decorator_1.DeviceAuth)(),
    (0, common_1.Post)('device/heartbeat'),
    (0, swagger_1.ApiOperation)({ summary: 'Record authenticated device heartbeat' }),
    __param(0, (0, device_principal_decorator_1.DevicePrincipal)()),
    __param(1, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, devices_dto_1.HeartbeatDto]),
    __metadata("design:returntype", void 0)
], DevicesController.prototype, "heartbeat", null);
exports.DevicesController = DevicesController = __decorate([
    (0, swagger_1.ApiTags)('devices'),
    (0, swagger_1.ApiBearerAuth)(),
    (0, common_1.Controller)('devices'),
    __metadata("design:paramtypes", [devices_service_1.DevicesService])
], DevicesController);
//# sourceMappingURL=devices.controller.js.map