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
exports.InternalApiController = void 0;
const common_1 = require("@nestjs/common");
const swagger_1 = require("@nestjs/swagger");
const class_validator_1 = require("class-validator");
const roles_decorator_1 = require("../../common/decorators/roles.decorator");
const internal_api_service_1 = require("./internal-api.service");
class SessionDto {
    conversation_id;
    device_id;
    ai_server_instance_id;
    status;
}
__decorate([
    (0, class_validator_1.IsString)(),
    __metadata("design:type", String)
], SessionDto.prototype, "conversation_id", void 0);
__decorate([
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsString)(),
    __metadata("design:type", String)
], SessionDto.prototype, "device_id", void 0);
__decorate([
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsString)(),
    __metadata("design:type", String)
], SessionDto.prototype, "ai_server_instance_id", void 0);
__decorate([
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsIn)(['active', 'completed', 'failed', 'closed']),
    __metadata("design:type", String)
], SessionDto.prototype, "status", void 0);
class SessionUpdateDto {
    status;
    error_code;
}
__decorate([
    (0, class_validator_1.IsIn)(['active', 'completed', 'failed', 'closed']),
    __metadata("design:type", String)
], SessionUpdateDto.prototype, "status", void 0);
__decorate([
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsString)(),
    __metadata("design:type", String)
], SessionUpdateDto.prototype, "error_code", void 0);
class UsageDto {
    user_id;
    provider_id;
    conversation_id;
    ai_session_id;
    request_kind;
    input_tokens;
    output_tokens;
    duration_ms;
    status;
    model_id;
    credential_id;
}
__decorate([
    (0, class_validator_1.IsString)(),
    __metadata("design:type", String)
], UsageDto.prototype, "user_id", void 0);
__decorate([
    (0, class_validator_1.IsString)(),
    __metadata("design:type", String)
], UsageDto.prototype, "provider_id", void 0);
__decorate([
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsString)(),
    __metadata("design:type", String)
], UsageDto.prototype, "conversation_id", void 0);
__decorate([
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsString)(),
    __metadata("design:type", String)
], UsageDto.prototype, "ai_session_id", void 0);
__decorate([
    (0, class_validator_1.IsString)(),
    __metadata("design:type", String)
], UsageDto.prototype, "request_kind", void 0);
__decorate([
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsInt)(),
    (0, class_validator_1.Min)(0),
    __metadata("design:type", Number)
], UsageDto.prototype, "input_tokens", void 0);
__decorate([
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsInt)(),
    (0, class_validator_1.Min)(0),
    __metadata("design:type", Number)
], UsageDto.prototype, "output_tokens", void 0);
__decorate([
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsInt)(),
    (0, class_validator_1.Min)(0),
    __metadata("design:type", Number)
], UsageDto.prototype, "duration_ms", void 0);
__decorate([
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsIn)(['success', 'failed', 'cancelled']),
    __metadata("design:type", String)
], UsageDto.prototype, "status", void 0);
__decorate([
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsString)(),
    __metadata("design:type", String)
], UsageDto.prototype, "model_id", void 0);
__decorate([
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsString)(),
    __metadata("design:type", String)
], UsageDto.prototype, "credential_id", void 0);
let InternalApiController = class InternalApiController {
    service;
    constructor(service) {
        this.service = service;
    }
    createSession(dto) { return this.service.createSession(dto); }
    updateSession(id, dto) { return this.service.updateSession(id, dto); }
    usage(dto) { return this.service.usage(dto); }
};
exports.InternalApiController = InternalApiController;
__decorate([
    (0, common_1.Post)('ai/sessions'),
    (0, roles_decorator_1.Roles)('ADMIN'),
    __param(0, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [SessionDto]),
    __metadata("design:returntype", void 0)
], InternalApiController.prototype, "createSession", null);
__decorate([
    (0, common_1.Patch)('ai/sessions/:id'),
    (0, roles_decorator_1.Roles)('ADMIN'),
    __param(0, (0, common_1.Param)('id')),
    __param(1, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [String, SessionUpdateDto]),
    __metadata("design:returntype", void 0)
], InternalApiController.prototype, "updateSession", null);
__decorate([
    (0, common_1.Post)('usage'),
    (0, roles_decorator_1.Roles)('ADMIN'),
    __param(0, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [UsageDto]),
    __metadata("design:returntype", void 0)
], InternalApiController.prototype, "usage", null);
exports.InternalApiController = InternalApiController = __decorate([
    (0, swagger_1.ApiTags)('internal'),
    (0, swagger_1.ApiBearerAuth)(),
    (0, common_1.Controller)('internal'),
    __metadata("design:paramtypes", [internal_api_service_1.InternalApiService])
], InternalApiController);
//# sourceMappingURL=internal-api.controller.js.map