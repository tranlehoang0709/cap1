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
var __param = (this && this.__param) || function (paramIndex, decorator) {
    return function (target, key) { decorator(target, key, paramIndex); }
};
Object.defineProperty(exports, "__esModule", { value: true });
exports.SystemSettingsRepository = void 0;
const common_1 = require("@nestjs/common");
const database_constants_1 = require("../../database/database.constants");
let SystemSettingsRepository = class SystemSettingsRepository {
    p;
    constructor(p) {
        this.p = p;
    }
    list() { return this.p.execute('SELECT setting_key,setting_value,updated_by,updated_at FROM system_settings ORDER BY setting_key').then(([r]) => r); }
    get(k) { return this.p.execute('SELECT setting_key,setting_value,updated_by,updated_at FROM system_settings WHERE setting_key=?', [k]).then(([r]) => r[0] ?? null); }
    async upsert(k, v, u) { await this.p.execute('INSERT INTO system_settings(setting_key,setting_value,updated_by,updated_at) VALUES(?,?,?,CURRENT_TIMESTAMP) ON DUPLICATE KEY UPDATE setting_value=VALUES(setting_value),updated_by=VALUES(updated_by),updated_at=CURRENT_TIMESTAMP', [k, JSON.stringify(v), u]); return (await this.p.execute('SELECT setting_key,setting_value,updated_by,updated_at FROM system_settings WHERE setting_key=?', [k]))[0][0]; }
};
exports.SystemSettingsRepository = SystemSettingsRepository;
exports.SystemSettingsRepository = SystemSettingsRepository = __decorate([
    (0, common_1.Injectable)(),
    __param(0, (0, common_1.Inject)(database_constants_1.MYSQL_POOL)),
    __metadata("design:paramtypes", [Object])
], SystemSettingsRepository);
//# sourceMappingURL=system-settings.repository.js.map