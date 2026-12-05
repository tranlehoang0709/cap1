"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.heartbeatInput = heartbeatInput;
const common_1 = require("@nestjs/common");
const ownership_dto_1 = require("../../devices/dto/ownership.dto");
function object(value) {
    if (!value || typeof value !== 'object' || Array.isArray(value))
        throw new common_1.BadRequestException('Invalid heartbeat object');
    return value;
}
function heartbeatInput(body) {
    const input = object(body);
    if (Object.keys(input).some(k => !['deviceUid', 'credential', 'observedAt', 'telemetry'].includes(k)))
        throw new common_1.BadRequestException('Unknown heartbeat field');
    const identity = (0, ownership_dto_1.authorizationInput)({ deviceUid: input.deviceUid, credential: input.credential });
    if (typeof input.observedAt !== 'string' || !/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.000)?Z$/.test(input.observedAt))
        throw new common_1.BadRequestException('observedAt must be UTC ISO time at whole-second precision');
    const observedAt = new Date(input.observedAt);
    if (!Number.isFinite(observedAt.getTime()) || observedAt.toISOString() !== input.observedAt.replace(/Z$/, input.observedAt.includes('.') ? 'Z' : '.000Z'))
        throw new common_1.BadRequestException('Invalid observedAt');
    const result = { ...identity, observedAt };
    if (input.telemetry === undefined)
        return result;
    const data = object(input.telemetry);
    if (Object.keys(data).some(k => !['wifiRssi', 'freeHeapBytes', 'batteryPercent', 'payload'].includes(k)))
        throw new common_1.BadRequestException('Unknown telemetry field');
    function integer(name, min, max) {
        const v = data[name];
        if (v === undefined || v === null)
            return null;
        if (typeof v !== 'number' || !Number.isSafeInteger(v) || v < min || v > max)
            throw new common_1.BadRequestException(`Invalid ${name}`);
        return v;
    }
    const wifiRssi = integer('wifiRssi', -127, 0);
    const batteryPercent = integer('batteryPercent', 0, 100);
    let freeHeapBytes = null;
    if (data.freeHeapBytes !== undefined && data.freeHeapBytes !== null) {
        const value = data.freeHeapBytes;
        if ((typeof value !== 'number' && typeof value !== 'string') || (typeof value === 'number' && (!Number.isSafeInteger(value) || value < 0))
            || !/^(0|[1-9]\d{0,18})$/.test(String(value)) || BigInt(value) > 9223372036854775807n)
            throw new common_1.BadRequestException('Invalid freeHeapBytes');
        freeHeapBytes = String(value);
    }
    let payload = null;
    if (data.payload !== undefined) {
        const p = object(data.payload);
        if (Object.keys(p).some(k => !['uptimeSeconds', 'firmwareVersion'].includes(k)))
            throw new common_1.BadRequestException('Unsupported telemetry payload');
        if (p.uptimeSeconds !== undefined && (typeof p.uptimeSeconds !== 'number' || !Number.isSafeInteger(p.uptimeSeconds) || p.uptimeSeconds < 0))
            throw new common_1.BadRequestException('Invalid uptimeSeconds');
        if (p.firmwareVersion !== undefined && (typeof p.firmwareVersion !== 'string' || !p.firmwareVersion || [...p.firmwareVersion].length > 100 || /[\u0000-\u001f\u007f]/.test(p.firmwareVersion)))
            throw new common_1.BadRequestException('Invalid firmwareVersion');
        if (Object.keys(p).length)
            payload = { ...p };
    }
    if (wifiRssi !== null || freeHeapBytes !== null || batteryPercent !== null || payload !== null)
        result.telemetry = { wifiRssi, freeHeapBytes, batteryPercent, payload };
    return result;
}
//# sourceMappingURL=heartbeat.dto.js.map