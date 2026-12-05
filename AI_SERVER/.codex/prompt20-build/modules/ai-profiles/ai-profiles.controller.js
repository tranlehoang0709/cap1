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
exports.AiProfilesController = exports.InternalAIConfigController = void 0;
const common_1 = require("@nestjs/common");
const public_decorator_1 = require("../../common/decorators/public.decorator");
const ai_providers_service_1 = require("../ai-providers/ai-providers.service");
const ai_guards_1 = require("../ai-providers/ai.guards");
const user_pairing_guard_1 = require("../pairing/user-pairing.guard");
const personal_assistant_service_1 = require("../personal-assistant/personal-assistant.service");
let InternalAIConfigController = class InternalAIConfigController {
    ai;
    pa;
    constructor(ai, pa) {
        this.ai = ai;
        this.pa = pa;
    }
    resolve(body, response) {
        response.setHeader('Cache-Control', 'no-store');
        return this.ai.resolveAIConfiguration(body);
    }
    start(body) { return this.ai.startTurn(body); }
    userMessage(body) { return this.ai.recordUserMessage(body); }
    assistantMessage(body) { return this.ai.recordAssistantMessage(body); }
    complete(body) { return this.ai.completeTurn(body); }
    async memoryContext(body) {
        const owner = await this.ai.verifyInternalUserDevice(body);
        const result = await this.pa.listMemories(owner.userId, { page: 1, limit: 100 });
        return { userId: owner.userId, items: result.items.map(item => ({
                key: item.memory_key, value: item.memory_value, category: item.category,
                updatedAt: item.updated_at,
            })) };
    }
    async upsertMemories(body) {
        const owner = await this.ai.verifyInternalUserDevice(body);
        const input = body;
        if (!Array.isArray(input.memories) || input.memories.length < 1 || input.memories.length > 8) {
            throw new common_1.BadRequestException('INVALID_MEMORY_INPUT');
        }
        const saved = [];
        for (const candidate of input.memories) {
            if (!candidate || typeof candidate !== 'object') {
                throw new common_1.BadRequestException('INVALID_MEMORY_INPUT');
            }
            const item = candidate;
            if (typeof item.key !== 'string' ||
                !(['profile.name', 'profile.residence'].includes(item.key) ||
                    /^(preference|habit)\.item\.[0-9a-f]{16}$/.test(item.key))
                || typeof item.value !== 'string' || !item.value.trim() || item.value.length > 200) {
                throw new common_1.BadRequestException('INVALID_MEMORY_INPUT');
            }
            saved.push(await this.pa.createMemory(owner.userId, {
                consent: true, memory_key: item.key, memory_value: item.value,
                category: 'personal_information', confidence: 1,
            }));
        }
        return { userId: owner.userId, saved: saved.map(item => ({
                key: item.memory_key, updatedAt: item.updated_at,
            })) };
    }
};
exports.InternalAIConfigController = InternalAIConfigController;
__decorate([
    (0, common_1.Post)('resolve-config'),
    (0, common_1.HttpCode)(200),
    __param(0, (0, common_1.Body)()),
    __param(1, (0, common_1.Res)({ passthrough: true })),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, Object]),
    __metadata("design:returntype", void 0)
], InternalAIConfigController.prototype, "resolve", null);
__decorate([
    (0, common_1.Post)('turns/start'),
    (0, common_1.HttpCode)(200),
    __param(0, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object]),
    __metadata("design:returntype", void 0)
], InternalAIConfigController.prototype, "start", null);
__decorate([
    (0, common_1.Post)('turns/user-message'),
    (0, common_1.HttpCode)(200),
    __param(0, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object]),
    __metadata("design:returntype", void 0)
], InternalAIConfigController.prototype, "userMessage", null);
__decorate([
    (0, common_1.Post)('turns/assistant-message'),
    (0, common_1.HttpCode)(200),
    __param(0, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object]),
    __metadata("design:returntype", void 0)
], InternalAIConfigController.prototype, "assistantMessage", null);
__decorate([
    (0, common_1.Post)('turns/complete'),
    (0, common_1.HttpCode)(200),
    __param(0, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object]),
    __metadata("design:returntype", void 0)
], InternalAIConfigController.prototype, "complete", null);
__decorate([
    (0, common_1.Post)('memories/context'),
    (0, common_1.HttpCode)(200),
    __param(0, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object]),
    __metadata("design:returntype", Promise)
], InternalAIConfigController.prototype, "memoryContext", null);
__decorate([
    (0, common_1.Post)('memories/upsert'),
    (0, common_1.HttpCode)(200),
    __param(0, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object]),
    __metadata("design:returntype", Promise)
], InternalAIConfigController.prototype, "upsertMemories", null);
exports.InternalAIConfigController = InternalAIConfigController = __decorate([
    (0, common_1.Controller)('internal/ai'),
    (0, public_decorator_1.Public)(),
    (0, common_1.UseGuards)(ai_guards_1.InternalAIConfigGuard),
    __metadata("design:paramtypes", [ai_providers_service_1.AiProvidersService, personal_assistant_service_1.PersonalAssistantService])
], InternalAIConfigController);
let AiProfilesController = class AiProfilesController {
    ai;
    constructor(ai) {
        this.ai = ai;
    }
    get(req) { return this.ai.getAIProfile(req.currentUser); }
    update(req, body) { return this.ai.updateAIProfile(req.currentUser, body); }
};
exports.AiProfilesController = AiProfilesController;
__decorate([
    (0, common_1.Get)(),
    __param(0, (0, common_1.Req)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object]),
    __metadata("design:returntype", void 0)
], AiProfilesController.prototype, "get", null);
__decorate([
    (0, common_1.Patch)(),
    __param(0, (0, common_1.Req)()),
    __param(1, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, Object]),
    __metadata("design:returntype", void 0)
], AiProfilesController.prototype, "update", null);
exports.AiProfilesController = AiProfilesController = __decorate([
    (0, common_1.Controller)('user/ai/profile'),
    (0, public_decorator_1.Public)(),
    (0, common_1.UseGuards)(user_pairing_guard_1.UserPairingGuard),
    __metadata("design:paramtypes", [ai_providers_service_1.AiProvidersService])
], AiProfilesController);
//# sourceMappingURL=ai-profiles.controller.js.map