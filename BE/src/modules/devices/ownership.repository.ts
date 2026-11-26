import { ConflictException, Inject, Injectable, InternalServerErrorException, NotFoundException } from '@nestjs/common';
import { Pool, PoolConnection, ResultSetHeader, RowDataPacket } from 'mysql2/promise';
import { MYSQL_POOL } from '../../database/database.constants';
import { PairingTransaction } from '../pairing/pairing.repository';
import { HeartbeatEvent } from '../monitoring/dto/heartbeat.dto';
import { recordReminderReceipt } from '../calendar/reminder-receipt';
import { canonicalMemoryContent } from './memory-update-content';
import { MemoryUpdateConfirmationBinding } from './memory-update-confirmation';

const ownedFrom=`FROM device_assignments a
  INNER JOIN devices d ON d.id=a.device_id
  INNER JOIN device_pairing_requests p ON p.id=a.pairing_request_id
    AND p.device_id=a.device_id AND p.user_id=a.user_id`;
// Ownership is current, approved, in a usable lifecycle; connection_status is intentionally absent.
const valid=`p.status='approved' AND d.lifecycle_status='assigned'
  AND NOT EXISTS (SELECT 1 FROM device_unlink_operations x WHERE x.device_id=d.id
    AND (x.status<>'completed' OR x.revoked_at IS NULL OR x.completed_at IS NULL))
  AND NOT EXISTS (SELECT 1 FROM device_reset_jobs j WHERE j.device_id=d.id
    AND j.id=(SELECT MAX(j2.id) FROM device_reset_jobs j2 WHERE j2.device_id=d.id)
    AND (j.status<>'acknowledged' OR j.acknowledged_at IS NULL))`;
const publicColumns=`CAST(d.id AS CHAR) AS id,d.device_uid AS deviceUid,
  d.display_name AS displayName,d.connection_status AS connectionStatus`;

export interface OwnedDevice {id:string;deviceUid:string;displayName:string|null;connectionStatus:string}

@Injectable()
export class OwnershipRepository {
  constructor(@Inject(MYSQL_POOL) private readonly pool:Pool) {}
  async getUserDevices(userId:string):Promise<OwnedDevice[]> {
    const [rows]=await this.pool.execute<(OwnedDevice & RowDataPacket)[]>(
      `SELECT ${publicColumns} ${ownedFrom} WHERE a.user_id=? AND ${valid} ORDER BY d.id ASC`,[userId]);
    return rows.map(row=>({id:row.id,deviceUid:row.deviceUid,displayName:row.displayName,connectionStatus:row.connectionStatus}));
  }
  async canAccessDashboard(userId:string):Promise<boolean> {
    const [rows]=await this.pool.execute<RowDataPacket[]>(
      `SELECT d.id ${ownedFrom} WHERE a.user_id=? AND ${valid} LIMIT 1`,[userId]);
    return rows.length>0;
  }
  async withTransaction<T>(work:(tx:OwnershipTransaction)=>Promise<T>):Promise<T> {
    const connection=await this.pool.getConnection();
    try {
      await connection.query('SET TRANSACTION ISOLATION LEVEL READ COMMITTED');
      await connection.beginTransaction();
      try {
        const result=await work(new OwnershipTransaction(this.pool,connection));
        await connection.commit();return result;
      } catch(error) {
        try {await connection.rollback();}
        catch(rollbackError){throw new AggregateError([error,rollbackError],'Ownership rollback failed');}
        throw error;
      }
    } finally {connection.release();}
  }
}

const memorySchemaCache = new WeakMap<object, Promise<'v15' | 'consent'>>();

function memoryCategoryForKey(key: string): string {
  if (key.startsWith('profile.')) return 'personal_information';
  if (key.startsWith('preference.')) return 'preference';
  if (key.startsWith('habit.')) return 'habit';
  return 'personal_information';
}

export class OwnershipTransaction {
  private async memorySchema(): Promise<'v15' | 'consent'> {
    if (!this.pool || typeof (this.pool as Pool).execute !== 'function') {
      return 'consent';
    }
    let cached = memorySchemaCache.get(this.pool);
    if (!cached) {
      cached = this.pool
        .execute<RowDataPacket[]>(
          `SELECT COLUMN_NAME FROM information_schema.COLUMNS
           WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'personal_memories'
             AND COLUMN_NAME IN ('memory_key', 'memory_type')`
        )
        .then(([rows]) => (rows.some((r) => r.COLUMN_NAME === 'memory_type') ? 'consent' : 'v15'))
        .catch(() => 'consent');
      memorySchemaCache.set(this.pool, cached);
    }
    return cached;
  }

