"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.memoryDeleteInput = memoryDeleteInput;
exports.memoryUpdateInput = memoryUpdateInput;
const common_1 = require("@nestjs/common");
const device_query_dto_1 = require("./device-query.dto");
const ownership_dto_1 = require("./ownership.dto");
const memoryType = /^(?:profile\.(?:name|residence)|(?:preference|habit)\.item\.[0-9a-f]{16})$/;
const fields = new Set(['deviceUid', 'credential', 'expectedOwner', 'memory_id',
    'expected_memory_type', 'expected_content', 'new_content', 'confirmation_proof', 'expected_updated_at', 'expires_at']);
function memoryDeleteInput(body) {
    if (!body || typeof body !== 'object' || Array.isArray(body))
        throw new common_1.BadRequestException('INVALID_INPUT');
    const input = body;
    for (const key of ['expected_updated_at', 'expires_at'])
        if (input[key] !== undefined && (typeof input[key] !== 'string' || !Number.isFinite(Date.parse(input[key]))))
            throw new common_1.BadRequestException('INVALID_MEMORY_SNAPSHOT');
    const allowed = new Set(['deviceUid', 'credential', 'expectedOwner', 'memory_id', 'expected_memory_type', 'expected_content', 'confirmation_proof', 'expected_updated_at', 'expires_at']);
    if (Object.keys(input).some(k => !allowed.has(k)) ||
        typeof input.deviceUid !== 'string' || typeof input.credential !== 'string' ||
        typeof input.expectedOwner !== 'string' || typeof input.expected_content !== 'string' ||
        typeof input.expected_memory_type !== 'string' || typeof input.confirmation_proof !== 'string') {
        throw new common_1.BadRequestException('INVALID_INPUT');
    }
    const memoryId = (0, device_query_dto_1.deviceId)(input.memory_id);
    if (!/^(?:profile\.(?:name|residence)|(?:preference|habit)\.item\.[0-9a-f]{16})$/.test(input.expected_memory_type) ||
        !input.expected_content.trim() || input.expected_content.length > 4000 ||
        !/^[A-Za-z0-9_.-]{32,512}$/.test(input.confirmation_proof))
        throw new common_1.BadRequestException('INVALID_INPUT');
    return { deviceUid: input.deviceUid, credential: input.credential, expectedOwner: input.expectedOwner,
        memory_id: memoryId, expected_memory_type: input.expected_memory_type,
        expected_content: input.expected_content, confirmation_proof: input.confirmation_proof,
        ...(input.expected_updated_at ? { expected_updated_at: input.expected_updated_at } : {}),
        ...(input.expires_at ? { expires_at: input.expires_at } : {}) };
}
function memoryUpdateInput(body) {
    if (typeof body !== 'object' || body === null || Array.isArray(body)) {
        throw new common_1.BadRequestException('INVALID_MEMORY_UPDATE');
    }
    const input = body;
    for (const key of ['expected_updated_at', 'expires_at'])
        if (input[key] !== undefined && (typeof input[key] !== 'string' || !Number.isFinite(Date.parse(input[key]))))
            throw new common_1.BadRequestException('INVALID_MEMORY_SNAPSHOT');
    if (Object.keys(input).some(key => !fields.has(key)) ||
        typeof input.expected_memory_type !== 'string' || !memoryType.test(input.expected_memory_type) ||
        typeof input.expected_content !== 'string' || !input.expected_content.trim() ||
        input.expected_content.length > 65_535 ||
        typeof input.new_content !== 'string' || !input.new_content.trim() ||
        [...input.new_content].length > 120 || /[\p{Cc}\p{Cf}\p{Cs}]/u.test(input.new_content)) {
        throw new common_1.BadRequestException('INVALID_MEMORY_UPDATE');
    }
    if (typeof input.confirmation_proof !== 'string' ||
        !/^[A-Za-z0-9_.-]{32,512}$/.test(input.confirmation_proof)) {
        throw new common_1.BadRequestException('MEMORY_CONFIRMATION_REQUIRED');
    }
    return {
        ...(0, ownership_dto_1.authorizationInput)({ deviceUid: input.deviceUid, credential: input.credential }),
        expectedOwner: (0, device_query_dto_1.deviceId)(input.expectedOwner),
        memory_id: (0, device_query_dto_1.deviceId)(input.memory_id),
        expected_memory_type: input.expected_memory_type,
        expected_content: input.expected_content,
        new_content: input.new_content,
        confirmation_proof: input.confirmation_proof,
        ...(input.expected_updated_at ? { expected_updated_at: input.expected_updated_at } : {}),
        ...(input.expires_at ? { expires_at: input.expires_at } : {}),
    };
}
//# sourceMappingURL=memory-update.dto.js.map