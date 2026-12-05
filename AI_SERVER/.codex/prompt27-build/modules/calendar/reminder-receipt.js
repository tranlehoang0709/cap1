"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.deadlineReceiptTargets = deadlineReceiptTargets;
exports.recordReminderReceipt = recordReminderReceipt;
const common_1 = require("@nestjs/common");
const reminder_storage_1 = require("./reminder-storage");
const deadlineReceiptSql = `r.event_id IS NULL AND r.task_id IS NOT NULL
  AND r.advance_minutes > 0 AND r.title LIKE CONCAT('[PA-22:',r.advance_minutes,':%')`;
async function deadlineReceiptTargets(connection, userId, deviceId) {
    const [rows] = await connection.execute(`
    SELECT CAST(r.id AS CHAR) AS reminder_id, CAST(d.id AS CHAR) AS delivery_id,
      r.title, r.advance_minutes AS minutes
    FROM personal_reminders r JOIN reminder_deliveries d ON d.reminder_id=r.id
    WHERE r.user_id=? AND ${deadlineReceiptSql}
      AND (d.delivery_channel='WEB' OR (d.delivery_channel='VOICE' AND d.device_id=?))
      AND d.status IN ('delivered','acknowledged')
    ORDER BY r.remind_at DESC, r.id DESC, d.id LIMIT 101`, [userId, deviceId]);
    return { truncated: rows.length > 100, items: rows.slice(0, 100).map(row => ({
            reminder_id: row.reminder_id, delivery_id: row.delivery_id,
            due_at: String(row.title).match(/:(\d{4}-[^\]]+)\]/)?.[1],
            title: String(row.title).replace(/^\[PA-22:[^\]]+\]\s*/, ''), minutes: row.minutes,
        })) };
}
async function recordReminderReceipt(connection, userId, reminderId, deliveryId, deviceId, channel) {
    const access = channel === 'web' ? "d.delivery_channel='WEB'" : channel === 'deadline'
        ? `${deadlineReceiptSql} AND (d.delivery_channel='WEB' OR (d.delivery_channel='VOICE' AND d.device_id=?))`
        : deviceId ? "d.device_id=? AND d.delivery_channel='VOICE'" : 'TRUE';
    const [rows] = await connection.execute(`
    SELECT d.status, d.acknowledged_at, CAST(r.id AS CHAR) AS reminder_id, (${deadlineReceiptSql}) AS is_deadline
    FROM reminder_deliveries d JOIN personal_reminders r ON r.id = d.reminder_id
    LEFT JOIN personal_events e ON e.id=r.event_id AND e.user_id=r.user_id
    WHERE r.user_id = ? AND ${reminderId === null ? 'TRUE' : 'r.id = ?'} AND d.id = ?
      AND ${access}
      AND (r.event_id IS NOT NULL OR r.title NOT LIKE '[PA-22:%' OR (${deadlineReceiptSql}))
      AND (r.event_id IS NULL OR ${reminder_storage_1.reminderBindingSql})
    FOR UPDATE`, [userId, ...(reminderId === null ? [] : [reminderId]), deliveryId, ...(deviceId ? [deviceId] : [])]);
    const delivery = rows[0];
    if (!delivery)
        throw new common_1.NotFoundException('Reminder delivery not found');
    const allowed = channel || delivery.is_deadline ? ['delivered', 'acknowledged'] : ['sent', 'delivered', 'acknowledged'];
    if (!allowed.includes(delivery.status)) {
        throw new common_1.ConflictException('Reminder delivery has not been sent');
    }
    reminderId = reminderId ?? String(delivery.reminder_id);
    let acknowledgedAt = delivery.acknowledged_at;
    if (delivery.status !== 'acknowledged' || !acknowledgedAt) {
        const [time] = await connection.execute('SELECT UTC_TIMESTAMP() AS acknowledged_at');
        acknowledgedAt = delivery.acknowledged_at ?? time[0].acknowledged_at;
        const [result] = await connection.execute(`
      UPDATE reminder_deliveries SET status = 'acknowledged', acknowledged_at = ?
      WHERE id = ? AND reminder_id = ?`, [acknowledgedAt, deliveryId, reminderId]);
        if (result.affectedRows !== 1)
            throw new common_1.ConflictException('Reminder receipt could not be recorded');
    }
    if (delivery.is_deadline) {
        await connection.execute(`UPDATE reminder_deliveries SET acknowledged_at=COALESCE(acknowledged_at,?)
      WHERE reminder_id=?`, [acknowledgedAt, reminderId]);
    }
    return { reminderId, deliveryId, status: 'acknowledged', acknowledgedAt };
}
//# sourceMappingURL=reminder-receipt.js.map