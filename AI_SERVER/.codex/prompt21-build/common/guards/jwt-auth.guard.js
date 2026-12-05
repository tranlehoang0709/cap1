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
exports.JwtAuthGuard = void 0;
const common_1 = require("@nestjs/common");
const config_1 = require("@nestjs/config");
const core_1 = require("@nestjs/core");
const jwt_1 = require("@nestjs/jwt");
const public_decorator_1 = require("../decorators/public.decorator");
const device_auth_decorator_1 = require("../decorators/device-auth.decorator");
const users_service_1 = require("../../modules/users/users.service");
let JwtAuthGuard = class JwtAuthGuard {
    reflector;
    jwt;
    config;
    users;
    constructor(reflector, jwt, config, users) {
        this.reflector = reflector;
        this.jwt = jwt;
        this.config = config;
        this.users = users;
    }
    async canActivate(context) {
        if (this.reflector.getAllAndOverride(public_decorator_1.IS_PUBLIC_KEY, [context.getHandler(), context.getClass()])
            || this.reflector.getAllAndOverride(device_auth_decorator_1.IS_DEVICE_AUTH_KEY, [context.getHandler(), context.getClass()]))
            return true;
        const request = context.switchToHttp().getRequest();
        const [scheme, token] = (request.headers.authorization ?? '').split(' ');
        if (scheme?.toLowerCase() !== 'bearer' || !token)
            throw new common_1.UnauthorizedException('Authentication required');
        try {
            const payload = await this.jwt.verifyAsync(token, {
                secret: this.config.getOrThrow('auth.accessTokenSecret'), issuer: 'aiva-iot', audience: 'aiva-api',
            });
            if (payload.typ !== 'access' || !payload.sub)
                throw new Error('Invalid token type');
            const [user, role] = await Promise.all([this.users.getUserById(payload.sub), this.users.getUserRole(payload.sub)]);
            if (user.status !== 'active' || !user.email_verified_at)
                throw new Error('Account is not active');
            request.user = { id: user.id, email: user.email, display_name: user.display_name, role };
            return true;
        }
        catch {
            throw new common_1.UnauthorizedException('Invalid or expired access token');
        }
    }
};
exports.JwtAuthGuard = JwtAuthGuard;
exports.JwtAuthGuard = JwtAuthGuard = __decorate([
    (0, common_1.Injectable)(),
    __metadata("design:paramtypes", [core_1.Reflector,
        jwt_1.JwtService,
        config_1.ConfigService,
        users_service_1.UsersService])
], JwtAuthGuard);
//# sourceMappingURL=jwt-auth.guard.js.map