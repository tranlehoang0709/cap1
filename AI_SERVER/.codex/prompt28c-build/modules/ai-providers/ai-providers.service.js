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
exports.AiProvidersService = void 0;
const common_1 = require("@nestjs/common");
const config_1 = require("@nestjs/config");
const ai_providers_repository_1 = require("./ai-providers.repository");
const ai_dto_1 = require("./ai.dto");
const secret_encryption_service_1 = require("../api-keys/secret-encryption.service");
const node_crypto_1 = require("node:crypto");
let AiProvidersService = class AiProvidersService {
    repo;
    crypto;
    config;
    constructor(repo, crypto, config) {
        this.repo = repo;
        this.crypto = crypto;
        this.config = config;
    }
    async database(work) {
        try {
            return await this.repo.transaction(work);
        }
        catch (e) {
            if (e instanceof common_1.HttpException)
                throw e;
            if (['ER_LOCK_DEADLOCK', 'ER_LOCK_WAIT_TIMEOUT'].includes(e?.code ?? ''))
                throw new common_1.ConflictException('AI_CONFIGURATION_RETRY');
            throw new common_1.InternalServerErrorException('AI_CONFIGURATION_UNAVAILABLE');
        }
    }
    async activeUser(tx, userId, role = 'USER') {
        const u = await tx.users.findByIdForUpdate(userId);
        const roles = u ? await tx.users.findUserRoles(userId) : [];
        if (!u || u.status !== 'active' || u.email_verified_at === null || roles.length !== 1 || roles[0].code !== role)
            throw new common_1.ForbiddenException('USER_ACCESS_DENIED');
        return u;
    }
    actor(actor, role) {
        if (!actor || actor.role !== role)
            throw new common_1.ForbiddenException('ROLE_REQUIRED');
        return (0, ai_dto_1.id)(actor.userId);
    }
    systemAllowed(userId) {
        const allowed = (this.config.get('AI_SYSTEM_CREDENTIAL_ALLOWED_USER_IDS') ?? '').split(',').map(v => v.trim()).filter(Boolean);
        if (!allowed.includes('*') && !allowed.includes(userId))
            throw new common_1.ForbiddenException('SYSTEM_SCOPE_NOT_ALLOWED');
    }
    effectiveScope(userId, stored) {
        return stored;
    }
    async provider(tx, providerId) {
        const p = await tx.provider(providerId);
        if (!p)
            throw new common_1.NotFoundException('PROVIDER_UNAVAILABLE');
        if (!p.isEnabled || !['LOCAL', 'OPENAI', 'GEMINI'].includes(p.code))
            throw new common_1.ForbiddenException('PROVIDER_UNAVAILABLE');
        return p;
    }
    async model(tx, providerId, modelId) {
        if (!modelId) {
            const defaults = await tx.setting(`ai.provider.${providerId}.defaults`);
            if (defaults?.defaultLlmModelId) {
                modelId = (0, ai_dto_1.id)(defaults.defaultLlmModelId);
            }
            else if (typeof tx.models === 'function') {
                const candidates = (await tx.models(providerId)).filter(m => m.capability === 'llm' && m.isEnabled && m.providerId === providerId);
                if (candidates.length > 0)
                    modelId = (0, ai_dto_1.id)(candidates[0].id);
            }
            if (!modelId)
                throw new common_1.ConflictException('MODEL_REQUIRED');
        }
        const m = await tx.model(modelId);
        if (!m || !m.isEnabled || m.providerId !== providerId || m.capability !== 'llm')
            throw new common_1.ConflictException('MODEL_UNAVAILABLE');
        return m;
    }
    decryptSecret(ciphertext, owner, providerId) {
        if (!ciphertext)
            throw new common_1.ConflictException('CREDENTIAL_UNAVAILABLE');
        try {
            if (ciphertext.split('.').length === 4) {
                const [version, iv, tag, data] = ciphertext.split('.');
                const key = Buffer.from(this.config.get('crypto.encryptionKey') ?? this.config.get('APP_ENCRYPTION_KEY') ?? '', 'base64url');
                if (version !== 'v1' || key.length !== 32 || Buffer.from(iv, 'base64url').length !== 12 || Buffer.from(tag, 'base64url').length !== 16)
                    throw new Error();
                const decipher = (0, node_crypto_1.createDecipheriv)('aes-256-gcm', key, Buffer.from(iv, 'base64url'));
                decipher.setAuthTag(Buffer.from(tag, 'base64url'));
                return (0, ai_dto_1.secretInput)(Buffer.concat([decipher.update(Buffer.from(data, 'base64url')), decipher.final()]).toString('utf8'));
            }
            else
                return (0, ai_dto_1.secretInput)(this.crypto.decrypt(ciphertext, `${owner.scope}:${owner.userId ?? '-'}:${providerId}`));
        }
        catch {
            throw new common_1.ConflictException('CREDENTIAL_UNAVAILABLE');
        }
    }
    async checkProviderPermission(tx, userId, providerId, modelId, scope) {
        const provider = await this.provider(tx, providerId), model = await this.model(tx, providerId, modelId);
        if (provider.code === 'LOCAL')
            return { provider, model, credentialScope: 'NONE', credentialSource: 'NONE', credentialReference: null };
        if (provider.code === 'GEMINI') {
            return { provider, model, credentialScope: 'SYSTEM', credentialSource: 'ENV_SYSTEM', credentialReference: null };
        }
        scope = this.effectiveScope(userId, scope ?? await tx.scope(userId));
        if (scope === 'SYSTEM')
            this.systemAllowed(userId);
        const owner = { scope, userId: scope === 'USER' ? userId : null };
        const credential = await tx.activeCredential(owner, providerId);
        if (!credential)
            throw new common_1.ConflictException('CREDENTIAL_REQUIRED');
        this.decryptSecret(credential.secretCiphertext, owner, providerId);
        return { provider, model, credentialScope: scope, credentialSource: 'BACKEND', credentialReference: { id: credential.id, providerId } };
    }
    async resolveAIConfiguration(body) {
        if (this.config.get('AI_CONFIG_CONTRACT_APPROVED') !== 'true')
            throw new common_1.ForbiddenException({ allowed: false, reason: 'CONTRACT_NOT_APPROVED' });
        const input = (0, ai_dto_1.objectInput)(body, ['userId', 'deviceId', 'providerId', 'modelId', 'includeCredential']);
        const userId = (0, ai_dto_1.id)(input.userId);
        const deviceId = input.deviceId === undefined || input.deviceId === null ? null : (0, ai_dto_1.id)(input.deviceId);
        const providerId = input.providerId === undefined || input.providerId === null ? null : (0, ai_dto_1.id)(input.providerId);
        const modelId = input.modelId === undefined || input.modelId === null ? null : (0, ai_dto_1.id)(input.modelId);
        if (input.includeCredential !== undefined && typeof input.includeCredential !== 'boolean')
            throw new common_1.BadRequestException('INVALID_CREDENTIAL_REQUEST');
        return this.database(async (tx) => {
            if (deviceId) {
                await tx.requireApprovedRobot(userId);
                const d = await tx.ownership.devices.findDeviceById(deviceId);
                const a = d ? await tx.ownership.devices.getActiveAssignment(deviceId) : null;
                if (!a || a.userId !== userId)
                    throw new common_1.ForbiddenException('DEVICE_ACCESS_DENIED');
            }
            const activeUser = await this.activeUser(tx, userId);
            if (deviceId && !await tx.ownership.verifyDeviceOwnership(userId, deviceId))
                throw new common_1.ForbiddenException('DEVICE_ACCESS_DENIED');
            const profile = (await tx.profile(userId)) ?? ai_dto_1.emptyProfile;
            const selectedProvider = providerId ?? profile?.preferredProviderId ?? null;
            const selectedModel = modelId ?? (providerId && providerId !== profile?.preferredProviderId ? null : profile?.preferredLlmModelId) ?? null;
            if (!selectedProvider)
                throw new common_1.ConflictException('PROVIDER_REQUIRED');
            const p = await this.checkProviderPermission(tx, userId, selectedProvider, selectedModel, await tx.scope(userId));
            let credential = null;
            if (input.includeCredential === true && p.credentialReference) {
                const scope = p.credentialScope;
                const owner = { scope, userId: scope === 'USER' ? userId : null };
                const stored = await tx.activeCredential(owner, p.provider.id);
                if (!stored || stored.id !== p.credentialReference.id)
                    throw new common_1.ConflictException('CREDENTIAL_UNAVAILABLE');
                credential = this.decryptSecret(stored.secretCiphertext, owner, p.provider.id);
            }
            const userDisplayName = typeof activeUser.display_name === 'string' && activeUser.display_name.trim() ? activeUser.display_name.trim() : null;
            return { userId, userDisplayName, provider: { id: p.provider.id, code: p.provider.code, name: p.provider.name },
                model: { id: p.model.id, modelCode: p.model.modelCode, capability: p.model.capability }, profile,
                credentialScope: p.credentialScope, credentialSource: p.credentialSource ?? 'BACKEND', credentialReference: p.credentialReference, ...(input.includeCredential === true && p.credentialSource !== 'ENV_SYSTEM' ? { credential } : {}) };
        });
    }
    async verifyInternalUserDevice(body) {
        const input = (0, ai_dto_1.objectInput)(body, ['userId', 'deviceId', 'memories']);
        const userId = (0, ai_dto_1.id)(input.userId), deviceId = (0, ai_dto_1.id)(input.deviceId);
        return this.database(async (tx) => {
            await tx.requireApprovedRobot(userId);
            await this.activeUser(tx, userId);
            const device = await tx.ownership.devices.findDeviceById(deviceId);
            const assignment = device ? await tx.ownership.devices.getActiveAssignment(deviceId) : null;
            if (!assignment || assignment.userId !== userId || !await tx.ownership.verifyDeviceOwnership(userId, deviceId)) {
                throw new common_1.ForbiddenException('DEVICE_ACCESS_DENIED');
            }
            return { userId, deviceId };
        });
    }
    async listAvailableProviders(actor) {
        if (!actor || !['USER', 'ADMIN'].includes(actor.role))
            throw new common_1.ForbiddenException();
        return this.database(async (tx) => {
            await this.activeUser(tx, (0, ai_dto_1.id)(actor.userId), actor.role);
            const providers = [];
            for (const p of await tx.providers())
                if (p.isEnabled && ['LOCAL', 'OPENAI', 'GEMINI'].includes(p.code))
                    providers.push({ ...p, models: (await tx.models(p.id)).filter(m => m.capability === 'llm') });
            return { providers };
        });
    }
    async startTurn(body) {
        const input = (0, ai_dto_1.objectInput)(body, ['userId', 'deviceId', 'channel', 'conversationId']);
        const userId = (0, ai_dto_1.id)(input.userId), deviceId = input.deviceId == null ? null : (0, ai_dto_1.id)(input.deviceId);
        const requestedConversationId = input.conversationId == null ? null : (0, ai_dto_1.id)(input.conversationId);
        if (!['web', 'robot'].includes(input.channel) || (input.channel === 'robot' && !deviceId) || (input.channel === 'web' && deviceId))
            throw new common_1.BadRequestException('INVALID_AI_CONTEXT');
        return this.database(async (tx) => {
            await this.activeUser(tx, userId);
            if (deviceId)
                await tx.ownership.devices.findDeviceById(deviceId);
            if (deviceId && !await tx.ownership.verifyDeviceOwnership(userId, deviceId))
                throw new common_1.ForbiddenException('DEVICE_ACCESS_DENIED');
            let conversationId;
            let history = [];
            if (requestedConversationId) {
                const existing = (await tx.rows(`SELECT CAST(id AS CHAR) AS id,CAST(user_id AS CHAR) AS userId,CAST(device_id AS CHAR) AS deviceId,LOWER(channel) AS channel,status,deleted_at AS deletedAt
           FROM conversations WHERE id=? FOR UPDATE`, [requestedConversationId]))[0];
                if (!existing || existing.deletedAt !== null)
                    throw new common_1.NotFoundException('CONVERSATION_NOT_FOUND');
                if (existing.userId !== userId || existing.deviceId !== deviceId || existing.channel !== input.channel)
                    throw new common_1.ForbiddenException('CONVERSATION_ACCESS_DENIED');
                if (existing.status === 'ended')
                    throw new common_1.ConflictException('CONVERSATION_CLOSED');
                if (existing.status !== 'active') {
                    await tx.rows("UPDATE conversations SET status='active',ended_at=NULL WHERE id=?", [requestedConversationId]);
                }
                conversationId = existing.id;
                const priorMessages = await tx.rows(`SELECT role,content FROM messages WHERE conversation_id=? AND role IN ('user','assistant') AND content IS NOT NULL ORDER BY created_at ASC,id ASC LIMIT 40`, [conversationId]);
                history = priorMessages.filter((m) => (m.role === 'user' || m.role === 'assistant') && typeof m.content === 'string' && m.content.length > 0);
            }
            else {
                await tx.rows("INSERT INTO conversations(user_id,device_id,channel,status,started_at) VALUES(?,?,?,'active',UTC_TIMESTAMP())", [userId, deviceId, input.channel]);
                conversationId = (await tx.rows('SELECT CAST(LAST_INSERT_ID() AS CHAR) AS id'))[0].id;
            }
            await tx.rows("INSERT INTO ai_sessions(conversation_id,device_id,status,started_at) VALUES(?,?,'active',UTC_TIMESTAMP())", [conversationId, deviceId]);
            const sessionId = (await tx.rows('SELECT CAST(LAST_INSERT_ID() AS CHAR) AS id'))[0].id;
            return requestedConversationId ? { conversationId, sessionId, history } : { conversationId, sessionId };
        });
    }
    async completeTurn(body) {
        const input = (0, ai_dto_1.objectInput)(body, ['userId', 'sessionId', 'requestId', 'content', 'response']);
        const userId = (0, ai_dto_1.id)(input.userId), sessionId = (0, ai_dto_1.id)(input.sessionId);
        const content = (0, ai_dto_1.text)(input.content, 16000, false, true), response = (0, ai_dto_1.text)(input.response, 500, false, true);
        if (typeof input.requestId !== 'string' || !/^[A-Za-z0-9_-]{16,128}$/.test(input.requestId))
            throw new common_1.BadRequestException('INVALID_REQUEST_ID');
        return this.database(async (tx) => {
            await this.activeUser(tx, userId);
            const s = (await tx.rows(`SELECT CAST(s.conversation_id AS CHAR) AS conversationId,s.status,CAST(s.device_id AS CHAR) AS deviceId FROM ai_sessions s JOIN conversations c ON c.id=s.conversation_id WHERE s.id=? AND c.user_id=? AND c.deleted_at IS NULL FOR UPDATE`, [sessionId, userId]))[0];
            if (!s)
                throw new common_1.ForbiddenException('INVALID_AI_CONTEXT');
            if (s.deviceId) {
                await tx.ownership.devices.findDeviceById(s.deviceId);
                if (!await tx.ownership.verifyDeviceOwnership(userId, s.deviceId))
                    throw new common_1.ForbiddenException('DEVICE_ACCESS_DENIED');
            }
            const usage = (await tx.rows(`SELECT CAST(provider_id AS CHAR) AS providerId FROM usage_records WHERE request_id=? AND user_id=? AND ai_session_id=? AND conversation_id=? AND finalized_at IS NOT NULL AND status='success' FOR UPDATE`, [input.requestId, userId, sessionId, s.conversationId]))[0];
            if (!usage)
                throw new common_1.ConflictException('USAGE_NOT_SETTLED');
            const privacy = (await tx.rows('SELECT save_history AS save FROM privacy_preferences WHERE user_id=? FOR UPDATE', [userId]))[0];
            const saved = privacy?.save === 1;
            if (s.status === 'completed') {
                if (saved) {
                    const messages = await tx.rows('SELECT role,content FROM messages WHERE conversation_id=? ORDER BY id', [s.conversationId]);
                    const tail = messages.slice(-2);
                    if (tail.length !== 2 || tail[0].content !== content || tail[1].content !== response)
                        throw new common_1.ConflictException('TURN_COMPLETION_CONFLICT');
                }
                return { conversationId: s.conversationId, sessionId, saved };
            }
            if (s.status !== 'active')
                throw new common_1.ConflictException('INVALID_AI_CONTEXT');
            if (saved) {
                const messages = await tx.rows('SELECT role FROM messages WHERE conversation_id=? ORDER BY id', [s.conversationId]);
                const hasUser = messages.some(m => m.role === 'user'), hasAssistant = messages.some(m => m.role === 'assistant');
                if (!hasUser && !hasAssistant)
                    await tx.rows("INSERT INTO messages(conversation_id,role,content,created_at) VALUES(?,'user',?,UTC_TIMESTAMP()),(?,'assistant',?,UTC_TIMESTAMP())", [s.conversationId, content, s.conversationId, response]);
                else {
                    if (!hasUser)
                        await tx.rows("INSERT INTO messages(conversation_id,role,content,created_at) VALUES(?,'user',?,UTC_TIMESTAMP())", [s.conversationId, content]);
                    if (!hasAssistant)
                        await tx.rows("INSERT INTO messages(conversation_id,role,content,provider_id,created_at) VALUES(?,'assistant',?,?,UTC_TIMESTAMP())", [s.conversationId, response, usage.providerId]);
                }
            }
            await tx.rows("UPDATE ai_sessions SET status='completed',ended_at=UTC_TIMESTAMP() WHERE id=?", [sessionId]);
            await tx.rows("UPDATE conversations SET status='active',ended_at=NULL,title=COALESCE(title,?) WHERE id=?", [content.slice(0, 80), s.conversationId]);
            return { conversationId: s.conversationId, sessionId, saved };
        });
    }
    async recordUserMessage(body) { return this.recordMessage(body, 'user'); }
    async recordAssistantMessage(body) { return this.recordMessage(body, 'assistant'); }
    async recordMessage(body, role) {
        const input = (0, ai_dto_1.objectInput)(body, role === 'assistant' ? ['userId', 'sessionId', 'content', 'providerId'] : ['userId', 'sessionId', 'content']);
        const userId = (0, ai_dto_1.id)(input.userId), sessionId = (0, ai_dto_1.id)(input.sessionId), content = (0, ai_dto_1.text)(input.content, role === 'user' ? 16000 : 500, false, true);
        const providerId = input.providerId == null ? null : (0, ai_dto_1.id)(input.providerId);
        return this.database(async (tx) => {
            await this.activeUser(tx, userId);
            const s = (await tx.rows(`SELECT CAST(s.conversation_id AS CHAR) conversationId,CAST(s.device_id AS CHAR) deviceId,s.status FROM ai_sessions s JOIN conversations c ON c.id=s.conversation_id WHERE s.id=? AND c.user_id=? AND c.deleted_at IS NULL FOR UPDATE`, [sessionId, userId]))[0];
            if (!s)
                throw new common_1.ForbiddenException('INVALID_AI_CONTEXT');
            if (s.deviceId) {
                await tx.ownership.devices.findDeviceById(s.deviceId);
                if (!await tx.ownership.verifyDeviceOwnership(userId, s.deviceId))
                    throw new common_1.ForbiddenException('DEVICE_ACCESS_DENIED');
            }
            const privacy = (await tx.rows('SELECT save_history AS save FROM privacy_preferences WHERE user_id=? FOR UPDATE', [userId]))[0];
            if (privacy?.save !== 1)
                return { conversationId: s.conversationId, sessionId, saved: false, recorded: false };
            const existing = (await tx.rows('SELECT id FROM messages WHERE conversation_id=? AND role=? LIMIT 1', [s.conversationId, role]))[0];
            if (existing)
                return { conversationId: s.conversationId, sessionId, saved: true, recorded: false };
            await tx.rows(`INSERT INTO messages(conversation_id,role,content${role === 'assistant' ? ',provider_id' : ''},created_at) VALUES(?,?,?${role === 'assistant' ? ',?' : ''},UTC_TIMESTAMP())`, role === 'assistant' ? [s.conversationId, role, content, providerId] : [s.conversationId, role, content]);
            return { conversationId: s.conversationId, sessionId, saved: true, recorded: true };
        });
    }
    async getAIProfile(actor) {
        const userId = this.actor(actor, 'USER');
        return this.database(async (tx) => { await tx.requireApprovedRobot(userId); await this.activeUser(tx, userId); return { ...(await tx.profile(userId) ?? ai_dto_1.emptyProfile), credentialScope: this.effectiveScope(userId, await tx.scope(userId)) }; });
    }
    async updateAIProfile(actor, body) {
        const userId = this.actor(actor, 'USER'), patch = (0, ai_dto_1.profileInput)(body);
        return this.database(async (tx) => {
            await tx.requireApprovedRobot(userId);
            await this.activeUser(tx, userId);
            const { credentialScope, ...fields } = patch, profile = { ...(await tx.profile(userId) ?? ai_dto_1.emptyProfile), ...fields };
            const scope = this.effectiveScope(userId, credentialScope ?? await tx.scope(userId));
            if (credentialScope === 'SYSTEM')
                this.systemAllowed(userId);
            if (profile.preferredProviderId) {
                const p = await this.checkProviderPermission(tx, userId, profile.preferredProviderId, profile.preferredLlmModelId, scope);
                profile.preferredLlmModelId = p.model.id;
            }
            else if (profile.preferredLlmModelId)
                throw new common_1.ConflictException('PROVIDER_REQUIRED');
            await tx.saveProfile(userId, profile);
            if (credentialScope)
                await tx.saveSetting(`ai.user.${userId}.credentialScope`, scope, userId);
            await tx.audit(userId, 'AI_PROFILE_CHANGED', userId, {});
            return { ...profile, credentialScope: scope };
        });
    }
    async updateProviderSettings(actor, providerId, body) {
        const actorId = this.actor(actor, 'ADMIN');
        providerId = (0, ai_dto_1.id)(providerId);
        const input = (0, ai_dto_1.objectInput)(body, ['isEnabled', 'defaultLlmModelId'], true);
        if (input.isEnabled !== undefined && typeof input.isEnabled !== 'boolean')
            throw new common_1.BadRequestException('Invalid isEnabled');
        return this.database(async (tx) => {
            await this.activeUser(tx, actorId, 'ADMIN');
            const p = await tx.provider(providerId);
            if (!p)
                throw new common_1.NotFoundException();
            if (input.defaultLlmModelId !== undefined) {
                const modelId = (0, ai_dto_1.id)(input.defaultLlmModelId);
                await this.model(tx, providerId, modelId);
                await tx.saveSetting(`ai.provider.${providerId}.defaults`, { defaultLlmModelId: modelId }, actorId);
            }
            if (input.isEnabled !== undefined)
                await tx.updateProvider(providerId, input.isEnabled);
            await tx.audit(actorId, 'AI_PROVIDER_CHANGED', providerId, {});
            return { id: providerId, isEnabled: input.isEnabled ?? !!p.isEnabled };
        });
    }
    credentialOwner(actor, scope) { const userId = this.actor(actor, scope === 'USER' ? 'USER' : 'ADMIN'); return { scope, userId: scope === 'USER' ? userId : null }; }
    async listCredentialMetadata(actor, scope) {
        const owner = this.credentialOwner(actor, scope);
        return this.database(async (tx) => { await this.activeUser(tx, actor.userId, actor.role); return { credentials: (await tx.credentials(owner)).map(c => ({ id: c.id, providerId: c.providerId, label: c.label, secretHint: 'configured', isActive: !!c.isActive })) }; });
    }
    async saveApiCredential(actor, scope, body, credentialId) {
        const owner = this.credentialOwner(actor, scope), input = (0, ai_dto_1.objectInput)(body, credentialId ? ['label', 'secret'] : ['providerId', 'label', 'secret'], true);
        const label = (0, ai_dto_1.text)(input.label, 100), secret = (0, ai_dto_1.secretInput)(input.secret);
        return this.database(async (tx) => {
            await this.activeUser(tx, actor.userId, actor.role);
            const old = credentialId ? await tx.credential(owner, (0, ai_dto_1.id)(credentialId)) : null;
            if (credentialId && !old)
                throw new common_1.NotFoundException();
            if (old && !old.isActive)
                throw new common_1.ConflictException('CREDENTIAL_REVOKED');
            const providerId = old?.providerId ?? (0, ai_dto_1.id)(input.providerId), p = await this.provider(tx, providerId);
            if (p.code === 'LOCAL')
                throw new common_1.ConflictException('LOCAL_CREDENTIAL_NOT_ALLOWED');
            const ciphertext = this.crypto.encrypt(secret, `${scope}:${owner.userId ?? '-'}:${providerId}`);
            const keyId = old?.id ?? await tx.insertCredential(owner, providerId, label, ciphertext);
            if (old)
                await tx.replaceCredential(owner, old.id, label, ciphertext);
            await tx.audit(actor.userId, 'AI_CREDENTIAL_CHANGED', keyId, { providerId, scope });
            return { id: keyId, providerId, label, secretHint: 'configured', isActive: true };
        });
    }
    async revokeApiCredential(actor, scope, credentialId) {
        const owner = this.credentialOwner(actor, scope);
        credentialId = (0, ai_dto_1.id)(credentialId);
        return this.database(async (tx) => {
            await this.activeUser(tx, actor.userId, actor.role);
            const c = await tx.credential(owner, credentialId);
            if (!c)
                throw new common_1.NotFoundException();
            if (c.isActive) {
                await tx.revokeCredential(owner, credentialId);
                await tx.audit(actor.userId, 'AI_CREDENTIAL_REVOKED', credentialId, {});
            }
            return { id: credentialId, isActive: false };
        });
    }
};
exports.AiProvidersService = AiProvidersService;
exports.AiProvidersService = AiProvidersService = __decorate([
    (0, common_1.Injectable)(),
    __metadata("design:paramtypes", [ai_providers_repository_1.AiProvidersRepository, secret_encryption_service_1.SecretEncryptionService, config_1.ConfigService])
], AiProvidersService);
//# sourceMappingURL=ai-providers.service.js.map