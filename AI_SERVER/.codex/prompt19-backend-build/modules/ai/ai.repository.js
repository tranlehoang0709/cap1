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
exports.AiRepository = void 0;
const common_1 = require("@nestjs/common");
const assignment_access_1 = require("../devices/assignment-access");
const database_constants_1 = require("../../database/database.constants");
const ai_errors_1 = require("./ai.errors");
let AiRepository = class AiRepository {
    pool;
    constructor(pool) {
        this.pool = pool;
    }
    async providers() { const [rows] = await this.pool.execute('SELECT id, code, name, is_enabled, health_status FROM ai_providers ORDER BY code'); return rows.map(provider); }
    async models(providerId) { const [rows] = await this.pool.execute('SELECT id,provider_id,model_code,capability,is_enabled FROM ai_models WHERE provider_id=? ORDER BY capability,model_code', [providerId]); return rows.map((r) => ({ id: String(r.id), provider_id: String(r.provider_id), model_code: r.model_code, capability: r.capability, is_enabled: Boolean(r.is_enabled) })); }
    async allModels() { const [rows] = await this.pool.execute('SELECT id,provider_id,model_code,capability,is_enabled FROM ai_models ORDER BY provider_id,capability,model_code'); return rows.map(model); }
    async createModel(providerId, modelCode, capability, enabled) { const [r] = await this.pool.execute('INSERT INTO ai_models(provider_id,model_code,capability,is_enabled) VALUES(?,?,?,?)', [providerId, modelCode, capability, enabled]); return this.model(String(r.insertId)); }
    async updateModel(id, input) { const fields = [], values = []; if (input.model_code !== undefined) {
        fields.push('model_code=?');
        values.push(input.model_code);
    } if (input.is_enabled !== undefined) {
        fields.push('is_enabled=?');
        values.push(input.is_enabled);
    } if (!fields.length)
        return null; values.push(id); const [r] = await this.pool.execute(`UPDATE ai_models SET ${fields.join(',')} WHERE id=?`, values); return r.affectedRows ? this.model(id) : null; }
    async model(id) { const [rows] = await this.pool.execute('SELECT id,provider_id,model_code,capability,is_enabled FROM ai_models WHERE id=? LIMIT 1', [id]); return rows[0] ? model(rows[0]) : null; }
    async compatibleModel(id, providerId) { const [rows] = await this.pool.execute('SELECT id FROM ai_models WHERE id=? AND provider_id=? AND capability=\'llm\' AND is_enabled=1 LIMIT 1', [id, providerId]); return !!rows[0]; }
    async provider(id) { const [rows] = await this.pool.execute('SELECT id, code, name, is_enabled, health_status FROM ai_providers WHERE id = ? LIMIT 1', [id]); return rows[0] ? provider(rows[0]) : null; }
    async setProvider(id, enabled, health) { await this.pool.execute('UPDATE ai_providers SET is_enabled = ?, health_status = ? WHERE id = ?', [enabled, health, id]); return this.provider(id); }
    async transaction(work) {
        const c = await this.pool.getConnection();
        try {
            await c.query('SET TRANSACTION ISOLATION LEVEL READ COMMITTED');
            await c.beginTransaction();
            const result = await work(c);
            await c.commit();
            return result;
        }
        catch (error) {
            await c.rollback();
            throw error;
        }
        finally {
            c.release();
        }
    }
    async readProfile(c, userId) {
        const [rows] = await c.execute(`SELECT p.user_id,p.assistant_name,p.system_prompt,p.language_code,p.voice_code,
      p.preferred_provider_id,p.preferred_llm_model_id,p.updated_at FROM ai_profiles p WHERE p.user_id=? LIMIT 1`, [userId]);
        return rows[0] ?? null;
    }
    async profile(userId) {
        return this.transaction(async (c) => {
            await (0, assignment_access_1.requireApprovedRobot)(this.pool, c, userId);
            return this.readProfile(c, userId);
        });
    }
    async upsertProfile(userId, data) {
        return this.transaction(async (c) => {
            await (0, assignment_access_1.requireApprovedRobot)(this.pool, c, userId);
            await c.execute(`INSERT INTO ai_profiles (user_id,assistant_name,system_prompt,language_code,voice_code,preferred_provider_id,preferred_llm_model_id,updated_at)
        VALUES (?,?,?,?,?,?,?,CURRENT_TIMESTAMP) ON DUPLICATE KEY UPDATE assistant_name=VALUES(assistant_name),system_prompt=VALUES(system_prompt),language_code=VALUES(language_code),voice_code=VALUES(voice_code),preferred_provider_id=VALUES(preferred_provider_id),preferred_llm_model_id=VALUES(preferred_llm_model_id),updated_at=CURRENT_TIMESTAMP`, [userId, data.assistant_name, data.system_prompt, data.language_code, data.voice_code, data.preferred_provider_id, data.preferred_llm_model_id]);
            return this.readProfile(c, userId);
        });
    }
    async createCredential(providerId, userId, label, encrypted, hint) {
        const [r] = await this.pool.execute(`INSERT INTO api_credentials (provider_id,owner_scope,owner_user_id,label,secret_ciphertext,secret_hint,is_active,created_at) VALUES (?,'USER',?,?,?,?,1,CURRENT_TIMESTAMP)`, [providerId, userId, label, encrypted, hint]);
        return String(r.insertId);
    }
    async replaceCredential(id, userId, label, encrypted, hint) { const [r] = await this.pool.execute(`UPDATE api_credentials SET label=?,secret_ciphertext=?,secret_hint=? WHERE id=? AND owner_scope='USER' AND owner_user_id=? AND is_active=1 AND revoked_at IS NULL`, [label, encrypted, hint, id, userId]); if (r.affectedRows !== 1)
        return null; const [rows] = await this.pool.execute('SELECT id,provider_id,label,is_active FROM api_credentials WHERE id=? AND owner_scope=\'USER\' AND owner_user_id=? LIMIT 1', [id, userId]); const row = rows[0]; return row ? { id: String(row.id), provider_id: String(row.provider_id), label: row.label, is_active: Boolean(row.is_active) } : null; }
    async listCredentials(userId) { const [rows] = await this.pool.execute(`SELECT id,provider_id,label,secret_hint,is_active,created_at,revoked_at FROM api_credentials WHERE owner_scope='USER' AND owner_user_id=? ORDER BY created_at DESC`, [userId]); return rows.map(credential); }
    async listSystemCredentials() { const [rows] = await this.pool.execute(`SELECT id,provider_id,label,secret_hint,is_active,created_at,revoked_at FROM api_credentials WHERE owner_scope='SYSTEM' ORDER BY created_at DESC`); return rows.map(credential); }
    async createSystemCredential(providerId, label, encrypted, hint) { const [r] = await this.pool.execute(`INSERT INTO api_credentials(provider_id,owner_scope,owner_user_id,label,secret_ciphertext,secret_hint,is_active,created_at) VALUES(?,'SYSTEM',NULL,?,?,?,1,CURRENT_TIMESTAMP)`, [providerId, label, encrypted, hint]); return String(r.insertId); }
    async revokeSystemCredential(id) { const [r] = await this.pool.execute(`UPDATE api_credentials SET is_active=0,revoked_at=CURRENT_TIMESTAMP WHERE id=? AND owner_scope='SYSTEM' AND revoked_at IS NULL`, [id]); return r.affectedRows === 1; }
    async revokeCredential(id, userId) { const [r] = await this.pool.execute(`UPDATE api_credentials SET is_active=0,revoked_at=CURRENT_TIMESTAMP WHERE id=? AND owner_scope='USER' AND owner_user_id=? AND revoked_at IS NULL`, [id, userId]); return r.affectedRows === 1; }
    async providerEnabled(id) { const [rows] = await this.pool.execute('SELECT id,code,name,is_enabled,health_status FROM ai_providers WHERE id=? LIMIT 1', [id]); return rows[0] ? provider(rows[0]) : null; }
    async quota(userId, providerId) { const [rows] = await this.pool.execute(`SELECT requests_per_minute,requests_per_day,tokens_per_month FROM quota_policies WHERE is_active=1 AND (user_id=? OR user_id IS NULL) AND (provider_id=? OR provider_id IS NULL) ORDER BY user_id IS NULL,provider_id IS NULL,id DESC`, [userId, providerId]); return rows[0] ?? null; }
    async quotas(userId) { const [rows] = await this.pool.execute(`SELECT id,user_id,provider_id,requests_per_minute,requests_per_day,tokens_per_month,is_active,created_at,updated_at FROM quota_policies WHERE (? IS NULL OR user_id=?) ORDER BY updated_at DESC`, [userId, userId]); return rows.map((r) => ({ ...r, id: String(r.id), user_id: r.user_id === null ? null : String(r.user_id), provider_id: r.provider_id === null ? null : String(r.provider_id), is_active: Boolean(r.is_active) })); }
    async upsertQuota(userId, providerId, rpm, rpd, monthly) {
        const [existing] = await this.pool.execute('SELECT id FROM quota_policies WHERE user_id <=> ? AND provider_id <=> ? ORDER BY id DESC LIMIT 1', [userId, providerId]);
        if (existing[0]) {
            await this.pool.execute('UPDATE quota_policies SET requests_per_minute=?,requests_per_day=?,tokens_per_month=?,is_active=1,updated_at=CURRENT_TIMESTAMP WHERE id=?', [rpm, rpd, monthly, existing[0].id]);
        }
        else {
            await this.pool.execute(`INSERT INTO quota_policies (user_id,provider_id,requests_per_minute,requests_per_day,tokens_per_month,is_active,created_at,updated_at) VALUES (?,?,?,?,?,1,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)`, [userId, providerId, rpm, rpd, monthly]);
        }
        return this.quotas(userId);
    }
    async deactivateQuota(id) { const [r] = await this.pool.execute('UPDATE quota_policies SET is_active=0,updated_at=CURRENT_TIMESTAMP WHERE id=? AND is_active=1', [id]); return r.affectedRows === 1; }
    async useCount(userId, providerId, from) { const [rows] = await this.pool.execute('SELECT COUNT(*) total FROM usage_records WHERE user_id=? AND provider_id=? AND occurred_at>=? AND status=\'success\'', [userId, providerId, from]); return Number(rows[0]?.total ?? 0); }
    async usageSince(userId, providerId, from) { const [rows] = await this.pool.execute('SELECT COUNT(*) requests, COALESCE(SUM(input_tokens+output_tokens),0) tokens FROM usage_records WHERE user_id=? AND provider_id=? AND occurred_at>=? AND status=\'success\'', [userId, providerId, from]); return { requests: Number(rows[0]?.requests ?? 0), tokens: Number(rows[0]?.tokens ?? 0) }; }
    async usageSummary(userId, from, to) { const [rows] = await this.pool.execute(`SELECT provider_id,COUNT(*) requests,COALESCE(SUM(input_tokens),0) input_tokens,COALESCE(SUM(output_tokens),0) output_tokens FROM usage_records WHERE user_id=? AND occurred_at>=? AND occurred_at<? GROUP BY provider_id ORDER BY requests DESC`, [userId, from, to]); return rows.map((r) => ({ provider_id: String(r.provider_id), requests: Number(r.requests), input_tokens: Number(r.input_tokens), output_tokens: Number(r.output_tokens), tokens: Number(r.input_tokens) + Number(r.output_tokens) })); }
    async createConversation(userId, title, providerId, content, response) {
        const c = await this.pool.getConnection();
        try {
            await c.beginTransaction();
            const [r] = await c.execute(`INSERT INTO conversations (user_id,channel,title,status,started_at) VALUES (?,'WEB',?,'active',CURRENT_TIMESTAMP)`, [userId, title]);
            const id = String(r.insertId);
            await c.execute(`INSERT INTO messages (conversation_id,role,content,created_at) VALUES (?, 'user', ?, CURRENT_TIMESTAMP), (?, 'assistant', ?, CURRENT_TIMESTAMP)`, [id, content, id, response]);
            await c.execute(`INSERT INTO usage_records (user_id,conversation_id,provider_id,request_kind,input_tokens,output_tokens,status,occurred_at) VALUES (?,?,?,'LLM',?,?, 'success', CURRENT_TIMESTAMP)`, [userId, id, providerId, estimate(content), estimate(response)]);
            await c.commit();
            return this.conversation(id, userId);
        }
        catch (e) {
            await c.rollback();
            throw e;
        }
        finally {
            c.release();
        }
    }
    async conversation(id, userId) {
        return this.transaction(async (c) => {
            await (0, assignment_access_1.lockUserDevices)(this.pool, c, userId);
            const [rows] = await c.execute(`SELECT c.id,c.user_id,c.device_id,c.channel,c.title,c.status,c.started_at,c.ended_at
        FROM conversations c WHERE c.id=? AND c.user_id=? AND c.deleted_at IS NULL AND ${assignment_access_1.ownedConversationHistory} LIMIT 1`, [id, userId]);
            if (!rows[0])
                return null;
            const [messages] = await c.execute('SELECT id,role,content,provider_id,created_at FROM messages WHERE conversation_id=? ORDER BY created_at,id', [id]);
            return { ...conversation(rows[0]), messages: messages.map(message) };
        });
    }
    async conversations(userId, page, limit) {
        return this.transaction(async (c) => {
            await (0, assignment_access_1.lockUserDevices)(this.pool, c, userId);
            const [n] = await c.execute(`SELECT COUNT(*) total FROM conversations c WHERE c.user_id=? AND c.deleted_at IS NULL AND ${assignment_access_1.ownedConversationHistory}`, [userId]);
            const [rows] = await c.execute(`SELECT c.id,c.user_id,c.device_id,c.channel,c.title,c.status,c.started_at,c.ended_at
        FROM conversations c WHERE c.user_id=? AND c.deleted_at IS NULL AND ${assignment_access_1.ownedConversationHistory}
        ORDER BY c.started_at DESC,c.id DESC LIMIT ? OFFSET ?`, [userId, limit, (page - 1) * limit]);
            return { items: rows.map(conversation), total: Number(n[0]?.total ?? 0) };
        });
    }
    async deleteConversation(id, userId) {
        return this.transaction(async (c) => {
            await (0, assignment_access_1.lockUserDevices)(this.pool, c, userId);
            const [r] = await c.execute(`UPDATE conversations c SET deleted_at=CURRENT_TIMESTAMP,status='deleted'
        WHERE c.id=? AND c.user_id=? AND c.deleted_at IS NULL AND ${assignment_access_1.ownedConversationHistory}`, [id, userId]);
            return r.affectedRows === 1;
        });
    }
    async renameConversation(id, userId, title) { return this.transaction(async (c) => { await (0, assignment_access_1.lockUserDevices)(this.pool, c, userId); const [r] = await c.execute(`UPDATE conversations c SET title=? WHERE c.id=? AND c.user_id=? AND c.deleted_at IS NULL AND ${assignment_access_1.ownedConversationHistory}`, [title, id, userId]); return r.affectedRows === 1; }); }
    async setConversationStatus(id, userId, status) { return this.transaction(async (c) => { await (0, assignment_access_1.lockUserDevices)(this.pool, c, userId); const sql = status === 'ended' ? `UPDATE conversations c SET status=?,ended_at=CURRENT_TIMESTAMP WHERE c.id=? AND c.user_id=? AND c.deleted_at IS NULL AND ${assignment_access_1.ownedConversationHistory}` : `UPDATE conversations c SET status=?,ended_at=NULL WHERE c.id=? AND c.user_id=? AND c.deleted_at IS NULL AND ${assignment_access_1.ownedConversationHistory}`; const [r] = await c.execute(sql, [status, id, userId]); return r.affectedRows === 1; }); }
    async deleteAllUserAiData(userId) { return this.transaction(async (c) => { await (0, assignment_access_1.lockUserDevices)(this.pool, c, userId); const [conversations] = await c.execute(`UPDATE conversations c SET deleted_at=CURRENT_TIMESTAMP,status='deleted' WHERE c.user_id=? AND c.deleted_at IS NULL AND ${assignment_access_1.ownedConversationHistory}`, [userId]); const [keys] = await c.execute("UPDATE api_credentials SET is_active=0,revoked_at=CURRENT_TIMESTAMP WHERE owner_scope='USER' AND owner_user_id=? AND revoked_at IS NULL", [userId]); return { success: true, deleted_conversations: conversations.affectedRows, revoked_api_keys: keys.affectedRows }; }); }
    async usageTimeseries(userId, from, to) { const [rows] = await this.pool.execute(`SELECT DATE(occurred_at) AS day,provider_id,COUNT(*) AS requests,COALESCE(SUM(input_tokens),0) AS input_tokens,COALESCE(SUM(output_tokens),0) AS output_tokens FROM usage_records WHERE user_id=? AND occurred_at>=? AND occurred_at<? GROUP BY DATE(occurred_at),provider_id ORDER BY day,provider_id`, [userId, from, to]); return rows.map(r => ({ day: r.day, provider_id: String(r.provider_id), requests: Number(r.requests), input_tokens: Number(r.input_tokens), output_tokens: Number(r.output_tokens), tokens: Number(r.input_tokens) + Number(r.output_tokens) })); }
    async getWebPersonalizationContext(userId) {
        if (!this.pool || typeof this.pool.execute !== 'function') {
            return { profile: null, saveHistory: true, memories: [] };
        }
        let profile = null;
        try {
            const [pRows] = await this.pool.execute(`SELECT assistant_name, system_prompt, language_code, voice_code FROM ai_profiles WHERE user_id = ? LIMIT 1`, [userId]);
            if (pRows[0]) {
                profile = {
                    assistant_name: pRows[0].assistant_name ?? null,
                    system_prompt: pRows[0].system_prompt ?? null,
                    language_code: pRows[0].language_code ?? null,
                    voice_code: pRows[0].voice_code ?? null,
                };
            }
        }
        catch {
            profile = null;
        }
        let saveHistory = true;
        try {
            const [prefRows] = await this.pool.execute(`SELECT save_history FROM privacy_preferences WHERE user_id = ? LIMIT 1`, [userId]);
            if (prefRows[0] && prefRows[0].save_history !== undefined && prefRows[0].save_history !== null) {
                saveHistory = Boolean(Number(prefRows[0].save_history));
            }
        }
        catch {
            saveHistory = true;
        }
        let memories = [];
        try {
            const [mRows] = await this.pool.execute(`SELECT memory_key, memory_value, category FROM personal_memories WHERE user_id = ? ORDER BY updated_at DESC, id DESC LIMIT 20`, [userId]);
            memories = mRows.map((r) => ({
                key: String(r.memory_key),
                value: String(r.memory_value),
                category: r.category === null || r.category === undefined ? null : String(r.category),
            }));
        }
        catch {
            memories = [];
        }
        return { profile, saveHistory, memories };
    }
    async validateWebConversation(userId, conversationId) {
        if (!this.pool || typeof this.pool.execute !== 'function')
            return;
        const [rows] = await this.pool.execute(`SELECT CAST(id AS CHAR) AS id, CAST(user_id AS CHAR) AS user_id, device_id, LOWER(channel) AS channel, status, deleted_at
       FROM conversations WHERE id = ? LIMIT 1`, [conversationId]);
        const row = rows[0];
        if (!row ||
            row.deleted_at !== null ||
            String(row.user_id) !== String(userId) ||
            row.device_id !== null ||
            String(row.channel) !== 'web') {
            throw new ai_errors_1.AiServiceError('CONVERSATION_NOT_FOUND', 'Conversation was not found');
        }
        if (String(row.status) === 'ended') {
            throw new common_1.ConflictException('CONVERSATION_CLOSED');
        }
    }
    async persistWebChatTurn(userId, conversationId, userContent, assistantContent, saveHistory = true) {
        if (!saveHistory)
            return conversationId ?? null;
        if (!this.pool || typeof this.pool.getConnection !== 'function')
            return conversationId ?? null;
        return this.transaction(async (c) => {
            let activeConvId = conversationId;
            if (activeConvId) {
                const [rows] = await c.execute(`SELECT CAST(id AS CHAR) AS id, CAST(user_id AS CHAR) AS user_id, device_id, LOWER(channel) AS channel, status, deleted_at
           FROM conversations WHERE id = ? LIMIT 1 FOR UPDATE`, [activeConvId]);
                const row = rows[0];
                if (!row ||
                    row.deleted_at !== null ||
                    String(row.user_id) !== String(userId) ||
                    row.device_id !== null ||
                    String(row.channel) !== 'web') {
                    throw new ai_errors_1.AiServiceError('CONVERSATION_NOT_FOUND', 'Conversation was not found');
                }
                if (String(row.status) === 'ended') {
                    throw new common_1.ConflictException('CONVERSATION_CLOSED');
                }
            }
            else {
                const title = userContent.trim().slice(0, 80) || 'Hội thoại Web';
                const [r] = await c.execute(`INSERT INTO conversations (user_id, device_id, channel, title, status, started_at)
           VALUES (?, NULL, 'WEB', ?, 'active', UTC_TIMESTAMP())`, [userId, title]);
                activeConvId = String(r.insertId);
            }
            await c.execute(`INSERT INTO messages (conversation_id, role, content, created_at)
         VALUES (?, 'user', ?, UTC_TIMESTAMP()), (?, 'assistant', ?, UTC_TIMESTAMP())`, [activeConvId, userContent, activeConvId, assistantContent]);
            return activeConvId;
        });
    }
};
exports.AiRepository = AiRepository;
exports.AiRepository = AiRepository = __decorate([
    (0, common_1.Injectable)(),
    __param(0, (0, common_1.Inject)(database_constants_1.MYSQL_POOL)),
    __metadata("design:paramtypes", [Object])
], AiRepository);
const provider = (r) => ({ id: String(r.id), code: r.code, name: r.name, is_enabled: Boolean(r.is_enabled), health_status: r.health_status });
const model = (r) => ({ id: String(r.id), provider_id: String(r.provider_id), model_code: String(r.model_code), capability: String(r.capability), is_enabled: Boolean(r.is_enabled) });
const credential = (r) => ({ id: String(r.id), provider_id: String(r.provider_id), label: r.label, secret_hint: r.secret_hint ? `****${r.secret_hint}` : null, is_active: Boolean(r.is_active), created_at: r.created_at, revoked_at: r.revoked_at });
const conversation = (r) => ({ ...r, id: String(r.id), user_id: String(r.user_id), device_id: r.device_id === null ? null : String(r.device_id) });
const message = (r) => ({ ...r, id: String(r.id), provider_id: r.provider_id === null ? null : String(r.provider_id) });
const estimate = (text) => Math.ceil(text.length / 4);
//# sourceMappingURL=ai.repository.js.map