  async updateSelectiveMemory(binding: MemoryUpdateConfirmationBinding) {
    const { ownerId, memoryId, expectedType, expectedContent, newType, newContent } = binding;
    if (binding.operation !== 'memory.update' || !newType || newContent === undefined) {
      throw new ConflictException('MEMORY_UPDATE_INVALID_BINDING');
    }
    if ((await this.memorySchema()) === 'v15') {
      const [currentRows] = await this.connection.execute<RowDataPacket[]>(
        `SELECT memory_key AS memory_type, memory_value AS content FROM personal_memories
         WHERE id = ? AND user_id = ? LIMIT 1 FOR UPDATE`, [memoryId, ownerId]);
      const current = currentRows[0];
      if (!current) throw new NotFoundException('MEMORY_NOT_FOUND');
      if (current.memory_type !== expectedType || current.content !== expectedContent) {
        throw new ConflictException('MEMORY_UPDATE_STALE');
      }
      if (newType === expectedType && newContent === expectedContent) {
        throw new ConflictException('MEMORY_UPDATE_NO_CHANGE');
      }
      const [duplicates] = await this.connection.execute<RowDataPacket[]>(
        `SELECT memory_value AS content FROM personal_memories
         WHERE user_id = ? AND memory_key = ? AND id <> ? LIMIT 1 FOR UPDATE`,
        [ownerId, newType, memoryId]);
      if (duplicates[0]) {
        throw new ConflictException(!newType.includes('.item.') ||
          canonicalMemoryContent(duplicates[0].content) === canonicalMemoryContent(newContent)
          ? 'MEMORY_UPDATE_DUPLICATE' : 'MEMORY_UPDATE_HASH_COLLISION');
      }
      let updated: ResultSetHeader;
      try {
        [updated] = await this.connection.execute<ResultSetHeader>(
          `UPDATE personal_memories SET memory_key = ?, memory_value = ?, category = ?, updated_at = UTC_TIMESTAMP()
           WHERE id = ? AND user_id = ?`, [newType, newContent, memoryCategoryForKey(newType), memoryId, ownerId]);
      } catch (error) {
        if ((error as { code?: string }).code === 'ER_DUP_ENTRY') {
          throw new ConflictException('MEMORY_UPDATE_DUPLICATE');
        }
        throw error;
      }
      if (updated.affectedRows !== 1) throw new ConflictException('MEMORY_UPDATE_STALE');
      const [savedRows] = await this.connection.execute<RowDataPacket[]>(
        `SELECT CAST(id AS CHAR) AS id, memory_key AS memory_type, memory_value AS content FROM personal_memories
         WHERE id = ? AND user_id = ? LIMIT 1`, [memoryId, ownerId]);
      const saved = savedRows[0];
      if (!saved || String(saved.id) !== memoryId || saved.memory_type !== newType || saved.content !== newContent) {
        throw new InternalServerErrorException('MEMORY_UPDATE_READBACK_FAILED');
      }
      return { updated: true as const, memory_id: memoryId, memory_type: newType, content: newContent };
    }
    const live = `deleted_at IS NULL AND consent_revoked_at IS NULL
      AND consented_at IS NOT NULL AND (expires_at IS NULL OR expires_at > UTC_TIMESTAMP())`;
    const [currentRows] = await this.connection.execute<RowDataPacket[]>(
      `SELECT memory_type, content FROM personal_memories
       WHERE id = ? AND user_id = ? AND ${live} LIMIT 1 FOR UPDATE`, [memoryId, ownerId]);
    const current = currentRows[0];
    if (!current) throw new NotFoundException('MEMORY_NOT_FOUND');
    if (current.memory_type !== expectedType || current.content !== expectedContent) {
      throw new ConflictException('MEMORY_UPDATE_STALE');
    }
    if (newType === expectedType && newContent === expectedContent) {
      throw new ConflictException('MEMORY_UPDATE_NO_CHANGE');
    }

    const [duplicates] = await this.connection.execute<RowDataPacket[]>(
      `SELECT content FROM personal_memories
       WHERE user_id = ? AND memory_type = ? AND id <> ? AND ${live} LIMIT 1 FOR UPDATE`,
      [ownerId, newType, memoryId]);
    if (duplicates[0]) {
      throw new ConflictException(!newType.includes('.item.') ||
        canonicalMemoryContent(duplicates[0].content) === canonicalMemoryContent(newContent)
        ? 'MEMORY_UPDATE_DUPLICATE' : 'MEMORY_UPDATE_HASH_COLLISION');
    }

    let updated: ResultSetHeader;
    try {
      [updated] = await this.connection.execute<ResultSetHeader>(
        `UPDATE personal_memories SET memory_type = ?, content = ?, updated_at = UTC_TIMESTAMP()
         WHERE id = ? AND user_id = ? AND ${live}`, [newType, newContent, memoryId, ownerId]);
    } catch (error) {
      if ((error as { code?: string }).code === 'ER_DUP_ENTRY') {
        throw new ConflictException('MEMORY_UPDATE_DUPLICATE');
      }
      throw error;
    }
    if (updated.affectedRows !== 1) throw new ConflictException('MEMORY_UPDATE_STALE');

    const [savedRows] = await this.connection.execute<RowDataPacket[]>(
      `SELECT CAST(id AS CHAR) AS id, memory_type, content FROM personal_memories
       WHERE id = ? AND user_id = ? AND ${live} LIMIT 1`, [memoryId, ownerId]);
    const saved = savedRows[0];
    if (!saved || String(saved.id) !== memoryId || saved.memory_type !== newType || saved.content !== newContent) {
      throw new InternalServerErrorException('MEMORY_UPDATE_READBACK_FAILED');
    }
    return { updated: true as const, memory_id: memoryId, memory_type: newType, content: newContent };
  }

