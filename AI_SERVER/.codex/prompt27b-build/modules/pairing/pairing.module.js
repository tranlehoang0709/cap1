"use strict";
var __decorate = (this && this.__decorate) || function (decorators, target, key, desc) {
    var c = arguments.length, r = c < 3 ? target : desc === null ? desc = Object.getOwnPropertyDescriptor(target, key) : desc, d;
    if (typeof Reflect === "object" && typeof Reflect.decorate === "function") r = Reflect.decorate(decorators, target, key, desc);
    else for (var i = decorators.length - 1; i >= 0; i--) if (d = decorators[i]) r = (c < 3 ? d(r) : c > 3 ? d(target, key, r) : d(target, key)) || r;
    return c > 3 && r && Object.defineProperty(target, key, r), r;
};
Object.defineProperty(exports, "__esModule", { value: true });
exports.PairingModule = void 0;
const common_1 = require("@nestjs/common");
const config_1 = require("@nestjs/config");
const database_module_1 = require("../../database/database.module");
const users_module_1 = require("../users/users.module");
const admin_device_guard_1 = require("../devices/admin-device.guard");
const pairing_controller_1 = require("./pairing.controller");
const pairing_repository_1 = require("./pairing.repository");
const pairing_service_1 = require("./pairing.service");
const user_pairing_guard_1 = require("./user-pairing.guard");
let PairingModule = class PairingModule {
};
exports.PairingModule = PairingModule;
exports.PairingModule = PairingModule = __decorate([
    (0, common_1.Module)({
        imports: [config_1.ConfigModule, database_module_1.DatabaseModule, users_module_1.UsersModule],
        controllers: [pairing_controller_1.UserPairingController, pairing_controller_1.AdminPairingController],
        providers: [pairing_repository_1.PairingRepository, pairing_service_1.PairingService, admin_device_guard_1.AdminDeviceGuard, user_pairing_guard_1.UserPairingGuard],
        exports: [pairing_service_1.PairingService],
    })
], PairingModule);
//# sourceMappingURL=pairing.module.js.map