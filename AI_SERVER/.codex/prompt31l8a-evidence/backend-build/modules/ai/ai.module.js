"use strict";
var __decorate = (this && this.__decorate) || function (decorators, target, key, desc) {
    var c = arguments.length, r = c < 3 ? target : desc === null ? desc = Object.getOwnPropertyDescriptor(target, key) : desc, d;
    if (typeof Reflect === "object" && typeof Reflect.decorate === "function") r = Reflect.decorate(decorators, target, key, desc);
    else for (var i = decorators.length - 1; i >= 0; i--) if (d = decorators[i]) r = (c < 3 ? d(r) : c > 3 ? d(target, key, r) : d(target, key)) || r;
    return c > 3 && r && Object.defineProperty(target, key, r), r;
};
Object.defineProperty(exports, "__esModule", { value: true });
exports.AiModule = void 0;
const common_1 = require("@nestjs/common");
const database_module_1 = require("../../database/database.module");
const secret_cipher_service_1 = require("../../common/crypto/secret-cipher.service");
const ai_controller_1 = require("./ai.controller");
const ai_repository_1 = require("./ai.repository");
const ai_service_1 = require("./ai.service");
const auth_module_1 = require("../auth/auth.module");
let AiModule = class AiModule {
};
exports.AiModule = AiModule;
exports.AiModule = AiModule = __decorate([
    (0, common_1.Module)({ imports: [database_module_1.DatabaseModule, auth_module_1.AuthModule], controllers: [ai_controller_1.AiController], providers: [ai_repository_1.AiRepository, ai_service_1.AiService, secret_cipher_service_1.SecretCipherService], exports: [ai_service_1.AiService] })
], AiModule);
//# sourceMappingURL=ai.module.js.map