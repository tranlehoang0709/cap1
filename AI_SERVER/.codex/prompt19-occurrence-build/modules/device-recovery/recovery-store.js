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
exports.RecoveryStore = void 0;
const common_1 = require("@nestjs/common");
const config_1 = require("@nestjs/config");
const promises_1 = require("node:fs/promises");
const node_path_1 = require("node:path");
const node_crypto_1 = require("node:crypto");
const secret_encryption_service_1 = require("../api-keys/secret-encryption.service");
let RecoveryStore = class RecoveryStore {
    config;
    encryption;
    constructor(config, encryption) {
        this.config = config;
        this.encryption = encryption;
    }
    async directory() {
        const root = this.config.get('RECOVERY_BACKUP_DIRECTORY');
        if (this.config.get('RECOVERY_STORAGE_APPROVED') !== 'true' || !root || !(0, node_path_1.isAbsolute)(root))
            throw new common_1.ConflictException('RECOVERY_STORAGE_NOT_CONFIGURED');
        const resolved = await (0, promises_1.realpath)(root);
        if (!(await (0, promises_1.stat)(resolved)).isDirectory())
            throw new common_1.ConflictException('RECOVERY_STORAGE_NOT_CONFIGURED');
        return resolved;
    }
    name(uri) { const match = /^recovery-file:([a-f0-9-]{36}\.enc)$/.exec(uri); if (!match)
        throw new common_1.ConflictException('INVALID_BACKUP_REFERENCE'); return match[1]; }
    async createRecoveryBackup(content, operationId) {
        const root = await this.directory();
        const name = `${(0, node_crypto_1.randomUUID)()}.enc`;
        const envelope = this.encryption.encrypt(JSON.stringify(content), `RECOVERY:${content.deviceId}:${operationId}`);
        const bytes = Buffer.from(envelope, 'utf8');
        const checksum = (0, node_crypto_1.createHash)('sha256').update(bytes).digest('hex');
        const file = await (0, promises_1.open)((0, node_path_1.join)(root, name), 'wx', 0o600);
        try {
            await file.writeFile(bytes);
            await file.sync();
        }
        finally {
            await file.close();
        }
        if (process.platform !== 'win32') {
            const directory = await (0, promises_1.open)(root, 'r');
            try {
                await directory.sync();
            }
            finally {
                await directory.close();
            }
        }
        if ((0, node_crypto_1.createHash)('sha256').update(await (0, promises_1.readFile)((0, node_path_1.join)(root, name))).digest('hex') !== checksum)
            throw new common_1.ConflictException('BACKUP_DURABILITY_CHECK_FAILED');
        return { uri: `recovery-file:${name}`, checksum, keyRef: envelope.split('.')[1] };
    }
    async read(backup, deviceId, operationId) {
        const bytes = await (0, promises_1.readFile)((0, node_path_1.join)(await this.directory(), this.name(backup.uri)));
        if (bytes.length > 65536 || (0, node_crypto_1.createHash)('sha256').update(bytes).digest('hex') !== backup.checksum)
            throw new common_1.ConflictException('BACKUP_INTEGRITY_FAILED');
        const envelope = bytes.toString('utf8');
        if (envelope.split('.')[1] !== backup.keyRef)
            throw new common_1.ConflictException('BACKUP_INTEGRITY_FAILED');
        return JSON.parse(this.encryption.decrypt(envelope, `RECOVERY:${deviceId}:${operationId}`));
    }
    async remove(uri) {
        const path = (0, node_path_1.join)(await this.directory(), this.name(uri));
        try {
            await (0, promises_1.unlink)(path);
        }
        catch (error) {
            if (error.code !== 'ENOENT')
                throw error;
        }
    }
    async orphanCandidates(now) {
        const root = await this.directory();
        const result = [];
        for (const name of await (0, promises_1.readdir)(root)) {
            if (!/^[a-f0-9-]{36}\.enc$/.test(name))
                continue;
            const info = await (0, promises_1.stat)((0, node_path_1.join)(root, name));
            if (info.isFile() && info.mtimeMs <= now.getTime() - 7 * 86400000)
                result.push(`recovery-file:${name}`);
        }
        return result;
    }
};
exports.RecoveryStore = RecoveryStore;
exports.RecoveryStore = RecoveryStore = __decorate([
    (0, common_1.Injectable)(),
    __metadata("design:paramtypes", [config_1.ConfigService, secret_encryption_service_1.SecretEncryptionService])
], RecoveryStore);
//# sourceMappingURL=recovery-store.js.map