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
exports.AuthRepository = void 0;
const common_1 = require("@nestjs/common");
const database_constants_1 = require("../../database/database.constants");
let AuthRepository = class AuthRepository {
    pool;
    constructor(pool) {
        this.pool = pool;
    }
    async findCredentialsByEmail(email) {
        const [rows] = await this.pool.execute(`SELECT id, email, password_hash, display_name, status, email_verified_at, last_login_at, created_at, updated_at
       FROM users WHERE email = ? LIMIT 1`, [email]);
        return rows[0] ? this.publicUser(rows[0]) : null;
    }
    async findCredentialsById(userId) {
        const [rows] = await this.pool.execute(`SELECT id, email, password_hash, display_name, status, email_verified_at, last_login_at, created_at, updated_at
       FROM users WHERE id = ? LIMIT 1`, [userId]);
        return rows[0] ? this.publicUser(rows[0]) : null;
    }
    async changePassword(userId, passwordHash) {
        const connection = await this.pool.getConnection();
        try {
            await connection.beginTransaction();
            await connection.execute('UPDATE users SET password_hash = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?', [passwordHash, userId]);
            await connection.execute('UPDATE auth_sessions SET revoked_at = CURRENT_TIMESTAMP WHERE user_id = ? AND revoked_at IS NULL', [userId]);
            await connection.execute(`INSERT INTO audit_logs (actor_user_id, action, entity_type, entity_id, metadata, occurred_at)
         VALUES (?, 'USER_PASSWORD_CHANGED', 'USER', ?, JSON_OBJECT(), CURRENT_TIMESTAMP)`, [userId, userId]);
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
    async resetPassword(userId, passwordHash) {
        const connection = await this.pool.getConnection();
        try {
            await connection.beginTransaction();
            await connection.execute('UPDATE users SET password_hash = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?', [passwordHash, userId]);
            await connection.execute('UPDATE auth_sessions SET revoked_at = CURRENT_TIMESTAMP WHERE user_id = ? AND revoked_at IS NULL', [userId]);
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
    async createUser(email, name, passwordHash, actorId = null) {
        const connection = await this.pool.getConnection();
        try {
            await connection.beginTransaction();
            const [insert] = await connection.execute(`INSERT INTO users (email, password_hash, display_name, status, email_verified_at, created_at, updated_at)
         VALUES (?, ?, ?, 'active', NULL, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)`, [email, passwordHash, name]);
            const userId = String(insert.insertId);
            const [roles] = await connection.execute('SELECT id FROM roles WHERE code = ? LIMIT 1', ['USER']);
            if (!roles[0])
                throw new Error('Required USER role was not seeded');
            await connection.execute('INSERT INTO user_roles (user_id, role_id) VALUES (?, ?)', [userId, roles[0].id]);
            await connection.execute('INSERT INTO privacy_preferences (user_id, save_history, updated_at) VALUES (?, 1, CURRENT_TIMESTAMP)', [userId]);
            await connection.execute(`INSERT INTO audit_logs (actor_user_id, action, entity_type, entity_id, metadata, occurred_at)
         VALUES (?, 'USER_REGISTERED', 'USER', ?, JSON_OBJECT('role', 'USER'), CURRENT_TIMESTAMP)`, [actorId, userId]);
            await connection.commit();
            const [users] = await connection.execute(`SELECT id, email, password_hash, display_name, status, email_verified_at, last_login_at, created_at, updated_at
         FROM users WHERE id = ?`, [userId]);
            return this.publicUser(users[0]);
        }
        catch (error) {
            await connection.rollback();
            throw error;
        }
        finally {
            connection.release();
        }
    }
    async updateLastLogin(userId) {
        await this.pool.execute('UPDATE users SET last_login_at = CURRENT_TIMESTAMP WHERE id = ?', [userId]);
    }
    async verifyEmail(userId) {
        const [result] = await this.pool.execute('UPDATE users SET email_verified_at = COALESCE(email_verified_at, CURRENT_TIMESTAMP), updated_at = CURRENT_TIMESTAMP WHERE id = ?', [userId]);
        return result.affectedRows === 1;
    }
    async createRefreshSession(userId, tokenHash, expiresAt) {
        await this.pool.execute('INSERT INTO auth_sessions (user_id, refresh_token_hash, expires_at, created_at) VALUES (?, ?, ?, CURRENT_TIMESTAMP)', [userId, tokenHash, expiresAt]);
    }
    async rotateRefreshSession(oldHash, newHash, expiresAt) {
        const [result] = await this.pool.execute(`UPDATE auth_sessions SET refresh_token_hash = ?, expires_at = ?
       WHERE refresh_token_hash = ? AND revoked_at IS NULL AND expires_at > UTC_TIMESTAMP()`, [newHash, expiresAt, oldHash]);
        return result.affectedRows === 1;
    }
    async revokeRefreshSession(tokenHash) {
        await this.pool.execute('UPDATE auth_sessions SET revoked_at = CURRENT_TIMESTAMP WHERE refresh_token_hash = ? AND revoked_at IS NULL', [tokenHash]);
    }
    async revokeAllSessions(userId) {
        await this.pool.execute('UPDATE auth_sessions SET revoked_at = CURRENT_TIMESTAMP WHERE user_id = ? AND revoked_at IS NULL', [userId]);
    }
    async countRecentEmailOtps(userId, purpose, since) {
        const [rows] = await this.pool.execute(`SELECT COUNT(*) AS cnt, UNIX_TIMESTAMP(MAX(created_at)) AS latest_created_at_seconds
       FROM auth_email_otps
       WHERE user_id = ? AND purpose = ? AND created_at >= FROM_UNIXTIME(?)`, [userId, purpose, since.getTime() / 1000]);
        const row = rows[0];
        return {
            count: Number(row?.cnt ?? 0),
            latestCreatedAt: row?.latest_created_at_seconds != null
                ? new Date(Number(row.latest_created_at_seconds) * 1000) : null,
        };
    }
    async createEmailOtp(userId, purpose, codeHash, expiresAt, maxAttempts = 5) {
        const connection = await this.pool.getConnection();
        try {
            await connection.beginTransaction();
            await connection.execute(`UPDATE auth_email_otps
         SET invalidated_at = CURRENT_TIMESTAMP
         WHERE user_id = ? AND purpose = ? AND consumed_at IS NULL AND invalidated_at IS NULL`, [userId, purpose]);
            await connection.execute(`INSERT INTO auth_email_otps (user_id, purpose, code_hash, attempts, max_attempts, expires_at, created_at)
         VALUES (?, ?, ?, 0, ?, ?, CURRENT_TIMESTAMP)`, [userId, purpose, codeHash, maxAttempts, expiresAt]);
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
    async findLatestPendingEmailOtp(userId, purpose) {
        const [rows] = await this.pool.execute(`SELECT id, user_id, purpose, code_hash, attempts, max_attempts, expires_at, consumed_at, invalidated_at, created_at
       FROM auth_email_otps
       WHERE user_id = ? AND purpose = ? AND consumed_at IS NULL AND invalidated_at IS NULL
       ORDER BY id DESC
       LIMIT 1`, [userId, purpose]);
        const row = rows[0];
        if (!row)
            return null;
        return {
            id: String(row.id),
            user_id: String(row.user_id),
            purpose: row.purpose,
            code_hash: row.code_hash,
            attempts: Number(row.attempts),
            max_attempts: Number(row.max_attempts),
            expires_at: new Date(row.expires_at),
            consumed_at: row.consumed_at ? new Date(row.consumed_at) : null,
            invalidated_at: row.invalidated_at ? new Date(row.invalidated_at) : null,
            created_at: new Date(row.created_at),
        };
    }
    async incrementEmailOtpAttempt(otpId) {
        await this.pool.execute(`UPDATE auth_email_otps
       SET attempts = attempts + 1,
           invalidated_at = CASE WHEN attempts >= max_attempts THEN CURRENT_TIMESTAMP ELSE invalidated_at END
       WHERE id = ? AND consumed_at IS NULL AND invalidated_at IS NULL
         AND attempts < max_attempts AND expires_at > UTC_TIMESTAMP()`, [otpId]);
        const [rows] = await this.pool.execute('SELECT attempts, max_attempts FROM auth_email_otps WHERE id = ? LIMIT 1', [otpId]);
        return {
            attempts: Number(rows[0]?.attempts ?? 0),
            max_attempts: Number(rows[0]?.max_attempts ?? 5),
        };
    }
    async consumeEmailOtp(otpId) {
        const [result] = await this.pool.execute(`UPDATE auth_email_otps
       SET consumed_at = CURRENT_TIMESTAMP
       WHERE id = ? AND consumed_at IS NULL AND invalidated_at IS NULL
         AND attempts < max_attempts AND expires_at > UTC_TIMESTAMP()`, [otpId]);
        return result.affectedRows === 1;
    }
    async emailOtpOutcome(userId, purpose, otpId) {
        const [rows] = await this.pool.execute(`SELECT CASE
         WHEN consumed_at IS NOT NULL THEN 'already_used'
         WHEN attempts >= max_attempts THEN 'attempt_limit'
         WHEN invalidated_at IS NOT NULL THEN 'invalidated'
         WHEN expires_at <= UTC_TIMESTAMP() THEN 'expired'
         ELSE 'pending'
       END AS outcome
       FROM auth_email_otps WHERE user_id = ? AND purpose = ?${otpId ? ' AND id = ?' : ''}
       ORDER BY id DESC LIMIT 1`, otpId ? [userId, purpose, otpId] : [userId, purpose]);
        return rows[0]?.outcome ?? 'not_found';
    }
    async invalidatePendingEmailOtps(userId, purpose) {
        await this.pool.execute(`UPDATE auth_email_otps
       SET invalidated_at = CURRENT_TIMESTAMP
       WHERE user_id = ? AND purpose = ? AND consumed_at IS NULL AND invalidated_at IS NULL`, [userId, purpose]);
    }
    publicUser(row) {
        return {
            id: String(row.id), email: row.email, display_name: row.display_name, status: row.status,
            email_verified_at: row.email_verified_at, last_login_at: row.last_login_at,
            created_at: row.created_at, updated_at: row.updated_at, password_hash: row.password_hash,
        };
    }
};
exports.AuthRepository = AuthRepository;
exports.AuthRepository = AuthRepository = __decorate([
    (0, common_1.Injectable)(),
    __param(0, (0, common_1.Inject)(database_constants_1.MYSQL_POOL)),
    __metadata("design:paramtypes", [Object])
], AuthRepository);
//# sourceMappingURL=auth.repository.js.map