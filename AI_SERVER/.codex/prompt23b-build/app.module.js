"use strict";
var __createBinding = (this && this.__createBinding) || (Object.create ? (function(o, m, k, k2) {
    if (k2 === undefined) k2 = k;
    var desc = Object.getOwnPropertyDescriptor(m, k);
    if (!desc || ("get" in desc ? !m.__esModule : desc.writable || desc.configurable)) {
      desc = { enumerable: true, get: function() { return m[k]; } };
    }
    Object.defineProperty(o, k2, desc);
}) : (function(o, m, k, k2) {
    if (k2 === undefined) k2 = k;
    o[k2] = m[k];
}));
var __setModuleDefault = (this && this.__setModuleDefault) || (Object.create ? (function(o, v) {
    Object.defineProperty(o, "default", { enumerable: true, value: v });
}) : function(o, v) {
    o["default"] = v;
});
var __decorate = (this && this.__decorate) || function (decorators, target, key, desc) {
    var c = arguments.length, r = c < 3 ? target : desc === null ? desc = Object.getOwnPropertyDescriptor(target, key) : desc, d;
    if (typeof Reflect === "object" && typeof Reflect.decorate === "function") r = Reflect.decorate(decorators, target, key, desc);
    else for (var i = decorators.length - 1; i >= 0; i--) if (d = decorators[i]) r = (c < 3 ? d(r) : c > 3 ? d(target, key, r) : d(target, key)) || r;
    return c > 3 && r && Object.defineProperty(target, key, r), r;
};
var __importStar = (this && this.__importStar) || (function () {
    var ownKeys = function(o) {
        ownKeys = Object.getOwnPropertyNames || function (o) {
            var ar = [];
            for (var k in o) if (Object.prototype.hasOwnProperty.call(o, k)) ar[ar.length] = k;
            return ar;
        };
        return ownKeys(o);
    };
    return function (mod) {
        if (mod && mod.__esModule) return mod;
        var result = {};
        if (mod != null) for (var k = ownKeys(mod), i = 0; i < k.length; i++) if (k[i] !== "default") __createBinding(result, mod, k[i]);
        __setModuleDefault(result, mod);
        return result;
    };
})();
Object.defineProperty(exports, "__esModule", { value: true });
exports.AppModule = void 0;
const common_1 = require("@nestjs/common");
const config_1 = require("@nestjs/config");
const core_1 = require("@nestjs/core");
const throttler_1 = require("@nestjs/throttler");
const configuration_1 = __importStar(require("./config/configuration"));
const database_module_1 = require("./database/database.module");
const health_controller_1 = require("./api/health.controller");
const jwt_auth_guard_1 = require("./common/guards/jwt-auth.guard");
const roles_guard_1 = require("./common/guards/roles.guard");
const device_auth_guard_1 = require("./common/guards/device-auth.guard");
const ai_profiles_module_1 = require("./modules/ai-profiles/ai-profiles.module");
const ai_module_1 = require("./modules/ai/ai.module");
const ai_providers_module_1 = require("./modules/ai-providers/ai-providers.module");
const api_keys_module_1 = require("./modules/api-keys/api-keys.module");
const auth_module_1 = require("./modules/auth/auth.module");
const conversations_module_1 = require("./modules/conversations/conversations.module");
const devices_module_1 = require("./modules/devices/devices.module");
const firmware_ota_module_1 = require("./modules/firmware-ota/firmware-ota.module");
const logs_module_1 = require("./modules/logs/logs.module");
const monitoring_module_1 = require("./modules/monitoring/monitoring.module");
const quotas_module_1 = require("./modules/quotas/quotas.module");
const system_settings_module_1 = require("./modules/system-settings/system-settings.module");
const users_module_1 = require("./modules/users/users.module");
const web_chat_module_1 = require("./modules/web-chat/web-chat.module");
const internal_api_module_1 = require("./modules/internal-api/internal-api.module");
const pairing_module_1 = require("./modules/pairing/pairing.module");
const recovery_module_1 = require("./modules/device-recovery/recovery.module");
const personal_assistant_module_1 = require("./modules/personal-assistant/personal-assistant.module");
const calendar_module_1 = require("./modules/calendar/calendar.module");
let AppModule = class AppModule {
};
exports.AppModule = AppModule;
exports.AppModule = AppModule = __decorate([
    (0, common_1.Module)({
        imports: [
            config_1.ConfigModule.forRoot({
                isGlobal: true,
                envFilePath: '.env',
                ignoreEnvFile: process.env.NODE_ENV === 'test' && process.env.MYSQL_INTEGRATION_TESTS === 'true'
                    && process.env.DB_NAME === 'aiva_pa01_voice_clone',
                load: [configuration_1.default],
                validate: configuration_1.validateEnvironment,
            }),
            throttler_1.ThrottlerModule.forRoot([{ name: 'default', ttl: 60_000, limit: 100 }]),
            database_module_1.DatabaseModule,
            pairing_module_1.PairingModule,
            auth_module_1.AuthModule,
            users_module_1.UsersModule,
            devices_module_1.DevicesModule,
            conversations_module_1.ConversationsModule,
            web_chat_module_1.WebChatModule,
            ai_providers_module_1.AiProvidersModule,
            ai_profiles_module_1.AiProfilesModule,
            ai_module_1.AiModule,
            api_keys_module_1.ApiKeysModule,
            quotas_module_1.QuotasModule,
            firmware_ota_module_1.FirmwareOtaModule,
            logs_module_1.LogsModule,
            monitoring_module_1.MonitoringModule,
            system_settings_module_1.SystemSettingsModule,
            internal_api_module_1.InternalApiModule,
            recovery_module_1.RecoveryModule,
            personal_assistant_module_1.PersonalAssistantModule,
            calendar_module_1.CalendarModule,
        ],
        controllers: [health_controller_1.HealthController],
        providers: [
            { provide: core_1.APP_GUARD, useClass: throttler_1.ThrottlerGuard },
            { provide: core_1.APP_GUARD, useClass: jwt_auth_guard_1.JwtAuthGuard },
            { provide: core_1.APP_GUARD, useClass: roles_guard_1.RolesGuard },
            { provide: core_1.APP_GUARD, useClass: device_auth_guard_1.DeviceAuthGuard },
        ],
    })
], AppModule);
//# sourceMappingURL=app.module.js.map