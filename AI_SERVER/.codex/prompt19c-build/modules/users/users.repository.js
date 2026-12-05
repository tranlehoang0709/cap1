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
var UsersRepository_1;
Object.defineProperty(exports, "__esModule", { value: true });
exports.UsersRepository = void 0;
const common_1 = require("@nestjs/common");
const promise_1 = require("mysql2/promise");
const database_constants_1 = require("../../database/database.constants");
let UsersRepository = UsersRepository_1 = class UsersRepository {
    pool;
    transactionConnection;
    constructor(pool, transactionConnection) {
        this.pool = pool;
        this.transactionConnection = transactionConnection;
    }
    get executor() {
        return this.transactionConnection ?? this.pool;
    }
    async selectRows(sql, values = []) {
        const [rows] = await this.executor.execute(sql, values);
        return rows;
    }
    async findById(userId) {
        const rows = await this.selectRows(`SELECT id, email, display_name, status, email_verified_at, last_login_at, created_at, updated_at
       FROM users WHERE id = ? LIMIT 1`, [userId]);
        return rows[0] ? this.toPublicUser(rows[0]) : null;
    }
    async findByEmail(email) {
        const rows = await this.selectRows(`SELECT id, email, password_hash, display_name, status, email_verified_at, last_login_at, created_at, updated_at
       FROM users WHERE email = ? LIMIT 1`, [email]);
        return rows[0] ? this.toUserWithCredential(rows[0]) : null;
    }
    async listUsers(page, limit, search) {
        const where = search ? 'WHERE u.email LIKE ? OR u.display_name LIKE ?' : '';
        const values = search ? [`%${search}%`, `%${search}%`] : [];
        const [countRows] = await this.executor.execute(`SELECT COUNT(*) AS total FROM users u ${where}`, values);
        const [rows] = await this.executor.execute(`SELECT u.id, u.email, u.display_name, u.status, u.email_verified_at, u.last_login_at, u.created_at, u.updated_at, r.code AS role,
              (SELECT COUNT(*) FROM device_assignments da WHERE da.user_id = u.id) AS robot_count
       FROM users u INNER JOIN user_roles ur ON ur.user_id = u.id INNER JOIN roles r ON r.id = ur.role_id
       ${where} ORDER BY u.created_at DESC LIMIT ? OFFSET ?`, [...values, limit, (page - 1) * limit]);
        return {
            items: rows.map((row) => ({ ...this.toPublicUser(row), role: row.role, robot_count: Number(row.robot_count ?? 0) })),
            total: Number(countRows[0]?.total ?? 0),
        };
    }
    async updateProfile(userId, displayName) {
        await this.executor.execute('UPDATE users SET display_name = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?', [displayName, userId]);
        const user = await this.findById(userId);
        if (!user)
            throw new Error('User disappeared while updating profile');
        return user;
    }
    async getSaveHistory(userId) {
        const rows = await this.selectRows('SELECT save_history FROM privacy_preferences WHERE user_id = ? LIMIT 1', [userId]);
        return rows[0] ? Boolean(rows[0].save_history) : true;
    }
    async setSaveHistory(userId, saveHistory) {
        await this.executor.execute(`INSERT INTO privacy_preferences (user_id, save_history, updated_at) VALUES (?, ?, CURRENT_TIMESTAMP)
       ON DUPLICATE KEY UPDATE save_history = VALUES(save_history), updated_at = CURRENT_TIMESTAMP`, [userId, saveHistory]);
        return saveHistory;
    }
    async findUserRoles(userId) {
        const rows = await this.selectRows(`SELECT r.id, r.code, r.name
       FROM user_roles ur
       INNER JOIN roles r ON r.id = ur.role_id
       WHERE ur.user_id = ?
       ORDER BY r.code`, [userId]);
        return rows.map((row) => ({ id: Number(row.id), code: row.code, name: row.name }));
    }
    async findRoleByCode(code) {
        const rows = await this.selectRows('SELECT id, code, name FROM roles WHERE code = ? LIMIT 1', [code]);
        return rows[0] ? { id: Number(rows[0].id), code: rows[0].code, name: rows[0].name } : null;
    }
    async findByIdForUpdate(userId) {
        const rows = await this.selectRows(`SELECT id, email, display_name, status, email_verified_at, last_login_at, created_at, updated_at
       FROM users WHERE id = ? LIMIT 1 FOR UPDATE`, [userId]);
        return rows[0] ? this.toPublicUser(rows[0]) : null;
    }
    async lockRoleByCode(code) {
        const rows = await this.selectRows('SELECT id, code, name FROM roles WHERE code = ? LIMIT 1 FOR UPDATE', [code]);
        return rows[0] ? { id: Number(rows[0].id), code: rows[0].code, name: rows[0].name } : null;
    }
    async replaceUserRole(userId, roleId) {
        await this.executor.execute('DELETE FROM user_roles WHERE user_id = ?', [userId]);
        await this.executor.execute('INSERT INTO user_roles (user_id, role_id) VALUES (?, ?)', [userId, roleId]);
    }
    async updateStatus(userId, status) {
        await this.executor.execute('UPDATE users SET status = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?', [status, userId]);
        const user = await this.findByIdForUpdate(userId);
        if (!user) {
            throw new Error('User disappeared while its row lock was held');
        }
        return user.updated_at;
    }
    async revokeAllSessions(userId) {
        const [result] = await this.executor.execute(`UPDATE auth_sessions
       SET revoked_at = CURRENT_TIMESTAMP
       WHERE user_id = ? AND revoked_at IS NULL`, [userId]);
        return result.affectedRows;
    }
    async insertAuditLog(actorUserId, action, entityType, entityId, metadata) {
        await this.executor.execute(`INSERT INTO audit_logs (actor_user_id, action, entity_type, entity_id, metadata, occurred_at)
       VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP)`, [actorUserId, action, entityType, entityId, JSON.stringify(metadata)]);
    }
    async countActiveAdmins() {
        const rows = await this.selectRows(`SELECT COUNT(DISTINCT u.id) AS total
       FROM users u
       INNER JOIN user_roles ur ON ur.user_id = u.id
       INNER JOIN roles r ON r.id = ur.role_id
       WHERE r.code = 'ADMIN' AND u.status = 'active'`);
        return Number(rows[0]?.total ?? 0);
    }
    async withTransaction(work) {
        if (this.transactionConnection) {
            throw new Error('Nested user repository transactions are not supported');
        }
        const connection = await this.pool.getConnection();
        try {
            await connection.beginTransaction();
            const transactionRepository = new UsersRepository_1(this.pool, connection);
            try {
                const result = await work(transactionRepository);
                await connection.commit();
                return result;
            }
            catch (error) {
                try {
                    await connection.rollback();
                }
                catch (rollbackError) {
                    throw new AggregateError([error, rollbackError], 'Database transaction and rollback both failed');
                }
                throw error;
            }
        }
        finally {
            connection.release();
        }
    }
    toPublicUser(row) {
        return {
            id: String(row.id),
            email: row.email,
            display_name: row.display_name,
            status: row.status,
            email_verified_at: row.email_verified_at,
            last_login_at: row.last_login_at,
            created_at: row.created_at,
            updated_at: row.updated_at,
        };
    }
    toUserWithCredential(row) {
        return { ...this.toPublicUser(row), password_hash: row.password_hash };
    }
};
exports.UsersRepository = UsersRepository;
exports.UsersRepository = UsersRepository = UsersRepository_1 = __decorate([
    (0, common_1.Injectable)(),
    __param(0, (0, common_1.Inject)(database_constants_1.MYSQL_POOL)),
    __param(1, (0, common_1.Optional)()),
    __metadata("design:paramtypes", [Object, promise_1.PoolConnection])
], UsersRepository);
//# sourceMappingURL=users.repository.js.map