"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.renameInput = renameInput;
exports.authorizationInput = authorizationInput;
const common_1 = require("@nestjs/common");
function bodyObject(body) {
    if (!body || typeof body !== 'object' || Array.isArray(body))
        throw new common_1.BadRequestException('JSON object required');
    return body;
}
function renameInput(body) {
    const input = bodyObject(body);
    if (Object.keys(input).some(key => key !== 'displayName') || typeof input.displayName !== 'string') {
        throw new common_1.BadRequestException('Only displayName is accepted');
    }
    const name = input.displayName.trim();
    if (!name || [...name].length > 120 || /[\u0000-\u001f\u007f]/.test(input.displayName)) {
        throw new common_1.BadRequestException('displayName must contain 1–120 characters without controls');
    }
    return name;
}
function authorizationInput(body) {
    if (!body || typeof body !== 'object' || Array.isArray(body)) {
        throw new common_1.BadRequestException({ allowed: false, reason: 'INVALID_INPUT', message: 'Invalid device authorization input' });
    }
    const input = bodyObject(body);
    if (Object.keys(input).some(key => !['deviceUid', 'credential'].includes(key))
        || typeof input.deviceUid !== 'string' || !input.deviceUid || [...input.deviceUid].length > 128
        || /[\s\u0000-\u001f\u007f]/.test(input.deviceUid)
        || typeof input.credential !== 'string' || !/^[A-Za-z0-9_-]{43,128}$/.test(input.credential)) {
        throw new common_1.BadRequestException({ allowed: false, reason: 'INVALID_INPUT', message: 'Invalid device authorization input' });
    }
    return { deviceUid: input.deviceUid, credential: input.credential };
}
//# sourceMappingURL=ownership.dto.js.map