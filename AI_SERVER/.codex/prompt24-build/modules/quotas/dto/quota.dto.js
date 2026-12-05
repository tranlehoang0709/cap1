"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.quotaId = quotaId;
exports.requestId = requestId;
exports.tokenCount = tokenCount;
exports.policyMode = policyMode;
exports.policyInput = policyInput;
exports.admissionInput = admissionInput;
exports.reportInput = reportInput;
exports.statisticsInput = statisticsInput;
const common_1 = require("@nestjs/common");
const device_query_dto_1 = require("../../devices/dto/device-query.dto");
const ai_dto_1 = require("../../ai-providers/ai.dto");
function quotaId(value) { return (0, device_query_dto_1.deviceId)(value); }
function requestId(value) {
    if (typeof value !== 'string' || !/^[A-Za-z0-9_-]{16,128}$/.test(value))
        throw new common_1.BadRequestException('Invalid requestId');
    return value;
}
function tokenCount(value) {
    if (typeof value !== 'string' || !/^(0|[1-9]\d{0,18})$/.test(value) || BigInt(value) > 9223372036854775807n)
        throw new common_1.BadRequestException('Token count must be a nonnegative BIGINT decimal string');
    return value;
}
function policyMode(p) {
    const fields = [p.requestsPerMinute, p.requestsPerDay, p.tokensPerMonth];
    if (fields.every(v => v === null))
        return 'UNLIMITED';
    if (fields.every(v => v !== null && String(v) === '0'))
        return 'BLOCKED';
    if (fields.some(v => v !== null && (typeof v === 'number' ? (!Number.isInteger(v) || v <= 0 || v > 2147483647) : (!/^[1-9]\d{0,18}$/.test(v) || BigInt(v) > 9223372036854775807n))))
        throw new common_1.ConflictException('INVALID_QUOTA_POLICY');
    return 'LIMITED';
}
function policyInput(body) {
    const input = (0, ai_dto_1.objectInput)(body, ['mode', 'requestsPerMinute', 'requestsPerDay', 'tokensPerMonth', 'expectedPolicyId'], true);
    if (!['UNLIMITED', 'LIMITED', 'BLOCKED'].includes(input.mode) || input.expectedPolicyId === undefined)
        throw new common_1.BadRequestException('mode and expectedPolicyId required');
    const mode = input.mode;
    const expectedPolicyId = input.expectedPolicyId === null ? null : quotaId(input.expectedPolicyId);
    const limits = { requestsPerMinute: null, requestsPerDay: null, tokensPerMonth: null };
    for (const name of ['requestsPerMinute', 'requestsPerDay', 'tokensPerMonth']) {
        const value = input[name];
        if (mode !== 'LIMITED') {
            const desired = mode === 'BLOCKED' ? (name === 'tokensPerMonth' ? '0' : 0) : null;
            if (value !== undefined && value !== desired)
                throw new common_1.BadRequestException('Limits contradict mode');
            if (name === 'tokensPerMonth')
                limits[name] = desired;
            else
                limits[name] = desired;
        }
        else {
            if (value === undefined)
                throw new common_1.BadRequestException('LIMITED requires all limit fields, with explicit null for unbounded dimensions');
            if (value === null)
                continue;
            if (name === 'tokensPerMonth') {
                limits[name] = tokenCount(value);
                if (limits[name] === '0')
                    throw new common_1.BadRequestException('LIMITED limits must be positive or null');
            }
            else {
                if (typeof value !== 'number' || !Number.isInteger(value) || value < 1 || value > 2147483647)
                    throw new common_1.BadRequestException('LIMITED request limits must be positive INTs or null');
                limits[name] = value;
            }
        }
    }
    if (mode === 'LIMITED' && Object.values(limits).every(v => v === null))
        throw new common_1.BadRequestException('Use UNLIMITED for all-null limits');
    return { mode, expectedPolicyId, ...limits };
}
function admissionInput(body) {
    const input = (0, ai_dto_1.objectInput)(body, ['requestId', 'userId', 'providerId', 'modelId', 'deviceId', 'sessionId', 'conversationId', 'maxTotalTokens']);
    const optionalId = (key) => input[key] === undefined || input[key] === null ? null : quotaId(input[key]);
    return { requestId: requestId(input.requestId), userId: quotaId(input.userId), providerId: quotaId(input.providerId), modelId: quotaId(input.modelId),
        deviceId: optionalId('deviceId'), sessionId: optionalId('sessionId'), conversationId: optionalId('conversationId'),
        maxTotalTokens: input.maxTotalTokens === undefined || input.maxTotalTokens === null ? null : tokenCount(input.maxTotalTokens) };
}
function reportInput(body) {
    const input = (0, ai_dto_1.objectInput)(body, ['requestId', 'providerId', 'status', 'inputTokens', 'outputTokens', 'durationMs']);
    if (typeof input.status !== 'string' || !['success', 'failed', 'cancelled'].includes(input.status.toLowerCase()))
        throw new common_1.BadRequestException('Invalid usage status');
    function integer(name) { const value = input[name]; if (typeof value !== 'number' || !Number.isInteger(value) || value < 0 || value > 2147483647)
        throw new common_1.BadRequestException(`Invalid ${name}`); return value; }
    return { requestId: requestId(input.requestId), providerId: quotaId(input.providerId), status: input.status.toLowerCase(),
        inputTokens: integer('inputTokens'), outputTokens: integer('outputTokens'), durationMs: integer('durationMs') };
}
function statisticsInput(query, admin) {
    (0, ai_dto_1.objectInput)(query, admin ? ['userId', 'providerId', 'from', 'to'] : ['providerId', 'from', 'to']);
    function date(key) {
        const value = query[key];
        if (value === undefined)
            return null;
        if (typeof value !== 'string' || !/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.000Z$/.test(value) || !Number.isFinite(Date.parse(value)) || new Date(value).toISOString() !== value)
            throw new common_1.BadRequestException(`Invalid ${key}; use UTC ISO whole seconds`);
        return new Date(value);
    }
    const from = date('from'), to = date('to');
    if ((from && !to) || (!from && to) || (from && to && from >= to))
        throw new common_1.BadRequestException('Supply both from and exclusive to with from < to');
    return { userId: query.userId === undefined ? null : quotaId(query.userId), providerId: query.providerId === undefined ? null : quotaId(query.providerId), from, to };
}
//# sourceMappingURL=quota.dto.js.map