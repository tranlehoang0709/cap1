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
exports.InternalApiRepository = void 0;
const common_1 = require("@nestjs/common");
const assignment_access_1 = require("../devices/assignment-access");
const database_constants_1 = require("../../database/database.constants");
let InternalApiRepository = class InternalApiRepository {
    pool;
    constructor(pool) {
        this.pool = pool;
    }
    async createSession(d) {
        const c = await this.pool.getConnection();
        try {
            await c.query('SET TRANSACTION ISOLATION LEVEL READ COMMITTED');
            await c.beginTransaction();
            const [candidate] = await c.execute('SELECT device_id FROM conversations WHERE id=?', [d.conversation_id]);
            if (candidate[0]?.device_id != null)
                await c.execute('SELECT id FROM devices WHERE id=? FOR UPDATE', [candidate[0].device_id]);
            const [context] = await c.execute(`SELECT c.id FROM conversations c
        WHERE c.id=? AND c.device_id <=> ? AND c.deleted_at IS NULL AND ${assignment_access_1.visibleConversation} FOR UPDATE`, [d.conversation_id, d.device_id ?? null]);
            if (!context.length)
                throw new common_1.ConflictException('INVALID_AI_CONTEXT');
            await c.execute(`INSERT INTO ai_sessions(conversation_id,device_id,ai_server_instance_id,status,started_at)
        VALUES(?,?,?,?,CURRENT_TIMESTAMP)`, [d.conversation_id, d.device_id ?? null, d.ai_server_instance_id ?? null, d.status ?? 'active']);
            const [ids] = await c.execute('SELECT CAST(LAST_INSERT_ID() AS CHAR) AS id');
            const [rows] = await c.execute('SELECT * FROM ai_sessions WHERE id=?', [ids[0].id]);
            await c.commit();
            return rows[0];
        }
        catch (error) {
            await c.rollback();
            throw error;
        }
        finally {
            c.release();
        }
    }
    async session(id) { const [r] = await this.pool.query('SELECT id,conversation_id,device_id,ai_server_instance_id,status,started_at,ended_at,error_code FROM ai_sessions WHERE id=?', [id]); return r[0] ?? null; }
    async updateSession(id, d) {
        const [r] = await this.pool.query(`UPDATE ai_sessions s JOIN conversations c ON c.id=s.conversation_id
      SET s.status=?,s.error_code=?,s.ended_at=IF(? IN ('completed','failed','closed'),CURRENT_TIMESTAMP,s.ended_at)
      WHERE s.id=? AND s.status<>'revoked' AND c.deleted_at IS NULL AND ${assignment_access_1.visibleConversation}`, [d.status, d.error_code ?? null, d.status, id]);
        if (!r.affectedRows)
            throw new common_1.ConflictException('INVALID_AI_CONTEXT');
        return this.session(id);
    }
    async usage(d) { const [r] = await this.pool.query('INSERT INTO usage_records(user_id,conversation_id,ai_session_id,provider_id,model_id,credential_id,request_kind,input_tokens,output_tokens,duration_ms,status,occurred_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,COALESCE(?,CURRENT_TIMESTAMP))', [d.user_id, d.conversation_id ?? null, d.ai_session_id ?? null, d.provider_id, d.model_id ?? null, d.credential_id ?? null, d.request_kind, d.input_tokens ?? null, d.output_tokens ?? null, d.duration_ms ?? null, d.status ?? 'success', d.occurred_at ?? null]); return { id: String(r.insertId) }; }
};
exports.InternalApiRepository = InternalApiRepository;
exports.InternalApiRepository = InternalApiRepository = __decorate([
    (0, common_1.Injectable)(),
    __param(0, (0, common_1.Inject)(database_constants_1.MYSQL_POOL)),
    __metadata("design:paramtypes", [Object])
], InternalApiRepository);
//# sourceMappingURL=internal-api.repository.js.map