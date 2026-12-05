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
exports.FirmwareOtaRepository = void 0;
const common_1 = require("@nestjs/common");
const database_constants_1 = require("../../database/database.constants");
let FirmwareOtaRepository = class FirmwareOtaRepository {
    p;
    constructor(p) {
        this.p = p;
    }
    async list() { const [r] = await this.p.execute('SELECT id,hardware_model,version,file_uri,checksum_sha256,uploaded_by,released_at,created_at FROM firmware_versions ORDER BY created_at DESC'); return r; }
    async create(a, u) { const [r] = await this.p.execute('INSERT INTO firmware_versions(hardware_model,version,file_uri,checksum_sha256,uploaded_by,created_at) VALUES(?,?,?,?,?,UTC_TIMESTAMP())', [a.hardware_model, a.version, a.file_uri, a.checksum_sha256, u]); return String(r.insertId); }
    async release(id) { await this.p.execute('UPDATE firmware_versions SET released_at=COALESCE(released_at,UTC_TIMESTAMP()) WHERE id=?', [id]); return (await this.p.execute('SELECT * FROM firmware_versions WHERE id=?', [id]))[0][0]; }
    async latest(model) { const [r] = await this.p.execute('SELECT * FROM firmware_versions WHERE hardware_model=? AND released_at IS NOT NULL ORDER BY created_at DESC LIMIT 1', [model]); return r[0] ?? null; }
    async updateStatus(id, status, deviceId) { await this.p.execute('UPDATE ota_updates SET status=?,completed_at=IF(? IN (\'completed\',\'failed\'),CURRENT_TIMESTAMP,completed_at) WHERE id=? AND device_id=?', [status, status, id, deviceId]); return { success: true }; }
};
exports.FirmwareOtaRepository = FirmwareOtaRepository;
exports.FirmwareOtaRepository = FirmwareOtaRepository = __decorate([
    (0, common_1.Injectable)(),
    __param(0, (0, common_1.Inject)(database_constants_1.MYSQL_POOL)),
    __metadata("design:paramtypes", [Object])
], FirmwareOtaRepository);
//# sourceMappingURL=firmware-ota.repository.js.map