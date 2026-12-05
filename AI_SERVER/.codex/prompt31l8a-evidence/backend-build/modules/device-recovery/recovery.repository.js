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
exports.RecoveryTransaction = exports.RecoveryRepository = void 0;
const common_1 = require("@nestjs/common");
const database_constants_1 = require("../../database/database.constants");
const ownership_repository_1 = require("../devices/ownership.repository");
const opColumns = 'CAST(id AS CHAR) AS id,CAST(device_id AS CHAR) AS deviceId,CAST(former_user_id AS CHAR) AS formerUserId,CAST(assignment_history_id AS CHAR) AS historyId,status,revoked_at AS revokedAt,completed_at AS completedAt';
const jobColumns = 'CAST(id AS CHAR) AS id,CAST(device_id AS CHAR) AS deviceId,CAST(unlink_operation_id AS CHAR) AS operationId,status,attempt_count AS attempt,sent_at AS sentAt,acknowledged_at AS acknowledgedAt,last_error AS lastError';
const backupColumns = `CAST(b.id AS CHAR) AS id,CAST(b.unlink_operation_id AS CHAR) AS operationId,
 CAST(o.device_id AS CHAR) AS deviceId,CAST(o.former_user_id AS CHAR) AS formerUserId,
 b.encrypted_blob_uri AS uri,b.checksum_sha256 AS checksum,b.encryption_key_ref AS keyRef,
 b.created_at AS createdAt,b.expires_at AS expiresAt,b.deleted_at AS deletedAt,b.restored_at AS restoredAt`;
