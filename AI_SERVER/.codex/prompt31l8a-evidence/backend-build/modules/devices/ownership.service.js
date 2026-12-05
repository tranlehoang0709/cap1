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
var __param = (this && this.__param) || function (paramIndex, decorator) {
    return function (target, key) { decorator(target, key, paramIndex); }
};
var OwnershipService_1;
Object.defineProperty(exports, "__esModule", { value: true });
exports.OwnershipService = void 0;
const common_1 = require("@nestjs/common");
const config_1 = require("@nestjs/config");
const node_crypto_1 = require("node:crypto");
const device_query_dto_1 = require("./dto/device-query.dto");
const ownership_dto_1 = require("./dto/ownership.dto");
const ownership_repository_1 = require("./ownership.repository");
const heartbeat_dto_1 = require("../monitoring/dto/heartbeat.dto");
const memory_update_dto_1 = require("./dto/memory-update.dto");
const memory_update_content_1 = require("./memory-update-content");
const memory_update_confirmation_1 = require("./memory-update-confirmation");
let OwnershipService = OwnershipService_1 = class OwnershipService {
    repository;
    config;
    memoryUpdateVerifier;
    logger = new common_1.Logger(OwnershipService_1.name);
    constructor(repository, config, memoryUpdateVerifier) {
        this.repository = repository;
        this.config = config;
        this.memoryUpdateVerifier = memoryUpdateVerifier;
    }
    user(actor) {
        if (!actor || actor.role !== 'USER')
            throw new common_1.ForbiddenException('USER role required');
        return (0, device_query_dto_1.deviceId)(actor.userId);
    }
    async getUserDevices(actor) {
        const userId = this.user(actor);
        return this.database(async () => { const devices = await this.repository.getUserDevices(userId); return { devices, total: devices.length }; });
    }
    async canAccessDashboard(actor) {
        const userId = this.user(actor);
        return this.database(async () => {
            const allowed = await this.repository.canAccessDashboard(userId);
            return { allowed, reason: allowed ? null : 'NO_APPROVED_DEVICE' };
        });
    }
    async verifyOwnershipInTransaction(tx, userId, id) {
        const device = await tx.devices.findDeviceById(id);
        if (!device)
            throw new common_1.NotFoundException('Device not found');
        const assignment = await tx.devices.getActiveAssignment(id);
        if (!assignment || assignment.userId !== userId)
            throw new common_1.NotFoundException('Device not found');
        const user = await tx.devices.users.findByIdForUpdate(userId);
        const roles = user ? await tx.devices.users.findUserRoles(userId) : [];
        if (!user || user.status !== 'active' || user.email_verified_at === null || roles.length !== 1 || roles[0].code !== 'USER') {
            throw new common_1.ForbiddenException('Active verified USER required');
        }
        const owned = await tx.verifyDeviceOwnership(userId, id);
        if (!owned)
            throw new common_1.ConflictException('Device access is blocked');
        return owned;
    }
    async verifyDeviceOwnership(actor, input) {
        const userId = this.user(actor);
        const id = (0, device_query_dto_1.deviceId)(input);
        return this.database(() => this.repository.withTransaction(tx => this.verifyOwnershipInTransaction(tx, userId, id)));
    }
    async renameUserDevice(actor, input, body) {
        const userId = this.user(actor);
        const id = (0, device_query_dto_1.deviceId)(input);
        const name = (0, ownership_dto_1.renameInput)(body);
        return this.database(() => this.repository.withTransaction(async (tx) => {
            await this.verifyOwnershipInTransaction(tx, userId, id);
            await tx.renameUserDevice(id, userId, name);
            return { id, displayName: name };
        }));
    }
    async authorizeDeviceConnection(body) {
        if (this.config.get('DEVICE_AUTH_CONTRACT_APPROVED') !== 'true') {
            throw new common_1.ForbiddenException({ allowed: false, reason: 'CONTRACT_NOT_APPROVED' });
        }
        const { deviceUid, credential } = (0, ownership_dto_1.authorizationInput)(body);
        return this.database(() => this.repository.withTransaction(async (tx) => {
            return this.validateAuthorizedDevice(tx, deviceUid, credential);
        }), true);
    }
    async recordDeviceHeartbeat(body) {
        if (this.config.get('DEVICE_AUTH_CONTRACT_APPROVED') !== 'true') {
            throw new common_1.ForbiddenException({ allowed: false, reason: 'CONTRACT_NOT_APPROVED' });
        }
        const input = (0, heartbeat_dto_1.heartbeatInput)(body);
        const timeoutValue = this.config.get('HEARTBEAT_TIMEOUT_SECONDS');
        if (!timeoutValue || !/^[1-9][0-9]*$/.test(timeoutValue) || Number(timeoutValue) > 2147483) {
            throw new common_1.ConflictException('INVALID_HEARTBEAT_TIMEOUT');
        }
        return this.database(() => this.repository.withTransaction(async (tx) => {
            const authorization = await this.validateAuthorizedDevice(tx, input.deviceUid, input.credential, 404);
            const now = await tx.now();
            if (input.observedAt > now)
                throw new common_1.ConflictException('HEARTBEAT_FROM_FUTURE');
            const previous = await tx.presence(authorization.deviceId);
            const stale = now.getTime() - input.observedAt.getTime() >= Number(timeoutValue) * 1000;
            if (stale || previous && input.observedAt <= previous) {
                return { accepted: false, deviceId: authorization.deviceId,
                    lastSeenAt: previous?.toISOString() ?? null, reason: 'STALE_OR_DUPLICATE' };
            }
            await tx.recordHeartbeat(authorization.deviceId, input.observedAt, input.telemetry);
            return { accepted: true, deviceId: authorization.deviceId, lastSeenAt: input.observedAt.toISOString() };
        }), true);
    }
    async reminderReceipt(body) {
        if (this.config.get('DEVICE_AUTH_CONTRACT_APPROVED') !== 'true') {
            throw new common_1.ForbiddenException('CONTRACT_NOT_APPROVED');
        }
        if (!body || typeof body !== 'object' || Array.isArray(body))
            throw new common_1.BadRequestException('INVALID_INPUT');
        const { deviceUid, credential, expectedOwner, reminderId, deliveryId, ...extra } = body;
        if (Object.keys(extra).length)
            throw new common_1.BadRequestException('INVALID_INPUT');
        const proof = (0, ownership_dto_1.authorizationInput)({ deviceUid, credential });
        const expected = (0, device_query_dto_1.deviceId)(expectedOwner);
        const reminder = (0, device_query_dto_1.deviceId)(reminderId);
        const delivery = (0, device_query_dto_1.deviceId)(deliveryId);
        return this.database(() => this.repository.withTransaction(async (tx) => {
            const authorized = await this.validateAuthorizedDevice(tx, proof.deviceUid, proof.credential);
            if (authorized.ownerUserId !== expected)
                throw new common_1.ForbiddenException('DEVICE_ACCESS_DENIED');
            return tx.confirmReminderReceipt(authorized.ownerUserId, authorized.deviceId, reminder, delivery);
        }), true);
    }
    async personalMemory(body, trace = {}) {
        if (this.config.get('DEVICE_AUTH_CONTRACT_APPROVED') !== 'true') {
            throw new common_1.ForbiddenException('CONTRACT_NOT_APPROVED');
        }
        if (!body || typeof body !== 'object' || Array.isArray(body))
            throw new common_1.BadRequestException('INVALID_INPUT');
        const { deviceUid, credential, expectedOwner, write, habitMetadata, ...extra } = body;
        if (Object.keys(extra).length || typeof expectedOwner !== 'string')
            throw new common_1.BadRequestException('INVALID_INPUT');
        const proof = (0, ownership_dto_1.authorizationInput)({ deviceUid, credential });
        const expectedUserId = (0, device_query_dto_1.deviceId)(expectedOwner);
        const values = [];
        if (write !== undefined) {
            if (!write || typeof write !== 'object' || Array.isArray(write))
                throw new common_1.BadRequestException('INVALID_INPUT');
            for (const [key, value] of Object.entries(write)) {
                if (!(key === 'name' || key === 'residence' || /^(preference|habit)\.item\.[0-9a-f]{16}$/.test(key)) || typeof value !== 'string' ||
                    !value.trim() || Array.from(value.trim()).length > 120 || /[\p{Cc}\p{Cf}]/u.test(value)) {
                    throw new common_1.BadRequestException('INVALID_INPUT');
                }
                values.push([key, value.trim()]);
            }
            if (!values.length)
                throw new common_1.BadRequestException('INVALID_INPUT');
        }
        if (habitMetadata !== undefined && (!habitMetadata || typeof habitMetadata !== 'object' || Array.isArray(habitMetadata))) {
            throw new common_1.BadRequestException('INVALID_INPUT');
        }
        const traceId = typeof trace.requestId === 'string' && /^[0-9a-f]{16}$/.test(trace.requestId)
            ? trace.requestId : undefined;
        const sessionRef = typeof trace.sessionRef === 'string' && /^[0-9a-f]{16}$/.test(trace.sessionRef)
            ? trace.sessionRef : undefined;
        const traceEvent = (event, fields = {}) => {
            try {
                this.logger.log(JSON.stringify({ event, request_id: traceId, session_ref: sessionRef, ...fields }));
            }
            catch { }
        };
        const operation = values.length ? 'memory.create' : 'memory.read';
        return this.database(async () => {
            let writeCounts = { insertedCount: 0, updatedCount: 0 };
            try {
                const ownerUserId = await this.repository.withTransaction(async (tx) => {
                    const authorized = await this.validateAuthorizedDevice(tx, proof.deviceUid, proof.credential);
                    if (authorized.ownerUserId !== expectedUserId)
                        throw new common_1.ForbiddenException('DEVICE_ACCESS_DENIED');
                    traceEvent(`${operation}.authenticated`, { owner_bound: true,
                        owner_ref: (0, node_crypto_1.createHash)('sha256').update(authorized.ownerUserId).digest('hex').slice(0, 16),
                        expected_count: values.length });
                    const metadata = body.habitMetadata;
                    writeCounts = await tx.voicePersonalMemory(authorized.ownerUserId, values, metadata && typeof metadata === 'object' ? metadata : undefined);
                    return authorized.ownerUserId;
                });
                traceEvent(`${operation}.transaction_committed`, { ...writeCounts, owner_bound: true });
                const result = await this.repository.readVoicePersonalMemory(ownerUserId, values);
                traceEvent(`${operation}.readback`, { owner_bound: true, consent_valid: result.saved,
                    expected_count: values.length, returned_count: result.items.length,
                    readback_match: result.saved === true });
                return result;
            }
            catch (error) {
                traceEvent(`${operation}.error`, {
                    error_type: error instanceof Error ? error.constructor.name : 'UnknownError',
                    error_category: error instanceof common_1.HttpException ? 'request_rejected' : 'persistence_failure'
                });
                throw error;
            }
        }, true);
    }
    async selectiveMemoryUpdate(body) {
        if (this.config.get('DEVICE_AUTH_CONTRACT_APPROVED') !== 'true') {
            throw new common_1.ForbiddenException('CONTRACT_NOT_APPROVED');
        }
        const input = (0, memory_update_dto_1.memoryUpdateInput)(body);
        const verifier = this.memoryUpdateVerifier;
        if (!verifier)
            throw new common_1.ServiceUnavailableException('MEMORY_CONFIRMATION_UNAVAILABLE');
        return this.database(() => this.repository.withTransaction(async (tx) => {
            const authorized = await this.validateAuthorizedDevice(tx, input.deviceUid, input.credential);
            if (authorized.ownerUserId !== input.expectedOwner)
                throw new common_1.ForbiddenException('DEVICE_ACCESS_DENIED');
            const binding = {
                operation: 'memory.update', ownerId: authorized.ownerUserId, deviceId: authorized.deviceId,
                memoryId: input.memory_id, expectedType: input.expected_memory_type,
                ...(input.expected_updated_at ? { expectedUpdatedAt: input.expected_updated_at } : {}),
                ...(input.expires_at ? { expiresAt: input.expires_at } : {}),
                expectedContent: input.expected_content, newContent: input.new_content,
                newType: (0, memory_update_content_1.memoryTypeForUpdate)(input.expected_memory_type, input.new_content),
            };
            if (await verifier.verifyAndConsume(input.confirmation_proof, binding) !== true) {
                throw new common_1.ForbiddenException('MEMORY_CONFIRMATION_INVALID');
            }
            return tx.updateSelectiveMemory(binding);
        }));
    }
    async selectiveMemoryDelete(body) {
        if (this.config.get('DEVICE_AUTH_CONTRACT_APPROVED') !== 'true') {
            throw new common_1.ForbiddenException('CONTRACT_NOT_APPROVED');
        }
        const input = (0, memory_update_dto_1.memoryDeleteInput)(body);
        const verifier = this.memoryUpdateVerifier;
        if (!verifier)
            throw new common_1.ServiceUnavailableException('MEMORY_CONFIRMATION_UNAVAILABLE');
        return this.database(() => this.repository.withTransaction(async (tx) => {
            const authorized = await this.validateAuthorizedDevice(tx, input.deviceUid, input.credential);
            if (authorized.ownerUserId !== input.expectedOwner)
                throw new common_1.ForbiddenException('DEVICE_ACCESS_DENIED');
            const binding = {
                operation: 'memory.delete', ownerId: authorized.ownerUserId, deviceId: authorized.deviceId,
                memoryId: input.memory_id, expectedType: input.expected_memory_type,
                ...(input.expected_updated_at ? { expectedUpdatedAt: input.expected_updated_at } : {}),
                ...(input.expires_at ? { expiresAt: input.expires_at } : {}),
                expectedContent: input.expected_content,
            };
            if (await verifier.verifyAndConsume(input.confirmation_proof, binding) !== true) {
                throw new common_1.ForbiddenException('MEMORY_CONFIRMATION_INVALID');
            }
            return tx.deleteSelectiveMemory(binding);
        }));
    }
    async validateAuthorizedDevice(tx, deviceUid, credential, unknownDeviceStatus = 401) {
        const hash = (0, node_crypto_1.createHash)('sha256').update(credential, 'utf8').digest('hex');
        const id = await tx.findDeviceIdByUid(deviceUid);
        if (!id && unknownDeviceStatus === 404)
            throw new common_1.NotFoundException('Device not found');
        if (!id || !await tx.devices.findDeviceById(id)
            || !await tx.validateDeviceCredential(id, hash)) {
            throw new common_1.UnauthorizedException({ allowed: false, reason: 'DEVICE_UNAUTHORIZED' });
        }
        const assignment = await tx.devices.getActiveAssignment(id);
        if (!assignment)
            throw new common_1.ForbiddenException({ allowed: false, reason: 'DEVICE_ACCESS_DENIED' });
        const owner = await tx.devices.users.findByIdForUpdate(assignment.userId);
        const roles = owner ? await tx.devices.users.findUserRoles(assignment.userId) : [];
        if (!owner || owner.status !== 'active' || owner.email_verified_at === null
            || roles.length !== 1 || roles[0].code !== 'USER'
            || !await tx.verifyDeviceOwnership(assignment.userId, id)) {
            throw new common_1.ForbiddenException({ allowed: false, reason: 'DEVICE_ACCESS_DENIED' });
        }
        return { allowed: true, deviceId: id, ownerUserId: assignment.userId };
    }
    async database(operation, internal = false) {
        try {
            return await operation();
        }
        catch (error) {
            if (error instanceof common_1.HttpException)
                throw error;
            const code = error?.code;
            if (['ER_LOCK_DEADLOCK', 'ER_LOCK_WAIT_TIMEOUT'].includes(code ?? '')) {
                throw new common_1.ConflictException(internal ? { allowed: false, reason: 'AUTHORIZATION_RETRY' } : 'Device state changed; refresh before retrying');
            }
            if (internal) {
                const detail = error instanceof Error ? `${error.message}\n${error.stack ?? ''}` : String(code ?? 'unknown');
                this.logger.error(`Device authorization database failure${code ? ` (${code})` : ''}: ${detail}`);
            }
            throw new common_1.InternalServerErrorException(internal ? { allowed: false, reason: 'AUTHORIZATION_UNAVAILABLE' } : 'Unable to access devices');
        }
    }
};
exports.OwnershipService = OwnershipService;
exports.OwnershipService = OwnershipService = OwnershipService_1 = __decorate([
    (0, common_1.Injectable)(),
    __param(2, (0, common_1.Optional)()),
    __param(2, (0, common_1.Inject)(memory_update_confirmation_1.MEMORY_UPDATE_CONFIRMATION_VERIFIER)),
    __metadata("design:paramtypes", [ownership_repository_1.OwnershipRepository, config_1.ConfigService, Object])
], OwnershipService);
//# sourceMappingURL=ownership.service.js.map