"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.DeviceAuth = exports.IS_DEVICE_AUTH_KEY = void 0;
const common_1 = require("@nestjs/common");
exports.IS_DEVICE_AUTH_KEY = 'isDeviceAuth';
const DeviceAuth = () => (0, common_1.SetMetadata)(exports.IS_DEVICE_AUTH_KEY, true);
exports.DeviceAuth = DeviceAuth;
//# sourceMappingURL=device-auth.decorator.js.map