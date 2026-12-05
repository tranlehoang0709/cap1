"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.reminderStartSql = exports.reminderOccurrenceActiveSql = exports.reminderBindingSql = void 0;
exports.boundReminderEvent = boundReminderEvent;
exports.reminderTitle = reminderTitle;
exports.reminderChannels = reminderChannels;
exports.hasEquivalentReminder = hasEquivalentReminder;
exports.insertScheduledReminder = insertScheduledReminder;
exports.eventReminderChanges = eventReminderChanges;
exports.cancelEventReminders = cancelEventReminders;
const common_1 = require("@nestjs/common");
const node_crypto_1 = require("node:crypto");
const recurrence_1 = require("../personal-assistant/recurrence");
const bindingPath = `CONCAT('$.bindings."',CAST(r.id AS CHAR),'"')`;
exports.reminderBindingSql = `(e.recurrence_rule IS NULL OR JSON_CONTAINS(
  JSON_EXTRACT(e.recurrence_exceptions,CONCAT(${bindingPath},'.delivery_ids')),JSON_QUOTE(CAST(d.id AS CHAR)))=1)`;
const originalSql = `JSON_UNQUOTE(JSON_EXTRACT(e.recurrence_exceptions,CONCAT(${bindingPath},'.original_start_at')))`;
exports.reminderOccurrenceActiveSql = `(e.recurrence_rule IS NULL OR COALESCE(JSON_UNQUOTE(
  JSON_EXTRACT(e.recurrence_exceptions,CONCAT('$.overrides."',${originalSql},'".cancelled'))),'false')<>'true')`;
const instantSql = (value) => `STR_TO_DATE(${value},'%Y-%m-%dT%H:%i:%s.%fZ')`;
exports.reminderStartSql = `IF(e.recurrence_rule IS NULL,e.start_at,COALESCE(
  ${instantSql(`JSON_UNQUOTE(JSON_EXTRACT(e.recurrence_exceptions,CONCAT('$.overrides."',${originalSql},'".start_at')))`)},
  TIMESTAMPADD(MICROSECOND,TIMESTAMPDIFF(MICROSECOND,e.start_at,COALESCE(
    ${instantSql("JSON_UNQUOTE(JSON_EXTRACT(e.recurrence_exceptions,'$.series.start_at'))")},e.start_at)),${instantSql(originalSql)})))`;
