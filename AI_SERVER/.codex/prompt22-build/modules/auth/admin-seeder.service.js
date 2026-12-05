"use strict";
var __createBinding = (this && this.__createBinding) || (Object.create ? (function(o, m, k, k2) {
    if (k2 === undefined) k2 = k;
    var desc = Object.getOwnPropertyDescriptor(m, k);
    if (!desc || ("get" in desc ? !m.__esModule : desc.writable || desc.configurable)) {
      desc = { enumerable: true, get: function() { return m[k]; } };
    }
    Object.defineProperty(o, k2, desc);
}) : (function(o, m, k, k2) {
    if (k2 === undefined) k2 = k;
    o[k2] = m[k];
}));
var __setModuleDefault = (this && this.__setModuleDefault) || (Object.create ? (function(o, v) {
    Object.defineProperty(o, "default", { enumerable: true, value: v });
}) : function(o, v) {
    o["default"] = v;
});
var __decorate = (this && this.__decorate) || function (decorators, target, key, desc) {
    var c = arguments.length, r = c < 3 ? target : desc === null ? desc = Object.getOwnPropertyDescriptor(target, key) : desc, d;
    if (typeof Reflect === "object" && typeof Reflect.decorate === "function") r = Reflect.decorate(decorators, target, key, desc);
    else for (var i = decorators.length - 1; i >= 0; i--) if (d = decorators[i]) r = (c < 3 ? d(r) : c > 3 ? d(target, key, r) : d(target, key)) || r;
    return c > 3 && r && Object.defineProperty(target, key, r), r;
};
var __importStar = (this && this.__importStar) || (function () {
    var ownKeys = function(o) {
        ownKeys = Object.getOwnPropertyNames || function (o) {
            var ar = [];
            for (var k in o) if (Object.prototype.hasOwnProperty.call(o, k)) ar[ar.length] = k;
            return ar;
        };
        return ownKeys(o);
    };
    return function (mod) {
        if (mod && mod.__esModule) return mod;
        var result = {};
        if (mod != null) for (var k = ownKeys(mod), i = 0; i < k.length; i++) if (k[i] !== "default") __createBinding(result, mod, k[i]);
        __setModuleDefault(result, mod);
        return result;
    };
})();
var __metadata = (this && this.__metadata) || function (k, v) {
    if (typeof Reflect === "object" && typeof Reflect.metadata === "function") return Reflect.metadata(k, v);
};
var __param = (this && this.__param) || function (paramIndex, decorator) {
    return function (target, key) { decorator(target, key, paramIndex); }
};
Object.defineProperty(exports, "__esModule", { value: true });
exports.AdminSeeder = void 0;
const common_1 = require("@nestjs/common");
const config_1 = require("@nestjs/config");
const common_2 = require("@nestjs/common");
const bcrypt = __importStar(require("bcrypt"));
const database_constants_1 = require("../../database/database.constants");
let AdminSeeder = class AdminSeeder {
    pool;
    config;
    constructor(pool, config) {
        this.pool = pool;
        this.config = config;
    }
    async onApplicationBootstrap() {
        if (this.config.get('auth.adminSeedEnabled') !== true)
            return;
        const email = this.config.getOrThrow('auth.adminEmail').trim().toLowerCase();
        const password = this.config.getOrThrow('auth.adminPassword');
        const displayName = this.config.getOrThrow('auth.adminDisplayName').trim();
        const [existingRows] = await this.pool.execute(`SELECT u.id, u.status, u.email_verified_at, COUNT(r.code) AS role_count, MAX(r.code) AS role
       FROM users u LEFT JOIN user_roles ur ON ur.user_id = u.id LEFT JOIN roles r ON r.id = ur.role_id
       WHERE u.email = ? GROUP BY u.id, u.status, u.email_verified_at LIMIT 1`, [email]);
        const existing = existingRows[0];
        if (existing) {
            if (Number(existing.role_count) !== 1 || existing.role !== 'ADMIN' || existing.status !== 'active' || !existing.email_verified_at) {
                throw new Error('ADMIN_EMAIL already belongs to an account that is not an active, verified Admin');
            }
            return;
        }
        const passwordHash = await bcrypt.hash(password, 12);
        const connection = await this.pool.getConnection();
        try {
            await connection.beginTransaction();
            const [roles] = await connection.execute('SELECT id FROM roles WHERE code = ? LIMIT 1 FOR UPDATE', ['ADMIN']);
            if (!roles[0])
                throw new Error('ADMIN role is missing; run the baseline migration first');
            const [result] = await connection.execute(`INSERT INTO users (email, password_hash, display_name, status, email_verified_at, created_at, updated_at)
         VALUES (?, ?, ?, 'active', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)`, [email, passwordHash, displayName]);
            const userId = String(result.insertId);
            await connection.execute('INSERT INTO user_roles (user_id, role_id) VALUES (?, ?)', [userId, roles[0].id]);
            await connection.execute(`INSERT INTO privacy_preferences (user_id, save_history, updated_at) VALUES (?, 1, CURRENT_TIMESTAMP)`, [userId]);
            await connection.execute(`INSERT INTO audit_logs (actor_user_id, action, entity_type, entity_id, metadata, occurred_at)
         VALUES (NULL, 'ADMIN_BOOTSTRAPPED', 'USER', ?, JSON_OBJECT('source', 'environment'), CURRENT_TIMESTAMP)`, [userId]);
            await connection.commit();
        }
        catch (error) {
            await connection.rollback();
            throw error;
        }
        finally {
            connection.release();
        }
    }
};
exports.AdminSeeder = AdminSeeder;
exports.AdminSeeder = AdminSeeder = __decorate([
    (0, common_1.Injectable)(),
    __param(0, (0, common_2.Inject)(database_constants_1.MYSQL_POOL)),
    __metadata("design:paramtypes", [Object, config_1.ConfigService])
], AdminSeeder);
//# sourceMappingURL=admin-seeder.service.js.map