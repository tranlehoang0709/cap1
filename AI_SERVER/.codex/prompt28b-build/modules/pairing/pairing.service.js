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
exports.PairingService = void 0;
const common_1 = require("@nestjs/common");
const node_crypto_1 = require("node:crypto");
const pairing_dto_1 = require("./dto/pairing.dto");
const pairing_repository_1 = require("./pairing.repository");
let PairingService = class PairingService {
    repository;
    constructor(repository) {
        this.repository = repository;
    }
    requireRole(actor, role) {
        if (!actor || actor.role !== role)
            throw new common_1.ForbiddenException('Required role missing');
        (0, pairing_dto_1.pairingId)(actor.userId);
    }
    async authorizeTransaction(tx, actor, requesterId) {
        const ids = [...new Set([actor.userId, ...(requesterId ? [requesterId] : [])])]
            .sort((a, b) => BigInt(a) < BigInt(b) ? -1 : 1);
        for (const id of ids) {
            const user = await tx.users.findByIdForUpdate(id);
            const roles = user ? await tx.users.findUserRoles(id) : [];
            const expectedRole = id === actor.userId ? actor.role : 'USER';
            const eligible = user && user.status === 'active' && user.email_verified_at !== null
                && roles.length === 1 && roles[0].code === expectedRole;
            if (!eligible) {
                if (id === actor.userId)
                    throw new common_1.ForbiddenException('Active verified account with the required role is required');
                throw new common_1.ConflictException('Requesting User is no longer eligible');
            }
        }
    }
    async validatePairingCode(tx, raw) {
        const code = (0, pairing_dto_1.pairingCode)(raw);
        const hash = (0, node_crypto_1.createHash)('sha256').update(code, 'utf8').digest('hex');
        const found = await tx.findCodeByHash(hash);
        if (!found || !found.usable)
            throw new common_1.BadRequestException('Invalid or unavailable pairing code');
        return found;
    }
    async checkDeviceEligibility(tx, device, code) {
        if (!['available', 'pending_approval'].includes(device.lifecycleStatus)) {
            throw new common_1.ConflictException('Device lifecycle does not allow pairing');
        }
        if (await tx.getActiveAssignment(device.id))
            throw new common_1.ConflictException('Device already has an owner');
        if (!await tx.resetAllowsPairing(device.id, code.createdAt)) {
            throw new common_1.ConflictException('Confirmed reset and a fresh pairing code are required');
        }
    }
    async createPairingRequest(actor, body) {
        this.requireRole(actor, 'USER');
        const codeText = pairing_dto_1.CreatePairingDto.parse(body);
        return this.databaseOperation(() => this.repository.withTransaction(async (tx) => {
            const candidate = await this.validatePairingCode(tx, codeText);
            const device = await tx.findDeviceById(candidate.deviceId);
            if (!device)
                throw new common_1.BadRequestException('Invalid or unavailable pairing code');
            await this.authorizeTransaction(tx, actor);
            const code = await tx.lockCode(candidate.id);
            if (!code || code.deviceId !== device.id || !code.usable) {
                throw new common_1.BadRequestException('Invalid or unavailable pairing code');
            }
            await this.checkDeviceEligibility(tx, device, code);
            if (await tx.hasAnyPending(device.id)) {
                throw new common_1.ConflictException('A pending request already exists for this device');
            }
            await tx.consumeCode(code.id);
            const id = await tx.createRequest(device.id, actor.userId, code.id);
            await tx.setLifecycle(device.id, 'pending_approval');
            await tx.writePairingRequestAudit(actor.userId, id, device.id);
            return { id, deviceId: device.id, status: 'PENDING' };
        }));
    }
    async listPairingRequests(actor, input) {
        if (!actor || !['ADMIN', 'USER'].includes(actor.role))
            throw new common_1.ForbiddenException('Required role missing');
        (0, pairing_dto_1.pairingId)(actor.userId);
        const filters = pairing_dto_1.PairingListDto.parse(input);
        return this.databaseOperation(() => this.repository.list(filters, actor.role === 'USER' ? actor.userId : undefined));
    }
    async approvePairing(requestId, actor, body) {
        this.requireRole(actor, 'ADMIN');
        const id = (0, pairing_dto_1.pairingId)(requestId);
        const note = pairing_dto_1.ReviewPairingDto.parse(body);
        return this.databaseOperation(() => this.repository.withTransaction(async (tx) => {
            const candidate = await tx.findRequest(id);
            if (!candidate)
                throw new common_1.NotFoundException('Pairing request not found');
            const device = await tx.findDeviceById(candidate.deviceId);
            if (!device)
                throw new common_1.NotFoundException('Device not found');
            const request = await tx.findRequest(id, true);
            if (!request || request.deviceId !== device.id || request.status !== 'pending') {
                throw new common_1.ConflictException('Pairing request is no longer pending');
            }
            await this.authorizeTransaction(tx, actor, request.userId);
            const code = await tx.lockCode(request.pairingCodeId);
            if (!code || code.deviceId !== device.id) {
                throw new common_1.ConflictException('Pairing code does not match request');
            }
            await this.checkDeviceEligibility(tx, device, code);
            await tx.reserveCodeForApproval(code.id, request.id);
            await tx.createAssignment(request, actor.userId);
            await tx.reviewRequest(request.id, 'approved', actor.userId, note);
            await tx.setLifecycle(device.id, 'assigned');
            await tx.writePairingAudit(actor.userId, request, 'approved', note);
            return { status: 'APPROVED', assignment: { deviceId: device.id, userId: request.userId } };
        }));
    }
    async rejectPairing(requestId, actor, body) {
        this.requireRole(actor, 'ADMIN');
        const id = (0, pairing_dto_1.pairingId)(requestId);
        const note = pairing_dto_1.ReviewPairingDto.parse(body);
        return this.databaseOperation(() => this.repository.withTransaction(async (tx) => {
            const candidate = await tx.findRequest(id);
            if (!candidate)
                throw new common_1.NotFoundException('Pairing request not found');
            const device = await tx.findDeviceById(candidate.deviceId);
            if (!device)
                throw new common_1.NotFoundException('Device not found');
            const request = await tx.findRequest(id, true);
            if (!request || request.deviceId !== device.id || request.status !== 'pending') {
                throw new common_1.ConflictException('Pairing request is no longer pending');
            }
            await this.authorizeTransaction(tx, actor);
            await tx.reviewRequest(id, 'rejected', actor.userId, note);
            if (device.lifecycleStatus === 'pending_approval'
                && !await tx.getActiveAssignment(device.id) && !await tx.hasAnyPending(device.id)) {
                await tx.setLifecycle(device.id, 'available');
            }
            await tx.writePairingAudit(actor.userId, request, 'rejected', note);
            return { status: 'REJECTED', reviewNote: note };
        }));
    }
    async databaseOperation(operation) {
        try {
            return await operation();
        }
        catch (error) {
            if (error instanceof common_1.HttpException)
                throw error;
            const code = error?.code;
            if (['ER_DUP_ENTRY', 'ER_LOCK_DEADLOCK', 'ER_LOCK_WAIT_TIMEOUT', 'PAIRING_CONFLICT'].includes(code ?? '')) {
                throw new common_1.ConflictException('Pairing state changed concurrently; refresh before retrying');
            }
            throw new common_1.InternalServerErrorException('Unable to process pairing request');
        }
    }
};
exports.PairingService = PairingService;
exports.PairingService = PairingService = __decorate([
    (0, common_1.Injectable)(),
    __metadata("design:paramtypes", [pairing_repository_1.PairingRepository])
], PairingService);
//# sourceMappingURL=pairing.service.js.map