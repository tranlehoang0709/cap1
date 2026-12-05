"use strict";
var __decorate = (this && this.__decorate) || function (decorators, target, key, desc) {
    var c = arguments.length, r = c < 3 ? target : desc === null ? desc = Object.getOwnPropertyDescriptor(target, key) : desc, d;
    if (typeof Reflect === "object" && typeof Reflect.decorate === "function") r = Reflect.decorate(decorators, target, key, desc);
    else for (var i = decorators.length - 1; i >= 0; i--) if (d = decorators[i]) r = (c < 3 ? d(r) : c > 3 ? d(target, key, r) : d(target, key)) || r;
    return c > 3 && r && Object.defineProperty(target, key, r), r;
};
Object.defineProperty(exports, "__esModule", { value: true });
exports.QuotasModule = void 0;
const common_1 = require("@nestjs/common");
const database_module_1 = require("../../database/database.module");
const ai_providers_module_1 = require("../ai-providers/ai-providers.module");
const users_module_1 = require("../users/users.module");
const admin_device_guard_1 = require("../devices/admin-device.guard");
const user_pairing_guard_1 = require("../pairing/user-pairing.guard");
const quota_source_guard_1 = require("./quota-source.guard");
const quotas_repository_1 = require("./quotas.repository");
const quotas_service_1 = require("./quotas.service");
const quotas_controller_1 = require("./quotas.controller");
const usage_report_sweeper_1 = require("./usage-report-sweeper");
let QuotasModule = class QuotasModule {
};
exports.QuotasModule = QuotasModule;
exports.QuotasModule = QuotasModule = __decorate([
    (0, common_1.Module)({ imports: [database_module_1.DatabaseModule, ai_providers_module_1.AiProvidersModule, users_module_1.UsersModule], controllers: [quotas_controller_1.InternalQuotasController, quotas_controller_1.AdminQuotasController, quotas_controller_1.UserUsageController],
        providers: [quotas_repository_1.QuotasRepository, quotas_service_1.QuotasService, quota_source_guard_1.QuotaSourceGuard, admin_device_guard_1.AdminDeviceGuard, user_pairing_guard_1.UserPairingGuard, usage_report_sweeper_1.UsageReportSweeper], exports: [quotas_service_1.QuotasService] })
], QuotasModule);
//# sourceMappingURL=quotas.module.js.map