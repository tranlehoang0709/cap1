"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.reminderTitle = reminderTitle;
exports.reminderChannels = reminderChannels;
exports.hasEquivalentReminder = hasEquivalentReminder;
exports.insertScheduledReminder = insertScheduledReminder;
exports.eventReminderChanges = eventReminderChanges;
const common_1 = require("@nestjs/common");
const node_crypto_1 = require("node:crypto");
function reminderTitle(value) {
    const title = value.trim().normalize('NFC');
    if (!title || [...title].length > 200) {
        throw new common_1.BadRequestException('Reminder title must contain between 1 and 200 characters');
    }
    return title;
}
function reminderChannels(channel) {
    return channel === 'BOTH' ? ['WEB', 'VOICE'] : [channel];
}
function reminderInstant(instant) {
    return new Date(Math.ceil(instant.getTime() / 1000) * 1000);
}
async function hasEquivalentReminder(conn, input, excludeId) {
    const channels = reminderChannels(input.channel);
    const [rows] = await conn.execute(`
    SELECT r.id FROM personal_reminders r JOIN reminder_deliveries d ON d.reminder_id=r.id
    WHERE r.user_id=? AND r.task_id <=> ? AND r.event_id <=> ?
      AND (? IS NULL OR r.id<>?)
      AND r.remind_at=? AND BINARY r.title=BINARY ?
      AND r.status IN ('scheduled','pending','delivered','acknowledged')
      AND d.status <> 'cancelled'
    GROUP BY r.id HAVING COUNT(DISTINCT d.delivery_channel)=?
      AND SUM(d.delivery_channel NOT IN (${channels.map(() => '?').join(',')}))=0
    LIMIT 1`, [input.user_id, input.task_id, input.event_id, excludeId ?? null, excludeId ?? null, reminderInstant(input.remind_at),
        reminderTitle(input.message), channels.length, ...channels]);
    return rows.length > 0;
}
async function insertScheduledReminder(conn, input) {
    const [result] = await conn.execute(`
    INSERT INTO personal_reminders
      (user_id,task_id,event_id,remind_at,title,timezone,advance_minutes)
    VALUES (?,?,?,?,?,?,?)`, [input.user_id, input.task_id, input.event_id, reminderInstant(input.remind_at),
        reminderTitle(input.message), input.timezone, input.advance_minutes ?? null]);
    const id = String(result.insertId);
    for (const channel of reminderChannels(input.channel)) {
        const device = channel === 'VOICE' ? input.device_id ?? null : null;
        const key = (0, node_crypto_1.createHash)('sha256').update(JSON.stringify(['pa02', id, channel, device])).digest('hex');
        await conn.execute(`
      INSERT INTO reminder_deliveries (reminder_id,device_id,delivery_channel,idempotency_key)
      VALUES (?,?,?,?)`, [id, device, channel, key]);
    }
    return id;
}
async function eventReminderChanges(conn, userId, eventId, start, changed, lock = false, apply = false) {
    const [rows] = await conn.execute(`SELECT * FROM personal_reminders WHERE user_id=? AND event_id=? ORDER BY id${lock ? ' FOR UPDATE' : ''}`, [userId, eventId]);
    const snapshots = [];
    for (const r of rows) {
        const [deliveries] = await conn.execute(`SELECT * FROM reminder_deliveries WHERE reminder_id=? ORDER BY id${lock ? ' FOR UPDATE' : ''}`, [r.id]);
        snapshots.push([r, deliveries]);
        if (!changed || r.status === 'cancelled')
            continue;
        const due = r.advance_minutes == null ? new Date(r.remind_at) :
            new Date(start.getTime() - Number(r.advance_minutes) * 60000);
        if (!Number.isFinite(due.getTime()) || (r.status !== 'disabled' && (due >= start || due.getTime() <= Date.now())))
            throw new common_1.ConflictException({ code: 'REMINDER_TIME_INVALID', message: 'Change the reminder time or disable it before moving the event' });
        if (due.getTime() === new Date(r.remind_at).getTime())
            continue;
        if (['delivered', 'acknowledged'].includes(r.status) || !deliveries.length ||
            deliveries.some(d => d.attempt_count > 0 || ['queued', 'delivered', 'acknowledged'].includes(d.status)))
            throw new common_1.ConflictException({ code: 'REMINDER_DELIVERY_UNCERTAIN', message: 'Reminder delivery attempted or outcome unknown; it cannot be rescheduled' });
        if (apply) {
            await conn.execute('UPDATE personal_reminders SET remind_at=?,updated_at=UTC_TIMESTAMP() WHERE id=? AND user_id=?', [due, r.id, userId]);
            if (r.status !== 'disabled')
                await conn.execute(`UPDATE reminder_deliveries SET status='pending',next_retry_at=NULL,last_error=NULL
         WHERE reminder_id=? AND attempt_count=0 AND status IN ('pending','failed')`, [r.id]);
        }
    }
    return (0, node_crypto_1.createHash)('sha256').update(JSON.stringify(snapshots)).digest('hex');
}
//# sourceMappingURL=reminder-storage.js.map