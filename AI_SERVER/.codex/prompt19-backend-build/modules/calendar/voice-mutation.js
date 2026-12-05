"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.eventVersionSql = void 0;
exports.conflictVersion = conflictVersion;
exports.payloadText = payloadText;
exports.payloadHash = payloadHash;
exports.verifyConfirmationProof = verifyConfirmationProof;
exports.updateConflictSnapshot = updateConflictSnapshot;
exports.executeVoiceMutation = executeVoiceMutation;
const node_crypto_1 = require("node:crypto");
const common_1 = require("@nestjs/common");
const recurrence_1 = require("../personal-assistant/recurrence");
const reminder_storage_1 = require("./reminder-storage");
exports.eventVersionSql = "SHA2(JSON_ARRAY(title,description,location,start_at,end_at,timezone,recurrence_rule,recurrence_exceptions,status,updated_at,deleted_at),256)";
function conflictVersion(rows) {
    return (0, node_crypto_1.createHash)('sha256').update(JSON.stringify(rows.map(r => [String(r.id), r.version]))).digest('hex');
}
const mysqlDate = (s) => s ? new Date(s).toISOString().slice(0, 19).replace('T', ' ') : null;
function payloadText(v) { return JSON.stringify(v, Object.keys(v).sort()); }
function payloadHash(v) { return (0, node_crypto_1.createHash)('sha256').update(payloadText(v)).digest('hex'); }
function verifyConfirmationProof(proof, v, secret) { const expected = Buffer.from((0, node_crypto_1.createHmac)('sha256', secret).update(payloadText(v)).digest('base64url')); const actual = Buffer.from(proof); if (!/^[A-Za-z0-9_-]{43,128}$/.test(proof) || actual.length !== expected.length || !(0, node_crypto_1.timingSafeEqual)(actual, expected))
    throw new common_1.ForbiddenException('Confirmation proof mismatch'); }
