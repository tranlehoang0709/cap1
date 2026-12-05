import { ConflictException, NotFoundException } from '@nestjs/common';
import { PoolConnection, ResultSetHeader, RowDataPacket } from 'mysql2/promise';
import { reminderBindingSql } from './reminder-storage';

const deadlineReceiptSql = `r.event_id IS NULL AND r.task_id IS NOT NULL
  AND r.advance_minutes > 0 AND r.message LIKE CONCAT('[PA-22:',r.advance_minutes,':%')`;

export async function deadlineReceiptTargets(connection: Pick<PoolConnection, 'execute'>, userId: string, deviceId: string) {
  const [rows] = await connection.execute<RowDataPacket[]>(`
    SELECT CAST(r.id AS CHAR) AS reminder_id, CAST(d.id AS CHAR) AS delivery_id,
      r.message AS title, r.advance_minutes AS minutes
    FROM personal_reminders r JOIN reminder_deliveries d ON d.reminder_id=r.id
    WHERE r.user_id=? AND ${deadlineReceiptSql}
      AND (d.channel='WEB' OR (d.channel='VOICE' AND d.device_id=?))
      AND d.status IN ('delivered','acknowledged')
    ORDER BY r.remind_at DESC, r.id DESC, d.id LIMIT 101`, [userId,deviceId]);
  return { truncated: rows.length > 100, items: rows.slice(0,100).map(row => ({
    reminder_id: row.reminder_id, delivery_id: row.delivery_id,
    due_at: String(row.title ?? row.message).match(/:(\d{4}-[^\]]+)\]/)?.[1],
    title: String(row.title ?? row.message).replace(/^\[PA-22:[^\]]+\]\s*/, ''), minutes: row.minutes,
  })) };
}

export async function recordReminderReceipt(
  connection: PoolConnection, userId: string, reminderId: string | null, deliveryId: string, deviceId?: string,
  channel?: 'web' | 'deadline',
) {
  const access = channel === 'web' ? "d.channel='WEB'" : channel === 'deadline'
    ? `${deadlineReceiptSql} AND (d.channel='WEB' OR (d.channel='VOICE' AND d.device_id=?))`
    : deviceId ? "d.device_id=? AND d.channel='VOICE'" : 'TRUE';
  const [rows] = await connection.execute<RowDataPacket[]>(`
    SELECT d.status, d.acknowledged_at, CAST(r.id AS CHAR) AS reminder_id, (${deadlineReceiptSql}) AS is_deadline
    FROM reminder_deliveries d JOIN personal_reminders r ON r.id = d.reminder_id
    LEFT JOIN personal_events e ON e.id=r.event_id AND e.user_id=r.user_id
    WHERE r.user_id = ? AND ${reminderId === null ? 'TRUE' : 'r.id = ?'} AND d.id = ?
      AND ${access}
      AND (r.event_id IS NOT NULL OR r.message NOT LIKE '[PA-22:%' OR (${deadlineReceiptSql}))
      AND (r.event_id IS NULL OR ${reminderBindingSql})
    FOR UPDATE`, [userId, ...(reminderId === null ? [] : [reminderId]), deliveryId, ...(deviceId ? [deviceId] : [])]);
  const delivery = rows[0];
  if (!delivery) throw new NotFoundException('Reminder delivery not found');
  const isDeadline = Number(delivery.is_deadline) === 1;
  const allowed = channel || isDeadline ? ['delivered','acknowledged'] : ['sent','delivered','acknowledged'];
  if (!allowed.includes(delivery.status)) {
    throw new ConflictException('Reminder delivery has not been sent');
  }
  reminderId = reminderId ?? String(delivery.reminder_id);
  let acknowledgedAt: Date | null = delivery.acknowledged_at;
  if (delivery.status !== 'acknowledged' || !acknowledgedAt) {
    const [time] = await connection.execute<RowDataPacket[]>('SELECT UTC_TIMESTAMP() AS acknowledged_at');
    acknowledgedAt = delivery.acknowledged_at ?? time[0].acknowledged_at;
    const [result] = await connection.execute<ResultSetHeader>(`
      UPDATE reminder_deliveries SET status = 'acknowledged', acknowledged_at = ?
      WHERE id = ? AND reminder_id = ?`, [acknowledgedAt, deliveryId, reminderId]);
    if (result.affectedRows !== 1) throw new ConflictException('Reminder receipt could not be recorded');
  }
  if (isDeadline) {
    // A receipt is shared by the channels of this warning only. Preserve transport state.
    await connection.execute(`UPDATE reminder_deliveries SET acknowledged_at=COALESCE(acknowledged_at,?)
      WHERE reminder_id=?`, [acknowledgedAt,reminderId]);
  }
  return { reminderId, deliveryId, status: 'acknowledged' as const, acknowledgedAt };
}