let RecoveryRepository = class RecoveryRepository {
    pool;
    constructor(pool) {
        this.pool = pool;
    }
    async transaction(work) {
        const c = await this.pool.getConnection();
        try {
            await c.query('SET TRANSACTION ISOLATION LEVEL READ COMMITTED');
            await c.beginTransaction();
            try {
                const result = await work(new RecoveryTransaction(this.pool, c));
                await c.commit();
                return result;
            }
            catch (error) {
                try {
                    await c.rollback();
                }
                catch (rollback) {
                    throw new AggregateError([error, rollback], 'Recovery rollback failed');
                }
                throw error;
            }
        }
        finally {
            c.release();
        }
    }
    async expiredIds() {
        const [rows] = await this.pool.execute(`SELECT CAST(id AS CHAR) AS id FROM device_recovery_backups
    WHERE expires_at<=UTC_TIMESTAMP() AND deleted_at IS NULL ORDER BY expires_at,id LIMIT 100`);
        return rows.map(row => row.id);
    }
    async referenced(uri) { const [rows] = await this.pool.execute('SELECT id FROM device_recovery_backups WHERE encrypted_blob_uri=? LIMIT 1', [uri]); return rows.length > 0; }
};
exports.RecoveryRepository = RecoveryRepository;
exports.RecoveryRepository = RecoveryRepository = __decorate([
    (0, common_1.Injectable)(),
    __param(0, (0, common_1.Inject)(database_constants_1.MYSQL_POOL)),
    __metadata("design:paramtypes", [Object])
], RecoveryRepository);
class RecoveryTransaction {
    c;
    ownership;
    constructor(pool, c) {
        this.c = c;
        this.ownership = new ownership_repository_1.OwnershipTransaction(pool, c);
    }
    async rows(sql, values = []) { const [rows] = await this.c.execute(sql, values); return rows; }
    async insertedId() { return (await this.rows('SELECT CAST(LAST_INSERT_ID() AS CHAR) AS id'))[0].id; }
    async now() { return (await this.rows('SELECT UTC_TIMESTAMP() AS now'))[0].now; }
    async assignment(deviceId) {
        return (await this.rows(`SELECT CAST(device_id AS CHAR) AS deviceId,CAST(user_id AS CHAR) AS userId,
    CAST(pairing_request_id AS CHAR) AS pairingRequestId,CAST(assigned_by AS CHAR) AS assignedBy,assigned_at AS assignedAt
    FROM device_assignments WHERE device_id=? FOR UPDATE`, [deviceId]))[0] ?? null;
    }
    async assignmentApproved(a) {
        return (await this.rows(`SELECT id FROM device_pairing_requests
    WHERE id=? AND device_id=? AND user_id=? AND status='approved' FOR UPDATE`, [a.pairingRequestId, a.deviceId, a.userId])).length > 0;
    }
    async displayName(deviceId) { return (await this.rows('SELECT display_name AS name FROM devices WHERE id=?', [deviceId]))[0].name; }
    async history(a) {
        const rows = await this.rows(`SELECT CAST(id AS CHAR) AS id FROM device_assignment_history WHERE device_id=?
      AND user_id=? AND pairing_request_id=? AND unlinked_at IS NULL ORDER BY id DESC LIMIT 1 FOR UPDATE`, [a.deviceId, a.userId, a.pairingRequestId]);
        if (rows.length)
            return rows[0].id;
        await this.c.execute(`INSERT INTO device_assignment_history(device_id,user_id,pairing_request_id,assigned_at) VALUES(?,?,?,?)`, [a.deviceId, a.userId, a.pairingRequestId, a.assignedAt]);
        return this.insertedId();
    }
    async createOperation(deviceId, userId, historyId, adminId, now) {
        await this.c.execute(`INSERT INTO device_unlink_operations(device_id,former_user_id,assignment_history_id,requested_by,status,requested_at)
      VALUES(?,?,?,?,'requested',?)`, [deviceId, userId, historyId, adminId, now]);
        return this.insertedId();
    }
    async insertBackup(operationId, stored, now) {
        await this.c.execute(`INSERT INTO device_recovery_backups(unlink_operation_id,encrypted_blob_uri,checksum_sha256,encryption_key_ref,created_at,expires_at)
      VALUES(?,?,?,?,?,DATE_ADD(?,INTERVAL 7 DAY))`, [operationId, stored.uri, stored.checksum, stored.keyRef, now, now]);
        return this.insertedId();
    }
    async revoke(a, historyId, operationId, adminId, reason, now) {
        await this.c.execute(`UPDATE device_assignment_history SET unlinked_at=?,unlinked_by=?,unlink_reason=? WHERE id=? AND unlinked_at IS NULL`, [now, adminId, reason, historyId]);
        await this.c.execute('DELETE FROM device_assignments WHERE device_id=? AND user_id=? AND pairing_request_id=?', [a.deviceId, a.userId, a.pairingRequestId]);
        await this.c.execute(`UPDATE device_credentials SET status='revoked',revoked_at=COALESCE(revoked_at,?) WHERE device_id=? AND status='active'`, [now, a.deviceId]);
        await this.c.execute(`UPDATE ai_sessions SET status='revoked',ended_at=?,error_code='DEVICE_REVOKED'
      WHERE device_id=? AND ended_at IS NULL`, [now, a.deviceId]);
        await this.c.execute(`UPDATE device_pairing_codes SET revoked_at=COALESCE(revoked_at,?) WHERE device_id=? AND consumed_at IS NULL`, [now, a.deviceId]);
        await this.c.execute(`UPDATE device_pairing_requests SET status='cancelled' WHERE device_id=? AND status='pending'`, [a.deviceId]);
        await this.c.execute(`UPDATE devices SET lifecycle_status='reset_pending',updated_at=? WHERE id=?`, [now, a.deviceId]);
        await this.c.execute(`UPDATE device_unlink_operations SET status='reset_pending',revoked_at=? WHERE id=?`, [now, operationId]);
        await this.c.execute(`INSERT INTO device_reset_jobs(unlink_operation_id,device_id,status,attempt_count,requested_at) VALUES(?,?,'pending',0,?)`, [operationId, a.deviceId, now]);
        return this.insertedId();
    }
    async latestOperation(deviceId) { return (await this.rows(`SELECT ${opColumns} FROM device_unlink_operations WHERE device_id=? ORDER BY id DESC LIMIT 1 FOR UPDATE`, [deviceId]))[0] ?? null; }
    async operation(id) { return (await this.rows(`SELECT ${opColumns} FROM device_unlink_operations WHERE id=? FOR UPDATE`, [id]))[0] ?? null; }
    async latestJob(deviceId) { return (await this.rows(`SELECT ${jobColumns} FROM device_reset_jobs WHERE device_id=? ORDER BY id DESC LIMIT 1 FOR UPDATE`, [deviceId]))[0] ?? null; }
    async job(id) { return (await this.rows(`SELECT ${jobColumns} FROM device_reset_jobs WHERE id=? FOR UPDATE`, [id]))[0] ?? null; }
    async backup(id, lock = true) {
        return (await this.rows(`SELECT ${backupColumns} FROM device_recovery_backups b
    INNER JOIN device_unlink_operations o ON o.id=b.unlink_operation_id WHERE b.id=?${lock ? ' FOR UPDATE' : ''}`, [id]))[0] ?? null;
    }
    async backups(deviceId) {
        return this.rows(`SELECT ${backupColumns} FROM device_recovery_backups b INNER JOIN device_unlink_operations o
    ON o.id=b.unlink_operation_id WHERE o.device_id=? ORDER BY b.id DESC LIMIT 100`, [deviceId]);
    }
    async backupForOperation(operationId) {
        return (await this.rows(`SELECT ${backupColumns} FROM device_recovery_backups b
    INNER JOIN device_unlink_operations o ON o.id=b.unlink_operation_id WHERE o.id=?`, [operationId]))[0] ?? null;
    }
    async setting(key) { const row = (await this.rows('SELECT setting_value AS value FROM system_settings WHERE setting_key=?', [key]))[0]; return row ? (typeof row.value === 'string' ? JSON.parse(row.value) : row.value) : null; }
    async saveSetting(key, value, actorId) {
        await this.c.execute(`INSERT INTO system_settings(setting_key,setting_value,updated_by,updated_at)
    VALUES(?,?,?,UTC_TIMESTAMP()) ON DUPLICATE KEY UPDATE setting_value=VALUES(setting_value),updated_by=VALUES(updated_by),updated_at=VALUES(updated_at)`, [key, JSON.stringify(value), actorId]);
    }
    async claim(job, challengeHash, now) {
        await this.c.execute(`UPDATE device_reset_jobs SET status='sent',attempt_count=attempt_count+1,sent_at=?,last_error=NULL WHERE id=?`, [now, job.id]);
        await this.saveSetting(`recovery.reset.${job.id}.challenge`, { hash: challengeHash, attempt: job.attempt + 1 }, null);
    }
    async acknowledge(job, success, failureCode, now) {
        await this.c.execute(`UPDATE device_reset_jobs SET status=?,acknowledged_at=?,last_error=? WHERE id=?`, [success ? 'acknowledged' : 'failed', success ? now : null, failureCode, job.id]);
        await this.c.execute(`UPDATE device_unlink_operations SET status=?,completed_at=?,failure_reason=? WHERE id=?`, [success ? 'completed' : 'failed', success ? now : null, failureCode, job.operationId]);
        if (success) {
            await this.c.execute(`UPDATE device_pairing_codes SET revoked_at=COALESCE(revoked_at,?) WHERE device_id=? AND consumed_at IS NULL`, [now, job.deviceId]);
            await this.c.execute(`UPDATE device_credentials SET status='revoked',revoked_at=COALESCE(revoked_at,?) WHERE device_id=? AND status='active'`, [now, job.deviceId]);
            await this.c.execute(`UPDATE devices SET lifecycle_status='available',updated_at=? WHERE id=? AND lifecycle_status='reset_pending'`, [now, job.deviceId]);
        }
    }
    async restore(backup, content, adminId, now) {
        await this.c.execute(`INSERT INTO device_assignments(device_id,user_id,pairing_request_id,assigned_by,assigned_at) VALUES(?,?,?,?,?)`, [backup.deviceId, backup.formerUserId, content.assignment.pairingRequestId, adminId, now]);
        await this.c.execute(`INSERT INTO device_assignment_history(device_id,user_id,pairing_request_id,assigned_at) VALUES(?,?,?,?)`, [backup.deviceId, backup.formerUserId, content.assignment.pairingRequestId, now]);
        await this.c.execute(`UPDATE devices SET display_name=?,lifecycle_status='assigned',updated_at=? WHERE id=?`, [content.displayName, now, backup.deviceId]);
        await this.c.execute(`UPDATE device_recovery_backups SET restored_at=?,restored_by=? WHERE id=?`, [now, adminId, backup.id]);
        await this.c.execute(`UPDATE device_pairing_codes SET revoked_at=COALESCE(revoked_at,?) WHERE device_id=? AND consumed_at IS NULL`, [now, backup.deviceId]);
        await this.c.execute(`UPDATE device_pairing_requests SET status='cancelled' WHERE device_id=? AND status='pending'`, [backup.deviceId]);
    }
    async markDeleted(backupId, now) { await this.c.execute('UPDATE device_recovery_backups SET deleted_at=? WHERE id=? AND deleted_at IS NULL', [now, backupId]); }
    async audit(actorId, action, entityId, metadata) {
        await this.ownership.devices.users.insertAuditLog(actorId, action, 'DEVICE_RECOVERY', entityId, metadata);
    }
}
exports.RecoveryTransaction = RecoveryTransaction;
//# sourceMappingURL=recovery.repository.js.map