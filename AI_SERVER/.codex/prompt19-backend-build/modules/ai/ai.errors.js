"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.AiServiceError = void 0;
class AiServiceError extends Error {
    code;
    constructor(code, message) {
        super(message);
        this.code = code;
        this.name = 'AiServiceError';
    }
}
exports.AiServiceError = AiServiceError;
//# sourceMappingURL=ai.errors.js.map