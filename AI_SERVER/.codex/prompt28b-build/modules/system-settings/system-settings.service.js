"use strict";
var __decorate = (this && this.__decorate) || function (decorators, target, key, desc) {
    var c = arguments.length, r = c < 3 ? target : desc === null ? desc = Object.getOwnPropertyDescriptor(target, key) : desc, d;
    if (typeof Reflect === "object" && typeof Reflect.decorate === "function") r = Reflect.decorate(decorators, target, key, desc);
    else for (var i = decorators.length - 1; i >= 0; i--) if (d = decorators[i]) r = (c < 3 ? d(r) : c > 3 ? d(target, key, r) : d(target, key)) || r;
    return c > 3 && r && Object.defineProperty(target, key, r), r;
};
var __metadata = (this && this.__metadata) || function (k, v) {
    if (typeof Reflect === "object" && typeof Reflect.metadata === "function") return Reflect.metadata(k, v);
};
Object.defineProperty(exports, "__esModule", { value: true });
exports.SystemSettingsService = void 0;
const common_1 = require("@nestjs/common");
const system_settings_repository_1 = require("./system-settings.repository");
let SystemSettingsService = class SystemSettingsService {
    r;
    constructor(r) {
        this.r = r;
    }
    list() { return this.r.list(); }
    async get(k) { const v = await this.r.get(k); if (!v)
        throw new common_1.NotFoundException('Setting was not found'); return v; }
    upsert(k, v, u) { if (!/^[A-Za-z0-9_.-]{1,120}$/.test(k))
        throw new common_1.BadRequestException('Invalid setting key'); if (/secret|token|password|api[_-]?key/i.test(k))
        throw new common_1.BadRequestException('Sensitive settings must not be stored here'); return this.r.upsert(k, v, u); }
};
exports.SystemSettingsService = SystemSettingsService;
exports.SystemSettingsService = SystemSettingsService = __decorate([
    (0, common_1.Injectable)(),
    __metadata("design:paramtypes", [system_settings_repository_1.SystemSettingsRepository])
], SystemSettingsService);
//# sourceMappingURL=system-settings.service.js.map