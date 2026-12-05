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
exports.SystemApiKeysController = exports.ApiKeysController = void 0;
const common_1 = require("@nestjs/common");
const ai_providers_service_1 = require("../ai-providers/ai-providers.service");
const user_pairing_guard_1 = require("../pairing/user-pairing.guard");
const admin_device_guard_1 = require("../devices/admin-device.guard");
let ApiKeysController = class ApiKeysController {
    ai;
    constructor(ai) {
        this.ai = ai;
    }
    list(r) { return this.ai.listCredentialMetadata(r.currentUser, 'USER'); }
    save(r, b) { return this.ai.saveApiCredential(r.currentUser, 'USER', b); }
    replace(r, id, b) { return this.ai.saveApiCredential(r.currentUser, 'USER', b, id); }
    revoke(r, id) { return this.ai.revokeApiCredential(r.currentUser, 'USER', id); }
};
exports.ApiKeysController = ApiKeysController;
__decorate([
    (0, common_1.Get)(),
    __param(0, (0, common_1.Req)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object]),
    __metadata("design:returntype", void 0)
], ApiKeysController.prototype, "list", null);
__decorate([
    (0, common_1.Post)(),
    __param(0, (0, common_1.Req)()),
    __param(1, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, Object]),
    __metadata("design:returntype", void 0)
], ApiKeysController.prototype, "save", null);
__decorate([
    (0, common_1.Patch)(':id'),
    __param(0, (0, common_1.Req)()),
    __param(1, (0, common_1.Param)('id')),
    __param(2, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, String, Object]),
    __metadata("design:returntype", void 0)
], ApiKeysController.prototype, "replace", null);
__decorate([
    (0, common_1.Delete)(':id'),
    (0, common_1.HttpCode)(200),
    __param(0, (0, common_1.Req)()),
    __param(1, (0, common_1.Param)('id')),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, String]),
    __metadata("design:returntype", void 0)
], ApiKeysController.prototype, "revoke", null);
exports.ApiKeysController = ApiKeysController = __decorate([
    (0, common_1.Controller)('user/ai/credentials'),
    (0, common_1.UseGuards)(user_pairing_guard_1.UserPairingGuard),
    __metadata("design:paramtypes", [ai_providers_service_1.AiProvidersService])
], ApiKeysController);
let SystemApiKeysController = class SystemApiKeysController {
    ai;
    constructor(ai) {
        this.ai = ai;
    }
    list(r) { return this.ai.listCredentialMetadata(r.currentUser, 'SYSTEM'); }
    save(r, b) { return this.ai.saveApiCredential(r.currentUser, 'SYSTEM', b); }
    replace(r, id, b) { return this.ai.saveApiCredential(r.currentUser, 'SYSTEM', b, id); }
    revoke(r, id) { return this.ai.revokeApiCredential(r.currentUser, 'SYSTEM', id); }
};
exports.SystemApiKeysController = SystemApiKeysController;
__decorate([
    (0, common_1.Get)(),
    __param(0, (0, common_1.Req)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object]),
    __metadata("design:returntype", void 0)
], SystemApiKeysController.prototype, "list", null);
__decorate([
    (0, common_1.Post)(),
    __param(0, (0, common_1.Req)()),
    __param(1, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, Object]),
    __metadata("design:returntype", void 0)
], SystemApiKeysController.prototype, "save", null);
__decorate([
    (0, common_1.Patch)(':id'),
    __param(0, (0, common_1.Req)()),
    __param(1, (0, common_1.Param)('id')),
    __param(2, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, String, Object]),
    __metadata("design:returntype", void 0)
], SystemApiKeysController.prototype, "replace", null);
__decorate([
    (0, common_1.Delete)(':id'),
    (0, common_1.HttpCode)(200),
    __param(0, (0, common_1.Req)()),
    __param(1, (0, common_1.Param)('id')),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, String]),
    __metadata("design:returntype", void 0)
], SystemApiKeysController.prototype, "revoke", null);
exports.SystemApiKeysController = SystemApiKeysController = __decorate([
    (0, common_1.Controller)('admin/ai/credentials'),
    (0, common_1.UseGuards)(admin_device_guard_1.AdminDeviceGuard),
    __metadata("design:paramtypes", [ai_providers_service_1.AiProvidersService])
], SystemApiKeysController);
//# sourceMappingURL=api-keys.controller.js.map