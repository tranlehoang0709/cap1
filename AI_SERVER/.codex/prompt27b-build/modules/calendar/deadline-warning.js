"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.deadlineDeliverySql = exports.DEADLINE_ALERT = exports.DEADLINE_CONFIG = void 0;
exports.deadlineMinutes = deadlineMinutes;
exports.deadlineConfig = deadlineConfig;
exports.deadlineRevision = deadlineRevision;
exports.deadlineSchedule = deadlineSchedule;
exports.deadlineTag = deadlineTag;
exports.syncDeadlineWarnings = syncDeadlineWarnings;
exports.saveDeadlineConfig = saveDeadlineConfig;
exports.deadlineMessage = deadlineMessage;
const common_1 = require("@nestjs/common");
const node_crypto_1 = require("node:crypto");
const reminder_storage_1 = require("./reminder-storage");
exports.DEADLINE_CONFIG = '[PA-22:config:v1]';
exports.DEADLINE_ALERT = '[PA-22:';
function deadlineMinutes(value) {
    if (!Array.isArray(value) || !value.length || value.length > 8 ||
        value.some(n => !Number.isInteger(n) || n < 1 || n > 525600) || new Set(value).size !== value.length)
        throw new common_1.BadRequestException('One to eight distinct positive warning offsets required');
    return [...value].sort((a, b) => b - a);
}
async function deadlineConfig(conn, user, task, _lock = false) {
    const [rows] = await conn.execute(`SELECT * FROM personal_reminders
    WHERE user_id=? AND task_id=? AND event_id IS NULL AND title LIKE ? ORDER BY id FOR UPDATE`, [user, task, exports.DEADLINE_CONFIG + '%']);
    if (rows.length > 1)
        throw new common_1.ConflictException('Duplicate deadline configuration');
    let config = { enabled: true, minutes: [4320, 1440], revision: 0, timezone: 'Asia/Ho_Chi_Minh' };
    if (rows[0]) {
        try {
            const v = JSON.parse(String(rows[0].title).slice(exports.DEADLINE_CONFIG.length));
            if (typeof v.enabled !== 'boolean' || !Number.isSafeInteger(v.revision) || v.revision < 1)
                throw Error();
            config = { enabled: v.enabled, minutes: deadlineMinutes(v.minutes), revision: v.revision, timezone: String(rows[0].timezone) };
            new Intl.DateTimeFormat('vi-VN', { timeZone: config.timezone });
        }
        catch {
            throw new common_1.ConflictException('Invalid deadline configuration');
        }
    }
    return { row: rows[0], config };
}
function deadlineRevision(task, config) {
    return (0, node_crypto_1.createHash)('sha256').update(JSON.stringify([task.id, task.user_id, task.title, task.due_at,
        task.status, task.deleted_at, task.updated_at, config])).digest('hex');
}
function deadlineSchedule(task, config, now) {
    const due = new Date(task.due_at).getTime();
    if (!task.due_at || !Number.isFinite(due) || due <= now.getTime() || task.deleted_at ||
        !['pending', 'in_progress', 'partial'].includes(task.status) || !config.enabled)
        return [];
    return config.minutes.map(minutes => ({ minutes, at: new Date(due - minutes * 60000) }))
        .filter(item => item.at.getTime() > now.getTime());
}
function deadlineTag(due, minutes) { return `[PA-22:${minutes}:${due.toISOString()}]`; }
async function syncDeadlineWarnings(conn, user, task, now) {
    const { config } = await deadlineConfig(conn, user, String(task.id), true);
    const valid = !!task.due_at && new Date(task.due_at).getTime() > now.getTime() && !task.deleted_at &&
        ['pending', 'in_progress', 'partial'].includes(task.status) && config.enabled;
    const [rows] = await conn.execute(`SELECT * FROM personal_reminders
    WHERE user_id=? AND task_id=? AND event_id IS NULL AND title LIKE ? AND title NOT LIKE ? FOR UPDATE`, [user, String(task.id), exports.DEADLINE_ALERT + '%', exports.DEADLINE_CONFIG + '%']);
    for (const row of rows) {
        const keep = valid && config.minutes.some(m => String(row.title).startsWith(deadlineTag(new Date(task.due_at), m)));
        if (!keep) {
            await conn.execute(`UPDATE personal_reminders SET status='cancelled',updated_at=UTC_TIMESTAMP() WHERE id=? AND user_id=? AND status IN ('scheduled','pending','disabled')`, [row.id, user]);
            await conn.execute(`UPDATE reminder_deliveries SET status='cancelled',next_retry_at=NULL
        WHERE reminder_id=? AND status IN ('pending','failed')`, [row.id]);
        }
    }
    for (const item of deadlineSchedule(task, config, now)) {
        const tag = deadlineTag(new Date(task.due_at), item.minutes);
        const existing = rows.find(r => String(r.title).startsWith(tag));
        if (existing) {
            if (existing.status === 'cancelled') {
                const [deliveries] = await conn.execute('SELECT * FROM reminder_deliveries WHERE reminder_id=? FOR UPDATE', [existing.id]);
                if (deliveries.length && deliveries.every(d => Number(d.attempt_count) === 0 && ['pending', 'cancelled'].includes(d.status))) {
                    await conn.execute("UPDATE personal_reminders SET status='scheduled',updated_at=UTC_TIMESTAMP() WHERE id=? AND user_id=?", [existing.id, user]);
                    await conn.execute("UPDATE reminder_deliveries SET status='pending',next_retry_at=NULL WHERE reminder_id=? AND attempt_count=0 AND status='cancelled'", [existing.id]);
                }
            }
            continue;
        }
        await (0, reminder_storage_1.insertScheduledReminder)(conn, { user_id: user, task_id: String(task.id), event_id: null,
            remind_at: item.at, timezone: config.timezone, advance_minutes: item.minutes,
            message: tag + ' ' + String(task.title).slice(0, 100), channel: 'BOTH' });
    }
}
async function saveDeadlineConfig(conn, user, task, expected, change, now) {
    const current = await deadlineConfig(conn, user, String(task.id), true);
    if (deadlineRevision(task, current.config) !== expected)
        throw new common_1.ConflictException('Deadline snapshot changed');
    const minutes = change.minutes === undefined ? current.config.minutes : deadlineMinutes(change.minutes);
    const enabled = change.enabled ?? current.config.enabled;
    const config = { enabled, minutes, revision: current.config.revision + 1, timezone: change.timezone };
    new Intl.DateTimeFormat('vi-VN', { timeZone: config.timezone });
    if (enabled && (!task.due_at || new Date(task.due_at) <= now || task.deleted_at || !['pending', 'in_progress', 'partial'].includes(task.status)))
        throw new common_1.ConflictException('Task has no active future deadline');
    const title = exports.DEADLINE_CONFIG + JSON.stringify({ enabled, minutes, revision: config.revision });
    if (title.length > 200)
        throw new common_1.BadRequestException('Configuration too large');
    if (current.row)
        await conn.execute(`UPDATE personal_reminders SET title=?,timezone=?,updated_at=UTC_TIMESTAMP()
    WHERE id=? AND user_id=?`, [title, config.timezone, current.row.id, user]);
    else
        await conn.execute(`INSERT INTO personal_reminders
    (user_id,task_id,event_id,title,remind_at,timezone,status) VALUES (?,?,NULL,?,UTC_TIMESTAMP(),?,'disabled')`, [user, String(task.id), title, config.timezone]);
    await syncDeadlineWarnings(conn, user, task, now);
    const read = await deadlineConfig(conn, user, String(task.id));
    if (JSON.stringify(read.config) !== JSON.stringify(config))
        throw new common_1.ConflictException('Configuration readback failed');
    return { id: String(task.id), user_id: user, title: task.title, due_at: task.due_at ? new Date(task.due_at).toISOString() : null,
        ...config, revision: deadlineRevision(task, config) };
}
exports.deadlineDeliverySql = `(r.event_id IS NOT NULL OR r.title NOT LIKE '[PA-22:%' OR (
  r.title NOT LIKE '[PA-22:config:v1]%' AND t.id IS NOT NULL AND t.deleted_at IS NULL
  AND t.status IN ('pending','in_progress','partial') AND t.due_at>UTC_TIMESTAMP()
  AND r.advance_minutes IS NOT NULL
  AND r.remind_at=TIMESTAMPADD(MINUTE,-r.advance_minutes,t.due_at)
  AND NOT EXISTS (SELECT 1 FROM personal_reminders cfg WHERE cfg.user_id=r.user_id
    AND cfg.task_id=r.task_id AND cfg.event_id IS NULL AND cfg.title LIKE '[PA-22:config:v1]%'
    AND (JSON_EXTRACT(SUBSTRING(cfg.title,${exports.DEADLINE_CONFIG.length + 1}),'$.enabled')=false
      OR NOT JSON_CONTAINS(JSON_EXTRACT(SUBSTRING(cfg.title,${exports.DEADLINE_CONFIG.length + 1}),'$.minutes'),CAST(r.advance_minutes AS JSON))))))`;
function deadlineMessage(title, due, zone, now = new Date()) {
    const deadline = new Date(due), minutes = Math.max(1, Math.ceil((deadline.getTime() - now.getTime()) / 60000));
    const remaining = minutes >= 1440 ? `${Math.ceil(minutes / 1440)} ngày` : minutes >= 60 ? `${Math.ceil(minutes / 60)} giờ` : `${minutes} phút`;
    const when = new Intl.DateTimeFormat('vi-VN', { timeZone: zone, day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' }).format(deadline);
    return `Công việc ${title.slice(0, 100)}, hạn ${when}, còn ${remaining}.`;
}
//# sourceMappingURL=deadline-warning.js.map