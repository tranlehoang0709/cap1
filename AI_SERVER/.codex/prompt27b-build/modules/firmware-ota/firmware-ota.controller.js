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
exports.FirmwareOtaController = void 0;
const common_1 = require("@nestjs/common");
const swagger_1 = require("@nestjs/swagger");
const current_user_decorator_1 = require("../../common/decorators/current-user.decorator");
const device_auth_decorator_1 = require("../../common/decorators/device-auth.decorator");
const device_principal_decorator_1 = require("../../common/decorators/device-principal.decorator");
const roles_decorator_1 = require("../../common/decorators/roles.decorator");
const firmware_ota_service_1 = require("./firmware-ota.service");
let FirmwareOtaController = class FirmwareOtaController {
    s;
    constructor(s) {
        this.s = s;
    }
    list() { return this.s.list(); }
    create(body, u) { return this.s.create(body, u.id); }
    release(id) { return this.s.release(id); }
    check(model, version) { return this.s.check(model, version); }
    status(id, status, d) { return this.s.updateStatus(id, status, d.deviceId); }
};
exports.FirmwareOtaController = FirmwareOtaController;
__decorate([
    (0, common_1.Get)('admin/firmware'),
    (0, roles_decorator_1.Roles)('ADMIN'),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", []),
    __metadata("design:returntype", void 0)
], FirmwareOtaController.prototype, "list", null);
__decorate([
    (0, common_1.Post)('admin/firmware'),
    (0, roles_decorator_1.Roles)('ADMIN'),
    __param(0, (0, common_1.Body)()),
    __param(1, (0, current_user_decorator_1.CurrentUser)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, Object]),
    __metadata("design:returntype", void 0)
], FirmwareOtaController.prototype, "create", null);
__decorate([
    (0, common_1.Post)('admin/firmware/:id/release'),
    (0, roles_decorator_1.Roles)('ADMIN'),
    __param(0, (0, common_1.Param)('id')),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [String]),
    __metadata("design:returntype", void 0)
], FirmwareOtaController.prototype, "release", null);
__decorate([
    (0, device_auth_decorator_1.DeviceAuth)(),
    (0, common_1.Get)('firmware/device/check'),
    __param(0, (0, common_1.Query)('hardware_model')),
    __param(1, (0, common_1.Query)('current_version')),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [String, String]),
    __metadata("design:returntype", void 0)
], FirmwareOtaController.prototype, "check", null);
__decorate([
    (0, device_auth_decorator_1.DeviceAuth)(),
    (0, common_1.Post)('firmware/device/updates/:id/status'),
    __param(0, (0, common_1.Param)('id')),
    __param(1, (0, common_1.Body)('status')),
    __param(2, (0, device_principal_decorator_1.DevicePrincipal)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [String, String, Object]),
    __metadata("design:returntype", void 0)
], FirmwareOtaController.prototype, "status", null);
exports.FirmwareOtaController = FirmwareOtaController = __decorate([
    (0, swagger_1.ApiTags)('firmware'),
    (0, common_1.Controller)(),
    __metadata("design:paramtypes", [firmware_ota_service_1.FirmwareOtaService])
], FirmwareOtaController);
//# sourceMappingURL=firmware-ota.controller.js.map