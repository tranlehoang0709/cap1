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
exports.DevicesService = void 0;
const node_crypto_1 = require("node:crypto");
const common_1 = require("@nestjs/common");
const devices_repository_1 = require("./devices.repository");
const devices_errors_1 = require("./devices.errors");
const pairing_service_1 = require("../pairing/pairing.service");
let DevicesService = class DevicesService {
    repository;
    pairing;
    constructor(repository, pairing) {
        this.repository = repository;
        this.pairing = pairing;
    }
    async register(uid, name, model, actorId = null) {
        try {
            return await this.repository.transaction(async (repo) => {
                const device = await repo.createDevice(uid.trim(), name?.trim() || null, model?.trim() || null);
                await repo.audit(actorId, 'DEVICE_REGISTERED', device.id, { device_uid: device.device_uid });
                const code = await this.issuePairingCode(repo, actorId, device.id, 10);
                return { ...device, ...code };
            });
        }
        catch (error) {
            if (this.duplicate(error))
                throw new devices_errors_1.DevicesServiceError('INVALID_INPUT', 'Device UID is already registered');
            throw error;
        }
    }
    async list(userId, page, limit) { return this.wrap(() => this.repository.listDevices(userId, page, limit)); }
    async getOwned(userId, deviceId) { const device = await this.repository.findOwnedByUser(deviceId, userId); if (!device)
        throw new devices_errors_1.DevicesServiceError('DEVICE_NOT_OWNED', 'Device is not owned by this user'); return device; }
    async rename(userId, deviceId, name) {
        return this.repository.transaction(async (repo) => {
            const device = await repo.findOwnedByUser(deviceId, userId, true);
            if (!device)
                throw new devices_errors_1.DevicesServiceError('DEVICE_NOT_OWNED', 'Device is not owned by this user');
            const updated = await repo.updateName(deviceId, name.trim());
            await repo.audit(userId, 'DEVICE_RENAMED', deviceId, { display_name: updated.display_name });
            return updated;
        });
    }
    async createPairingCode(actorId, deviceId, ttlMinutes) {
        return this.repository.transaction(async (repo) => {
            const device = await repo.findById(deviceId, true);
            if (!device)
                throw new devices_errors_1.DevicesServiceError('DEVICE_NOT_FOUND', 'Device was not found');
            if (device.lifecycle_status !== 'available')
                throw new devices_errors_1.DevicesServiceError('DEVICE_NOT_AVAILABLE', 'Only available devices can receive a pairing code');
            return this.issuePairingCode(repo, actorId, deviceId, ttlMinutes);
        });
    }
    async issuePairingCode(repo, actorId, deviceId, ttlMinutes) {
        await repo.assertPairingReady(deviceId);
        const code = (0, node_crypto_1.randomBytes)(24).toString('base64url');
        const expiresAt = new Date(Date.now() + ttlMinutes * 60_000);
        await repo.createPairingCode(deviceId, this.hash(code), expiresAt);
        await repo.audit(actorId, 'DEVICE_PAIRING_CODE_ISSUED', deviceId, { expires_at: expiresAt.toISOString() });
        return { pairing_code: code, expires_at: expiresAt };
    }
    async requestPairing(userId, code) {
        const result = await this.pairing.createPairingRequest({ userId, role: 'USER' }, { pairingCode: code });
        return this.requestRecord(result.id);
    }
    async requestRecord(id) {
        const request = await this.repository.findRequestById(id);
        if (!request)
            throw new Error('Pairing request disappeared');
        return request;
    }
    async listRequests(userId, page, limit) { return this.wrap(() => this.repository.listRequests(userId, page, limit)); }
    async reviewPairing(adminId, requestId, approved, note) {
        const actor = { userId: adminId, role: 'ADMIN' };
        const body = note === undefined ? {} : { reviewNote: note };
        if (approved)
            await this.pairing.approvePairing(requestId, actor, body);
        else
            await this.pairing.rejectPairing(requestId, actor, body);
        return this.requestRecord(requestId);
    }
    async unlink(_userId, _deviceId) {
        throw new common_1.ForbiddenException({
            error: 'ADMIN_RECOVERY_REQUIRED',
            message: 'Direct unlink is disabled. An Admin must use POST /admin/devices/{id}/revoke and wait for confirmed reset.',
        });
    }
    async issueCredential(actorId, deviceId) {
        return this.repository.transaction(async (repo) => {
            const device = await repo.findById(deviceId, true);
            if (!device)
                throw new devices_errors_1.DevicesServiceError('DEVICE_NOT_FOUND', 'Device was not found');
            await repo.assertCredentialReady(deviceId);
            const credential = (0, node_crypto_1.randomBytes)(32).toString('base64url');
            await repo.issueCredential(deviceId, this.hash(credential));
            await repo.audit(actorId, 'DEVICE_CREDENTIAL_ISSUED', deviceId, {});
            return { credential };
        });
    }
    async verifyCredential(credential) {
        const found = await this.wrap(() => this.repository.findCredential(this.hash(credential)));
        if (!found)
            throw new devices_errors_1.DevicesServiceError('CREDENTIAL_INVALID', 'Device credential is invalid or revoked');
        return { deviceId: found.device_id, deviceUid: found.device_uid };
    }
    async ownerForDevice(deviceId) {
        return this.repository.findActiveOwner(deviceId);
    }
    async heartbeat(principal, battery, rssi, heap) {
        return this.repository.transaction(async (repo) => {
            const device = await repo.recordHeartbeat(principal.deviceId, battery ?? null, rssi ?? null, heap ?? null);
            await repo.audit(null, 'DEVICE_HEARTBEAT', principal.deviceId, { battery_percent: battery ?? null, wifi_rssi: rssi ?? null });
            return device;
        });
    }
    hash(value) { return (0, node_crypto_1.createHash)('sha256').update(value).digest('hex'); }
    async wrap(work) { try {
        return await work();
    }
    catch (error) {
        if (error instanceof devices_errors_1.DevicesServiceError)
            throw error;
        throw this.databaseError(error);
    } }
    databaseError(error) { return new devices_errors_1.DevicesServiceError('DATABASE_ERROR', 'A database operation failed'); }
    duplicate(error) { return Boolean(error && typeof error === 'object' && 'code' in error && error.code === 'ER_DUP_ENTRY'); }
};
exports.DevicesService = DevicesService;
exports.DevicesService = DevicesService = __decorate([
    (0, common_1.Injectable)(),
    __metadata("design:paramtypes", [devices_repository_1.DevicesRepository, pairing_service_1.PairingService])
], DevicesService);
//# sourceMappingURL=devices.service.js.map