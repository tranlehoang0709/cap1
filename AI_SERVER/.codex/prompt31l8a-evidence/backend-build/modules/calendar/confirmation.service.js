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
    hash(payload) {
        const canonical = (value) => value instanceof Date ? value.toJSON() : Array.isArray(value) ? value.map(canonical) : value && typeof value === 'object'
            ? Object.fromEntries(Object.keys(value).sort().map(key => [key, canonical(value[key])])) : value;
        return (0, node_crypto_1.createHash)('sha256').update(JSON.stringify(canonical(payload))).digest('hex');
    }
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
        this.pending.set(id, { ...input, payload: structuredClone(input.payload), id, payloadHash, expiresAt: Date.now() + (input.ttlMs ?? 300000), used: false });
        return { pending_id: id, payload_hash: payloadHash, expires_at: new Date(Date.now() + (input.ttlMs ?? 300000)).toISOString() };
    }
    consumeTask(id, userId, deviceId, sessionId, scope = 'task.create') {
        const pending = this.pending.get(id);
        if (!pending || pending.operation !== scope || pending.used || pending.expiresAt <= Date.now()
            || pending.userId !== userId || pending.deviceId !== deviceId || pending.sessionId !== sessionId) {
            throw new common_1.ConflictException('Confirmation expired or unavailable');
        }
        pending.used = true;
        return structuredClone(pending.payload);
    }
    async executeTask(id, userId, deviceId, sessionId, scope, work, expectedAction) {
        const pending = this.bound(id, userId, deviceId, sessionId, scope);
        if (!pending)
            throw new common_1.ConflictException('Confirmation expired or unavailable');
        if (this.hash(pending.payload) !== pending.payloadHash ||
            (expectedAction !== undefined && pending.payload.action !== expectedAction))
            throw new common_1.ConflictException('Execution payload changed');
        if (pending.execution) {
            if (pending.execution.status === 'SUCCESS')
                return structuredClone(pending.execution.result);
            throw new common_1.ConflictException('Execution already attempted; reconcile without replay');
        }
        const payload = this.consumeTask(id, userId, deviceId, sessionId, scope);
        pending.execution = { status: 'UNKNOWN' };
        try {
            const result = await work(payload);
            pending.execution = { status: 'SUCCESS', result: structuredClone(result) };
            return result;
        }
        catch (error) {
            if (error && typeof error === 'object' && error.transactionRolledBack === true)
                pending.execution = { status: 'FAILED' };
            throw error;
        }
    }
    bound(id, userId, deviceId, sessionId, scope, includeExpired = false) {
        const p = this.pending.get(id);
        return p && p.userId === userId && p.deviceId === deviceId && p.sessionId === sessionId
            && p.operation === scope && (includeExpired || p.expiresAt > Date.now()) ? p : undefined;
    }
    async executionReceipt(id, userId, deviceId, sessionId, scope, readback) {
        const p = this.bound(id, userId, deviceId, sessionId, scope, true);
        if (!p)
            return { status: 'UNKNOWN' };
        if (!p.used)
            return { status: p.expiresAt <= Date.now() ? 'FAILED' : 'UNKNOWN' };
        if (!p.execution || p.execution.status !== 'SUCCESS')
            return { status: p.execution?.status ?? 'UNKNOWN' };
        try {
            const current = await readback(p.execution.result);
            const fields = scope.startsWith('reminder.')
                ? ['id', 'user_id', 'event_id', 'remind_at', 'advance_minutes', 'channel', 'original_start_at',
                    ...(scope === 'reminder.create' ? [] : ['status'])]
                : scope === 'deadline.configure' ? ['id', 'user_id', 'minutes', 'enabled', 'revision']
                    : scope === 'plan.update' ? ['id', 'user_id', 'title', 'goal', 'start_at', 'target_end_at', 'status', 'total_sessions']
                        : scope === 'task.delete' ? ['id', 'deleted']
                            : ['id', 'user_id', 'title', 'description', 'due_at', 'parent_task_id', 'priority', ...(scope === 'task.update' ? ['status'] : [])];
            if (!current || fields.some(key => JSON.stringify(current[key]) !== JSON.stringify(p.execution.result[key])))
                return { status: 'UNKNOWN' };
            return { status: 'SUCCESS', execution_id: id, data: structuredClone(current) };
        }
        catch {
            return { status: 'UNKNOWN' };
        }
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
            exceptionsPolicy: payload.exceptions_policy } : { ...body, recurrenceRule: payload.recurrence_rule };
        return { confirmation_proof: (0, node_crypto_1.createHmac)('sha256', this.secretProvider.get('toolExecution.voiceMutationSecret') ?? '').update(JSON.stringify(fields, Object.keys(fields).sort())).digest('base64url'), payload_hash: p.payloadHash };
    }
};
exports.CalendarConfirmationService = CalendarConfirmationService;
exports.CalendarConfirmationService = CalendarConfirmationService = __decorate([
    (0, common_1.Injectable)(),
    __metadata("design:paramtypes", [config_1.ConfigService])
], CalendarConfirmationService);
//# sourceMappingURL=confirmation.service.js.map