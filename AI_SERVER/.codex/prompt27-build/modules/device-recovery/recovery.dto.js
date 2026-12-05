"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.recoveryId = void 0;
exports.revokeInput = revokeInput;
exports.claimInput = claimInput;
exports.ackInput = ackInput;
const common_1 = require("@nestjs/common");
const device_query_dto_1 = require("../devices/dto/device-query.dto");
Object.defineProperty(exports, "recoveryId", { enumerable: true, get: function () { return device_query_dto_1.deviceId; } });
const ai_dto_1 = require("../ai-providers/ai.dto");
function revokeInput(body, header) {
    const value = (0, ai_dto_1.objectInput)(body === undefined ? {} : body, ['reason']);
    const reason = value.reason === undefined ? null : (0, ai_dto_1.text)(value.reason, 500, true);
    if (typeof header !== 'string' || !/^[A-Za-z0-9_-]{16,128}$/.test(header))
        throw new common_1.BadRequestException('Idempotency-Key of 16–128 letters/digits/_/- required');
    return { reason, key: header };
}
function claimInput(body) { const input = (0, ai_dto_1.objectInput)(body, ['deviceId']); return (0, device_query_dto_1.deviceId)(input.deviceId); }
function ackInput(body) {
    const input = (0, ai_dto_1.objectInput)(body, ['deviceId', 'attempt', 'challenge', 'result', 'sessionsInvalidated', 'firmwareResetConfirmed', 'failureCode']);
    const id = (0, device_query_dto_1.deviceId)(input.deviceId);
    if (typeof input.attempt !== 'number' || !Number.isSafeInteger(input.attempt) || input.attempt < 1 || input.attempt > 2147483647
        || typeof input.challenge !== 'string' || !/^[A-Za-z0-9_-]{43}$/.test(input.challenge)
        || !['success', 'failed'].includes(input.result))
        throw new common_1.BadRequestException('Invalid reset ACK');
    if (input.result === 'success' && (input.sessionsInvalidated !== true || input.firmwareResetConfirmed !== true || input.failureCode !== undefined))
        throw new common_1.BadRequestException('Successful reset requires both confirmations');
    if (input.result === 'failed' && (!['RESET_FAILED', 'SESSION_INVALIDATION_FAILED', 'DELIVERY_FAILED'].includes(input.failureCode)
        || (input.sessionsInvalidated !== undefined && typeof input.sessionsInvalidated !== 'boolean')
        || (input.firmwareResetConfirmed !== undefined && typeof input.firmwareResetConfirmed !== 'boolean')))
        throw new common_1.BadRequestException('Invalid reset failure');
    return { deviceId: id, attempt: input.attempt, challenge: input.challenge, result: input.result, failureCode: input.failureCode };
}
//# sourceMappingURL=recovery.dto.js.map