  async deleteSelectiveMemory(binding: MemoryUpdateConfirmationBinding) {
    const { ownerId, memoryId, expectedType, expectedContent } = binding;
    if ((await this.memorySchema()) === 'v15') {
      const [rows] = await this.connection.execute<RowDataPacket[]>(
        `SELECT memory_key AS memory_type, memory_value AS content FROM personal_memories
         WHERE id=? AND user_id=? LIMIT 1 FOR UPDATE`,
        [memoryId, ownerId]);
      const current = rows[0];
      if (!current) throw new NotFoundException('MEMORY_NOT_FOUND');
      if (current.memory_type !== expectedType || current.content !== expectedContent) {
        throw new ConflictException('MEMORY_DELETE_STALE');
      }
      const [result] = await this.connection.execute<ResultSetHeader>(
        `DELETE FROM personal_memories WHERE id=? AND user_id=?`, [memoryId, ownerId]);
      if (result.affectedRows !== 1) throw new ConflictException('MEMORY_DELETE_STALE');
      const [remaining] = await this.connection.execute<RowDataPacket[]>(
        `SELECT id FROM personal_memories WHERE id=? AND user_id=? LIMIT 1`, [memoryId, ownerId]);
      if (remaining[0]) throw new InternalServerErrorException('MEMORY_DELETE_READBACK_FAILED');
      return { deleted: true as const, memory_id: memoryId };
    }
    const live = `deleted_at IS NULL AND consent_revoked_at IS NULL
      AND consented_at IS NOT NULL AND (expires_at IS NULL OR expires_at > UTC_TIMESTAMP())`;
    const [rows] = await this.connection.execute<RowDataPacket[]>(
      `SELECT memory_type, content FROM personal_memories WHERE id=? AND user_id=? AND ${live} LIMIT 1 FOR UPDATE`,
      [memoryId, ownerId]);
    const current = rows[0];
    if (!current) throw new NotFoundException('MEMORY_NOT_FOUND');
    if (current.memory_type !== expectedType || current.content !== expectedContent) {
      throw new ConflictException('MEMORY_DELETE_STALE');
    }
    const [result] = await this.connection.execute<ResultSetHeader>(
      `UPDATE personal_memories SET deleted_at=UTC_TIMESTAMP(), updated_at=UTC_TIMESTAMP()
       WHERE id=? AND user_id=? AND ${live}`, [memoryId, ownerId]);
    if (result.affectedRows !== 1) throw new ConflictException('MEMORY_DELETE_STALE');
    const [remaining] = await this.connection.execute<RowDataPacket[]>(
      `SELECT id FROM personal_memories WHERE id=? AND user_id=? AND deleted_at IS NULL LIMIT 1`, [memoryId, ownerId]);
    if (remaining[0]) throw new InternalServerErrorException('MEMORY_DELETE_READBACK_FAILED');
    return { deleted: true as const, memory_id: memoryId };
  }

