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
exports.MemoryConfirmationService = void 0;
const common_1 = require("@nestjs/common");
const config_1 = require("@nestjs/config");
const node_crypto_1 = require("node:crypto");
let MemoryConfirmationService = class MemoryConfirmationService {
    config;
    consumed = new Set();
    constructor(config) {
        this.config = config;
    }
    async verifyAndConsume(proof, binding) {
        const secret = this.config.get('toolExecution.voiceMutationSecret');
        if (!secret)
            return false;
        if (binding.expiresAt && (!Number.isFinite(Date.parse(binding.expiresAt)) ||
            Date.parse(binding.expiresAt) <= Date.now() || Date.parse(binding.expiresAt) > Date.now() + 300_000))
            return false;
        const payload = JSON.stringify(binding, Object.keys(binding).sort());
        const expected = (0, node_crypto_1.createHmac)('sha256', secret).update(payload).digest('base64url');
        if (!/^[A-Za-z0-9_-]{43,128}$/.test(proof) || proof.length !== expected.length)
            return false;
        const valid = (0, node_crypto_1.timingSafeEqual)(Buffer.from(proof), Buffer.from(expected));
        if (!valid || this.consumed.has(proof))
            return false;
        this.consumed.add(proof);
        return true;
    }
};
exports.MemoryConfirmationService = MemoryConfirmationService;
exports.MemoryConfirmationService = MemoryConfirmationService = __decorate([
    (0, common_1.Injectable)(),
    __metadata("design:paramtypes", [config_1.ConfigService])
], MemoryConfirmationService);
//# sourceMappingURL=memory-confirmation.service.js.map