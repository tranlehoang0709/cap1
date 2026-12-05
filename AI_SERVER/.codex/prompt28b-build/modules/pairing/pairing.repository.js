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
exports.PairingTransaction = exports.PairingRepository = void 0;
const common_1 = require("@nestjs/common");
const database_constants_1 = require("../../database/database.constants");
const users_repository_1 = require("../users/users.repository");
const requestColumns = `CAST(id AS CHAR) AS id, CAST(device_id AS CHAR) AS deviceId,
  CAST(user_id AS CHAR) AS userId, CAST(pairing_code_id AS CHAR) AS pairingCodeId,
  status, review_note AS reviewNote, CAST(reviewed_by AS CHAR) AS reviewedBy,
  reviewed_at AS reviewedAt, created_at AS createdAt`;
let PairingRepository = class PairingRepository {
    pool;
    constructor(pool) {
        this.pool = pool;
    }
    async withTransaction(work) {
        const connection = await this.pool.getConnection();
        try {
            await connection.query('SET TRANSACTION ISOLATION LEVEL READ COMMITTED');
            await connection.beginTransaction();
            try {
                const result = await work(new PairingTransaction(this.pool, connection));
                await connection.commit();
                return result;
            }
            catch (error) {
                try {
                    await connection.rollback();
                }
                catch (rollbackError) {
                    throw new AggregateError([error, rollbackError], 'Pairing rollback failed');
                }
                throw error;
            }
        }
        finally {
            connection.release();
        }
    }
    async list(query, userId) {
        const conditions = [];
        const values = [];
        if (userId !== undefined) {
            conditions.push('user_id = ?');
            values.push(userId);
        }
        if (query.status !== undefined) {
            conditions.push('status = ?');
            values.push(query.status);
        }
        const where = conditions.length ? `WHERE ${conditions.join(' AND ')}` : '';
        const connection = await this.pool.getConnection();
        try {
            await connection.query('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ');
            await connection.query('START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY');
            const [counts] = await connection.execute(`SELECT COUNT(*) AS total FROM device_pairing_requests ${where}`, values);
            const [rows] = await connection.execute(`SELECT ${requestColumns} FROM device_pairing_requests ${where}
         ORDER BY id DESC LIMIT ${query.limit} OFFSET ${(query.page - 1) * query.limit}`, values);
            await connection.commit();
            return { items: rows.map(row => ({ id: row.id, deviceId: row.deviceId, userId: row.userId,
                    status: row.status.toUpperCase(), reviewNote: row.reviewNote, reviewedBy: row.reviewedBy,
                    reviewedAt: row.reviewedAt, createdAt: row.createdAt })),
                pagination: { page: query.page, limit: query.limit, total: Number(counts[0].total) } };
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
exports.PairingRepository = PairingRepository;
exports.PairingRepository = PairingRepository = __decorate([
    (0, common_1.Injectable)(),
    __param(0, (0, common_1.Inject)(database_constants_1.MYSQL_POOL)),
    __metadata("design:paramtypes", [Object])
], PairingRepository);
class PairingTransaction {
    connection;
    users;
    constructor(pool, connection) {
        this.connection = connection;
        this.users = new users_repository_1.UsersRepository(pool, connection);
    }
    async rows(sql, values = []) {
        const [rows] = await this.connection.execute(sql, values);
        return rows;
    }
    async findCodeByHash(hash) {
        const code = (await this.rows(`SELECT CAST(id AS CHAR) AS id,
      CAST(device_id AS CHAR) AS deviceId, created_at AS createdAt,
      (expires_at > UTC_TIMESTAMP() AND consumed_at IS NULL AND revoked_at IS NULL) AS usable
      FROM device_pairing_codes WHERE code_hash = ? LIMIT 1`, [hash]))[0] ?? null;
        return code ? { ...code, usable: Number(code.usable) } : null;
    }
    async lockCode(id) {
        const code = (await this.rows(`SELECT CAST(id AS CHAR) AS id,
      CAST(device_id AS CHAR) AS deviceId, created_at AS createdAt,
      (expires_at > UTC_TIMESTAMP() AND consumed_at IS NULL AND revoked_at IS NULL) AS usable
      FROM device_pairing_codes WHERE id = ? FOR UPDATE`, [id]))[0] ?? null;
        return code ? { ...code, usable: Number(code.usable) } : null;
    }
    async findRequest(id, lock = false) {
        return (await this.rows(`SELECT ${requestColumns}
      FROM device_pairing_requests WHERE id = ?${lock ? ' FOR UPDATE' : ''}`, [id]))[0] ?? null;
    }
    async findDeviceById(id) {
        return (await this.rows(`SELECT CAST(id AS CHAR) AS id,
      lifecycle_status AS lifecycleStatus FROM devices WHERE id = ? FOR UPDATE`, [id]))[0] ?? null;
    }
    async getActiveAssignment(id) {
        return (await this.rows(`SELECT CAST(device_id AS CHAR) AS deviceId,
      CAST(user_id AS CHAR) AS userId FROM device_assignments WHERE device_id = ? FOR UPDATE`, [id]))[0] ?? null;
    }
    async hasPendingRequest(deviceId, userId) {
        return (await this.rows(`SELECT id FROM device_pairing_requests
      WHERE device_id = ? AND user_id = ? AND status = 'pending' LIMIT 1 FOR UPDATE`, [deviceId, userId])).length > 0;
    }
    async resetAllowsPairing(deviceId, codeCreatedAt) {
        const blocked = await this.rows(`SELECT id FROM device_unlink_operations
      WHERE device_id = ? AND (status <> 'completed' OR revoked_at IS NULL OR completed_at IS NULL)
      LIMIT 1 FOR UPDATE`, [deviceId]);
        if (blocked.length)
            return false;
        const operations = await this.rows(`SELECT CAST(id AS CHAR) AS id,
      CAST(assignment_history_id AS CHAR) AS historyId, revoked_at AS revokedAt FROM device_unlink_operations WHERE device_id = ?
      ORDER BY id DESC LIMIT 1 FOR UPDATE`, [deviceId]);
        const operation = operations[0];
        const histories = await this.rows(`SELECT CAST(id AS CHAR) AS id, unlinked_at AS unlinkedAt
      FROM device_assignment_history WHERE device_id = ? ORDER BY id DESC LIMIT 1 FOR UPDATE`, [deviceId]);
        if (histories.length && (histories[0].unlinkedAt === null || !operation))
            return false;
        if (operation && (!histories.length || operation.historyId !== histories[0].id))
            return false;
        const jobs = await this.rows(`SELECT CAST(unlink_operation_id AS CHAR) AS unlinkId, status, acknowledged_at AS acknowledgedAt
       FROM device_reset_jobs WHERE device_id = ? ORDER BY id DESC LIMIT 1 FOR UPDATE`, [deviceId]);
        const job = jobs[0];
        if (!operation)
            return !job;
        if (!job || job.unlinkId !== operation.id || job.status !== 'acknowledged' || !job.acknowledgedAt)
            return false;
        const acknowledgedAt = job.acknowledgedAt.getTime();
        return acknowledgedAt >= operation.revokedAt.getTime()
            && (!histories.length || acknowledgedAt >= histories[0].unlinkedAt.getTime())
            && codeCreatedAt.getTime() >= acknowledgedAt;
    }
    async createRequest(deviceId, userId, codeId) {
        await this.connection.execute(`INSERT INTO device_pairing_requests
      (device_id,user_id,pairing_code_id,status,created_at) VALUES (?,?,?,'pending',UTC_TIMESTAMP())`, [deviceId, userId, codeId]);
        return (await this.rows('SELECT CAST(LAST_INSERT_ID() AS CHAR) AS id'))[0].id;
    }
    async setLifecycle(deviceId, status) {
        if (status === 'available') {
            const [clock] = await this.rows('SELECT UTC_TIMESTAMP() AS now');
            if (await this.getActiveAssignment(deviceId) || await this.hasAnyPending(deviceId)
                || !await this.resetAllowsPairing(deviceId, clock.now)) {
                throw new common_1.ConflictException('Confirmed reset and no active owner or pending request are required');
            }
        }
        await this.connection.execute('UPDATE devices SET lifecycle_status = ?, updated_at = UTC_TIMESTAMP() WHERE id = ?', [status, deviceId]);
    }
    async createAssignment(request, adminId) {
        await this.connection.execute(`INSERT INTO device_assignments
      (device_id,user_id,pairing_request_id,assigned_by,assigned_at) VALUES (?,?,?,?,UTC_TIMESTAMP())`, [request.deviceId, request.userId, request.id, adminId]);
        await this.connection.execute(`INSERT INTO device_assignment_history
      (device_id,user_id,pairing_request_id,assigned_at)
      SELECT device_id,user_id,pairing_request_id,assigned_at FROM device_assignments WHERE device_id = ?`, [request.deviceId]);
    }
    async reviewRequest(id, status, adminId, note) {
        const [result] = await this.connection.execute(`UPDATE device_pairing_requests
      SET status = ?, reviewed_by = ?, reviewed_at = UTC_TIMESTAMP(), review_note = ?
      WHERE id = ? AND status = 'pending'`, [status, adminId, note, id]);
        if (result.affectedRows !== 1)
            throw Object.assign(new Error('Request changed concurrently'), { code: 'PAIRING_CONFLICT' });
    }
    async consumeCode(id) {
        const [result] = await this.connection.execute(`UPDATE device_pairing_codes
      SET consumed_at = UTC_TIMESTAMP() WHERE id = ? AND consumed_at IS NULL
      AND revoked_at IS NULL AND expires_at > UTC_TIMESTAMP()`, [id]);
        if (result.affectedRows !== 1)
            throw Object.assign(new Error('Code changed concurrently'), { code: 'PAIRING_CONFLICT' });
    }
    async reserveCodeForApproval(codeId, requestId) {
        const codes = await this.rows(`SELECT consumed_at AS consumedAt, revoked_at AS revokedAt,
       (expires_at > UTC_TIMESTAMP()) AS usable FROM device_pairing_codes WHERE id=? FOR UPDATE`, [codeId]);
        const requests = await this.rows(`SELECT CAST(id AS CHAR) AS id FROM device_pairing_requests
      WHERE pairing_code_id=? AND status IN ('pending','approved') FOR UPDATE`, [codeId]);
        const code = codes[0];
        if (!code || code.revokedAt || requests.length !== 1 || requests[0].id !== requestId) {
            throw Object.assign(new Error('Code reservation is ambiguous or revoked'), { code: 'PAIRING_CONFLICT' });
        }
        if (!code.consumedAt) {
            if (!Number(code.usable))
                throw Object.assign(new Error('Legacy code expired'), { code: 'PAIRING_CONFLICT' });
            await this.consumeCode(codeId);
        }
    }
    async writePairingAudit(adminId, request, status, note) {
        await this.users.insertAuditLog(adminId, `DEVICE_PAIRING_${status.toUpperCase()}`, 'DEVICE_PAIRING_REQUEST', request.id, { deviceId: request.deviceId, userId: request.userId, reviewNote: note });
    }
    async writePairingRequestAudit(userId, requestId, deviceId) {
        await this.users.insertAuditLog(userId, 'DEVICE_PAIRING_REQUESTED', 'DEVICE_PAIRING_REQUEST', requestId, { deviceId, userId });
    }
    async hasAnyPending(deviceId) {
        return (await this.rows(`SELECT id FROM device_pairing_requests
      WHERE device_id = ? AND status = 'pending' LIMIT 1 FOR UPDATE`, [deviceId])).length > 0;
    }
}
exports.PairingTransaction = PairingTransaction;
//# sourceMappingURL=pairing.repository.js.map