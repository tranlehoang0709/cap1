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
  async readVoicePersonalMemory(userId: string, expectedValues: Array<[string, string]> = []) {
    const [rows] = await this.pool.execute<RowDataPacket[]>(
      `SELECT CAST(id AS CHAR) AS id, user_id, memory_type, content, updated_at, habit_period, habit_time, habit_frequency, habit_recurrence, consented_at FROM personal_memories
       WHERE user_id = ? AND (memory_type IN ('profile.name', 'profile.residence', 'profile.education') OR memory_type LIKE 'preference.item.%' OR memory_type LIKE 'habit.item.%')
         AND deleted_at IS NULL AND consent_revoked_at IS NULL AND consented_at IS NOT NULL
         AND (expires_at IS NULL OR expires_at > UTC_TIMESTAMP())
       ORDER BY updated_at DESC, id DESC`, [userId]);
    if (rows.some(row => !row.id || !Number.isFinite(new Date(row.updated_at).getTime()))) {
      throw new InternalServerErrorException('VOICE_MEMORY_SNAPSHOT_FAILED');
    }
    const items = rows.map(row => ({ key: String(row.memory_type), value: String(row.content),
      id: String(row.id), updated_at: new Date(row.updated_at).toISOString() }));
    const habitMetadata = Object.fromEntries(rows
      .filter(row => String(row.memory_type).startsWith('habit.item.'))
      .map(row => [String(row.memory_type), {
        period: row.habit_period == null ? null : String(row.habit_period),
        time: row.habit_time == null ? null : String(row.habit_time),
        frequency: row.habit_frequency == null ? null : String(row.habit_frequency),
        recurrence: row.habit_recurrence == null ? null :
          typeof row.habit_recurrence === 'string' ? row.habit_recurrence :
          JSON.stringify(row.habit_recurrence) ?? null,
      }]));
    const verified = expectedValues.every(([field, value]) => {
      const type = field === 'name' || field === 'residence' || field === 'education' ? `profile.${field}` : field;
      return rows.some(row => String(row.user_id) === userId && row.memory_type === type &&
        row.content === value && row.consented_at !== null && row.consented_at !== undefined);
    });
    if (expectedValues.length && !verified) {
      throw new InternalServerErrorException('VOICE_MEMORY_READBACK_FAILED');
    }
    return {
      saved: expectedValues.length > 0 && verified,
      name: rows.find(row => row.memory_type === 'profile.name')?.content ?? null,
      residence: rows.find(row => row.memory_type === 'profile.residence')?.content ?? null,
      items,
      habitMetadata,
    };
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

export class OwnershipTransaction {
  async updateSelectiveMemory(binding: MemoryUpdateConfirmationBinding) {
    const { ownerId, memoryId, expectedType, expectedContent, newType, newContent } = binding;
    if (binding.operation !== 'memory.update' || !newType || newContent === undefined) {
      throw new ConflictException('MEMORY_UPDATE_INVALID_BINDING');
    }
    const live = `deleted_at IS NULL AND consent_revoked_at IS NULL
      AND consented_at IS NOT NULL AND (expires_at IS NULL OR expires_at > UTC_TIMESTAMP())`;
    const [currentRows] = await this.connection.execute<RowDataPacket[]>(
      `SELECT memory_type, content, updated_at FROM personal_memories
       WHERE id = ? AND user_id = ? AND ${live} LIMIT 1 FOR UPDATE`, [memoryId, ownerId]);
    const current = currentRows[0];
    if (!current) throw new NotFoundException('MEMORY_NOT_FOUND');
    if (current.memory_type !== expectedType || current.content !== expectedContent) {
      throw new ConflictException('MEMORY_UPDATE_STALE');
    }
    if (binding.expectedUpdatedAt && new Date(current.updated_at).toISOString() !== binding.expectedUpdatedAt) {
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
    const habit = expectedType.startsWith('habit.item.');
    const clocks = [...newContent.matchAll(/\b((?:[01]\d|2[0-3]):[0-5]\d)\b/g)];
    const habitTime = clocks.length === 1 ? clocks[0][1] : null;
    try {
      [updated] = await this.connection.execute<ResultSetHeader>(
        `UPDATE personal_memories SET memory_type = ?, content = ?, updated_at = UTC_TIMESTAMP()${habit ? ', habit_time = ?, habit_period = NULL' : ''}
         WHERE id = ? AND user_id = ? AND ${live}`, [newType, newContent, ...(habit ? [habitTime] : []), memoryId, ownerId]);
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
    const live = `deleted_at IS NULL AND consent_revoked_at IS NULL
      AND consented_at IS NOT NULL AND (expires_at IS NULL OR expires_at > UTC_TIMESTAMP())`;
    const [rows] = await this.connection.execute<RowDataPacket[]>(
      `SELECT memory_type, content, updated_at FROM personal_memories WHERE id=? AND user_id=? AND ${live} LIMIT 1 FOR UPDATE`,
      [memoryId, ownerId]);
    const current = rows[0];
    if (!current) throw new NotFoundException('MEMORY_NOT_FOUND');
    if (current.memory_type !== expectedType || current.content !== expectedContent) {
      throw new ConflictException('MEMORY_DELETE_STALE');
    }
    if (binding.expectedUpdatedAt && new Date(current.updated_at).toISOString() !== binding.expectedUpdatedAt) {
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
  async voicePersonalMemory(userId: string, values: Array<[string, string]>, habitMetadata?: Record<string, Record<string, string | null>>): Promise<{insertedCount:number;updatedCount:number}> {
    // Device authorization holds the owner row lock through this transaction.
    const source = 'PA-04:robot-voice';
    let insertedCount = 0;
    let updatedCount = 0;
    for (const [field, value] of values) {
      const type = field === 'name' || field === 'residence' || field === 'education' ? `profile.${field}` : field;
      const [existing] = await this.connection.execute<RowDataPacket[]>(
        `SELECT id FROM personal_memories WHERE user_id = ? AND memory_type = ?
         AND deleted_at IS NULL AND consent_revoked_at IS NULL
         AND (expires_at IS NULL OR expires_at > UTC_TIMESTAMP())
         ORDER BY updated_at DESC, id DESC LIMIT 1 FOR UPDATE`, [userId, type]);
      if (existing[0]) {
        await this.connection.execute(
          `UPDATE personal_memories SET content = ?, habit_period=?, habit_time=?, habit_frequency=?, habit_recurrence=?, consented_at = UTC_TIMESTAMP(), updated_at = UTC_TIMESTAMP()
           WHERE id = ? AND user_id = ?`, [value,
            ...(type.startsWith('habit.item.') ? [habitMetadata?.[type]?.period ?? null, habitMetadata?.[type]?.time ?? null, habitMetadata?.[type]?.frequency ?? null, habitMetadata?.[type]?.recurrence ?? null] : [null, null, null, null]),
            existing[0].id, userId]);
        updatedCount += 1;
      } else {
        await this.connection.execute(
          `INSERT INTO personal_memories (user_id, memory_type, content, source, habit_period, habit_time, habit_frequency, habit_recurrence, consented_at, created_at, updated_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, UTC_TIMESTAMP(), UTC_TIMESTAMP(), UTC_TIMESTAMP())`, [userId, type, value, source, ...(type.startsWith('habit.item.') ? [habitMetadata?.[type]?.period ?? null, habitMetadata?.[type]?.time ?? null, habitMetadata?.[type]?.frequency ?? null, habitMetadata?.[type]?.recurrence ?? null] : [null, null, null, null])]);
        insertedCount += 1;
      }
    }
    return {insertedCount, updatedCount};
  }
  readonly devices:PairingTransaction;
  constructor(pool:Pool,private readonly connection:PoolConnection) {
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