const receipt = (v) => (0, node_crypto_1.createHash)('sha256').update(`${v.operation}:${v.operationId}`).digest('hex');
async function updateConflictSnapshot(conn, userId, id, start, end, scope, lock = false) {
    const [rows] = await conn.execute(`SELECT id,title,description,location,start_at,end_at,timezone,recurrence_rule,recurrence_exceptions,
      status,${exports.eventVersionSql} AS version FROM personal_events
     WHERE user_id=? AND deleted_at IS NULL ORDER BY id${lock ? ' FOR UPDATE' : ''}`, [userId]);
    const target = rows.find(r => String(r.id) === id);
    if (!target)
        throw new common_1.ConflictException('Calendar target unavailable');
    if (target.status !== 'scheduled')
        throw new common_1.ConflictException('Calendar target is not scheduled');
    const json = (value) => {
        try {
            return JSON.parse(value);
        }
        catch {
            throw new common_1.ConflictException('Invalid stored recurrence encoding');
        }
    };
    const exceptions = (r) => {
        const value = typeof r.recurrence_exceptions === 'string' ? json(r.recurrence_exceptions) : r.recurrence_exceptions;
        if (value && Object.keys(value).length)
            throw new common_1.ConflictException('Occurrence exception encoding is unsupported by the runtime contract');
    };
    const expand = (r, left, right, limit, complete = false) => {
        if (!Number.isFinite(left.getTime()) || !Number.isFinite(right.getTime()) || right < left ||
            (r.recurrence_rule && right.getTime() === left.getTime()))
            throw new common_1.ConflictException('Calendar occurrence has no verified duration');
        exceptions(r);
        if (!r.recurrence_rule)
            return [{ startMs: left.getTime(), endMs: right.getTime() }];
        const raw = String(r.recurrence_rule).trim();
        let declaredUntil;
        if (!raw.startsWith('{')) {
            const tokens = raw.replace(/^RRULE:/i, '').toUpperCase().split(';');
            const keys = tokens.map(token => token.split('=')[0]);
            if (new Set(keys).size !== keys.length || tokens.some(token => !/^(?:FREQ|INTERVAL|COUNT|UNTIL|BYDAY)=.+$/.test(token)))
                throw new common_1.ConflictException('Unsupported recurrence option');
            for (const token of tokens) {
                const [key, value] = token.split('=');
                if (['COUNT', 'INTERVAL'].includes(key) && (!/^\d+$/.test(value) || !Number.isSafeInteger(Number(value)) || Number(value) < 1))
                    throw new common_1.ConflictException('Invalid recurrence integer');
                if (key === 'BYDAY' && value.split(',').some(v => !['MO', 'TU', 'WE', 'TH', 'FR', 'SA', 'SU'].includes(v)))
                    throw new common_1.ConflictException('Unsupported recurrence weekday');
                if (key === 'UNTIL')
                    declaredUntil = value;
            }
        }
        if (raw.startsWith('{')) {
            const config = json(raw);
            if (Object.keys(config).some(k => !['freq', 'interval', 'count', 'until', 'byweekday', 'timezone'].includes(k)))
                throw new common_1.ConflictException('Unsupported recurrence option');
            if ((config.count != null && (!Number.isSafeInteger(config.count) || config.count < 1 || config.count > 500)) ||
                (config.interval != null && (!Number.isSafeInteger(config.interval) || config.interval < 1 || config.interval > 365)))
                throw new common_1.ConflictException('Recurrence limits cannot be represented without truncation');
            declaredUntil = config.until;
            if (config.byweekday && (!Array.isArray(config.byweekday) || !config.byweekday.length ||
                config.byweekday.some((v) => !['MO', 'TU', 'WE', 'TH', 'FR', 'SA', 'SU'].includes(String(v)))))
                throw new common_1.ConflictException('Unsupported recurrence weekday');
        }
        const rule = (0, recurrence_1.parseRecurrenceRule)(r.recurrence_rule);
        if (!rule)
            throw new common_1.ConflictException('Unsupported recurrence rule');
        if (declaredUntil && !rule.until)
            throw new common_1.ConflictException('Invalid recurrence limit');
        if (rule.byweekday?.length && !['WEEKLY'].includes(rule.freq))
            throw new common_1.ConflictException('Weekday selection is only supported for weekly recurrence');
        if (complete && !rule.count && !rule.until)
            throw new common_1.ConflictException('A finite recurrence scope is required');
        const values = (0, recurrence_1.generateOccurrenceStartMs)(left.getTime(), rule, limit, r.timezone);
        if (values.length >= 1999 || (complete && rule.count && !rule.until && values.length !== rule.count))
            throw new common_1.ConflictException('Recurrence expansion is incomplete');
        return values.map(v => ({ startMs: v.startMs, endMs: v.startMs + right.getTime() - left.getTime() }));
    };
    if (target.recurrence_rule && scope !== 'series')
        throw new common_1.ConflictException('Choose whole series; isolated occurrence edits require an unavailable occurrence contract');
    if (!target.recurrence_rule && scope === 'series')
        throw new common_1.ConflictException('Target is not a recurring series');
    const proposed = expand(target, start, end, 8.64e15, true);
    if (!proposed.length)
        throw new common_1.ConflictException('No occurrences in update scope');
    const limit = Math.max(...proposed.map(o => o.endMs));
    const others = rows.filter(r => r !== target && r.status === 'scheduled').flatMap(r => expand(r, new Date(r.start_at), new Date(r.end_at ?? r.start_at), limit));
    const overlaps = (a, b) => a.startMs < b.endMs && b.startMs < a.endMs;
    const count = proposed.filter((a, i) => others.some(b => overlaps(a, b)) ||
        proposed.some((b, j) => i !== j && overlaps(a, b))).length;
    const changed = start.getTime() !== new Date(target.start_at).getTime();
    const reminderVersion = await (0, reminder_storage_1.eventReminderChanges)(conn, userId, id, start, changed, lock);
    return { has_conflict: count > 0, conflicting_occurrences: count, total_occurrences: proposed.length,
        conflict_ratio: count / proposed.length, suggest_alternative: count / proposed.length > 0.3,
        conflict_version: (0, node_crypto_1.createHash)('sha256').update(JSON.stringify([rows.map(r => [String(r.id), r.version]),
            proposed, scope ?? 'single', reminderVersion])).digest('hex') };
}
async function executeVoiceMutation(pool, v) {
    const c = await pool.getConnection();
    const hash = payloadHash(v);
    try {
        await c.beginTransaction();
        await c.execute('SELECT id FROM users WHERE id=? FOR UPDATE', [v.userId]);
        let id = v.eventId ?? null;
        if (v.operation === 'create') {
            const start = mysqlDate(v.startsAt), end = mysqlDate(v.endsAt);
            if (!start || !end || start >= end)
                throw new common_1.BadRequestException('Invalid calendar range');
            if (!/^[a-f0-9]{64}$/.test(v.conflictVersion ?? '') || typeof v.allowConflict !== 'boolean')
                throw new common_1.BadRequestException('Calendar conflict proof is required');
            const k = (0, node_crypto_1.createHash)('sha256').update(`${v.userId}:${v.operationId}`).digest();
            const [old] = await c.execute('SELECT id,voice_mutation_receipts FROM personal_events WHERE user_id=? AND voice_create_key=? FOR UPDATE', [v.userId, k]);
            if (old[0]) {
                if (old[0].voice_mutation_receipts?.[receipt(v)]?.payload_hash !== hash)
                    throw new common_1.ConflictException('Voice replay payload mismatch');
                await c.commit();
                return { id: String(old[0].id), replay: true };
            }
            const [overlaps] = await c.execute('SELECT id,' + exports.eventVersionSql + ' AS version FROM personal_events WHERE user_id=? AND deleted_at IS NULL AND start_at < ? AND COALESCE(end_at,start_at) > ? ORDER BY id FOR UPDATE', [v.userId, end, start]);
            if (conflictVersion(overlaps) !== v.conflictVersion)
                throw new common_1.ConflictException('Calendar conflicts changed; confirmation required again');
            if ((overlaps.length > 0) !== v.allowConflict)
                throw new common_1.ConflictException(overlaps.length
                    ? 'Calendar event conflicts with an existing event'
                    : 'Calendar conflict override no longer applies');
            const [r] = await c.query("INSERT INTO personal_events(user_id,title,start_at,end_at,timezone,voice_create_key,voice_mutation_receipts,created_at,updated_at) VALUES(?,?,?,?,?,?,JSON_OBJECT(?,JSON_OBJECT('user_id',?,'device_id',?,'session_id',?,'operation',?,'payload_hash',?,'status','committed')),UTC_TIMESTAMP(),UTC_TIMESTAMP())", [v.userId, v.title, mysqlDate(v.startsAt), mysqlDate(v.endsAt), v.timezone ?? 'UTC', k, receipt(v), v.userId, v.deviceId, v.sessionId, v.operation, hash]);
            id = String(r.insertId);
        }
        else {
            if (!id)
                throw new common_1.BadRequestException('eventId required');
            const [rows] = await c.execute('SELECT id,deleted_at,voice_mutation_receipts,' + exports.eventVersionSql + ' AS version FROM personal_events WHERE id=? AND user_id=? FOR UPDATE', [id, v.userId]);
            if (!rows[0] || (v.operation !== 'delete' && rows[0].deleted_at))
                throw new common_1.ConflictException('Event not found or not owned');
            if (rows[0].voice_mutation_receipts?.[receipt(v)]) {
                if (rows[0].voice_mutation_receipts[receipt(v)].payload_hash !== hash)
                    throw new common_1.ConflictException('Voice replay payload mismatch');
                await c.commit();
                return { id, replay: true };
            }
            if (rows[0].deleted_at || rows[0].version !== v.expectedVersion)
                throw new common_1.ConflictException('Calendar target changed; confirmation required again');
            if (v.operation === 'update') {
                const start = mysqlDate(v.startsAt), end = mysqlDate(v.endsAt);
                if (!start || !end || start >= end)
                    throw new common_1.BadRequestException('Invalid calendar range');
                const conflicts = await updateConflictSnapshot(c, v.userId, id, new Date(v.startsAt), new Date(v.endsAt), v.editScope, true);
                if (conflicts.conflict_version !== v.conflictVersion)
                    throw new common_1.ConflictException('Calendar conflicts changed; confirmation required again');
                if (conflicts.has_conflict !== (v.allowConflict === true))
                    throw new common_1.ConflictException('Explicit conflict consent is required');
                const [current] = await c.execute('SELECT start_at FROM personal_events WHERE id=? AND user_id=?', [id, v.userId]);
                await (0, reminder_storage_1.eventReminderChanges)(c, v.userId, id, new Date(v.startsAt), new Date(current[0].start_at).getTime() !== new Date(v.startsAt).getTime(), true, true);
            }
            const path = '$."' + receipt(v) + '"';
            if (v.operation === 'delete')
                await c.query("UPDATE personal_events SET deleted_at=UTC_TIMESTAMP(),voice_mutation_receipts=JSON_SET(COALESCE(voice_mutation_receipts,JSON_OBJECT()),?,JSON_OBJECT('user_id',?,'device_id',?,'session_id',?,'operation',?,'payload_hash',?,'status','committed')),updated_at=UTC_TIMESTAMP() WHERE id=? AND user_id=?", [path, v.userId, v.deviceId, v.sessionId, v.operation, hash, id, v.userId]);
            else
                await c.query("UPDATE personal_events SET title=?,description=COALESCE(?,description),location=COALESCE(?,location),start_at=?,end_at=?,duration_minutes=TIMESTAMPDIFF(MINUTE,?,?),timezone=?,voice_mutation_receipts=JSON_SET(COALESCE(voice_mutation_receipts,JSON_OBJECT()),?,JSON_OBJECT('user_id',?,'device_id',?,'session_id',?,'operation',?,'payload_hash',?,'status','committed')),updated_at=UTC_TIMESTAMP() WHERE id=? AND user_id=?", [v.title, v.description ?? null, v.location ?? null, mysqlDate(v.startsAt), mysqlDate(v.endsAt), mysqlDate(v.startsAt), mysqlDate(v.endsAt), v.timezone ?? 'UTC', path, v.userId, v.deviceId, v.sessionId, v.operation, hash, id, v.userId]);
        }
        await c.commit();
        return { id, replay: false };
    }
    catch (e) {
        await c.rollback();
        throw e;
    }
    finally {
        c.release();
    }
}
//# sourceMappingURL=voice-mutation.js.map