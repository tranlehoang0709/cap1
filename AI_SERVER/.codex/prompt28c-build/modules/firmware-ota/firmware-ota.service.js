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
exports.FirmwareOtaService = void 0;
const common_1 = require("@nestjs/common");
const firmware_ota_repository_1 = require("./firmware-ota.repository");
let FirmwareOtaService = class FirmwareOtaService {
    r;
    constructor(r) {
        this.r = r;
    }
    list() { return this.r.list(); }
    create(a, u) { if (!/^[a-f0-9]{64}$/i.test(a.checksum_sha256))
        throw new common_1.BadRequestException('checksum_sha256 must be SHA-256'); return this.r.create(a, u); }
    release(id) { return this.r.release(id); }
    async check(model, current) { const f = await this.r.latest(model); return { update_available: Boolean(f && f.version !== current), current_version: current, firmware: f }; }
    updateStatus(id, status, deviceId) { if (!['downloading', 'installing', 'completed', 'failed'].includes(status))
        throw new common_1.BadRequestException('Invalid OTA status'); return this.r.updateStatus(id, status, deviceId); }
};
exports.FirmwareOtaService = FirmwareOtaService;
exports.FirmwareOtaService = FirmwareOtaService = __decorate([
    (0, common_1.Injectable)(),
    __metadata("design:paramtypes", [firmware_ota_repository_1.FirmwareOtaRepository])
], FirmwareOtaService);
//# sourceMappingURL=firmware-ota.service.js.map