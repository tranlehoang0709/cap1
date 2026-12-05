"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.UsersServiceError = void 0;
class UsersServiceError extends Error {
    code;
    constructor(code, message) {
        super(message);
        this.code = code;
        this.name = 'UsersServiceError';
    }
}
exports.UsersServiceError = UsersServiceError;
//# sourceMappingURL=users.errors.js.map