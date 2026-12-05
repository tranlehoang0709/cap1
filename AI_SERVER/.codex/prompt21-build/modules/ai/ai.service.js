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
exports.AiService = void 0;
const common_1 = require("@nestjs/common");
const config_1 = require("@nestjs/config");
const ai_repository_1 = require("./ai.repository");
const ai_errors_1 = require("./ai.errors");
const secret_cipher_service_1 = require("../../common/crypto/secret-cipher.service");
const auth_service_1 = require("../auth/auth.service");
const node_crypto_1 = require("node:crypto");
let AiService = class AiService {
    repo;
    cipher;
    config;
    auth;
    constructor(repo, cipher, config = new config_1.ConfigService(), auth) {
        this.repo = repo;
        this.cipher = cipher;
        this.config = config;
        this.auth = auth;
    }
    providers() { return this.repo.providers(); }
    models(providerId) { return this.repo.models(providerId); }
    adminModels() { return this.repo.allModels(); }
    async createModel(providerId, modelCode, capability, enabled) { const p = await this.repo.provider(providerId); if (!p || !['OPENAI', 'GEMINI', 'LOCAL'].includes(p.code))
        throw new ai_errors_1.AiServiceError('PROVIDER_NOT_FOUND', 'Provider was not found'); return this.repo.createModel(providerId, modelCode, capability, enabled); }
    async updateModel(id, input) { if (input.model_code === undefined && input.is_enabled === undefined)
        throw new ai_errors_1.AiServiceError('INVALID_MODEL_UPDATE', 'At least one model field is required'); const model = await this.repo.updateModel(id, input); if (!model)
        throw new ai_errors_1.AiServiceError('MODEL_NOT_FOUND', 'Model was not found'); return model; }
    async setProvider(id, enabled, health) { const p = await this.repo.setProvider(id, enabled, health); if (!p)
        throw new ai_errors_1.AiServiceError('PROVIDER_NOT_FOUND', 'Provider was not found'); return p; }
    async profile(userId) { return (await this.repo.profile(userId)) ?? { user_id: userId, assistant_name: 'Xiaozhi', system_prompt: null, language_code: 'vi', voice_code: null, preferred_provider_id: null, preferred_llm_model_id: null }; }
    async updateProfile(userId, input) { if (input.preferred_provider_id) {
        const p = await this.repo.providerEnabled(input.preferred_provider_id);
        if (!p || !p.is_enabled)
            throw new ai_errors_1.AiServiceError('PROVIDER_UNAVAILABLE', 'Preferred provider is unavailable');
        if (input.preferred_llm_model_id && !await this.repo.compatibleModel(input.preferred_llm_model_id, input.preferred_provider_id))
            throw new ai_errors_1.AiServiceError('MODEL_UNAVAILABLE', 'Preferred model does not belong to the selected provider');
    }
    else if (input.preferred_llm_model_id)
        throw new ai_errors_1.AiServiceError('PROVIDER_UNAVAILABLE', 'Provider is required for a model'); const saved = await this.repo.upsertProfile(userId, input); if (!saved)
        throw new ai_errors_1.AiServiceError('DATABASE_ERROR', 'Profile could not be saved'); return saved; }
    async addKey(userId, providerId, label, secret) { const p = await this.repo.providerEnabled(providerId); if (!p || !['OPENAI', 'GEMINI'].includes(p.code))
        throw new ai_errors_1.AiServiceError('PROVIDER_NOT_FOUND', 'Cloud provider was not found'); const id = await this.repo.createCredential(providerId, userId, label.trim(), this.cipher.encrypt(secret), secret.slice(-4)); return { id, label: label.trim(), provider_id: providerId, secret_hint: 'configured' }; }
    async replaceKey(userId, id, label, secret) { const key = await this.repo.replaceCredential(id, userId, label.trim(), this.cipher.encrypt(secret), secret.slice(-4)); if (!key)
        throw new ai_errors_1.AiServiceError('API_KEY_NOT_FOUND', 'Active API key was not found'); return { ...key, secret_hint: 'configured' }; }
    keys(userId) { return this.repo.listCredentials(userId); }
    systemKeys() { return this.repo.listSystemCredentials(); }
    async addSystemKey(providerId, label, secret) { const p = await this.repo.providerEnabled(providerId); if (!p)
        throw new ai_errors_1.AiServiceError('PROVIDER_NOT_FOUND', 'Provider was not found'); const id = await this.repo.createSystemCredential(providerId, label.trim(), this.cipher.encrypt(secret), secret.slice(-4)); return { id, label: label.trim(), provider_id: providerId, secret_hint: `****${secret.slice(-4)}` }; }
    async revokeSystemKey(id) { if (!await this.repo.revokeSystemCredential(id))
        throw new ai_errors_1.AiServiceError('API_KEY_NOT_FOUND', 'System API key was not found'); return { success: true }; }
    async revokeKey(userId, id) { if (!await this.repo.revokeCredential(id, userId))
        throw new ai_errors_1.AiServiceError('API_KEY_NOT_FOUND', 'API key was not found'); return { success: true }; }
    async chat(userId, content, providerId, conversationId) {
        const serviceToken = this.config.get('toolExecution.serviceToken');
        const webToken = this.config.get('AI_SERVER_WEB_TOKEN');
        const aiServerUrl = this.config.get('AI_SERVER_URL');
        if ((!this.auth || !serviceToken || serviceToken.length < 43) && webToken && webToken.length >= 43 && aiServerUrl) {
            let resolvedProviderId = providerId;
            if (!resolvedProviderId && this.repo && typeof this.repo.providers === 'function') {
                const list = await this.repo.providers();
                const enabled = list.find(p => p.is_enabled);
                if (enabled)
                    resolvedProviderId = String(enabled.id);
            }
            if (!resolvedProviderId)
                throw new ai_errors_1.AiServiceError('AI_PIPELINE_UNAVAILABLE', 'No enabled AI provider available');
            try {
                const res = await fetch(new URL('/internal/web-chat', aiServerUrl), {
                    method: 'POST', redirect: 'error',
                    headers: { Authorization: `Bearer ${webToken}`, 'Content-Type': 'application/json' },
                    body: JSON.stringify({ userId, providerId: resolvedProviderId, content, ...(conversationId ? { conversationId } : {}) }),
                    signal: AbortSignal.timeout(120000),
                });
                if (!res.ok) {
                    await res.body?.cancel();
                    throw new common_1.HttpException('AI_REQUEST_FAILED', [400, 401, 403, 404, 409, 422, 429].includes(res.status) ? res.status : 503);
                }
                const data = await res.json();
                if (typeof data.content !== 'string' || data.content.length > 8000)
                    throw new Error();
                return {
                    content: data.content,
                    ...(typeof data.conversation_id === 'string' ? { conversation_id: data.conversation_id } : {}),
                    ...(data.usage && typeof data.usage.input_tokens === 'number' && typeof data.usage.output_tokens === 'number'
                        ? { usage: { input_tokens: data.usage.input_tokens, output_tokens: data.usage.output_tokens } } : {}),
                };
            }
            catch (error) {
                if (error instanceof common_1.HttpException || error instanceof ai_errors_1.AiServiceError)
                    throw error;
                throw new ai_errors_1.AiServiceError('AI_PIPELINE_UNAVAILABLE', 'AI Server could not complete the request');
            }
        }
        if (!this.auth)
            throw new ai_errors_1.AiServiceError('AI_PIPELINE_UNAVAILABLE', 'Authentication service is unavailable');
        const origin = this.config.get('AI_SERVER_LOCAL_URL') || 'http://127.0.0.1:8002';
        if (!serviceToken || serviceToken.length < 43)
            throw new ai_errors_1.AiServiceError('AI_PIPELINE_UNAVAILABLE', 'AI tool service authentication is not configured');
        if (conversationId && typeof this.repo.validateWebConversation === 'function') {
            await this.repo.validateWebConversation(userId, conversationId);
        }
        const ctx = (typeof this.repo.getWebPersonalizationContext === 'function'
            ? await this.repo.getWebPersonalizationContext(userId)
            : null) ?? { profile: null, saveHistory: true, memories: [] };
        const assistantName = ctx.profile?.assistant_name?.trim() || null;
        const systemPrompt = ctx.profile?.system_prompt?.trim() || null;
        const memories = Array.isArray(ctx.memories) ? ctx.memories : [];
        const hasPersonalization = Boolean(assistantName || systemPrompt || memories.length > 0);
        const sessionId = conversationId ? `web_conv_${conversationId}` : 'web_' + (0, node_crypto_1.randomUUID)().replaceAll('-', '');
        const delegation = await this.auth.issueToolDelegation(userId, 'schedule.query', sessionId);
        try {
            const result = await fetch(new URL('/internal/pa08-chat', origin), { method: 'POST', redirect: 'error',
                headers: { 'X-AI-Tool-Service': serviceToken, 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    user_id: userId,
                    session_id: sessionId,
                    content,
                    timezone: 'Asia/Ho_Chi_Minh',
                    delegation: delegation.delegation_token,
                    stream: false,
                    personalize: hasPersonalization,
                    ...(assistantName ? { assistant_name: assistantName } : {}),
                    ...(systemPrompt ? { system_prompt: systemPrompt } : {}),
                    ...(memories.length > 0 ? { memories } : {}),
                }),
                signal: AbortSignal.timeout(120000) });
            if (!result.ok) {
                await result.body?.cancel();
                throw new common_1.HttpException('AI_REQUEST_FAILED', [400, 401, 403, 404, 409, 422, 429].includes(result.status) ? result.status : 503);
            }
            const data = await result.json();
            if (typeof data.content !== 'string' || data.content.length > 8000)
                throw new Error();
            const persistedConvId = typeof this.repo.persistWebChatTurn === 'function'
                ? await this.repo.persistWebChatTurn(userId, conversationId, content, data.content, ctx.saveHistory)
                : null;
            return {
                content: data.content,
                tool: data.tool ?? null,
                grounded: data.grounded === true,
                ...(persistedConvId ? { conversation_id: persistedConvId } : {}),
            };
        }
        catch (error) {
            if (error instanceof common_1.HttpException || error instanceof ai_errors_1.AiServiceError)
                throw error;
            throw new ai_errors_1.AiServiceError('AI_PIPELINE_UNAVAILABLE', 'Local AI Server could not complete the request');
        }
    }
    conversations(userId, page, limit) { return this.repo.conversations(userId, page, limit); }
    quotas(userId) { return this.repo.quotas(userId); }
    usage(userId, from, to) { return this.repo.usageSummary(userId, from, to); }
    setQuota(userId, providerId, rpm, rpd, monthly) { return this.repo.upsertQuota(userId, providerId, rpm, rpd, monthly); }
    async deactivateQuota(id) { if (!await this.repo.deactivateQuota(id))
        throw new ai_errors_1.AiServiceError('QUOTA_NOT_FOUND', 'Quota policy was not found'); return { success: true }; }
    async conversation(userId, id) { const c = await this.repo.conversation(id, userId); if (!c)
        throw new ai_errors_1.AiServiceError('CONVERSATION_NOT_FOUND', 'Conversation was not found'); return c; }
    async renameConversation(userId, id, title) { const c = await this.repo.renameConversation(id, userId, title.trim()); if (!c)
        throw new ai_errors_1.AiServiceError('CONVERSATION_NOT_FOUND', 'Conversation was not found'); return this.repo.conversation(id, userId); }
    async closeConversation(userId, id) { const c = await this.repo.setConversationStatus(id, userId, 'ended'); if (!c)
        throw new ai_errors_1.AiServiceError('CONVERSATION_NOT_FOUND', 'Conversation was not found'); return this.repo.conversation(id, userId); }
    async resumeConversation(userId, id) { const c = await this.repo.setConversationStatus(id, userId, 'active'); if (!c)
        throw new ai_errors_1.AiServiceError('CONVERSATION_NOT_FOUND', 'Conversation was not found'); return this.repo.conversation(id, userId); }
    async deleteConversation(userId, id) { if (!await this.repo.deleteConversation(id, userId))
        throw new ai_errors_1.AiServiceError('CONVERSATION_NOT_FOUND', 'Conversation was not found'); return { success: true }; }
    deleteAllUserAiData(userId) { return this.repo.deleteAllUserAiData(userId); }
    usageTimeseries(userId, from, to) { return this.repo.usageTimeseries(userId, from, to); }
};
exports.AiService = AiService;
exports.AiService = AiService = __decorate([
    (0, common_1.Injectable)(),
    __metadata("design:paramtypes", [ai_repository_1.AiRepository, secret_cipher_service_1.SecretCipherService,
        config_1.ConfigService, auth_service_1.AuthService])
], AiService);
//# sourceMappingURL=ai.service.js.map