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
exports.DeviceToolDelegationDto = void 0;
const class_validator_1 = require("class-validator");
class DeviceToolDelegationDto {
    device_uid;
    credential;
    session_id;
    proof_nonce;
    scope;
    expected_owner;
}
exports.DeviceToolDelegationDto = DeviceToolDelegationDto;
__decorate([
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MinLength)(1),
    (0, class_validator_1.MaxLength)(128),
    __metadata("design:type", String)
], DeviceToolDelegationDto.prototype, "device_uid", void 0);
__decorate([
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MinLength)(43),
    (0, class_validator_1.MaxLength)(128),
    __metadata("design:type", String)
], DeviceToolDelegationDto.prototype, "credential", void 0);
__decorate([
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MinLength)(1),
    (0, class_validator_1.MaxLength)(128),
    __metadata("design:type", String)
], DeviceToolDelegationDto.prototype, "session_id", void 0);
__decorate([
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MinLength)(16),
    (0, class_validator_1.MaxLength)(128),
    __metadata("design:type", String)
], DeviceToolDelegationDto.prototype, "proof_nonce", void 0);
__decorate([
    (0, class_validator_1.IsIn)(['schedule.query', 'event.query', 'event.check_conflict', 'event.create', 'event.update', 'event.delete', 'planning.commit', 'task.query', 'task.create', 'task.update', 'reminder.query', 'reminder.create', 'reminder.update', 'reminder.delete', 'reminder.delivery']),
    __metadata("design:type", String)
], DeviceToolDelegationDto.prototype, "scope", void 0);
__decorate([
    (0, class_validator_1.IsOptional)(),
    (0, class_validator_1.IsString)(),
    (0, class_validator_1.MinLength)(1),
    (0, class_validator_1.MaxLength)(128),
    __metadata("design:type", String)
], DeviceToolDelegationDto.prototype, "expected_owner", void 0);
//# sourceMappingURL=device-tool-delegation.dto.js.map