"use strict";
var __decorate = (this && this.__decorate) || function (decorators, target, key, desc) {
    var c = arguments.length, r = c < 3 ? target : desc === null ? desc = Object.getOwnPropertyDescriptor(target, key) : desc, d;
    if (typeof Reflect === "object" && typeof Reflect.decorate === "function") r = Reflect.decorate(decorators, target, key, desc);
    else for (var i = decorators.length - 1; i >= 0; i--) if (d = decorators[i]) r = (c < 3 ? d(r) : c > 3 ? d(target, key, r) : d(target, key)) || r;
    return c > 3 && r && Object.defineProperty(target, key, r), r;
};
Object.defineProperty(exports, "__esModule", { value: true });
exports.FirmwareOtaModule = void 0;
const common_1 = require("@nestjs/common");
const database_module_1 = require("../../database/database.module");
const firmware_ota_repository_1 = require("./firmware-ota.repository");
const firmware_ota_service_1 = require("./firmware-ota.service");
const firmware_ota_controller_1 = require("./firmware-ota.controller");
let FirmwareOtaModule = class FirmwareOtaModule {
};
exports.FirmwareOtaModule = FirmwareOtaModule;
exports.FirmwareOtaModule = FirmwareOtaModule = __decorate([
    (0, common_1.Module)({ imports: [database_module_1.DatabaseModule], providers: [firmware_ota_repository_1.FirmwareOtaRepository, firmware_ota_service_1.FirmwareOtaService], controllers: [firmware_ota_controller_1.FirmwareOtaController] })
], FirmwareOtaModule);
//# sourceMappingURL=firmware-ota.module.js.map