  confirmReminderReceipt(userId: string, deviceId: string, reminderId: string, deliveryId: string) {
    return recordReminderReceipt(this.connection, userId, reminderId, deliveryId, deviceId);
  }
  async voicePersonalMemory(userId: string, values: Array<[string, string]>) {
    if ((await this.memorySchema()) === 'v15') {
      for (const [field, value] of values) {
        const type = field === 'name' || field === 'residence' ? `profile.${field}` : field;
        const category = memoryCategoryForKey(type);
        const [existing] = await this.connection.execute<RowDataPacket[]>(
          `SELECT id FROM personal_memories WHERE user_id = ? AND memory_key = ?
           ORDER BY updated_at DESC, id DESC LIMIT 1 FOR UPDATE`, [userId, type]);
        if (existing[0]) {
          await this.connection.execute(
            `UPDATE personal_memories SET memory_value = ?, category = ?, updated_at = UTC_TIMESTAMP()
             WHERE id = ? AND user_id = ?`, [value, category, existing[0].id, userId]);
        } else {
          await this.connection.execute(
            `INSERT INTO personal_memories (user_id, memory_key, memory_value, category, confidence, created_at, updated_at)
             VALUES (?, ?, ?, ?, 1, UTC_TIMESTAMP(), UTC_TIMESTAMP())`, [userId, type, value, category]);
        }
      }
      const [rows] = await this.connection.execute<RowDataPacket[]>(
        `SELECT memory_key AS memory_type, memory_value AS content FROM personal_memories
         WHERE user_id = ? AND (memory_key IN ('profile.name', 'profile.residence') OR memory_key LIKE 'preference.item.%' OR memory_key LIKE 'habit.item.%')
         ORDER BY updated_at DESC, id DESC`, [userId]);
      return {
        saved: values.length > 0,
        name: rows.find(row => row.memory_type === 'profile.name')?.content ?? null,
        residence: rows.find(row => row.memory_type === 'profile.residence')?.content ?? null,
        items: rows.map(row => ({ key: row.memory_type, value: row.content })),
      };
    }
    // Device authorization holds the owner row lock through this transaction.
    const source = 'PA-04:robot-voice';
    for (const [field, value] of values) {
      const type = field === 'name' || field === 'residence' ? `profile.${field}` : field;
      const [existing] = await this.connection.execute<RowDataPacket[]>(
        `SELECT id FROM personal_memories WHERE user_id = ? AND memory_type = ?
         AND deleted_at IS NULL AND consent_revoked_at IS NULL
         AND (expires_at IS NULL OR expires_at > UTC_TIMESTAMP())
         ORDER BY updated_at DESC, id DESC LIMIT 1 FOR UPDATE`, [userId, type]);
      if (existing[0]) {
        await this.connection.execute(
          `UPDATE personal_memories SET content = ?, consented_at = UTC_TIMESTAMP(), updated_at = UTC_TIMESTAMP()
           WHERE id = ? AND user_id = ?`, [value, existing[0].id, userId]);
      } else {
        await this.connection.execute(
          `INSERT INTO personal_memories (user_id, memory_type, content, source, consented_at, created_at, updated_at)
           VALUES (?, ?, ?, ?, UTC_TIMESTAMP(), UTC_TIMESTAMP(), UTC_TIMESTAMP())`, [userId, type, value, source]);
      }
    }
    const [rows] = await this.connection.execute<RowDataPacket[]>(
      `SELECT memory_type, content FROM personal_memories
       WHERE user_id = ? AND (memory_type IN ('profile.name', 'profile.residence') OR memory_type LIKE 'preference.item.%' OR memory_type LIKE 'habit.item.%')
         AND deleted_at IS NULL AND consent_revoked_at IS NULL
         AND (expires_at IS NULL OR expires_at > UTC_TIMESTAMP())
       ORDER BY updated_at DESC, id DESC`, [userId]);
    return {
      saved: values.length > 0,
      name: rows.find(row => row.memory_type === 'profile.name')?.content ?? null,
      residence: rows.find(row => row.memory_type === 'profile.residence')?.content ?? null,
      items: rows.map(row => ({ key: row.memory_type, value: row.content })),
    };
  }
  readonly devices:PairingTransaction;
  constructor(private readonly pool:Pool,private readonly connection:PoolConnection) {
    // Reuse Prompt 2's parent-device, assignment and user locks on this connection.
    this.devices=new PairingTransaction(pool,connection);
  }
  async findDeviceIdByUid(uid:string):Promise<string|null> {
    const [rows]=await this.connection.execute<RowDataPacket[]>(
      'SELECT CAST(id AS CHAR) AS id FROM devices WHERE device_uid=? LIMIT 1',[uid]);
    return rows[0]?.id ?? null;
  }
  async verifyDeviceOwnership(userId:string,deviceId:string):Promise<OwnedDevice|null> {
    const [rows]=await this.connection.execute<(OwnedDevice & RowDataPacket)[]>(
      `SELECT ${publicColumns} ${ownedFrom} WHERE a.user_id=? AND d.id=? AND ${valid} LIMIT 1`,[userId,deviceId]);
    const row=rows[0];
    return row ? {id:row.id,deviceUid:row.deviceUid,displayName:row.displayName,connectionStatus:row.connectionStatus} : null;
  }
  async renameUserDevice(deviceId:string,userId:string,name:string):Promise<void> {
    // A second owner predicate protects against alternate writers; the device row is locked.
    await this.connection.execute(`UPDATE devices d INNER JOIN device_assignments a ON a.device_id=d.id
      SET d.display_name=?,d.updated_at=UTC_TIMESTAMP() WHERE d.id=? AND a.user_id=?`,[name,deviceId,userId]);
  }
  async activeHistoryId(userId:string,deviceId:string):Promise<string|null> {
    const [rows]=await this.connection.execute<RowDataPacket[]>(`SELECT CAST(h.id AS CHAR) AS id
      FROM device_assignment_history h JOIN device_assignments a ON a.device_id=h.device_id
      AND a.user_id=h.user_id AND a.pairing_request_id=h.pairing_request_id AND a.assigned_at=h.assigned_at
      WHERE h.device_id=? AND h.user_id=? AND h.unlinked_at IS NULL ORDER BY h.id DESC FOR UPDATE`,[deviceId,userId]);
    return rows.length===1 ? rows[0].id : null;
  }
  async validateDeviceCredential(deviceId:string,hash:string):Promise<boolean> {
    const [rows]=await this.connection.execute<RowDataPacket[]>(`SELECT id FROM device_credentials
      WHERE credential_hash=? AND device_id=? AND status='active' AND revoked_at IS NULL
      AND (expires_at IS NULL OR expires_at>UTC_TIMESTAMP()) LIMIT 1 FOR UPDATE`,[hash,deviceId]);
    return rows.length>0;
  }
  async now():Promise<Date>{
    const [rows]=await this.connection.query<RowDataPacket[]>('SELECT UTC_TIMESTAMP() AS now');
    return rows[0].now as Date;
  }
  async presence(deviceId:string):Promise<Date|null>{
    const [rows]=await this.connection.execute<RowDataPacket[]>(
      'SELECT last_seen_at AS lastSeenAt FROM devices WHERE id=? FOR UPDATE',[deviceId]);
    return (rows[0]?.lastSeenAt as Date|null|undefined)??null;
  }
  async recordHeartbeat(deviceId:string,observedAt:Date,telemetry:HeartbeatEvent['telemetry']):Promise<void>{
    const [updated]=await this.connection.execute<ResultSetHeader>(
      `UPDATE devices SET connection_status='online',last_seen_at=?,updated_at=UTC_TIMESTAMP()
       WHERE id=? AND (last_seen_at IS NULL OR last_seen_at<?)`,[observedAt,deviceId,observedAt]);
    if(updated.affectedRows!==1)throw new ConflictException('HEARTBEAT_CONFLICT');
    if(!telemetry)return;
    await this.connection.execute(`INSERT INTO device_telemetry
      (device_id,event_type,wifi_rssi,free_heap_bytes,battery_percent,payload,recorded_at)
      VALUES (?,'heartbeat',?,?,?,?,?)`,[deviceId,telemetry.wifiRssi,telemetry.freeHeapBytes,
        telemetry.batteryPercent,telemetry.payload?JSON.stringify(telemetry.payload):null,observedAt]);
  }
}
