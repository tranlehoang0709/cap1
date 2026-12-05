"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.AccessRoleGuard = void 0;
const common_1 = require("@nestjs/common");
const node_crypto_1 = require("node:crypto");
const users_errors_1 = require("../users/users.errors");
class AccessRoleGuard {
    config;
    users;
    requiredRole;
    constructor(config, users, requiredRole) {
        this.config = config;
        this.users = users;
        this.requiredRole = requiredRole;
    }
    async canActivate(context) {
        const request = context.switchToHttp().getRequest();
        const legacy = this.config.get('ADMIN_ACCESS_JWT_SECRET');
        const secret = legacy ?? this.config.get('auth.accessTokenSecret');
        const issuer = legacy ? this.config.get('ADMIN_ACCESS_JWT_ISSUER') : 'aiva-iot';
        const audience = legacy ? this.config.get('ADMIN_ACCESS_JWT_AUDIENCE') : 'aiva-api';
        const authorization = request.headers.authorization;
        let subject;
        try {
            if (!secret || Buffer.byteLength(secret) < 32 || !issuer || !audience
                || typeof authorization !== 'string' || authorization.length > 8192)
                throw new Error();
            const match = /^Bearer ([A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+)$/.exec(authorization);
            if (!match)
                throw new Error();
            const [header, payload, signature] = match[1].split('.');
            const metadata = JSON.parse(Buffer.from(header, 'base64url').toString('utf8'));
            if (metadata.alg !== 'HS256' || metadata.typ !== 'JWT' || metadata.crit !== undefined)
                throw new Error();
            const expected = (0, node_crypto_1.createHmac)('sha256', secret).update(`${header}.${payload}`).digest();
            const actual = Buffer.from(signature, 'base64url');
            if (actual.length !== expected.length || !(0, node_crypto_1.timingSafeEqual)(actual, expected))
                throw new Error();
            const claims = JSON.parse(Buffer.from(payload, 'base64url').toString('utf8'));
            if (!legacy && claims.typ !== 'access')
                throw new Error();
            const now = Math.floor(Date.now() / 1000);
            if (!Number.isSafeInteger(claims.exp) || claims.exp <= now
                || (claims.nbf !== undefined && (!Number.isSafeInteger(claims.nbf) || claims.nbf > now))
                || claims.iss !== issuer || claims.aud !== audience
                || typeof claims.sub !== 'string' || !/^[1-9]\d{0,18}$/.test(claims.sub)
                || BigInt(claims.sub) > 9223372036854775807n)
                throw new Error();
            subject = claims.sub;
        }
        catch {
            throw new common_1.UnauthorizedException('A valid access token is required');
        }
        let verifiedRole;
        try {
            const eligibility = await this.users.canLogin(subject);
            const role = await this.users.getUserRole(subject);
            if (!eligibility.allowed || (this.requiredRole && role !== this.requiredRole))
                throw new common_1.ForbiddenException('Active verified account with the required role is required');
            verifiedRole = role;
        }
        catch (error) {
            if (error instanceof users_errors_1.UsersServiceError && error.code !== 'DATABASE_ERROR') {
                throw new common_1.ForbiddenException('Active verified account with the required role is required');
            }
            throw error;
        }
        request.currentUser = { userId: subject, role: verifiedRole };
        return true;
    }
}
exports.AccessRoleGuard = AccessRoleGuard;
//# sourceMappingURL=access-role.guard.js.map