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
exports.SecretEncryptionService = void 0;
const common_1 = require("@nestjs/common");
const config_1 = require("@nestjs/config");
const node_crypto_1 = require("node:crypto");
let SecretEncryptionService = class SecretEncryptionService {
    config;
    constructor(config) {
        this.config = config;
    }
    key() {
        const encoded = this.config.get('AI_SECRET_KEY_BASE64');
        const id = this.config.get('AI_SECRET_KEY_ID');
        if (!encoded || !/^[A-Za-z0-9+/]{43}=$/.test(encoded) || !id || !/^[A-Za-z0-9_-]{1,32}$/.test(id)) {
            throw new common_1.ConflictException('SECRET_ENCRYPTION_NOT_CONFIGURED');
        }
        const key = Buffer.from(encoded, 'base64');
        if (key.length !== 32)
            throw new common_1.ConflictException('SECRET_ENCRYPTION_NOT_CONFIGURED');
        return { key, id };
    }
    encrypt(secret, context) {
        const { key, id } = this.key();
        const iv = (0, node_crypto_1.randomBytes)(12);
        const cipher = (0, node_crypto_1.createCipheriv)('aes-256-gcm', key, iv);
        cipher.setAAD(Buffer.from(`v1:${id}:${context}`));
        const ciphertext = Buffer.concat([cipher.update(secret, 'utf8'), cipher.final()]);
        return ['v1', id, iv.toString('base64url'), cipher.getAuthTag().toString('base64url'), ciphertext.toString('base64url')].join('.');
    }
    decrypt(envelope, context) {
        const { key, id } = this.key();
        try {
            const parts = envelope.split('.');
            if (parts.length !== 5 || parts[0] !== 'v1' || parts[1] !== id)
                throw new Error();
            const iv = Buffer.from(parts[2], 'base64url');
            const tag = Buffer.from(parts[3], 'base64url');
            if (iv.length !== 12 || tag.length !== 16)
                throw new Error();
            const decipher = (0, node_crypto_1.createDecipheriv)('aes-256-gcm', key, iv);
            decipher.setAAD(Buffer.from(`v1:${id}:${context}`));
            decipher.setAuthTag(tag);
            return Buffer.concat([decipher.update(Buffer.from(parts[4], 'base64url')), decipher.final()]).toString('utf8');
        }
        catch {
            throw new common_1.ConflictException('CREDENTIAL_UNAVAILABLE');
        }
    }
};
exports.SecretEncryptionService = SecretEncryptionService;
exports.SecretEncryptionService = SecretEncryptionService = __decorate([
    (0, common_1.Injectable)(),
    __metadata("design:paramtypes", [config_1.ConfigService])
], SecretEncryptionService);
//# sourceMappingURL=secret-encryption.service.js.map