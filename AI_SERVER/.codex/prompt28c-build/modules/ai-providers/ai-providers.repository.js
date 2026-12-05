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
exports.AITransaction = exports.AiProvidersRepository = void 0;
const common_1 = require("@nestjs/common");
const database_constants_1 = require("../../database/database.constants");
const users_repository_1 = require("../users/users.repository");
const ownership_repository_1 = require("../devices/ownership.repository");
const assignment_access_1 = require("../devices/assignment-access");
let AiProvidersRepository = class AiProvidersRepository {
    pool;
    constructor(pool) {
        this.pool = pool;
    }
    async transaction(work) {
        const c = await this.pool.getConnection();
        try {
            await c.query('SET TRANSACTION ISOLATION LEVEL READ COMMITTED');
            await c.beginTransaction();
            try {
                const result = await work(new AITransaction(this.pool, c));
                await c.commit();
                return result;
            }
            catch (error) {
                try {
                    await c.rollback();
                }
                catch (rollback) {
                    throw new AggregateError([error, rollback]);
                }
                throw error;
            }
        }
        finally {
            c.release();
        }
    }
};
exports.AiProvidersRepository = AiProvidersRepository;
exports.AiProvidersRepository = AiProvidersRepository = __decorate([
    (0, common_1.Injectable)(),
    __param(0, (0, common_1.Inject)(database_constants_1.MYSQL_POOL)),
    __metadata("design:paramtypes", [Object])
], AiProvidersRepository);
class AITransaction {
    pool;
    connection;
    users;
    ownership;
    constructor(pool, connection) {
        this.pool = pool;
        this.connection = connection;
        this.users = new users_repository_1.UsersRepository(pool, connection);
        this.ownership = new ownership_repository_1.OwnershipTransaction(pool, connection);
    }
    requireApprovedRobot(userId) { return (0, assignment_access_1.requireApprovedRobot)(this.pool, this.connection, userId); }
    async rows(sql, values = []) {
        const [rows] = await this.connection.execute(sql, values);
        return rows;
    }
    async provider(id) { return (await this.rows('SELECT CAST(id AS CHAR) AS id,code,name,is_enabled AS isEnabled FROM ai_providers WHERE id=? FOR UPDATE', [id]))[0] ?? null; }
    providers() { return this.rows('SELECT CAST(id AS CHAR) AS id,code,name,is_enabled AS isEnabled FROM ai_providers WHERE is_enabled=1 ORDER BY id'); }
    async model(id) { return (await this.rows('SELECT CAST(id AS CHAR) AS id,CAST(provider_id AS CHAR) AS providerId,model_code AS modelCode,capability,is_enabled AS isEnabled FROM ai_models WHERE id=? FOR UPDATE', [id]))[0] ?? null; }
    models(providerId) { return this.rows('SELECT CAST(id AS CHAR) AS id,CAST(provider_id AS CHAR) AS providerId,model_code AS modelCode,capability,is_enabled AS isEnabled FROM ai_models WHERE provider_id=? AND is_enabled=1 ORDER BY id', [providerId]); }
    async profile(userId) {
        return (await this.rows(`SELECT assistant_name AS assistantName,system_prompt AS systemPrompt,
      CAST(preferred_provider_id AS CHAR) AS preferredProviderId,CAST(preferred_llm_model_id AS CHAR) AS preferredLlmModelId,
      language_code AS languageCode,voice_code AS voiceCode FROM ai_profiles WHERE user_id=? FOR UPDATE`, [userId]))[0] ?? null;
    }
    async setting(key) {
        const row = (await this.rows('SELECT setting_value AS value FROM system_settings WHERE setting_key=? FOR UPDATE', [key]))[0];
        return row ? (typeof row.value === 'string' ? JSON.parse(row.value) : row.value) : null;
    }
    async scope(userId) {
        const value = await this.setting(`ai.user.${userId}.credentialScope`);
        if (value === 'USER')
            return 'USER';
        if (value === 'SYSTEM')
            return 'SYSTEM';
        if (value === null) {
            const userKey = await this.rows("SELECT CAST(id AS CHAR) AS id FROM api_credentials WHERE owner_scope='USER' AND owner_user_id=? AND is_active=1 AND revoked_at IS NULL LIMIT 1", [userId]);
            if (userKey.length > 0)
                return 'USER';
            const systemKey = await this.rows("SELECT CAST(id AS CHAR) AS id FROM api_credentials WHERE owner_scope='SYSTEM' AND is_active=1 AND revoked_at IS NULL LIMIT 1");
            if (systemKey.length > 0)
                return 'SYSTEM';
            return 'USER';
        }
        throw new Error('Invalid stored credential scope');
    }
    async activeCredential(owner, providerId) {
        const rows = await this.rows(`SELECT CAST(id AS CHAR) AS id,CAST(provider_id AS CHAR) AS providerId,
      secret_ciphertext AS secretCiphertext FROM api_credentials WHERE owner_scope=? AND owner_user_id <=> ?
      AND provider_id=? AND is_active=1 AND revoked_at IS NULL ORDER BY id DESC LIMIT 1 FOR UPDATE`, [owner.scope, owner.userId, providerId]);
        return rows[0] ?? null;
    }
    credentials(owner) {
        return this.rows(`SELECT CAST(id AS CHAR) AS id,CAST(provider_id AS CHAR) AS providerId,
    label,secret_hint AS secretHint,is_active AS isActive FROM api_credentials WHERE owner_scope=? AND owner_user_id <=> ? ORDER BY id`, [owner.scope, owner.userId]);
    }
    async credential(owner, id) {
        return (await this.rows(`SELECT CAST(id AS CHAR) AS id,CAST(provider_id AS CHAR) AS providerId,
    label,secret_hint AS secretHint,is_active AS isActive FROM api_credentials WHERE id=? AND owner_scope=? AND owner_user_id <=> ? FOR UPDATE`, [id, owner.scope, owner.userId]))[0] ?? null;
    }
    async saveProfile(userId, p) {
        await this.rows(`INSERT INTO ai_profiles(user_id,assistant_name,system_prompt,preferred_provider_id,preferred_llm_model_id,language_code,voice_code,updated_at)
      VALUES(?,?,?,?,?,?,?,UTC_TIMESTAMP()) ON DUPLICATE KEY UPDATE assistant_name=VALUES(assistant_name),system_prompt=VALUES(system_prompt),
      preferred_provider_id=VALUES(preferred_provider_id),preferred_llm_model_id=VALUES(preferred_llm_model_id),language_code=VALUES(language_code),voice_code=VALUES(voice_code),updated_at=UTC_TIMESTAMP()`, [userId, p.assistantName, p.systemPrompt, p.preferredProviderId, p.preferredLlmModelId, p.languageCode, p.voiceCode]);
    }
    async saveSetting(key, value, actor) {
        await this.rows(`INSERT INTO system_settings(setting_key,setting_value,updated_by,updated_at)
    VALUES(?,?,?,UTC_TIMESTAMP()) ON DUPLICATE KEY UPDATE setting_value=VALUES(setting_value),updated_by=VALUES(updated_by),updated_at=UTC_TIMESTAMP()`, [key, JSON.stringify(value), actor]);
    }
    async updateProvider(id, enabled) { await this.rows('UPDATE ai_providers SET is_enabled=? WHERE id=?', [enabled, id]); }
    async insertCredential(owner, providerId, label, ciphertext) {
        await this.rows(`INSERT INTO api_credentials(provider_id,owner_scope,owner_user_id,label,secret_ciphertext,secret_hint,is_active,created_at)
      VALUES(?,?,?,?,?,'configured',1,UTC_TIMESTAMP())`, [providerId, owner.scope, owner.userId, label, ciphertext]);
        return (await this.rows('SELECT CAST(LAST_INSERT_ID() AS CHAR) AS id'))[0].id;
    }
    async replaceCredential(owner, id, label, ciphertext) {
        await this.rows(`UPDATE api_credentials SET label=?,secret_ciphertext=?,secret_hint='configured'
    WHERE id=? AND owner_scope=? AND owner_user_id <=> ? AND is_active=1 AND revoked_at IS NULL`, [label, ciphertext, id, owner.scope, owner.userId]);
    }
    async revokeCredential(owner, id) { await this.rows('UPDATE api_credentials SET is_active=0,revoked_at=UTC_TIMESTAMP() WHERE id=? AND owner_scope=? AND owner_user_id <=> ?', [id, owner.scope, owner.userId]); }
    async audit(actor, action, entityId, metadata) {
        await this.rows("INSERT INTO audit_logs(actor_user_id,action,entity_type,entity_id,metadata,occurred_at) VALUES(?,?,'AI_CONFIGURATION',?,?,UTC_TIMESTAMP())", [actor, action, entityId, JSON.stringify(metadata)]);
    }
}
exports.AITransaction = AITransaction;
//# sourceMappingURL=ai-providers.repository.js.map