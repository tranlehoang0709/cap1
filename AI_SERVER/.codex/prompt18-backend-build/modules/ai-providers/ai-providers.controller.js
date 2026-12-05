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
exports.AdminProvidersController = exports.AiProvidersController = void 0;
const common_1 = require("@nestjs/common");
const ai_providers_service_1 = require("./ai-providers.service");
const ai_guards_1 = require("./ai.guards");
const admin_device_guard_1 = require("../devices/admin-device.guard");
let AiProvidersController = class AiProvidersController {
    ai;
    constructor(ai) {
        this.ai = ai;
    }
    list(req) { return this.ai.listAvailableProviders(req.currentUser); }
};
exports.AiProvidersController = AiProvidersController;
__decorate([
    (0, common_1.Get)(),
    __param(0, (0, common_1.Req)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object]),
    __metadata("design:returntype", void 0)
], AiProvidersController.prototype, "list", null);
exports.AiProvidersController = AiProvidersController = __decorate([
    (0, common_1.Controller)('ai/providers'),
    (0, common_1.UseGuards)(ai_guards_1.AIActorGuard),
    __metadata("design:paramtypes", [ai_providers_service_1.AiProvidersService])
], AiProvidersController);
let AdminProvidersController = class AdminProvidersController {
    ai;
    constructor(ai) {
        this.ai = ai;
    }
    update(req, id, body) { return this.ai.updateProviderSettings(req.currentUser, id, body); }
};
exports.AdminProvidersController = AdminProvidersController;
__decorate([
    (0, common_1.Patch)(':id'),
    __param(0, (0, common_1.Req)()),
    __param(1, (0, common_1.Param)('id')),
    __param(2, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, String, Object]),
    __metadata("design:returntype", void 0)
], AdminProvidersController.prototype, "update", null);
exports.AdminProvidersController = AdminProvidersController = __decorate([
    (0, common_1.Controller)('admin/ai/providers'),
    (0, common_1.UseGuards)(admin_device_guard_1.AdminDeviceGuard),
    __metadata("design:paramtypes", [ai_providers_service_1.AiProvidersService])
], AdminProvidersController);
//# sourceMappingURL=ai-providers.controller.js.map