"use strict";
var __decorate = (this && this.__decorate) || function (decorators, target, key, desc) {
    var c = arguments.length, r = c < 3 ? target : desc === null ? desc = Object.getOwnPropertyDescriptor(target, key) : desc, d;
    if (typeof Reflect === "object" && typeof Reflect.decorate === "function") r = Reflect.decorate(decorators, target, key, desc);
    else for (var i = decorators.length - 1; i >= 0; i--) if (d = decorators[i]) r = (c < 3 ? d(r) : c > 3 ? d(target, key, r) : d(target, key)) || r;
    return c > 3 && r && Object.defineProperty(target, key, r), r;
};
Object.defineProperty(exports, "__esModule", { value: true });
exports.DevicesModule = void 0;
const common_1 = require("@nestjs/common");
const database_module_1 = require("../../database/database.module");
const devices_controller_1 = require("./devices.controller");
const devices_repository_1 = require("./devices.repository");
const devices_service_1 = require("./devices.service");
const config_1 = require("@nestjs/config");
const users_module_1 = require("../users/users.module");
const ownership_controller_1 = require("./ownership.controller");
const ownership_repository_1 = require("./ownership.repository");
const ownership_service_1 = require("./ownership.service");
const user_pairing_guard_1 = require("../pairing/user-pairing.guard");
const pairing_module_1 = require("../pairing/pairing.module");
const internal_device_guard_1 = require("./internal-device.guard");
const memory_update_confirmation_1 = require("./memory-update-confirmation");
const memory_confirmation_service_1 = require("./memory-confirmation.service");
let DevicesModule = class DevicesModule {
};
exports.DevicesModule = DevicesModule;
exports.DevicesModule = DevicesModule = __decorate([
    (0, common_1.Module)({ imports: [database_module_1.DatabaseModule, config_1.ConfigModule, users_module_1.UsersModule, pairing_module_1.PairingModule], controllers: [devices_controller_1.DevicesController, ownership_controller_1.UserDevicesController, ownership_controller_1.DashboardAccessController, ownership_controller_1.InternalDevicesController, ownership_controller_1.InternalMemoryUpdateController], providers: [devices_repository_1.DevicesRepository, devices_service_1.DevicesService, ownership_repository_1.OwnershipRepository, ownership_service_1.OwnershipService, user_pairing_guard_1.UserPairingGuard, internal_device_guard_1.InternalDeviceGuard, memory_confirmation_service_1.MemoryConfirmationService, { provide: memory_update_confirmation_1.MEMORY_UPDATE_CONFIRMATION_VERIFIER, useExisting: memory_confirmation_service_1.MemoryConfirmationService }], exports: [devices_service_1.DevicesService] })
], DevicesModule);
//# sourceMappingURL=devices.module.js.map