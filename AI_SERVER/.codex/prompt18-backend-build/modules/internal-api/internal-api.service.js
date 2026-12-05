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
exports.InternalApiService = void 0;
const common_1 = require("@nestjs/common");
const internal_api_repository_1 = require("./internal-api.repository");
let InternalApiService = class InternalApiService {
    repo;
    constructor(repo) {
        this.repo = repo;
    }
    createSession(d) { return this.repo.createSession(d); }
    async updateSession(id, d) { const r = await this.repo.updateSession(id, d); if (!r)
        throw new common_1.NotFoundException('AI session was not found'); return r; }
    usage(d) { return this.repo.usage(d); }
};
exports.InternalApiService = InternalApiService;
exports.InternalApiService = InternalApiService = __decorate([
    (0, common_1.Injectable)(),
    __metadata("design:paramtypes", [internal_api_repository_1.InternalApiRepository])
], InternalApiService);
//# sourceMappingURL=internal-api.service.js.map