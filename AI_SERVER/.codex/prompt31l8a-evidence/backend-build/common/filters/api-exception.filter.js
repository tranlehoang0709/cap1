"use strict";
var __decorate = (this && this.__decorate) || function (decorators, target, key, desc) {
    var c = arguments.length, r = c < 3 ? target : desc === null ? desc = Object.getOwnPropertyDescriptor(target, key) : desc, d;
    if (typeof Reflect === "object" && typeof Reflect.decorate === "function") r = Reflect.decorate(decorators, target, key, desc);
    else for (var i = decorators.length - 1; i >= 0; i--) if (d = decorators[i]) r = (c < 3 ? d(r) : c > 3 ? d(target, key, r) : d(target, key)) || r;
    return c > 3 && r && Object.defineProperty(target, key, r), r;
};
Object.defineProperty(exports, "__esModule", { value: true });
exports.ApiExceptionFilter = void 0;
const common_1 = require("@nestjs/common");
const users_errors_1 = require("../../modules/users/users.errors");
const devices_errors_1 = require("../../modules/devices/devices.errors");
const ai_errors_1 = require("../../modules/ai/ai.errors");
const USER_ERROR_STATUS = {
    USER_NOT_FOUND: 404,
    FORBIDDEN: 403,
    INVALID_INPUT: 400,
    INVALID_ROLE: 400,
    INVALID_STATUS: 400,
    ROLE_NOT_FOUND: 500,
    ROLE_DATA_INCONSISTENT: 409,
    LAST_ADMIN_PROTECTED: 409,
};
let ApiExceptionFilter = class ApiExceptionFilter {
    catch(exception, host) {
        const http = host.switchToHttp();
        const request = http.getRequest();
        const response = http.getResponse();
        let status = common_1.HttpStatus.INTERNAL_SERVER_ERROR;
        let code = 'INTERNAL_ERROR';
        let message = 'An unexpected error occurred';
        if (exception instanceof users_errors_1.UsersServiceError) {
            status = USER_ERROR_STATUS[exception.code] ?? common_1.HttpStatus.INTERNAL_SERVER_ERROR;
            code = exception.code;
            message = status < 500 ? exception.message : 'The request could not be completed';
        }
        else if (exception instanceof devices_errors_1.DevicesServiceError) {
            const statuses = {
                DEVICE_NOT_FOUND: 404, DEVICE_NOT_OWNED: 403, DEVICE_ALREADY_ASSIGNED: 409, DEVICE_NOT_AVAILABLE: 409,
                PAIRING_CODE_INVALID: 400, PAIRING_REQUEST_NOT_FOUND: 404, PAIRING_REQUEST_INVALID_STATE: 409,
                CREDENTIAL_INVALID: 401, INVALID_INPUT: 400,
            };
            status = statuses[exception.code] ?? common_1.HttpStatus.INTERNAL_SERVER_ERROR;
            code = exception.code;
            message = status < 500 ? exception.message : 'The request could not be completed';
        }
        else if (exception instanceof ai_errors_1.AiServiceError) {
            const statuses = { PROVIDER_NOT_FOUND: 404, PROVIDER_UNAVAILABLE: 409, API_KEY_NOT_FOUND: 404, CONVERSATION_NOT_FOUND: 404, QUOTA_EXCEEDED: 429, QUOTA_NOT_FOUND: 404 };
            status = statuses[exception.code] ?? common_1.HttpStatus.INTERNAL_SERVER_ERROR;
            code = exception.code;
            message = status < 500 ? exception.message : 'The request could not be completed';
        }
        else if (exception instanceof common_1.HttpException) {
            status = exception.getStatus();
            code = 'HTTP_ERROR';
            const payload = exception.getResponse();
            if (typeof payload === 'string')
                message = payload;
            else if (payload && typeof payload === 'object') {
                const body = payload;
                const validCode = (value) => typeof value === 'string' && /^[A-Z][A-Z0-9_]{0,63}$/.test(value);
                const fallback = typeof body.error === 'string' ? body.error.toUpperCase().replaceAll(' ', '_') : undefined;
                code = validCode(body.code) ? body.code : validCode(fallback) ? fallback : 'HTTP_ERROR';
                message = Array.isArray(body.message) ? body.message.join('; ') : body.message ?? message;
            }
            if (status >= 500)
                message = 'The request could not be completed';
        }
        response.status(status).json({ statusCode: status, code, message, path: request.url, timestamp: new Date().toISOString() });
    }
};
exports.ApiExceptionFilter = ApiExceptionFilter;
exports.ApiExceptionFilter = ApiExceptionFilter = __decorate([
    (0, common_1.Catch)()
], ApiExceptionFilter);
//# sourceMappingURL=api-exception.filter.js.map