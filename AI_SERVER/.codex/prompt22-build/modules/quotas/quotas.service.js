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
exports.QuotasService = void 0;
const common_1 = require("@nestjs/common");
const config_1 = require("@nestjs/config");
const node_crypto_1 = require("node:crypto");
const ai_providers_service_1 = require("../ai-providers/ai-providers.service");
const quotas_repository_1 = require("./quotas.repository");
const quota_dto_1 = require("./dto/quota.dto");
const hash = (value) => (0, node_crypto_1.createHash)('sha256').update(JSON.stringify(value)).digest('hex');
const floor = (n) => (n < 0n ? 0n : n).toString();
const deny = (status, reason, id) => new common_1.HttpException({ allowed: false, ...(id ? { requestId: id } : {}), reason }, status);
let QuotasService = class QuotasService {
    repo;
    providers;
    config;
    constructor(repo, providers, config) {
        this.repo = repo;
        this.providers = providers;
        this.config = config;
    }
    reportTimeoutSeconds() {
        const value = this.config.get('AI_USAGE_REPORT_TIMEOUT_SECONDS');
        if (!value || !/^[1-9][0-9]*$/.test(value) || Number(value) > 2147483)
            throw new common_1.ConflictException('USAGE_REPORT_TIMEOUT_NOT_CONFIGURED');
        return Number(value);
    }
    async database(work) {
        try {
            await this.repo.assertSchema();
            return await work();
        }
        catch (e) {
            if (e instanceof common_1.HttpException)
                throw e;
            if (['ER_DUP_ENTRY', 'ER_LOCK_DEADLOCK', 'ER_LOCK_WAIT_TIMEOUT'].includes(e?.code ?? ''))
                throw new common_1.ConflictException('QUOTA_REQUEST_CONFLICT');
            throw new common_1.InternalServerErrorException('QUOTA_UNAVAILABLE');
        }
    }
    async user(tx, userId, role = 'USER', active = true) {
        const u = await tx.ai.users.findByIdForUpdate(userId), roles = u ? await tx.ai.users.findUserRoles(userId) : [];
        if (!u)
            throw new common_1.NotFoundException('USER_NOT_FOUND');
        if (roles.length !== 1 || roles[0].code !== role || active && (u.status !== 'active' || u.email_verified_at === null))
            throw new common_1.ForbiddenException('USER_ACCESS_DENIED');
    }
    policy(rows) {
        if (!rows.length)
            throw deny(403, 'QUOTA_POLICY_MISSING');
        if (rows.length !== 1)
            throw new common_1.ConflictException('AMBIGUOUS_QUOTA_POLICY');
        (0, quota_dto_1.policyMode)(rows[0]);
        return rows[0];
    }
    remaining(p, t) {
        const mode = (0, quota_dto_1.policyMode)(p);
        if (mode === 'BLOCKED')
            return { requestsPerMinute: '0', requestsPerDay: '0', tokensPerMonth: '0' };
        return { requestsPerMinute: p.requestsPerMinute === null ? null : floor(BigInt(p.requestsPerMinute) - BigInt(t.minuteRequests)),
            requestsPerDay: p.requestsPerDay === null ? null : floor(BigInt(p.requestsPerDay) - BigInt(t.dayRequests)),
            tokensPerMonth: p.tokensPerMonth === null ? null : BigInt(t.unboundedRequests) > 0n ? null : floor(BigInt(p.tokensPerMonth) - BigInt(t.monthTokens) - BigInt(t.reservedTokens)) };
    }
    async replay(tx, row, now) {
        if (!row.finalizedAt && row.status === 'admitted' && row.reportDueAt && row.reportDueAt <= now) {
            await tx.markMissing(row);
            row = { ...row, status: 'report_missing' };
            await tx.audit(null, 'AI_USAGE_REPORT_MISSING', row.id, { requestId: row.requestId, userId: row.userId });
        }
        return { allowed: false, requestId: row.requestId, providerId: row.providerId, replayed: true, executionAllowed: false,
            state: row.status.toUpperCase(), reason: row.finalizedAt ? 'REQUEST_FINALIZED' : row.status === 'report_missing' ? 'USAGE_REPORT_MISSING' : 'REQUEST_ALREADY_ADMITTED' };
    }
    async authorizeAIRequest(body) {
        if (this.config.get('AI_QUOTA_CONTRACT_APPROVED') !== 'true')
            throw deny(403, 'CONTRACT_NOT_APPROVED');
        const timeout = this.reportTimeoutSeconds(), input = (0, quota_dto_1.admissionInput)(body), fingerprint = hash(input);
        const result = await this.database(() => this.repo.transaction(async (tx) => {
            if (input.deviceId && !await tx.ai.ownership.devices.findDeviceById(input.deviceId))
                throw new common_1.NotFoundException('DEVICE_NOT_FOUND');
            await this.user(tx, input.userId);
            const now = await tx.now(), previous = await tx.request(input.requestId);
            if (previous) {
                if (previous.fingerprint !== fingerprint)
                    throw new common_1.ConflictException('REQUEST_CONTEXT_CONFLICT');
                return { value: await this.replay(tx, previous, now) };
            }
            let prepared;
            try {
                if (input.deviceId && !await tx.ai.ownership.verifyDeviceOwnership(input.userId, input.deviceId))
                    throw deny(403, 'DEVICE_ACCESS_DENIED', input.requestId);
                const conversationId = await tx.context(input);
                const permission = await this.providers.checkProviderPermission(tx.ai, input.userId, input.providerId, input.modelId);
                const policy = this.policy(await tx.policies(input.userId, input.providerId)), mode = (0, quota_dto_1.policyMode)(policy);
                if (mode === 'BLOCKED')
                    throw deny(403, 'QUOTA_BLOCKED', input.requestId);
                const totals = await tx.totals(input.userId, input.providerId, now), globalUsed = BigInt(await tx.userMinuteRequests(input.userId, now));
                if (globalUsed >= 12n || policy.requestsPerMinute !== null && BigInt(totals.minuteRequests) >= BigInt(policy.requestsPerMinute)
                    || policy.requestsPerDay !== null && BigInt(totals.dayRequests) >= BigInt(policy.requestsPerDay))
                    throw deny(429, 'QUOTA_EXCEEDED', input.requestId);
                if (policy.tokensPerMonth !== null) {
                    if (input.maxTotalTokens === null)
                        throw deny(400, 'TOKEN_RESERVATION_REQUIRED', input.requestId);
                    if (BigInt(totals.unboundedRequests) > 0n)
                        throw deny(409, 'UNBOUNDED_REQUESTS_IN_FLIGHT', input.requestId);
                    if (BigInt(totals.monthTokens) + BigInt(totals.reservedTokens) + BigInt(input.maxTotalTokens) > BigInt(policy.tokensPerMonth)
                        || BigInt(totals.monthTokens) + BigInt(totals.reservedTokens) >= BigInt(policy.tokensPerMonth))
                        throw deny(429, 'QUOTA_EXCEEDED', input.requestId);
                }
                prepared = { policy, permission, conversationId, totals, globalUsed };
            }
            catch (e) {
                if (!(e instanceof common_1.HttpException))
                    throw e;
                await tx.audit(null, 'AI_REQUEST_DENIED', null, { requestId: input.requestId, userId: input.userId, providerId: input.providerId, status: e.getStatus() });
                return { error: e };
            }
            const { policy, permission, conversationId, totals, globalUsed } = prepared, due = new Date(now.getTime() + timeout * 1000);
            await tx.admit(input, fingerprint, policy.id, permission.credentialReference?.id ?? null, conversationId, now, due);
            await tx.audit(null, 'AI_REQUEST_ADMITTED', input.requestId, { requestId: input.requestId, userId: input.userId, providerId: input.providerId, policyId: policy.id });
            const remaining = this.remaining(policy, { ...totals, minuteRequests: (BigInt(totals.minuteRequests) + 1n).toString(),
                dayRequests: (BigInt(totals.dayRequests) + 1n).toString(), reservedTokens: (BigInt(totals.reservedTokens) + BigInt(input.maxTotalTokens ?? '0')).toString() });
            const globalRemaining = 12n - globalUsed - 1n;
            remaining.requestsPerMinute = remaining.requestsPerMinute === null ? globalRemaining.toString() : (BigInt(remaining.requestsPerMinute) < globalRemaining ? remaining.requestsPerMinute : globalRemaining.toString());
            return { value: { allowed: true, requestId: input.requestId, providerId: input.providerId, credentialId: permission.credentialReference?.id ?? null, mode: (0, quota_dto_1.policyMode)(policy), remainingQuota: remaining,
                    reservedTokens: input.maxTotalTokens, reportDueAt: due.toISOString(), replayed: false, executionAllowed: true } };
        }));
        if ('error' in result)
            throw result.error;
        return result.value;
    }
    async recordAIUsage(body) {
        const report = (0, quota_dto_1.reportInput)(body), fingerprint = hash(report);
        return this.database(async () => {
            const located = await this.repo.locateRequest(report.requestId);
            if (!located)
                throw new common_1.NotFoundException('REQUEST_NOT_FOUND');
            return this.repo.transaction(async (tx) => {
                await tx.ai.users.findByIdForUpdate(located.userId);
                const row = await tx.request(report.requestId);
                if (!row)
                    throw new common_1.NotFoundException('REQUEST_NOT_FOUND');
                if (row.providerId !== report.providerId)
                    throw new common_1.ConflictException('USAGE_CONTEXT_CONFLICT');
                const exceeded = row.reservedTokens !== null && BigInt(report.inputTokens) + BigInt(report.outputTokens) > BigInt(row.reservedTokens);
                if (row.finalizedAt) {
                    if (row.reportFingerprint !== fingerprint)
                        throw new common_1.ConflictException('USAGE_REPORT_CONFLICT');
                    return { requestId: report.requestId, status: report.status.toUpperCase(), recorded: true, replayed: true, budgetExceeded: exceeded };
                }
                await tx.finalize(row, report, fingerprint, await tx.now());
                await tx.audit(null, 'AI_USAGE_RECORDED', row.id, { requestId: row.requestId, userId: row.userId, providerId: row.providerId, status: report.status });
                if (exceeded)
                    await tx.audit(null, 'AI_TOKEN_BUDGET_EXCEEDED', row.id, { requestId: row.requestId, userId: row.userId });
                return { requestId: report.requestId, status: report.status.toUpperCase(), recorded: true, replayed: false, budgetExceeded: exceeded };
            });
        });
    }
    async markMissingReports() {
        return this.database(async () => {
            let marked = 0;
            for (const id of await this.repo.overdueRequestIds()) {
                const located = await this.repo.locateRequest(id);
                if (!located)
                    continue;
                marked += await this.repo.transaction(async (tx) => {
                    await tx.ai.users.findByIdForUpdate(located.userId);
                    const row = await tx.request(id), now = await tx.now();
                    if (!row || row.finalizedAt || row.status !== 'admitted' || !row.reportDueAt || row.reportDueAt > now)
                        return 0;
                    await this.replay(tx, row, now);
                    return 1;
                });
            }
            return { marked };
        });
    }
    admin(actor) { if (!actor || actor.role !== 'ADMIN')
        throw new common_1.ForbiddenException('ADMIN_REQUIRED'); return (0, quota_dto_1.quotaId)(actor.userId); }
    async policyContext(tx, actorId, userId, providerId) {
        for (const id of [...new Set([actorId, userId])].sort((a, b) => BigInt(a) < BigInt(b) ? -1 : 1))
            await this.user(tx, id, id === actorId ? 'ADMIN' : 'USER', id === actorId);
        if (!await tx.ai.provider(providerId))
            throw new common_1.NotFoundException('PROVIDER_NOT_FOUND');
    }
    async getQuotaPolicy(actor, userId, providerId) {
        const actorId = this.admin(actor);
        userId = (0, quota_dto_1.quotaId)(userId);
        providerId = (0, quota_dto_1.quotaId)(providerId);
        return this.database(() => this.repo.transaction(async (tx) => {
            await this.policyContext(tx, actorId, userId, providerId);
            const rows = await tx.policies(userId, providerId);
            if (!rows.length)
                return { userId, providerId, policyId: null, mode: null, policyStatus: 'MISSING' };
            const p = this.policy(rows);
            return { userId, providerId, policyId: p.id, mode: (0, quota_dto_1.policyMode)(p), requestsPerMinute: p.requestsPerMinute, requestsPerDay: p.requestsPerDay, tokensPerMonth: p.tokensPerMonth };
        }));
    }
    async updateQuotaPolicy(actor, userId, providerId, body) {
        const actorId = this.admin(actor), input = (0, quota_dto_1.policyInput)(body);
        userId = (0, quota_dto_1.quotaId)(userId);
        providerId = (0, quota_dto_1.quotaId)(providerId);
        return this.database(() => this.repo.transaction(async (tx) => {
            await this.policyContext(tx, actorId, userId, providerId);
            const rows = await tx.policies(userId, providerId);
            if (rows.length > 1)
                throw new common_1.ConflictException('AMBIGUOUS_QUOTA_POLICY');
            if ((rows[0]?.id ?? null) !== input.expectedPolicyId)
                throw new common_1.ConflictException('QUOTA_POLICY_CHANGED');
            const now = await tx.now();
            if (input.tokensPerMonth !== null && input.mode === 'LIMITED' && BigInt((await tx.totals(userId, providerId, now)).unboundedRequests) > 0n)
                throw new common_1.ConflictException('UNBOUNDED_REQUESTS_IN_FLIGHT');
            const policyId = await tx.replacePolicy(userId, providerId, input, now);
            await tx.audit(actorId, 'AI_QUOTA_POLICY_CHANGED', policyId, { userId, providerId, previousPolicyId: input.expectedPolicyId });
            return { userId, providerId, policyId, mode: input.mode, requestsPerMinute: input.requestsPerMinute, requestsPerDay: input.requestsPerDay, tokensPerMonth: input.tokensPerMonth };
        }));
    }
    async getUsageStatistics(actor, query) {
        if (!actor || !['ADMIN', 'USER'].includes(actor.role))
            throw new common_1.ForbiddenException();
        const input = (0, quota_dto_1.statisticsInput)(query, actor.role === 'ADMIN'), userId = actor.role === 'USER' ? (0, quota_dto_1.quotaId)(actor.userId) : input.userId;
        return this.database(() => this.repo.transaction(async (tx) => {
            await this.user(tx, actor.userId, actor.role);
            const now = await tx.now();
            const from = input.from ?? new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), 1)), to = input.to ?? new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth() + 1, 1));
            const totals = await tx.statistics(userId, input.providerId, from, to);
            const result = { ...totals, policyStatus: 'NOT_SCOPED', mode: null, quotaLimit: null, remainingQuota: null,
                range: { from: from.toISOString(), to: to.toISOString() }, quotaWindowAt: now.toISOString(), quotaUnboundedRequests: '0', admissionBlockedByUnboundedRequests: false };
            if (userId && input.providerId) {
                if (userId !== actor.userId)
                    await this.user(tx, userId, 'USER', false);
                const rows = await tx.policies(userId, input.providerId);
                if (!rows.length)
                    return { ...result, policyStatus: 'MISSING' };
                const p = this.policy(rows), t = await tx.totals(userId, input.providerId, now), mode = (0, quota_dto_1.policyMode)(p);
                return { ...result, policyStatus: 'READY', mode, quotaLimit: { requestsPerMinute: p.requestsPerMinute, requestsPerDay: p.requestsPerDay, tokensPerMonth: p.tokensPerMonth }, remainingQuota: this.remaining(p, t),
                    quotaUnboundedRequests: t.unboundedRequests, admissionBlockedByUnboundedRequests: mode === 'LIMITED' && p.tokensPerMonth !== null && BigInt(t.unboundedRequests) > 0n };
            }
            return result;
        }));
    }
};
exports.QuotasService = QuotasService;
exports.QuotasService = QuotasService = __decorate([
    (0, common_1.Injectable)(),
    __metadata("design:paramtypes", [quotas_repository_1.QuotasRepository, ai_providers_service_1.AiProvidersService, config_1.ConfigService])
], QuotasService);
//# sourceMappingURL=quotas.service.js.map