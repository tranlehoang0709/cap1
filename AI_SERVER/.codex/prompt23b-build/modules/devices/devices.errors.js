"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.DevicesServiceError = void 0;
class DevicesServiceError extends Error {
    code;
    constructor(code, message) {
        super(message);
        this.code = code;
        this.name = 'DevicesServiceError';
    }
}
exports.DevicesServiceError = DevicesServiceError;
//# sourceMappingURL=devices.errors.js.map