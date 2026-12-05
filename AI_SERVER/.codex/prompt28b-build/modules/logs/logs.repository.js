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
exports.LogsRepository = void 0;
const common_1 = require("@nestjs/common");
const database_constants_1 = require("../../database/database.constants");
let LogsRepository = class LogsRepository {
    pool;
    constructor(pool) {
        this.pool = pool;
    }
    async ingest(d) {
        const [r] = await this.pool.query('INSERT INTO system_logs(instance_id,device_id,severity,component,event_code,message,occurred_at) VALUES(?,?,?,?,?,?,COALESCE(?,CURRENT_TIMESTAMP))', [d.instance_id ?? null, d.device_id ?? null, d.severity, d.component, d.event_code ?? null, d.message ?? null, d.occurred_at ?? null]);
        return { id: String(r.insertId) };
    }
    async system(page, limit, severity, component) {
        const where = [];
        const params = [];
        if (severity) {
            where.push('severity=?');
            params.push(severity);
        }
        if (component) {
            where.push('component=?');
            params.push(component);
        }
        const clause = where.length ? ` WHERE ${where.join(' AND ')}` : '';
        const [n] = await this.pool.query(`SELECT COUNT(*) total FROM system_logs${clause}`, params);
        const [rows] = await this.pool.query(`SELECT id,instance_id,device_id,severity,component,event_code,message,occurred_at FROM system_logs${clause} ORDER BY occurred_at DESC LIMIT ? OFFSET ?`, [...params, limit, (page - 1) * limit]);
        return { items: rows, total: Number(n[0]?.total ?? 0) };
    }
    async audit(page, limit) {
        const [n] = await this.pool.query('SELECT COUNT(*) total FROM audit_logs');
        const [rows] = await this.pool.query('SELECT id,actor_user_id,action,entity_type,entity_id,metadata,occurred_at FROM audit_logs ORDER BY occurred_at DESC LIMIT ? OFFSET ?', [limit, (page - 1) * limit]);
        return { items: rows, total: Number(n[0]?.total ?? 0) };
    }
};
exports.LogsRepository = LogsRepository;
exports.LogsRepository = LogsRepository = __decorate([
    (0, common_1.Injectable)(),
    __param(0, (0, common_1.Inject)(database_constants_1.MYSQL_POOL)),
    __metadata("design:paramtypes", [Object])
], LogsRepository);
//# sourceMappingURL=logs.repository.js.map