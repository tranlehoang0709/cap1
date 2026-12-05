"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.PairingListDto = exports.ReviewPairingDto = exports.CreatePairingDto = exports.REQUEST_STATUSES = void 0;
exports.pairingId = pairingId;
exports.pairingCode = pairingCode;
const common_1 = require("@nestjs/common");
const device_query_dto_1 = require("../../devices/dto/device-query.dto");
exports.REQUEST_STATUSES = ['pending', 'approved', 'rejected', 'cancelled'];
function pairingId(value) {
    if (typeof value !== 'string' || !/^[1-9]\d{0,18}$/.test(value)
        || BigInt(value) > 9223372036854775807n)
        throw new common_1.BadRequestException('Invalid request ID');
    return value;
}
function objectBody(value) {
    if (!value || typeof value !== 'object' || Array.isArray(value)) {
        throw new common_1.BadRequestException('A JSON object is required');
    }
    return value;
}
function pairingCode(value) {
    if (typeof value !== 'string' || !/^[A-Za-z0-9_-]{6,128}$/.test(value)) {
        throw new common_1.BadRequestException('pairingCode must contain 6–128 letters, digits, underscores or hyphens');
    }
    return value;
}
class CreatePairingDto {
    static parse(body) {
        const value = objectBody(body);
        if (Object.keys(value).some(key => key !== 'pairingCode'))
            throw new common_1.BadRequestException('Unknown body field');
        return pairingCode(value.pairingCode);
    }
}
exports.CreatePairingDto = CreatePairingDto;
class ReviewPairingDto {
    static parse(body) {
        const value = body === undefined ? {} : objectBody(body);
        if (Object.keys(value).some(key => key !== 'reviewNote'))
            throw new common_1.BadRequestException('Unknown body field');
        if (value.reviewNote === undefined)
            return null;
        if (typeof value.reviewNote !== 'string' || value.reviewNote.length > 500
            || /[\u0000-\u001f\u007f]/.test(value.reviewNote)) {
            throw new common_1.BadRequestException('reviewNote must be text of at most 500 characters without control characters');
        }
        return value.reviewNote.trim() || null;
    }
}
exports.ReviewPairingDto = ReviewPairingDto;
class PairingListDto {
    page = 1;
    limit = 20;
    status;
    static parse(value) {
        if (Object.keys(value).some(key => !['page', 'limit', 'status'].includes(key))) {
            throw new common_1.BadRequestException('Unknown list filter');
        }
        const bounds = device_query_dto_1.DeviceQueryDto.parse({ page: value.page, limit: value.limit });
        const query = new PairingListDto();
        query.page = bounds.page;
        query.limit = bounds.limit;
        if (value.status !== undefined) {
            if (typeof value.status !== 'string'
                || !exports.REQUEST_STATUSES.includes(value.status.toLowerCase())) {
                throw new common_1.BadRequestException('Invalid pairing request status');
            }
            query.status = value.status.toLowerCase();
        }
        return query;
    }
}
exports.PairingListDto = PairingListDto;
//# sourceMappingURL=pairing.dto.js.map