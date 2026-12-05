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
exports.AdminPairingController = exports.UserPairingController = void 0;
const common_1 = require("@nestjs/common");
const admin_device_guard_1 = require("../devices/admin-device.guard");
const pairing_service_1 = require("./pairing.service");
const user_pairing_guard_1 = require("./user-pairing.guard");
let UserPairingController = class UserPairingController {
    pairing;
    constructor(pairing) {
        this.pairing = pairing;
    }
    create(request, body) {
        return this.pairing.createPairingRequest(request.currentUser, body);
    }
    list(request, query) {
        return this.pairing.listPairingRequests(request.currentUser, query);
    }
};
exports.UserPairingController = UserPairingController;
__decorate([
    (0, common_1.Post)(),
    __param(0, (0, common_1.Req)()),
    __param(1, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, Object]),
    __metadata("design:returntype", void 0)
], UserPairingController.prototype, "create", null);
__decorate([
    (0, common_1.Get)(),
    __param(0, (0, common_1.Req)()),
    __param(1, (0, common_1.Query)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, Object]),
    __metadata("design:returntype", void 0)
], UserPairingController.prototype, "list", null);
exports.UserPairingController = UserPairingController = __decorate([
    (0, common_1.Controller)('user/devices/pairing-requests'),
    (0, common_1.UseGuards)(user_pairing_guard_1.UserPairingGuard),
    __metadata("design:paramtypes", [pairing_service_1.PairingService])
], UserPairingController);
let AdminPairingController = class AdminPairingController {
    pairing;
    constructor(pairing) {
        this.pairing = pairing;
    }
    list(request, query) {
        return this.pairing.listPairingRequests(request.currentUser, query);
    }
    approve(request, id, body) {
        return this.pairing.approvePairing(id, request.currentUser, body);
    }
    reject(request, id, body) {
        return this.pairing.rejectPairing(id, request.currentUser, body);
    }
};
exports.AdminPairingController = AdminPairingController;
__decorate([
    (0, common_1.Get)(),
    __param(0, (0, common_1.Req)()),
    __param(1, (0, common_1.Query)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, Object]),
    __metadata("design:returntype", void 0)
], AdminPairingController.prototype, "list", null);
__decorate([
    (0, common_1.Post)(':id/approve'),
    (0, common_1.HttpCode)(200),
    __param(0, (0, common_1.Req)()),
    __param(1, (0, common_1.Param)('id')),
    __param(2, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, String, Object]),
    __metadata("design:returntype", void 0)
], AdminPairingController.prototype, "approve", null);
__decorate([
    (0, common_1.Post)(':id/reject'),
    (0, common_1.HttpCode)(200),
    __param(0, (0, common_1.Req)()),
    __param(1, (0, common_1.Param)('id')),
    __param(2, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, String, Object]),
    __metadata("design:returntype", void 0)
], AdminPairingController.prototype, "reject", null);
exports.AdminPairingController = AdminPairingController = __decorate([
    (0, common_1.Controller)('admin/pairing-requests'),
    (0, common_1.UseGuards)(admin_device_guard_1.AdminDeviceGuard),
    __metadata("design:paramtypes", [pairing_service_1.PairingService])
], AdminPairingController);
//# sourceMappingURL=pairing.controller.js.map