"use strict";
var __decorate = (this && this.__decorate) || function (decorators, target, key, desc) {
    var c = arguments.length, r = c < 3 ? target : desc === null ? desc = Object.getOwnPropertyDescriptor(target, key) : desc, d;
    if (typeof Reflect === "object" && typeof Reflect.decorate === "function") r = Reflect.decorate(decorators, target, key, desc);
    else for (var i = decorators.length - 1; i >= 0; i--) if (d = decorators[i]) r = (c < 3 ? d(r) : c > 3 ? d(target, key, r) : d(target, key)) || r;
    return c > 3 && r && Object.defineProperty(target, key, r), r;
};
Object.defineProperty(exports, "__esModule", { value: true });
exports.RecoveryModule = void 0;
const common_1 = require("@nestjs/common");
const config_1 = require("@nestjs/config");
const database_module_1 = require("../../database/database.module");
const users_module_1 = require("../users/users.module");
const admin_device_guard_1 = require("../devices/admin-device.guard");
const secret_encryption_service_1 = require("../api-keys/secret-encryption.service");
const recovery_controller_1 = require("./recovery.controller");
const recovery_repository_1 = require("./recovery.repository");
const recovery_service_1 = require("./recovery.service");
const recovery_store_1 = require("./recovery-store");
const reset_source_guard_1 = require("./reset-source.guard");
let RecoveryModule = class RecoveryModule {
};
exports.RecoveryModule = RecoveryModule;
exports.RecoveryModule = RecoveryModule = __decorate([
    (0, common_1.Module)({ imports: [config_1.ConfigModule, database_module_1.DatabaseModule, users_module_1.UsersModule], controllers: [recovery_controller_1.RecoveryController, recovery_controller_1.InternalResetController],
        providers: [recovery_repository_1.RecoveryRepository, recovery_service_1.RecoveryService, recovery_store_1.RecoveryStore, secret_encryption_service_1.SecretEncryptionService, admin_device_guard_1.AdminDeviceGuard, reset_source_guard_1.ResetSourceGuard], exports: [recovery_service_1.RecoveryService] })
], RecoveryModule);
//# sourceMappingURL=recovery.module.js.map