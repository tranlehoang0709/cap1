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
exports.ResetSourceGuard = void 0;
const common_1 = require("@nestjs/common");
const config_1 = require("@nestjs/config");
const node_crypto_1 = require("node:crypto");
let ResetSourceGuard = class ResetSourceGuard {
    config;
    constructor(config) {
        this.config = config;
    }
    canActivate(context) {
        const header = context.switchToHttp().getRequest().headers.authorization;
        const token = typeof header === 'string' && header.length <= 1024 ? /^Bearer ([A-Za-z0-9_-]{43,128})$/.exec(header)?.[1] : undefined;
        const expected = this.config.get('DEVICE_RESET_SERVICE_TOKEN');
        if (!token || !expected || !/^[A-Za-z0-9_-]{43,128}$/.test(expected) || !(0, node_crypto_1.timingSafeEqual)((0, node_crypto_1.createHash)('sha256').update(token).digest(), (0, node_crypto_1.createHash)('sha256').update(expected).digest()))
            throw new common_1.UnauthorizedException({ reason: 'SERVICE_UNAUTHORIZED' });
        if (this.config.get('RESET_CONTRACT_APPROVED') !== 'true')
            throw new common_1.ForbiddenException({ reason: 'RESET_CONTRACT_NOT_APPROVED' });
        return true;
    }
};
exports.ResetSourceGuard = ResetSourceGuard;
exports.ResetSourceGuard = ResetSourceGuard = __decorate([
    (0, common_1.Injectable)(),
    __metadata("design:paramtypes", [config_1.ConfigService])
], ResetSourceGuard);
//# sourceMappingURL=reset-source.guard.js.map