function boundReminderEvent(event, reminderId, deliveryId) {
    if (!event.recurrence_rule)
        return event;
    const binding = (0, recurrence_1.occurrenceExceptions)(event?.recurrence_exceptions).bindings?.[reminderId];
    if (!binding || (deliveryId && !binding.delivery_ids.includes(deliveryId)))
        throw new common_1.ConflictException('Reminder occurrence/delivery binding is unavailable');
    const occurrence = (0, recurrence_1.originalOccurrence)((0, recurrence_1.eventSeriesRow)(event), binding.original_start_at);
    return { ...event, title: occurrence.title, start_at: occurrence.start_at, end_at: occurrence.end_at,
        original_start_at: binding.original_start_at };
}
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
    LEFT JOIN personal_events e ON e.id=r.event_id AND e.user_id=r.user_id
    WHERE r.user_id=? AND r.task_id <=> ? AND r.event_id <=> ?
      AND (? IS NULL OR r.id<>?)
      AND (? IS NULL OR ${originalSql}=?)
      AND r.remind_at=? AND BINARY r.title=BINARY ?
      AND r.status IN ('scheduled','pending','delivered','acknowledged')
      AND d.status <> 'cancelled'
    GROUP BY r.id HAVING COUNT(DISTINCT d.delivery_channel)=?
      AND SUM(d.delivery_channel NOT IN (${channels.map(() => '?').join(',')}))=0
    LIMIT 1`, [input.user_id, input.task_id, input.event_id, excludeId ?? null, excludeId ?? null, input.occurrence_start ?? null, input.occurrence_start ?? null, reminderInstant(input.remind_at),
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
    const deliveryIds = [];
    for (const channel of reminderChannels(input.channel)) {
        const device = channel === 'VOICE' ? input.device_id ?? null : null;
        const key = (0, node_crypto_1.createHash)('sha256').update(JSON.stringify(['pa02', id, channel, device])).digest('hex');
        const [delivery] = await conn.execute(`
      INSERT INTO reminder_deliveries (reminder_id,device_id,delivery_channel,idempotency_key)
      VALUES (?,?,?,?)`, [id, device, channel, key]);
        deliveryIds.push(String(delivery.insertId));
    }
    if (input.occurrence_start) {
        if (!input.event_id)
            throw new common_1.BadRequestException('Occurrence reminder requires an event');
        const [events] = await conn.execute('SELECT * FROM personal_events WHERE id=? AND user_id=? AND deleted_at IS NULL FOR UPDATE', [input.event_id, input.user_id]);
        const event = events[0];
        if (!event || event.status !== 'scheduled')
            throw new common_1.ConflictException('Occurrence event unavailable');
        const occurrence = (0, recurrence_1.originalOccurrence)((0, recurrence_1.eventSeriesRow)(event), input.occurrence_start);
        if (occurrence.status !== 'scheduled' || Date.parse(occurrence.start_at) <= Date.now() || input.remind_at.getTime() > Date.parse(occurrence.start_at))
            throw new common_1.ConflictException('Occurrence reminder time invalid');
        const previous = (0, recurrence_1.occurrenceExceptions)(event.recurrence_exceptions);
        const state = { ...previous, bindings: { ...previous.bindings, [id]: { original_start_at: input.occurrence_start, delivery_ids: deliveryIds } } };
        (0, recurrence_1.occurrenceExceptions)(state);
        await conn.execute('UPDATE personal_events SET recurrence_exceptions=?,updated_at=UTC_TIMESTAMP() WHERE id=? AND user_id=?', [JSON.stringify(state), input.event_id, input.user_id]);
    }
    return id;
}
async function eventReminderChanges(conn, userId, eventId, start, changed, lock = false, apply = false, scope, preserveFinished = false) {
    const [rows] = await conn.execute(`SELECT * FROM personal_reminders WHERE user_id=? AND event_id=? ORDER BY id${lock ? ' FOR UPDATE' : ''}`, [userId, eventId]);
    const snapshots = [];
    for (const r of rows) {
        const [deliveries] = await conn.execute(`SELECT * FROM reminder_deliveries WHERE reminder_id=? ORDER BY id${lock ? ' FOR UPDATE' : ''}`, [r.id]);
        snapshots.push([r, deliveries]);
        if (!changed || r.status === 'cancelled')
            continue;
        if ((scope || preserveFinished) && deliveries.length && deliveries.every(d => ['delivered', 'acknowledged', 'cancelled'].includes(d.status)) &&
            deliveries.some(d => ['delivered', 'acknowledged'].includes(d.status)))
            continue;
        let effectiveStart = start;
        if (scope) {
            const binding = (0, recurrence_1.occurrenceExceptions)(scope.event.recurrence_exceptions).bindings?.[String(r.id)];
            if (!binding)
                throw new common_1.ConflictException({ code: 'REMINDER_OCCURRENCE_UNBOUND', message: 'Existing reminder has no verified occurrence binding' });
            if (scope.original && binding.original_start_at !== scope.original)
                continue;
            if (deliveries.some(d => !binding.delivery_ids.includes(String(d.id))) ||
                binding.delivery_ids.some(id => !deliveries.some(d => String(d.id) === id)))
                throw new common_1.ConflictException('Reminder delivery binding changed');
            const old = (0, recurrence_1.originalOccurrence)(scope.event, binding.original_start_at);
            const next = (0, recurrence_1.originalOccurrence)(scope.projected, binding.original_start_at);
            if (old.start_at === next.start_at)
                continue;
            effectiveStart = new Date(next.start_at);
        }
        const due = r.advance_minutes == null ? new Date(r.remind_at) :
            new Date(effectiveStart.getTime() - Number(r.advance_minutes) * 60000);
        if (!Number.isFinite(due.getTime()) || (r.status !== 'disabled' && (due >= effectiveStart || due.getTime() <= Date.now())))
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
async function cancelEventReminders(conn, userId, event, original, apply = false, taskId) {
    const [rows] = await conn.execute(taskId ? 'SELECT * FROM personal_reminders WHERE user_id=? AND task_id=? AND event_id IS NULL ORDER BY id FOR UPDATE'
        : 'SELECT * FROM personal_reminders WHERE user_id=? AND event_id=? ORDER BY id FOR UPDATE', [userId, taskId ?? event.id]);
    const bindings = (0, recurrence_1.occurrenceExceptions)(event?.recurrence_exceptions).bindings ?? {};
    const selected = [];
    for (const row of rows) {
        const [deliveries] = await conn.execute('SELECT * FROM reminder_deliveries WHERE reminder_id=? ORDER BY id FOR UPDATE', [row.id]);
        const live = deliveries.some(d => ['pending', 'failed', 'queued', 'sent'].includes(d.status));
        if (original) {
            const binding = bindings[String(row.id)];
            if (!binding) {
                if (row.status !== 'cancelled' && (live || !deliveries.length))
                    throw new common_1.ConflictException({ code: 'REMINDER_OCCURRENCE_UNBOUND', message: 'A live legacy reminder has no verified occurrence; nothing was cancelled' });
                continue;
            }
            if (binding.original_start_at !== original)
                continue;
            if (deliveries.some(d => !binding.delivery_ids.includes(String(d.id))) ||
                binding.delivery_ids.some(id => !deliveries.some(d => String(d.id) === id)))
                throw new common_1.ConflictException('Reminder delivery binding changed');
        }
        selected.push({ row, deliveries });
    }
    const queued = selected.reduce((n, s) => n + s.deliveries.filter(d => ['queued', 'sent'].includes(d.status)).length, 0);
    if (apply)
        for (const { row } of selected) {
            await conn.execute(`UPDATE personal_reminders SET status='cancelled',updated_at=UTC_TIMESTAMP()
      WHERE id=? AND user_id=? AND status NOT IN ('cancelled','delivered','acknowledged','completed')`, [row.id, userId]);
            await conn.execute(`UPDATE reminder_deliveries SET status='cancelled',next_retry_at=NULL
      WHERE reminder_id=? AND status IN ('pending','failed')`, [row.id]);
        }
    return { queued_deliveries: queued, reminder_ids: selected.map(s => String(s.row.id)),
        delivery_version: (0, node_crypto_1.createHash)('sha256').update(JSON.stringify(selected)).digest('hex') };
}
//# sourceMappingURL=reminder-storage.js.map