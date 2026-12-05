"use strict";
var __decorate = (this && this.__decorate) || function (decorators, target, key, desc) {
    var c = arguments.length, r = c < 3 ? target : desc === null ? desc = Object.getOwnPropertyDescriptor(target, key) : desc, d;
    if (typeof Reflect === "object" && typeof Reflect.decorate === "function") r = Reflect.decorate(decorators, target, key, desc);
    else for (var i = decorators.length - 1; i >= 0; i--) if (d = decorators[i]) r = (c < 3 ? d(r) : c > 3 ? d(target, key, r) : d(target, key)) || r;
    return c > 3 && r && Object.defineProperty(target, key, r), r;
};
Object.defineProperty(exports, "__esModule", { value: true });
exports.InternalApiModule = void 0;
const common_1 = require("@nestjs/common");
const database_module_1 = require("../../database/database.module");
const internal_api_controller_1 = require("./internal-api.controller");
const internal_api_repository_1 = require("./internal-api.repository");
const internal_api_service_1 = require("./internal-api.service");
let InternalApiModule = class InternalApiModule {
};
exports.InternalApiModule = InternalApiModule;
exports.InternalApiModule = InternalApiModule = __decorate([
    (0, common_1.Module)({ imports: [database_module_1.DatabaseModule], controllers: [internal_api_controller_1.InternalApiController], providers: [internal_api_repository_1.InternalApiRepository, internal_api_service_1.InternalApiService] })
], InternalApiModule);
//# sourceMappingURL=internal-api.module.js.map