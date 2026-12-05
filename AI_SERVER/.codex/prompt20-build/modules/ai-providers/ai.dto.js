"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.emptyProfile = exports.profileFields = void 0;
exports.objectInput = objectInput;
exports.id = id;
exports.text = text;
exports.secretInput = secretInput;
exports.profileInput = profileInput;
const common_1 = require("@nestjs/common");
const device_query_dto_1 = require("../devices/dto/device-query.dto");
exports.profileFields = ['assistantName', 'systemPrompt', 'preferredProviderId', 'preferredLlmModelId', 'languageCode', 'voiceCode'];
exports.emptyProfile = { assistantName: null, systemPrompt: null, preferredProviderId: null, preferredLlmModelId: null, languageCode: null, voiceCode: null };
function objectInput(body, fields, required = false) {
    if (!body || typeof body !== 'object' || Array.isArray(body) || Object.keys(body).some(k => !fields.includes(k))
        || (required && !Object.keys(body).length))
        throw new common_1.BadRequestException('Invalid body fields');
    return body;
}
function id(value) { return (0, device_query_dto_1.deviceId)(value); }
function text(value, max, nullable = false, multiline = false) {
    if (nullable && value === null)
        return null;
    if (typeof value !== 'string' || [...value].length > max || !value.trim()
        || (multiline ? /[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f]/ : /[\u0000-\u001f\u007f]/).test(value))
        throw new common_1.BadRequestException('Invalid text value');
    return value.trim();
}
function secretInput(value) {
    if (typeof value !== 'string' || value.length < 16 || value.length > 8192 || /[^\x21-\x7e]/.test(value))
        throw new common_1.BadRequestException('Invalid secret format');
    return value;
}
function profileInput(body) {
    const input = objectInput(body, [...exports.profileFields, 'credentialScope'], true);
    const result = {};
    for (const key of exports.profileFields) {
        if (input[key] === undefined)
            continue;
        if (key === 'preferredProviderId' || key === 'preferredLlmModelId')
            result[key] = input[key] === null ? null : id(input[key]);
        else
            result[key] = text(input[key], { assistantName: 100, systemPrompt: 16000, languageCode: 20, voiceCode: 100 }[key], true, key === 'systemPrompt');
    }
    if (input.credentialScope !== undefined) {
        if (!['USER', 'SYSTEM'].includes(input.credentialScope))
            throw new common_1.BadRequestException('Invalid credentialScope');
        result.credentialScope = input.credentialScope;
    }
    return result;
}
//# sourceMappingURL=ai.dto.js.map