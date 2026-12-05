"use strict";
var __decorate = (this && this.__decorate) || function (decorators, target, key, desc) {
    var c = arguments.length, r = c < 3 ? target : desc === null ? desc = Object.getOwnPropertyDescriptor(target, key) : desc, d;
    if (typeof Reflect === "object" && typeof Reflect.decorate === "function") r = Reflect.decorate(decorators, target, key, desc);
    else for (var i = decorators.length - 1; i >= 0; i--) if (d = decorators[i]) r = (c < 3 ? d(r) : c > 3 ? d(target, key, r) : d(target, key)) || r;
    return c > 3 && r && Object.defineProperty(target, key, r), r;
};
var __metadata = (this && this.__metadata) || function (k, v) {
    if (typeof Reflect === "object" && typeof Reflect.metadata === "function") return Reflect.metadata(k, v);
};
Object.defineProperty(exports, "__esModule", { value: true });
exports.InternalAIConfigGuard = exports.AIActorGuard = void 0;
const common_1 = require("@nestjs/common");
const config_1 = require("@nestjs/config");
const node_crypto_1 = require("node:crypto");
const access_role_guard_1 = require("../auth/access-role.guard");
const users_service_1 = require("../users/users.service");
let AIActorGuard = class AIActorGuard extends access_role_guard_1.AccessRoleGuard {
    constructor(config, users) { super(config, users); }
};
exports.AIActorGuard = AIActorGuard;
exports.AIActorGuard = AIActorGuard = __decorate([
    (0, common_1.Injectable)(),
    __metadata("design:paramtypes", [config_1.ConfigService, users_service_1.UsersService])
], AIActorGuard);
let InternalAIConfigGuard = class InternalAIConfigGuard {
    config;
    constructor(config) {
        this.config = config;
    }
    canActivate(context) {
        const value = context.switchToHttp().getRequest().headers.authorization;
        const token = typeof value === 'string' && value.length <= 1024 ? /^Bearer ([A-Za-z0-9_-]{43,128})$/.exec(value)?.[1] : undefined;
        const expected = this.config.get('AI_CONFIG_SERVICE_TOKEN');
        if (!expected || !/^[A-Za-z0-9_-]{43,128}$/.test(expected) || !token || !(0, node_crypto_1.timingSafeEqual)((0, node_crypto_1.createHash)('sha256').update(expected).digest(), (0, node_crypto_1.createHash)('sha256').update(token).digest())) {
            throw new common_1.UnauthorizedException({ allowed: false, reason: 'SERVICE_UNAUTHORIZED' });
        }
        if (this.config.get('AI_CONFIG_CONTRACT_APPROVED') !== 'true')
            throw new common_1.ForbiddenException({ allowed: false, reason: 'CONTRACT_NOT_APPROVED' });
        return true;
    }
};
exports.InternalAIConfigGuard = InternalAIConfigGuard;
exports.InternalAIConfigGuard = InternalAIConfigGuard = __decorate([
    (0, common_1.Injectable)(),
    __metadata("design:paramtypes", [config_1.ConfigService])
], InternalAIConfigGuard);
//# sourceMappingURL=ai.guards.js.map