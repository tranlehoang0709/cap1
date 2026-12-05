"use strict";
var __decorate = (this && this.__decorate) || function (decorators, target, key, desc) {
    var c = arguments.length, r = c < 3 ? target : desc === null ? desc = Object.getOwnPropertyDescriptor(target, key) : desc, d;
    if (typeof Reflect === "object" && typeof Reflect.decorate === "function") r = Reflect.decorate(decorators, target, key, desc);
    else for (var i = decorators.length - 1; i >= 0; i--) if (d = decorators[i]) r = (c < 3 ? d(r) : c > 3 ? d(target, key, r) : d(target, key)) || r;
    return c > 3 && r && Object.defineProperty(target, key, r), r;
};
Object.defineProperty(exports, "__esModule", { value: true });
exports.AiProvidersModule = void 0;
const common_1 = require("@nestjs/common");
const database_module_1 = require("../../database/database.module");
const ai_providers_repository_1 = require("./ai-providers.repository");
const ai_providers_service_1 = require("./ai-providers.service");
const secret_encryption_service_1 = require("../api-keys/secret-encryption.service");
const ai_guards_1 = require("./ai.guards");
const ai_profiles_controller_1 = require("../ai-profiles/ai-profiles.controller");
const users_module_1 = require("../users/users.module");
const user_pairing_guard_1 = require("../pairing/user-pairing.guard");
const personal_assistant_module_1 = require("../personal-assistant/personal-assistant.module");
let AiProvidersModule = class AiProvidersModule {
};
exports.AiProvidersModule = AiProvidersModule;
exports.AiProvidersModule = AiProvidersModule = __decorate([
    (0, common_1.Module)({ imports: [database_module_1.DatabaseModule, users_module_1.UsersModule, personal_assistant_module_1.PersonalAssistantModule], controllers: [ai_profiles_controller_1.InternalAIConfigController, ai_profiles_controller_1.AiProfilesController],
        providers: [ai_providers_repository_1.AiProvidersRepository, ai_providers_service_1.AiProvidersService, secret_encryption_service_1.SecretEncryptionService, ai_guards_1.InternalAIConfigGuard, user_pairing_guard_1.UserPairingGuard],
        exports: [ai_providers_service_1.AiProvidersService] })
], AiProvidersModule);
//# sourceMappingURL=ai-providers.module.js.map