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
exports.CalendarConfirmationService = void 0;
const common_1 = require("@nestjs/common");
const config_1 = require("@nestjs/config");
const node_crypto_1 = require("node:crypto");
let CalendarConfirmationService = class CalendarConfirmationService {
    secretProvider;
    pending = new Map();
    constructor(secretProvider) {
        this.secretProvider = secretProvider;
    }
    hash(payload) { return (0, node_crypto_1.createHash)('sha256').update(JSON.stringify(payload, Object.keys(payload).sort())).digest('hex'); }
    prepare(input) {
        if (input.operation === 'plan.create.conflict') {
            for (const [id, pending] of this.pending) {
                if (pending.operation !== input.operation)
                    continue;
                if (pending.expiresAt <= Date.now() || (pending.userId === input.userId &&
                    pending.sessionId === input.sessionId && pending.deviceId === input.deviceId))
                    this.pending.delete(id);
            }
        }
        if (input.operation.startsWith('task.') || input.operation.startsWith('reminder.') || ['deadline.configure', 'plan.update'].includes(input.operation)) {
            for (const [key, pending] of this.pending) {
                if ((pending.operation.startsWith('task.') || pending.operation.startsWith('reminder.') || ['deadline.configure', 'plan.update'].includes(pending.operation))
                    && pending.expiresAt <= Date.now())
                    this.pending.delete(key);
            }
        }
        if (input.operation.startsWith('reminder.') && input.payload.reminder_id) {
            for (const p of this.pending.values()) {
                if (p.operation.startsWith('reminder.') && p.payload.reminder_id === input.payload.reminder_id
                    && p.userId === input.userId && p.deviceId === input.deviceId && p.sessionId === input.sessionId)
                    p.used = true;
            }
        }
        if (input.operation === 'plan.update') {
            for (const pending of this.pending.values()) {
                if (pending.operation === input.operation && pending.payload.id === input.payload.id
                    && pending.userId === input.userId && pending.deviceId === input.deviceId
                    && pending.sessionId === input.sessionId)
                    pending.used = true;
            }
        }
        const payloadHash = this.hash(input.payload);
        const id = (0, node_crypto_1.randomUUID)();
        this.pending.set(id, { ...input, id, payloadHash, expiresAt: Date.now() + (input.ttlMs ?? 300000), used: false });
        return { pending_id: id, payload_hash: payloadHash, expires_at: new Date(Date.now() + (input.ttlMs ?? 300000)).toISOString() };
    }
    consumeTask(id, userId, deviceId, sessionId, scope = 'task.create') {
        const pending = this.pending.get(id);
        if (!pending || pending.operation !== scope || pending.used || pending.expiresAt <= Date.now()
            || pending.userId !== userId || pending.deviceId !== deviceId || pending.sessionId !== sessionId) {
            throw new common_1.ConflictException('Confirmation expired or unavailable');
        }
        pending.used = true;
        return pending.payload;
    }
    confirm(id, userId, deviceId, sessionId, payload, scope) {
        const p = this.pending.get(id);
        if (!p || p.used || p.expiresAt < Date.now())
            throw new common_1.ConflictException('Calendar confirmation expired or unavailable');
        if (p.userId !== userId || p.deviceId !== deviceId || p.sessionId !== sessionId || this.hash(payload) !== p.payloadHash)
            throw new common_1.ConflictException('Calendar confirmation binding mismatch');
        if (scope !== undefined && scope !== 'event.' + p.operation)
            throw new common_1.ConflictException('Calendar confirmation scope mismatch');
        p.used = true;
        const body = { userId, deviceId, sessionId, operation: p.operation, operationId: payload.idempotency_key, eventId: payload.event_id, title: payload.title, startsAt: payload.starts_at, endsAt: payload.ends_at, timezone: payload.timezone, expectedVersion: payload.expected_version, conflictVersion: payload.conflict_version, allowConflict: payload.allow_conflict };
        const fields = p.operation === 'delete' ? { ...body, editScope: payload.edit_scope, occurrenceStart: payload.occurrence_start } : p.operation === 'update' ? { ...body, editScope: payload.edit_scope,
            description: payload.description, location: payload.location, occurrenceStart: payload.occurrence_start,
            exceptionsPolicy: payload.exceptions_policy } : body;
        return { confirmation_proof: (0, node_crypto_1.createHmac)('sha256', this.secretProvider.get('toolExecution.voiceMutationSecret') ?? '').update(JSON.stringify(fields, Object.keys(fields).sort())).digest('base64url'), payload_hash: p.payloadHash };
    }
};
exports.CalendarConfirmationService = CalendarConfirmationService;
exports.CalendarConfirmationService = CalendarConfirmationService = __decorate([
    (0, common_1.Injectable)(),
    __metadata("design:paramtypes", [config_1.ConfigService])
], CalendarConfirmationService);
//# sourceMappingURL=confirmation.service.js.map