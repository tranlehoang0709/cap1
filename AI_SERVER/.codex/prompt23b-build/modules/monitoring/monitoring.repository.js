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
exports.MonitoringRepository = void 0;
const common_1 = require("@nestjs/common");
const database_constants_1 = require("../../database/database.constants");
let MonitoringRepository = class MonitoringRepository {
    pool;
    constructor(pool) {
        this.pool = pool;
    }
    async sweepStaleDevices() {
        const [result] = await this.pool.query("UPDATE devices SET connection_status='offline',updated_at=CURRENT_TIMESTAMP WHERE connection_status='online' AND last_seen_at < (CURRENT_TIMESTAMP - INTERVAL 120 SECOND)");
        return Number(result.affectedRows ?? 0);
    }
    async dashboard() {
        await this.sweepStaleDevices();
        const q = async (sql) => { const [r] = await this.pool.query(sql); return Number(r[0]?.total ?? 0); };
        return { users: await q('SELECT COUNT(*) total FROM users'), devices: await q('SELECT COUNT(*) total FROM devices'), assigned_devices: await q("SELECT COUNT(*) total FROM devices WHERE lifecycle_status='assigned'"), online_devices: await q("SELECT COUNT(*) total FROM devices WHERE connection_status='online'"), conversations: await q('SELECT COUNT(*) total FROM conversations WHERE deleted_at IS NULL'), usage_today: await q('SELECT COUNT(*) total FROM usage_records WHERE occurred_at>=CURRENT_DATE'), generated_at: new Date().toISOString() };
    }
    async instances() { const [r] = await this.pool.query('SELECT id,instance_code,status,last_healthcheck_at,started_at FROM ai_server_instances ORDER BY instance_code'); return r; }
    async heartbeat(d) {
        await this.pool.query('INSERT INTO ai_server_instances(instance_code,status,last_healthcheck_at,started_at) VALUES(?,?,CURRENT_TIMESTAMP,COALESCE(?,CURRENT_TIMESTAMP)) ON DUPLICATE KEY UPDATE status=VALUES(status),last_healthcheck_at=CURRENT_TIMESTAMP,started_at=COALESCE(started_at,VALUES(started_at))', [d.instance_code, d.status ?? 'online', d.started_at ?? null]);
        const [r] = await this.pool.query('SELECT id,instance_code,status,last_healthcheck_at,started_at FROM ai_server_instances WHERE instance_code=?', [d.instance_code]);
        return r[0] ?? null;
    }
    async metrics(instanceId, d) {
        const [r] = await this.pool.query('INSERT INTO resource_metrics(instance_id,cpu_percent,memory_percent,gpu_percent,gpu_memory_percent,active_sessions,recorded_at) VALUES(?,?,?,?,?,?,COALESCE(?,CURRENT_TIMESTAMP))', [instanceId, d.cpu_percent ?? null, d.memory_percent ?? null, d.gpu_percent ?? null, d.gpu_memory_percent ?? null, d.active_sessions ?? null, d.recorded_at ?? null]);
        return { id: String(r.insertId) };
    }
    async instanceMetrics(instanceId, limit = 20) {
        const [rows] = await this.pool.query('SELECT id,instance_id,cpu_percent,memory_percent,gpu_percent,gpu_memory_percent,active_sessions,recorded_at FROM resource_metrics WHERE instance_id=? ORDER BY recorded_at DESC,id DESC LIMIT ?', [instanceId, limit]);
        return rows.map((r) => ({
            id: String(r.id),
            instance_id: String(r.instance_id),
            cpu_percent: r.cpu_percent === null || r.cpu_percent === undefined ? null : Number(r.cpu_percent),
            memory_percent: r.memory_percent === null || r.memory_percent === undefined ? null : Number(r.memory_percent),
            gpu_percent: r.gpu_percent === null || r.gpu_percent === undefined ? null : Number(r.gpu_percent),
            gpu_memory_percent: r.gpu_memory_percent === null || r.gpu_memory_percent === undefined ? null : Number(r.gpu_memory_percent),
            active_sessions: r.active_sessions === null || r.active_sessions === undefined ? null : Number(r.active_sessions),
            recorded_at: r.recorded_at,
        }));
    }
};
exports.MonitoringRepository = MonitoringRepository;
exports.MonitoringRepository = MonitoringRepository = __decorate([
    (0, common_1.Injectable)(),
    __param(0, (0, common_1.Inject)(database_constants_1.MYSQL_POOL)),
    __metadata("design:paramtypes", [Object])
], MonitoringRepository);
//# sourceMappingURL=monitoring.repository.js.map