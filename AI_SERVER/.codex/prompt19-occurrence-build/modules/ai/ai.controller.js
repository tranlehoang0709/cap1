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
exports.AiController = void 0;
const common_1 = require("@nestjs/common");
const swagger_1 = require("@nestjs/swagger");
const current_user_decorator_1 = require("../../common/decorators/current-user.decorator");
const roles_decorator_1 = require("../../common/decorators/roles.decorator");
const ai_service_1 = require("./ai.service");
const ai_dto_1 = require("./dto/ai.dto");
const conversation_dto_1 = require("./dto/conversation.dto");
let AiController = class AiController {
    ai;
    constructor(ai) {
        this.ai = ai;
    }
    providers() { return this.ai.providers(); }
    models(id) { return this.ai.models(id); }
    provider(id, dto) { return this.ai.setProvider(id, dto.is_enabled, dto.health_status ?? null); }
    adminModels() { return this.ai.adminModels(); }
    createModel(dto) { return this.ai.createModel(dto.provider_id, dto.model_code, dto.capability, dto.is_enabled); }
    updateModel(id, dto) { return this.ai.updateModel(id, dto); }
    profile(u) { return this.ai.profile(u.id); }
    updateProfile(u, dto) { return this.ai.updateProfile(u.id, { assistant_name: dto.assistant_name ?? null, system_prompt: dto.system_prompt ?? null, language_code: dto.language_code ?? null, voice_code: dto.voice_code ?? null, preferred_provider_id: dto.preferred_provider_id ?? null, preferred_llm_model_id: dto.preferred_llm_model_id ?? null }); }
    keys(u) { return this.ai.keys(u.id); }
    key(u, dto) { return this.ai.addKey(u.id, dto.provider_id, dto.label, dto.secret); }
    keyReplace(u, id, dto) { return this.ai.replaceKey(u.id, id, dto.label, dto.secret); }
    revoke(u, id) { return this.ai.revokeKey(u.id, id); }
    systemKeys() { return this.ai.systemKeys(); }
    systemKey(dto) { return this.ai.addSystemKey(dto.provider_id, dto.label, dto.secret); }
    revokeSystemKey(id) { return this.ai.revokeSystemKey(id); }
    chat(u, dto) { return this.ai.chat(u.id, dto.content, dto.provider_id, dto.conversation_id); }
    async conversations(u, q) { const r = await this.ai.conversations(u.id, q.page, q.limit); return { ...r, page: q.page, limit: q.limit, total_pages: Math.ceil(r.total / q.limit) }; }
    conversation(u, id) { return this.ai.conversation(u.id, id); }
    rename(u, id, dto) { return this.ai.renameConversation(u.id, id, dto.title); }
    close(u, id) { return this.ai.closeConversation(u.id, id); }
    resume(u, id) { return this.ai.resumeConversation(u.id, id); }
    delete(u, id) { return this.ai.deleteConversation(u.id, id); }
    deleteAiData(u) { return this.ai.deleteAllUserAiData(u.id); }
    quotas(u) { return this.ai.quotas(u.id); }
    usage(u, from, to) { const end = to ? new Date(to) : new Date(); const start = from ? new Date(from) : new Date(end.getFullYear(), end.getMonth(), 1); if (Number.isNaN(start.getTime()) || Number.isNaN(end.getTime()) || start >= end)
        throw new common_1.BadRequestException('Invalid usage date range'); return this.ai.usage(u.id, start, end); }
    usageTimeseries(u, from, to) { const end = to ? new Date(to) : new Date(); const start = from ? new Date(from) : new Date(end.getFullYear(), end.getMonth(), 1); if (Number.isNaN(start.getTime()) || Number.isNaN(end.getTime()) || start >= end)
        throw new common_1.BadRequestException('Invalid usage date range'); return this.ai.usageTimeseries(u.id, start, end); }
    adminQuotas() { return this.ai.quotas(null); }
    setQuota(dto) { return this.ai.setQuota(dto.user_id ?? null, dto.provider_id ?? null, dto.requests_per_minute ?? null, dto.requests_per_day ?? null, dto.tokens_per_month ?? null); }
    deleteQuota(id) { return this.ai.deactivateQuota(id); }
};
exports.AiController = AiController;
__decorate([
    (0, common_1.Get)('ai/providers'),
    (0, swagger_1.ApiOperation)({ summary: 'List AI providers' }),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", []),
    __metadata("design:returntype", void 0)
], AiController.prototype, "providers", null);
__decorate([
    (0, common_1.Get)('ai/providers/:id/models'),
    (0, swagger_1.ApiOperation)({ summary: 'List enabled models for a provider' }),
    __param(0, (0, common_1.Param)('id')),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [String]),
    __metadata("design:returntype", void 0)
], AiController.prototype, "models", null);
__decorate([
    (0, common_1.Patch)('admin/ai/providers/:id'),
    (0, roles_decorator_1.Roles)('ADMIN'),
    (0, swagger_1.ApiOperation)({ summary: 'Enable or disable AI provider' }),
    __param(0, (0, common_1.Param)('id')),
    __param(1, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [String, ai_dto_1.ProviderDto]),
    __metadata("design:returntype", void 0)
], AiController.prototype, "provider", null);
__decorate([
    (0, common_1.Get)('admin/ai/models'),
    (0, roles_decorator_1.Roles)('ADMIN'),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", []),
    __metadata("design:returntype", void 0)
], AiController.prototype, "adminModels", null);
__decorate([
    (0, common_1.Post)('admin/ai/models'),
    (0, roles_decorator_1.Roles)('ADMIN'),
    __param(0, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [ai_dto_1.ModelDto]),
    __metadata("design:returntype", void 0)
], AiController.prototype, "createModel", null);
__decorate([
    (0, common_1.Patch)('admin/ai/models/:id'),
    (0, roles_decorator_1.Roles)('ADMIN'),
    __param(0, (0, common_1.Param)('id')),
    __param(1, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [String, ai_dto_1.ModelPatchDto]),
    __metadata("design:returntype", void 0)
], AiController.prototype, "updateModel", null);
__decorate([
    (0, common_1.Get)('ai/profile'),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object]),
    __metadata("design:returntype", void 0)
], AiController.prototype, "profile", null);
__decorate([
    (0, common_1.Patch)('ai/profile'),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, ai_dto_1.ProfileDto]),
    __metadata("design:returntype", void 0)
], AiController.prototype, "updateProfile", null);
__decorate([
    (0, common_1.Get)('api-keys'),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object]),
    __metadata("design:returntype", void 0)
], AiController.prototype, "keys", null);
__decorate([
    (0, common_1.Post)('api-keys'),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, ai_dto_1.KeyDto]),
    __metadata("design:returntype", void 0)
], AiController.prototype, "key", null);
__decorate([
    (0, common_1.Patch)('api-keys/:id'),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Param)('id')),
    __param(2, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, String, ai_dto_1.ReplaceKeyDto]),
    __metadata("design:returntype", void 0)
], AiController.prototype, "keyReplace", null);
__decorate([
    (0, common_1.Delete)('api-keys/:id'),
    (0, common_1.HttpCode)(common_1.HttpStatus.OK),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Param)('id')),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, String]),
    __metadata("design:returntype", void 0)
], AiController.prototype, "revoke", null);
__decorate([
    (0, common_1.Get)('admin/api-keys/system'),
    (0, roles_decorator_1.Roles)('ADMIN'),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", []),
    __metadata("design:returntype", void 0)
], AiController.prototype, "systemKeys", null);
__decorate([
    (0, common_1.Post)('admin/api-keys/system'),
    (0, roles_decorator_1.Roles)('ADMIN'),
    __param(0, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [ai_dto_1.KeyDto]),
    __metadata("design:returntype", void 0)
], AiController.prototype, "systemKey", null);
__decorate([
    (0, common_1.Delete)('admin/api-keys/system/:id'),
    (0, roles_decorator_1.Roles)('ADMIN'),
    (0, common_1.HttpCode)(common_1.HttpStatus.OK),
    __param(0, (0, common_1.Param)('id')),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [String]),
    __metadata("design:returntype", void 0)
], AiController.prototype, "revokeSystemKey", null);
__decorate([
    (0, common_1.Post)('web-chat/messages'),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, ai_dto_1.ChatDto]),
    __metadata("design:returntype", void 0)
], AiController.prototype, "chat", null);
__decorate([
    (0, common_1.Get)('conversations'),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Query)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, ai_dto_1.PageDto]),
    __metadata("design:returntype", Promise)
], AiController.prototype, "conversations", null);
__decorate([
    (0, common_1.Get)('conversations/:id'),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Param)('id')),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, String]),
    __metadata("design:returntype", void 0)
], AiController.prototype, "conversation", null);
__decorate([
    (0, common_1.Patch)('conversations/:id'),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Param)('id')),
    __param(2, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, String, conversation_dto_1.RenameConversationDto]),
    __metadata("design:returntype", void 0)
], AiController.prototype, "rename", null);
__decorate([
    (0, common_1.Post)('conversations/:id/close'),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Param)('id')),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, String]),
    __metadata("design:returntype", void 0)
], AiController.prototype, "close", null);
__decorate([
    (0, common_1.Post)('conversations/:id/resume'),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Param)('id')),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, String]),
    __metadata("design:returntype", void 0)
], AiController.prototype, "resume", null);
__decorate([
    (0, common_1.Delete)('conversations/:id'),
    (0, common_1.HttpCode)(common_1.HttpStatus.OK),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Param)('id')),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, String]),
    __metadata("design:returntype", void 0)
], AiController.prototype, "delete", null);
__decorate([
    (0, common_1.Delete)('users/me/ai-data'),
    (0, common_1.HttpCode)(common_1.HttpStatus.OK),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object]),
    __metadata("design:returntype", void 0)
], AiController.prototype, "deleteAiData", null);
__decorate([
    (0, common_1.Get)('quotas'),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object]),
    __metadata("design:returntype", void 0)
], AiController.prototype, "quotas", null);
__decorate([
    (0, common_1.Get)('usage'),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Query)('from')),
    __param(2, (0, common_1.Query)('to')),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, String, String]),
    __metadata("design:returntype", void 0)
], AiController.prototype, "usage", null);
__decorate([
    (0, common_1.Get)('usage/timeseries'),
    __param(0, (0, current_user_decorator_1.CurrentUser)()),
    __param(1, (0, common_1.Query)('from')),
    __param(2, (0, common_1.Query)('to')),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, String, String]),
    __metadata("design:returntype", void 0)
], AiController.prototype, "usageTimeseries", null);
__decorate([
    (0, common_1.Get)('admin/quotas'),
    (0, roles_decorator_1.Roles)('ADMIN'),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", []),
    __metadata("design:returntype", void 0)
], AiController.prototype, "adminQuotas", null);
__decorate([
    (0, common_1.Post)('admin/quotas'),
    (0, roles_decorator_1.Roles)('ADMIN'),
    __param(0, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [ai_dto_1.QuotaDto]),
    __metadata("design:returntype", void 0)
], AiController.prototype, "setQuota", null);
__decorate([
    (0, common_1.Delete)('admin/quotas/:id'),
    (0, roles_decorator_1.Roles)('ADMIN'),
    (0, common_1.HttpCode)(common_1.HttpStatus.OK),
    __param(0, (0, common_1.Param)('id')),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [String]),
    __metadata("design:returntype", void 0)
], AiController.prototype, "deleteQuota", null);
exports.AiController = AiController = __decorate([
    (0, swagger_1.ApiTags)('ai'),
    (0, swagger_1.ApiBearerAuth)(),
    (0, common_1.Controller)(),
    __metadata("design:paramtypes", [ai_service_1.AiService])
], AiController);
//# sourceMappingURL=ai.controller.js.map