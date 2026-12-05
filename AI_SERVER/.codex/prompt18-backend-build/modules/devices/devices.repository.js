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
var DevicesRepository_1;
Object.defineProperty(exports, "__esModule", { value: true });
exports.DevicesRepository = void 0;
const common_1 = require("@nestjs/common");
const promise_1 = require("mysql2/promise");
const database_constants_1 = require("../../database/database.constants");
const pairing_repository_1 = require("../pairing/pairing.repository");
const ownership_repository_1 = require("./ownership.repository");
const common_2 = require("@nestjs/common");
let DevicesRepository = DevicesRepository_1 = class DevicesRepository {
    pool;
    connection;
    constructor(pool, connection) {
        this.pool = pool;
        this.connection = connection;
    }
    get db() { return this.connection ?? this.pool; }
    async transaction(work) {
        if (this.connection)
            return work(this);
        const connection = await this.pool.getConnection();
        try {
            await connection.query('SET TRANSACTION ISOLATION LEVEL READ COMMITTED');
            await connection.beginTransaction();
            const result = await work(new DevicesRepository_1(this.pool, connection));
            await connection.commit();
            return result;
        }
        catch (error) {
            await connection.rollback();
            throw error;
        }
        finally {
            connection.release();
        }
    }
    async createDevice(uid, name, model) {
        await this.db.execute(`INSERT INTO devices (device_uid, display_name, hardware_model, lifecycle_status, connection_status, created_at, updated_at)
       VALUES (?, ?, ?, 'available', 'offline', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)`, [uid, name, model]);
        const [ids] = await this.db.execute('SELECT CAST(LAST_INSERT_ID() AS CHAR) AS id');
        const device = await this.findById(ids[0].id);
        if (!device)
            throw new Error('Device was not created');
        return device;
    }
    async findById(id, forUpdate = false) {
        const [rows] = await this.db.execute(`${deviceSelect} WHERE d.id = ? LIMIT 1${forUpdate ? ' FOR UPDATE' : ''}`, [id]);
        return rows[0] ? toDevice(rows[0]) : null;
    }
    async findOwnedByUser(id, userId, forUpdate = false) {
        const [rows] = await this.db.execute(`${deviceSelect} INNER JOIN device_assignments da ON da.device_id = d.id WHERE d.id = ? AND da.user_id = ? LIMIT 1${forUpdate ? ' FOR UPDATE' : ''}`, [id, userId]);
        return rows[0] ? toDevice(rows[0]) : null;
    }
    async findActiveOwner(deviceId) {
        const [rows] = await this.db.execute('SELECT CAST(user_id AS CHAR) AS userId FROM device_assignments WHERE device_id = ? LIMIT 1', [deviceId]);
        return rows[0]?.userId ? String(rows[0].userId) : null;
    }
    async listDevices(userId, page, limit) {
        const join = userId ? 'INNER JOIN device_assignments da ON da.device_id = d.id' : '';
        const where = userId ? 'WHERE da.user_id = ?' : '';
        const values = userId ? [userId] : [];
        const [count] = await this.db.execute(`SELECT COUNT(*) total FROM devices d ${join} ${where}`, values);
        const [rows] = await this.db.execute(`${deviceSelect} ${join} ${where} ORDER BY d.created_at DESC LIMIT ? OFFSET ?`, [...values, limit, (page - 1) * limit]);
        return { items: rows.map(toDevice), total: Number(count[0]?.total ?? 0) };
    }
    async updateName(id, name) {
        await this.db.execute('UPDATE devices SET display_name = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?', [name, id]);
        const device = await this.findById(id);
        if (!device)
            throw new Error('Device missing after update');
        return device;
    }
    async createPairingCode(deviceId, hash, expiresAt) {
        await this.db.execute('UPDATE device_pairing_codes SET revoked_at = UTC_TIMESTAMP() WHERE device_id = ? AND consumed_at IS NULL AND revoked_at IS NULL', [deviceId]);
        await this.db.execute('INSERT INTO device_pairing_codes (device_id, code_hash, expires_at, created_at) VALUES (?, ?, ?, UTC_TIMESTAMP())', [deviceId, hash, expiresAt]);
    }
    async findRequestById(id, forUpdate = false) {
        const [rows] = await this.db.execute(`SELECT id, device_id, user_id, status, reviewed_by, reviewed_at, review_note, created_at
       FROM device_pairing_requests WHERE id = ? LIMIT 1${forUpdate ? ' FOR UPDATE' : ''}`, [id]);
        return rows[0] ? toRequest(rows[0]) : null;
    }
    async listRequests(userId, page, limit) {
        const where = userId ? 'WHERE user_id = ?' : '';
        const values = userId ? [userId] : [];
        const [count] = await this.db.execute(`SELECT COUNT(*) total FROM device_pairing_requests ${where}`, values);
        const [rows] = await this.db.execute(`SELECT id, device_id, user_id, status, reviewed_by, reviewed_at, review_note, created_at
       FROM device_pairing_requests ${where} ORDER BY created_at DESC LIMIT ? OFFSET ?`, [...values, limit, (page - 1) * limit]);
        return { items: rows.map(toRequest), total: Number(count[0]?.total ?? 0) };
    }
    transactionConnection() {
        if (!this.connection)
            throw new Error('Device lifecycle check requires a transaction');
        return this.connection;
    }
    async assertPairingReady(deviceId) {
        const tx = new pairing_repository_1.PairingTransaction(this.pool, this.transactionConnection());
        const [clock] = await this.db.execute('SELECT UTC_TIMESTAMP() AS now');
        if (await tx.getActiveAssignment(deviceId) || await tx.hasAnyPending(deviceId)
            || !await tx.resetAllowsPairing(deviceId, clock[0].now)) {
            throw new common_2.ConflictException('Device has an owner, pending request or unconfirmed reset');
        }
    }
    async assertCredentialReady(deviceId) {
        const tx = new ownership_repository_1.OwnershipTransaction(this.pool, this.transactionConnection());
        const assignment = await tx.devices.getActiveAssignment(deviceId);
        if (!assignment || !await tx.verifyDeviceOwnership(assignment.userId, deviceId)) {
            throw new common_2.ForbiddenException('Device requires an approved assignment and confirmed reset');
        }
        const owner = await tx.devices.users.findByIdForUpdate(assignment.userId);
        const roles = owner ? await tx.devices.users.findUserRoles(assignment.userId) : [];
        if (!owner || owner.status !== 'active' || owner.email_verified_at === null || roles.length !== 1 || roles[0].code !== 'USER') {
            throw new common_2.ForbiddenException('Device owner is not eligible');
        }
    }
    async issueCredential(deviceId, hash) {
        await this.db.execute(`UPDATE device_credentials SET status = 'revoked', revoked_at = CURRENT_TIMESTAMP WHERE device_id = ? AND status = 'active'`, [deviceId]);
        await this.db.execute('INSERT INTO device_credentials (device_id, credential_hash, status, created_at) VALUES (?, ?, \'active\', CURRENT_TIMESTAMP)', [deviceId, hash]);
    }
    async findCredential(hash) {
        const [rows] = await this.db.execute(`SELECT dc.device_id, d.device_uid FROM device_credentials dc INNER JOIN devices d ON d.id = dc.device_id
       WHERE dc.credential_hash = ? AND dc.status = 'active' AND dc.revoked_at IS NULL AND (dc.expires_at IS NULL OR dc.expires_at > CURRENT_TIMESTAMP) LIMIT 1`, [hash]);
        return rows[0] ? { device_id: String(rows[0].device_id), device_uid: rows[0].device_uid } : null;
    }
    async recordHeartbeat(deviceId, battery, rssi, heap) {
        await this.db.execute(`INSERT INTO device_telemetry (device_id, event_type, wifi_rssi, free_heap_bytes, battery_percent, recorded_at)
       VALUES (?, 'heartbeat', ?, ?, ?, UTC_TIMESTAMP())`, [deviceId, rssi, heap, battery]);
        await this.db.execute(`UPDATE devices SET connection_status = 'online', last_seen_at = UTC_TIMESTAMP(), updated_at = UTC_TIMESTAMP() WHERE id = ?`, [deviceId]);
        const device = await this.findById(deviceId);
        if (!device)
            throw new Error('Device missing after heartbeat');
        return device;
    }
    async audit(actorId, action, entityId, metadata) {
        await this.db.execute(`INSERT INTO audit_logs (actor_user_id, action, entity_type, entity_id, metadata, occurred_at) VALUES (?, ?, 'DEVICE', ?, ?, CURRENT_TIMESTAMP)`, [actorId, action, entityId, JSON.stringify(metadata)]);
    }
};
exports.DevicesRepository = DevicesRepository;
exports.DevicesRepository = DevicesRepository = DevicesRepository_1 = __decorate([
    (0, common_1.Injectable)(),
    __param(0, (0, common_1.Inject)(database_constants_1.MYSQL_POOL)),
    __param(1, (0, common_1.Optional)()),
    __metadata("design:paramtypes", [Object, promise_1.PoolConnection])
], DevicesRepository);
const deviceSelect = `SELECT d.id, d.device_uid, d.display_name, d.hardware_model, d.lifecycle_status, d.connection_status, d.last_seen_at, d.created_at, d.updated_at,
  (SELECT dt.battery_percent FROM device_telemetry dt WHERE dt.device_id = d.id AND dt.battery_percent IS NOT NULL ORDER BY dt.recorded_at DESC LIMIT 1) battery_percent,
  (SELECT dt.wifi_rssi FROM device_telemetry dt WHERE dt.device_id = d.id AND dt.wifi_rssi IS NOT NULL ORDER BY dt.recorded_at DESC LIMIT 1) wifi_rssi FROM devices d`;
const toDevice = (r) => ({ ...r, id: String(r.id), battery_percent: r.battery_percent === null ? null : Number(r.battery_percent), wifi_rssi: r.wifi_rssi === null ? null : Number(r.wifi_rssi) });
const toRequest = (r) => ({ ...r, id: String(r.id), device_id: String(r.device_id), user_id: String(r.user_id), reviewed_by: r.reviewed_by === null ? null : String(r.reviewed_by) });
//# sourceMappingURL=devices.repository.js.map