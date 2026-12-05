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
exports.UserUsageController = exports.AdminQuotasController = exports.InternalQuotasController = void 0;
const common_1 = require("@nestjs/common");
const public_decorator_1 = require("../../common/decorators/public.decorator");
const admin_device_guard_1 = require("../devices/admin-device.guard");
const user_pairing_guard_1 = require("../pairing/user-pairing.guard");
const quota_source_guard_1 = require("./quota-source.guard");
const quotas_service_1 = require("./quotas.service");
let InternalQuotasController = class InternalQuotasController {
    quotas;
    constructor(quotas) {
        this.quotas = quotas;
    }
    admit(body) { return this.quotas.authorizeAIRequest(body); }
    usage(body) { return this.quotas.recordAIUsage(body); }
};
exports.InternalQuotasController = InternalQuotasController;
__decorate([
    (0, common_1.Post)('authorize-request'),
    (0, common_1.HttpCode)(200),
    __param(0, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object]),
    __metadata("design:returntype", void 0)
], InternalQuotasController.prototype, "admit", null);
__decorate([
    (0, common_1.Post)('usage'),
    (0, common_1.HttpCode)(200),
    __param(0, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object]),
    __metadata("design:returntype", void 0)
], InternalQuotasController.prototype, "usage", null);
exports.InternalQuotasController = InternalQuotasController = __decorate([
    (0, common_1.Controller)('internal/ai'),
    (0, public_decorator_1.Public)(),
    (0, common_1.UseGuards)(quota_source_guard_1.QuotaSourceGuard),
    __metadata("design:paramtypes", [quotas_service_1.QuotasService])
], InternalQuotasController);
let AdminQuotasController = class AdminQuotasController {
    quotas;
    constructor(quotas) {
        this.quotas = quotas;
    }
    get(req, userId, providerId) { return this.quotas.getQuotaPolicy(req.currentUser, userId, providerId); }
    put(req, userId, providerId, body) { return this.quotas.updateQuotaPolicy(req.currentUser, userId, providerId, body); }
    usage(req, query) { return this.quotas.getUsageStatistics(req.currentUser, query); }
};
exports.AdminQuotasController = AdminQuotasController;
__decorate([
    (0, common_1.Get)('quotas/users/:userId/providers/:providerId'),
    __param(0, (0, common_1.Req)()),
    __param(1, (0, common_1.Param)('userId')),
    __param(2, (0, common_1.Param)('providerId')),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, String, String]),
    __metadata("design:returntype", void 0)
], AdminQuotasController.prototype, "get", null);
__decorate([
    (0, common_1.Put)('quotas/users/:userId/providers/:providerId'),
    __param(0, (0, common_1.Req)()),
    __param(1, (0, common_1.Param)('userId')),
    __param(2, (0, common_1.Param)('providerId')),
    __param(3, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, String, String, Object]),
    __metadata("design:returntype", void 0)
], AdminQuotasController.prototype, "put", null);
__decorate([
    (0, common_1.Get)('usage'),
    __param(0, (0, common_1.Req)()),
    __param(1, (0, common_1.Query)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, Object]),
    __metadata("design:returntype", void 0)
], AdminQuotasController.prototype, "usage", null);
exports.AdminQuotasController = AdminQuotasController = __decorate([
    (0, common_1.Controller)('admin/ai'),
    (0, public_decorator_1.Public)(),
    (0, common_1.UseGuards)(admin_device_guard_1.AdminDeviceGuard),
    __metadata("design:paramtypes", [quotas_service_1.QuotasService])
], AdminQuotasController);
let UserUsageController = class UserUsageController {
    quotas;
    constructor(quotas) {
        this.quotas = quotas;
    }
    usage(req, query) { return this.quotas.getUsageStatistics(req.currentUser, query); }
};
exports.UserUsageController = UserUsageController;
__decorate([
    (0, common_1.Get)(),
    __param(0, (0, common_1.Req)()),
    __param(1, (0, common_1.Query)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, Object]),
    __metadata("design:returntype", void 0)
], UserUsageController.prototype, "usage", null);
exports.UserUsageController = UserUsageController = __decorate([
    (0, common_1.Controller)('user/ai/usage'),
    (0, public_decorator_1.Public)(),
    (0, common_1.UseGuards)(user_pairing_guard_1.UserPairingGuard),
    __metadata("design:paramtypes", [quotas_service_1.QuotasService])
], UserUsageController);
//# sourceMappingURL=quotas.controller.js.map