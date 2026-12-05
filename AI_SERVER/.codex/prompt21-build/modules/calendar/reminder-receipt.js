"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.recordReminderReceipt = recordReminderReceipt;
const common_1 = require("@nestjs/common");
const reminder_storage_1 = require("./reminder-storage");
async function recordReminderReceipt(connection, userId, reminderId, deliveryId, deviceId) {
    const [rows] = await connection.execute(`
    SELECT d.status, d.acknowledged_at
    FROM reminder_deliveries d JOIN personal_reminders r ON r.id = d.reminder_id
    LEFT JOIN personal_events e ON e.id=r.event_id AND e.user_id=r.user_id
    WHERE r.user_id = ? AND r.id = ? AND d.id = ? AND (r.event_id IS NOT NULL OR r.title NOT LIKE '[PA-22:%')
      ${deviceId ? "AND d.device_id = ? AND d.delivery_channel = 'VOICE'" : ''}
      AND (r.event_id IS NULL OR ${reminder_storage_1.reminderBindingSql})
    FOR UPDATE`, deviceId ? [userId, reminderId, deliveryId, deviceId] : [userId, reminderId, deliveryId]);
    const delivery = rows[0];
    if (!delivery)
        throw new common_1.NotFoundException('Reminder delivery not found');
    if (!['sent', 'delivered', 'acknowledged'].includes(delivery.status)) {
        throw new common_1.ConflictException('Reminder delivery has not been sent');
    }
    let acknowledgedAt = delivery.acknowledged_at;
    if (delivery.status !== 'acknowledged' || !acknowledgedAt) {
        const [time] = await connection.execute('SELECT UTC_TIMESTAMP() AS acknowledged_at');
        acknowledgedAt = delivery.acknowledged_at ?? time[0].acknowledged_at;
        await connection.execute(`
      UPDATE reminder_deliveries SET status = 'acknowledged', acknowledged_at = ?
      WHERE id = ? AND reminder_id = ?`, [acknowledgedAt, deliveryId, reminderId]);
    }
    return { reminderId, deliveryId, status: 'acknowledged', acknowledgedAt };
}
//# sourceMappingURL=reminder-receipt.js.map