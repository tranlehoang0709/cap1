"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.DevicePrincipal = void 0;
const common_1 = require("@nestjs/common");
exports.DevicePrincipal = (0, common_1.createParamDecorator)((_data, context) => context.switchToHttp().getRequest().device);
//# sourceMappingURL=device-principal.decorator.js.map