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
exports.QuotaTransaction = exports.QuotasRepository = void 0;
const common_1 = require("@nestjs/common");
const database_constants_1 = require("../../database/database.constants");
const ai_providers_repository_1 = require("../ai-providers/ai-providers.repository");
const usageColumns = `CAST(id AS CHAR) AS id,CAST(user_id AS CHAR) AS userId,CAST(provider_id AS CHAR) AS providerId,
  CAST(model_id AS CHAR) AS modelId,CAST(conversation_id AS CHAR) AS conversationId,CAST(ai_session_id AS CHAR) AS sessionId,
  request_id AS requestId,request_fingerprint AS fingerprint,CAST(quota_policy_id AS CHAR) AS policyId,
  CAST(reserved_tokens AS CHAR) AS reservedTokens,status,occurred_at AS occurredAt,report_due_at AS reportDueAt,
  report_fingerprint AS reportFingerprint,finalized_at AS finalizedAt`;
const final = "(finalized_at IS NOT NULL OR (request_id IS NULL AND status IN ('success','failed','cancelled')))";
const pending = "(finalized_at IS NULL AND NOT (request_id IS NULL AND status IN ('success','failed','cancelled')))";
let QuotasRepository = class QuotasRepository {
    pool;
    constructor(pool) {
        this.pool = pool;
    }
    async assertSchema() {
        const [columns] = await this.pool.execute(`SELECT COLUMN_NAME AS name,DATA_TYPE AS type,COLLATION_NAME AS collation
      FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='usage_records'
      AND COLUMN_NAME IN ('request_id','request_fingerprint','quota_policy_id','reserved_tokens','report_due_at','report_fingerprint','finalized_at')
      AND (COLUMN_NAME<>'request_id' OR CHARACTER_MAXIMUM_LENGTH=128)
      AND (COLUMN_NAME NOT IN ('request_fingerprint','report_fingerprint') OR (CHARACTER_MAXIMUM_LENGTH=64 AND COLLATION_NAME='ascii_bin'))`);
        const types = { request_id: 'varchar', request_fingerprint: 'char', quota_policy_id: 'bigint', reserved_tokens: 'bigint', report_due_at: 'datetime', report_fingerprint: 'char', finalized_at: 'datetime' };
        if (Object.entries(types).some(([name, type]) => !columns.some(c => c.name === name && c.type === type && (name !== 'request_id' || c.collation === 'ascii_bin'))))
            throw new common_1.ConflictException('QUOTA_SCHEMA_NOT_READY');
        const [indexes] = await this.pool.execute(`SELECT INDEX_NAME AS name,NON_UNIQUE AS nonUnique,
      GROUP_CONCAT(COLUMN_NAME ORDER BY SEQ_IN_INDEX) AS columnsList,SUM(SUB_PART IS NOT NULL) AS prefixes
      FROM information_schema.STATISTICS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='usage_records' GROUP BY INDEX_NAME,NON_UNIQUE`);
        if (!indexes.some(i => Number(i.nonUnique) === 0 && i.columnsList === 'request_id' && Number(i.prefixes) === 0))
            throw new common_1.ConflictException('QUOTA_SCHEMA_NOT_READY');
        const [fks] = await this.pool.execute(`SELECT COLUMN_NAME AS name FROM information_schema.KEY_COLUMN_USAGE
      WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='usage_records' AND COLUMN_NAME='quota_policy_id'
      AND REFERENCED_TABLE_SCHEMA=DATABASE() AND REFERENCED_TABLE_NAME='quota_policies' AND REFERENCED_COLUMN_NAME='id'`);
        if (!fks.length)
            throw new common_1.ConflictException('QUOTA_SCHEMA_NOT_READY');
    }
    async transaction(work) {
        const c = await this.pool.getConnection();
        try {
            await c.query('SET TRANSACTION ISOLATION LEVEL READ COMMITTED');
            await c.beginTransaction();
            try {
                const result = await work(new QuotaTransaction(this.pool, c));
                await c.commit();
                return result;
            }
            catch (e) {
                try {
                    await c.rollback();
                }
                catch (rollback) {
                    throw new AggregateError([e, rollback]);
                }
                throw e;
            }
        }
        finally {
            c.release();
        }
    }
    async overdueRequestIds() {
        const [rows] = await this.pool.execute(`SELECT request_id AS id FROM usage_records WHERE status='admitted'
      AND finalized_at IS NULL AND report_due_at<=UTC_TIMESTAMP() ORDER BY report_due_at,id LIMIT 100`);
        return rows.map(r => r.id);
    }
    async locateRequest(id) {
        const [rows] = await this.pool.execute(`SELECT ${usageColumns} FROM usage_records WHERE request_id=?`, [id]);
        return rows[0] ?? null;
    }
};
exports.QuotasRepository = QuotasRepository;
exports.QuotasRepository = QuotasRepository = __decorate([
    (0, common_1.Injectable)(),
    __param(0, (0, common_1.Inject)(database_constants_1.MYSQL_POOL)),
    __metadata("design:paramtypes", [Object])
], QuotasRepository);
class QuotaTransaction {
    c;
    ai;
    constructor(pool, c) {
        this.c = c;
        this.ai = new ai_providers_repository_1.AITransaction(pool, c);
    }
    async rows(sql, values = []) { const [rows] = await this.c.execute(sql, values); return rows; }
    async now() { return (await this.rows('SELECT UTC_TIMESTAMP() AS now'))[0].now; }
    policies(userId, providerId) {
        return this.rows(`SELECT CAST(id AS CHAR) AS id,CAST(user_id AS CHAR) AS userId,
    CAST(provider_id AS CHAR) AS providerId,requests_per_minute AS requestsPerMinute,requests_per_day AS requestsPerDay,
    CAST(tokens_per_month AS CHAR) AS tokensPerMonth FROM quota_policies WHERE user_id=? AND provider_id=? AND is_active=1 ORDER BY id FOR UPDATE`, [userId, providerId]);
    }
    async request(id) { return (await this.rows(`SELECT ${usageColumns} FROM usage_records WHERE request_id=? FOR UPDATE`, [id]))[0] ?? null; }
    async userMinuteRequests(userId, now) {
        return (await this.rows(`SELECT CAST(COUNT(*) AS CHAR) AS count FROM usage_records
      WHERE user_id=? AND request_kind='LLM' AND occurred_at>? AND occurred_at<=?`, [userId, new Date(now.getTime() - 60000), now]))[0].count;
    }
    async totals(userId, providerId, now) {
        const day = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate()));
        const month = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), 1));
        return (await this.rows(`SELECT
      CAST(COALESCE(SUM(occurred_at>? AND occurred_at<=?),0) AS CHAR) AS minuteRequests,
      CAST(COALESCE(SUM(occurred_at>=? AND occurred_at<=?),0) AS CHAR) AS dayRequests,
      CAST(COALESCE(SUM(CASE WHEN occurred_at>=? AND occurred_at<=? AND ${final} THEN COALESCE(input_tokens,0)+COALESCE(output_tokens,0) ELSE 0 END),0) AS CHAR) AS monthTokens,
      CAST(COALESCE(SUM(CASE WHEN ${pending} THEN COALESCE(reserved_tokens,0) ELSE 0 END),0) AS CHAR) AS reservedTokens,
      CAST(COALESCE(SUM(${pending} AND reserved_tokens IS NULL),0) AS CHAR) AS unboundedRequests
      FROM usage_records WHERE user_id=? AND provider_id=?`, [new Date(now.getTime() - 60000), now, day, now, month, now, userId, providerId]))[0];
    }
    async context(i) {
        let conversationId = i.conversationId;
        if (i.sessionId) {
            const s = (await this.rows(`SELECT CAST(conversation_id AS CHAR) AS conversationId,
        CAST(device_id AS CHAR) AS deviceId,status,ended_at AS endedAt FROM ai_sessions WHERE id=? FOR UPDATE`, [i.sessionId]))[0];
            if (!s || s.status !== 'active' || s.endedAt !== null || s.deviceId !== i.deviceId || (conversationId !== null && conversationId !== s.conversationId))
                throw new common_1.ConflictException('INVALID_AI_CONTEXT');
            conversationId = s.conversationId;
        }
        if (conversationId) {
            const c = (await this.rows(`SELECT CAST(user_id AS CHAR) AS userId,
        CAST(device_id AS CHAR) AS deviceId,status,deleted_at AS deletedAt,ended_at AS endedAt FROM conversations WHERE id=? FOR UPDATE`, [conversationId]))[0];
            if (!c || c.userId !== i.userId || c.deviceId !== i.deviceId || c.status !== 'active' || c.deletedAt !== null || c.endedAt)
                throw new common_1.ConflictException('INVALID_AI_CONTEXT');
        }
        return conversationId;
    }
    async admit(i, hash, policyId, credentialId, conversationId, now, due) {
        await this.c.execute(`INSERT INTO usage_records(user_id,conversation_id,ai_session_id,provider_id,model_id,credential_id,
      request_kind,input_tokens,output_tokens,duration_ms,status,occurred_at,request_id,request_fingerprint,quota_policy_id,reserved_tokens,report_due_at)
      VALUES(?,?,?,?,?,?,'LLM',NULL,NULL,NULL,'admitted',?,?,?,?,?,?)`, [i.userId, conversationId, i.sessionId, i.providerId, i.modelId, credentialId, now, i.requestId, hash, policyId, i.maxTotalTokens, due]);
    }
    async finalize(row, u, hash, now) {
        const [r] = await this.c.execute(`UPDATE usage_records SET status=?,input_tokens=?,output_tokens=?,duration_ms=?,report_fingerprint=?,finalized_at=?
      WHERE id=? AND finalized_at IS NULL`, [u.status, u.inputTokens, u.outputTokens, u.durationMs, hash, now, row.id]);
        if (r.affectedRows !== 1)
            throw new common_1.ConflictException('USAGE_REPORT_CONFLICT');
    }
    async markMissing(row) { await this.c.execute("UPDATE usage_records SET status='report_missing' WHERE id=? AND status='admitted' AND finalized_at IS NULL", [row.id]); }
    async audit(actor, action, entityId, metadata) {
        await this.c.execute("INSERT INTO audit_logs(actor_user_id,action,entity_type,entity_id,metadata,occurred_at) VALUES(?,?,'AI_QUOTA',?,?,UTC_TIMESTAMP())", [actor, action, entityId, JSON.stringify(metadata)]);
    }
    async replacePolicy(userId, providerId, p, now) {
        await this.c.execute('UPDATE quota_policies SET is_active=0,updated_at=? WHERE user_id=? AND provider_id=? AND is_active=1', [now, userId, providerId]);
        await this.c.execute(`INSERT INTO quota_policies(user_id,provider_id,requests_per_minute,requests_per_day,tokens_per_month,is_active,created_at,updated_at)
      VALUES(?,?,?,?,?,1,?,?)`, [userId, providerId, p.requestsPerMinute, p.requestsPerDay, p.tokensPerMonth, now, now]);
        return (await this.rows('SELECT CAST(LAST_INSERT_ID() AS CHAR) AS id'))[0].id;
    }
    async statistics(userId, providerId, from, to) {
        const conditions = ['occurred_at>=? AND occurred_at<?'];
        const values = [from, to];
        if (userId) {
            conditions.push('user_id=?');
            values.push(userId);
        }
        if (providerId) {
            conditions.push('provider_id=?');
            values.push(providerId);
        }
        return (await this.rows(`SELECT CAST(COUNT(*) AS CHAR) AS requestsUsed,
      CAST(COALESCE(SUM(CASE WHEN ${final} THEN COALESCE(input_tokens,0) ELSE 0 END),0) AS CHAR) AS inputTokens,
      CAST(COALESCE(SUM(CASE WHEN ${final} THEN COALESCE(output_tokens,0) ELSE 0 END),0) AS CHAR) AS outputTokens,
      CAST(COALESCE(SUM(CASE WHEN NOT ${final} THEN COALESCE(reserved_tokens,0) ELSE 0 END),0) AS CHAR) AS reservedTokens,
      CAST(COALESCE(SUM(NOT ${final} AND reserved_tokens IS NULL),0) AS CHAR) AS unboundedRequests
      FROM usage_records WHERE ${conditions.join(' AND ')}`, values))[0];
    }
}
exports.QuotaTransaction = QuotaTransaction;
//# sourceMappingURL=quotas.repository.js.map