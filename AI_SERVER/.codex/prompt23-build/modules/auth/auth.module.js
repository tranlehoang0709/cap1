"use strict";
var __decorate = (this && this.__decorate) || function (decorators, target, key, desc) {
    var c = arguments.length, r = c < 3 ? target : desc === null ? desc = Object.getOwnPropertyDescriptor(target, key) : desc, d;
    if (typeof Reflect === "object" && typeof Reflect.decorate === "function") r = Reflect.decorate(decorators, target, key, desc);
    else for (var i = decorators.length - 1; i >= 0; i--) if (d = decorators[i]) r = (c < 3 ? d(r) : c > 3 ? d(target, key, r) : d(target, key)) || r;
    return c > 3 && r && Object.defineProperty(target, key, r), r;
};
Object.defineProperty(exports, "__esModule", { value: true });
exports.AuthModule = void 0;
const common_1 = require("@nestjs/common");
const jwt_1 = require("@nestjs/jwt");
const database_module_1 = require("../../database/database.module");
const users_module_1 = require("../users/users.module");
const admin_seeder_service_1 = require("./admin-seeder.service");
const admin_users_controller_1 = require("./admin-users.controller");
const auth_controller_1 = require("./auth.controller");
const auth_repository_1 = require("./auth.repository");
const auth_service_1 = require("./auth.service");
const smtp_mailer_service_1 = require("./smtp-mailer.service");
const devices_module_1 = require("../devices/devices.module");
let AuthModule = class AuthModule {
};
exports.AuthModule = AuthModule;
exports.AuthModule = AuthModule = __decorate([
    (0, common_1.Module)({
        imports: [database_module_1.DatabaseModule, users_module_1.UsersModule, devices_module_1.DevicesModule, jwt_1.JwtModule.register({})],
        controllers: [auth_controller_1.AuthController, admin_users_controller_1.AdminUsersController],
        providers: [auth_repository_1.AuthRepository, auth_service_1.AuthService, admin_seeder_service_1.AdminSeeder, smtp_mailer_service_1.SmtpMailerService],
        exports: [auth_service_1.AuthService, jwt_1.JwtModule],
    })
], AuthModule);
//# sourceMappingURL=auth.module.js.map