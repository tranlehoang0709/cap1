"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.eventVersionSql = void 0;
exports.conflictVersion = conflictVersion;
exports.payloadText = payloadText;
exports.payloadHash = payloadHash;
exports.verifyConfirmationProof = verifyConfirmationProof;
exports.voiceMutationInput = voiceMutationInput;
exports.readVoiceReceipt = readVoiceReceipt;
exports.deleteCalendarTarget = deleteCalendarTarget;
exports.executeCalendarDelete = executeCalendarDelete;
exports.createConflictSnapshot = createConflictSnapshot;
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
function voiceMutationInput(userId, deviceId, sessionId, scope, body) {
    const operation = scope.slice(6);
    if (!['create', 'update', 'delete'].includes(operation))
        throw new common_1.BadRequestException('Invalid operation');
    return { userId, deviceId, sessionId, operation, operationId: body.idempotency_key,
        ...(operation === 'create' ? { recurrenceRule: body.recurrence_rule } : { eventId: body.event_id, expectedVersion: body.expected_version,
            editScope: body.edit_scope, occurrenceStart: body.occurrence_start }),
        title: body.title, startsAt: body.starts_at, endsAt: body.ends_at, timezone: body.timezone ?? (operation === 'delete' ? undefined : 'UTC'),
        ...(operation === 'delete' ? {} : { conflictVersion: body.conflict_version, allowConflict: body.allow_conflict }),
        ...(operation === 'update' ? { description: body.description, location: body.location, exceptionsPolicy: body.exceptions_policy } : {}) };
}
async function readVoiceReceipt(pool, v) {
    const [rows] = await pool.execute(v.operation === 'create'
        ? 'SELECT * FROM personal_events WHERE user_id=? AND voice_create_key=? LIMIT 1'
        : 'SELECT * FROM personal_events WHERE user_id=? AND id=? LIMIT 1', [v.userId, v.operation === 'create' ? (0, node_crypto_1.createHash)('sha256').update(`${v.userId}:${v.operationId}`).digest() : v.eventId ?? null]);
    const row = rows[0];
    const receipts = typeof row?.voice_mutation_receipts === 'string' ? JSON.parse(row.voice_mutation_receipts) : row?.voice_mutation_receipts;
    const saved = receipts?.[receipt(v)];
    if (!saved || saved.status !== 'committed' || saved.payload_hash !== payloadHash(v)
        || saved.user_id !== v.userId || saved.device_id !== v.deviceId || saved.session_id !== v.sessionId)
        return { status: 'UNKNOWN' };
    const event = (0, recurrence_1.eventSeriesRow)(row);
    const occurrence = v.occurrenceStart ? (0, recurrence_1.occurrenceExceptions)(event.recurrence_exceptions).overrides[v.occurrenceStart] : null;
    const actual = occurrence ? { ...row, ...occurrence } : row;
    const deleted = v.occurrenceStart ? occurrence?.cancelled === true : !!row.deleted_at;
    if (v.operation === 'delete' ? !deleted : !!row.deleted_at || actual.title !== v.title
        || +new Date(actual.start_at) !== +new Date(v.startsAt) || +new Date(actual.end_at) !== +new Date(v.endsAt)
        || row.timezone !== v.timezone
        || (v.description !== undefined && actual.description !== v.description)
        || (v.location !== undefined && actual.location !== v.location))
        return { status: 'UNKNOWN' };
    return { status: 'SUCCESS', execution_id: v.operationId, data: { id: String(row.id), replay: true } };
}
async function deleteCalendarTarget(conn, userId, row, scope, original, apply = false) {
    if (scope !== undefined && scope !== 'single' && scope !== 'series')
        throw new common_1.BadRequestException('Invalid deletion scope');
    const event = (0, recurrence_1.eventSeriesRow)(row);
    let state = (0, recurrence_1.occurrenceExceptions)(event.recurrence_exceptions);
    if (event.recurrence_rule) {
        if (!scope)
            throw new common_1.BadRequestException('Choose one occurrence or the whole series');
        if (scope === 'single') {
            if (!original)
                throw new common_1.BadRequestException('An immutable original occurrence is required');
            let selected;
            try {
                selected = (0, recurrence_1.originalOccurrence)(event, original);
            }
            catch {
                throw new common_1.ConflictException('Occurrence does not belong to this series');
            }
            state = { ...state, overrides: { ...state.overrides, [original]: { ...state.overrides[original],
                        start_at: selected.start_at, ...(selected.end_at ? { end_at: selected.end_at } : {}), cancelled: true } } };
            (0, recurrence_1.occurrenceExceptions)(state);
        }
        else if (original)
            throw new common_1.BadRequestException('A series deletion must not select one occurrence');
    }
    else if (original || scope === 'series')
        throw new common_1.BadRequestException('Target is not a recurring series');
    const reminders = await (0, reminder_storage_1.cancelEventReminders)(conn, userId, event, event.recurrence_rule && scope === 'single' ? original : undefined, apply);
    return { ...reminders, scope: scope ?? 'single', occurrence_start: original,
        ...(event.recurrence_rule && scope === 'single' ? { recurrence_exceptions: state } : {}) };
}
async function executeCalendarDelete(pool, userId, id, scope, original, expectedVersion, preview = false) {
    const c = await pool.getConnection();
    try {
        await c.beginTransaction();
        await c.execute('SELECT id FROM users WHERE id=? FOR UPDATE', [userId]);
        const [rows] = await c.execute('SELECT *,' + exports.eventVersionSql + ' AS version FROM personal_events WHERE id=? AND user_id=? FOR UPDATE', [id, userId]);
        if (!rows[0])
            throw new common_1.ConflictException('Calendar target not found or not owned');
        if (rows[0].recurrence_rule && !expectedVersion)
            throw new common_1.BadRequestException('Recurring deletion requires a version');
        if (expectedVersion && rows[0].version !== expectedVersion)
            throw new common_1.ConflictException('Calendar target changed; confirm again');
        const result = await deleteCalendarTarget(c, userId, rows[0], scope, original, !preview);
        if (!preview) {
            if (result.recurrence_exceptions)
                await c.execute('UPDATE personal_events SET recurrence_exceptions=?,updated_at=UTC_TIMESTAMP() WHERE id=? AND user_id=?', [JSON.stringify(result.recurrence_exceptions), id, userId]);
            else
                await c.execute("UPDATE personal_events SET status='cancelled',deleted_at=COALESCE(deleted_at,UTC_TIMESTAMP()),updated_at=UTC_TIMESTAMP() WHERE id=? AND user_id=?", [id, userId]);
            const [read] = await c.execute('SELECT deleted_at,recurrence_exceptions FROM personal_events WHERE id=? AND user_id=?', [id, userId]);
            if (!read[0] || (original ? (!!read[0].deleted_at || !(0, recurrence_1.occurrenceExceptions)(read[0].recurrence_exceptions).overrides[original]?.cancelled) : !read[0].deleted_at))
                throw new common_1.ConflictException('Calendar delete readback mismatch');
        }
        await c.commit();
        return { id, success: true, scope: result.scope, occurrence_start: original, queued_deliveries: result.queued_deliveries };
    }
    catch (error) {
        await c.rollback();
        throw error;
    }
    finally {
        c.release();
    }
}
const json = (value) => {
    try {
        return JSON.parse(value);
    }
    catch {
        throw new common_1.ConflictException('Invalid stored recurrence encoding');
    }
};
function expandConflictOccurrences(r, left, right, limit, complete = false) {
    if (!Number.isFinite(left.getTime()) || !Number.isFinite(right.getTime()) || right < left ||
        (r.recurrence_rule && right.getTime() === left.getTime()))
        throw new common_1.ConflictException('Calendar occurrence has no verified duration');
    try {
        (0, recurrence_1.occurrenceExceptions)(r.recurrence_exceptions);
    }
    catch {
        throw new common_1.ConflictException('Unsupported occurrence exception contract');
    }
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
    const normalized = (0, recurrence_1.eventSeriesRow)({ ...r, start_at: left, end_at: right });
    return (0, recurrence_1.expandRecurringEvents)([normalized], new Date(-8.64e15), new Date(limit)).map(o => ({
        startMs: Date.parse(o.start_at), endMs: Date.parse(o.end_at), original: o.original_start_at
    }));
}
function createConflictSnapshot(rows, start, end, recurrenceRule, timezone = 'UTC') {
    if (!Number.isFinite(start.getTime()) || !Number.isFinite(end.getTime()) || start >= end)
        throw new common_1.BadRequestException('Invalid calendar range');
    let proposed = [{ startMs: start.getTime(), endMs: end.getTime() }];
    if (recurrenceRule !== undefined) {
        try {
            new Intl.DateTimeFormat('en', { timeZone: timezone });
        }
        catch {
            throw new common_1.BadRequestException('Invalid calendar timezone');
        }
        proposed = expandConflictOccurrences({ id: 'candidate', title: '', status: 'scheduled',
            recurrence_rule: recurrenceRule, timezone }, start, end, 8.64e15, true);
        if (!proposed.length || proposed.some((slot, index) => index > 0 && slot.startMs < proposed[index - 1].endMs))
            throw new common_1.ConflictException('Invalid or overlapping proposed occurrences');
    }
    const hits = proposed.map(slot => (0, recurrence_1.overlappingOccurrences)(rows, new Date(slot.startMs), new Date(slot.endMs))
        .map(o => ({ id: o.occurrence_id, version: rows.find(row => String(row.id) === o.id).version })));
    const count = hits.filter(matches => matches.length > 0).length;
    const ratio = count / proposed.length;
    return { has_conflict: count > 0, conflicting_occurrences: count, total_occurrences: proposed.length,
        conflict_ratio: ratio, suggest_alternative: ratio > 0.3,
        conflict_version: recurrenceRule === undefined ? conflictVersion(hits[0]) :
            (0, node_crypto_1.createHash)('sha256').update(JSON.stringify([recurrenceRule, timezone, proposed, hits])).digest('hex') };
}
async function updateConflictSnapshot(conn, userId, id, start, end, scope, lock = false, original, changes = {}) {
    const [rows] = await conn.execute(`SELECT id,user_id,title,description,location,start_at,end_at,timezone,recurrence_rule,recurrence_exceptions,
      status,${exports.eventVersionSql} AS version FROM personal_events
     WHERE user_id=? AND deleted_at IS NULL ORDER BY id${lock ? ' FOR UPDATE' : ''}`, [userId]);
    const target = rows.find(r => String(r.id) === id);
    if (!target)
        throw new common_1.ConflictException('Calendar target unavailable');
    if (target.status !== 'scheduled')
        throw new common_1.ConflictException('Calendar target is not scheduled');
    let selected;
    if (target.recurrence_rule && scope === 'single' && original) {
        try {
            selected = (0, recurrence_1.originalOccurrence)((0, recurrence_1.eventSeriesRow)(target), original);
        }
        catch {
            throw new common_1.ConflictException('Original occurrence is not in the series');
        }
        if (selected.status === 'cancelled')
            throw new common_1.ConflictException('Cancelled occurrence cannot be updated');
    }
    else if (target.recurrence_rule && scope !== 'series')
        throw new common_1.ConflictException('A single occurrence needs its verified original start');
    if (original && !selected)
        throw new common_1.ConflictException('Occurrence does not belong to a recurring target');
    if (!target.recurrence_rule && scope === 'series')
        throw new common_1.ConflictException('Target is not a recurring series');
    const targetEvent = (0, recurrence_1.eventSeriesRow)(target);
    let projected = targetEvent;
    if (scope === 'series') {
        try {
            projected = (0, recurrence_1.projectSeries)(targetEvent, start, end, changes);
        }
        catch (error) {
            if (error instanceof Error && error.message === 'RECURRENCE_POLICY_REQUIRED')
                throw new common_1.ConflictException({ code: 'RECURRENCE_POLICY_REQUIRED', message: 'Choose keep or apply for existing overrides' });
            throw new common_1.ConflictException('Invalid recurrence projection');
        }
    }
    else if (selected) {
        const state = (0, recurrence_1.occurrenceExceptions)(target.recurrence_exceptions);
        projected = { ...targetEvent, recurrence_exceptions: { ...state, overrides: { ...state.overrides,
                    [original]: { ...state.overrides[original], start_at: start.toISOString(), end_at: end.toISOString() } } } };
    }
    const projectedRaw = { ...target, recurrence_exceptions: projected.recurrence_exceptions };
    const proposed = selected ? [{ startMs: start.getTime(), endMs: end.getTime() }] : scope === 'series' ?
        expandConflictOccurrences(projectedRaw, new Date(target.start_at), new Date(target.end_at), 8.64e15, true) : expandConflictOccurrences(target, start, end, 8.64e15, true);
    if (!proposed.length)
        throw new common_1.ConflictException('No occurrences in update scope');
    const limit = Math.max(...proposed.map(o => o.endMs));
    const others = rows.filter(r => r !== target && r.status === 'scheduled').flatMap(r => expandConflictOccurrences(r, new Date(r.start_at), new Date(r.end_at ?? r.start_at), limit));
    if (selected)
        others.push(...expandConflictOccurrences(target, new Date(target.start_at), new Date(target.end_at), limit)
            .filter(o => o.original !== original));
    const overlaps = (a, b) => a.startMs < b.endMs && b.startMs < a.endMs;
    const count = proposed.filter((a, i) => others.some(b => overlaps(a, b)) ||
        proposed.some((b, j) => i !== j && overlaps(a, b))).length;
    const base = target.recurrence_rule ? (0, recurrence_1.seriesTimes)(targetEvent) : { start_at: target.start_at, end_at: target.end_at };
    const changed = selected ? start.getTime() !== Date.parse(selected.start_at) :
        start.getTime() !== new Date(base.start_at).getTime() ||
            (scope === 'series' && changes.exceptionsPolicy === 'apply' && end.getTime() !== Date.parse(base.end_at));
    const reminderVersion = await (0, reminder_storage_1.eventReminderChanges)(conn, userId, id, start, changed, lock, false, target.recurrence_rule ? { event: targetEvent, projected, original } : undefined);
    return { has_conflict: count > 0, conflicting_occurrences: count, total_occurrences: proposed.length,
        conflict_ratio: count / proposed.length, suggest_alternative: count / proposed.length > 0.3,
        conflict_version: (0, node_crypto_1.createHash)('sha256').update(JSON.stringify([rows.map(r => [String(r.id), r.version]),
            proposed, scope ?? 'single', original, changes.exceptionsPolicy, reminderVersion])).digest('hex') };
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
            const [overlaps] = await c.execute('SELECT *,' + exports.eventVersionSql + ' AS version FROM personal_events WHERE user_id=? AND deleted_at IS NULL ORDER BY id FOR UPDATE', [v.userId]);
            const checked = createConflictSnapshot(overlaps, new Date(v.startsAt), new Date(v.endsAt), v.recurrenceRule, v.timezone);
            if (checked.conflict_version !== v.conflictVersion)
                throw new common_1.ConflictException({ code: 'CALENDAR_CONFLICT_CHANGED', message: 'Calendar conflicts changed; confirmation required again' });
            if (checked.has_conflict !== v.allowConflict)
                throw new common_1.ConflictException(checked.has_conflict
                    ? 'Calendar event conflicts with an existing event'
                    : 'Calendar conflict override no longer applies');
            const [r] = await c.query("INSERT INTO personal_events(user_id,title,start_at,end_at,timezone,recurrence_rule,voice_create_key,voice_mutation_receipts,created_at,updated_at) VALUES(?,?,?,?,?,?,?,JSON_OBJECT(?,JSON_OBJECT('user_id',?,'device_id',?,'session_id',?,'operation',?,'payload_hash',?,'status','committed')),UTC_TIMESTAMP(),UTC_TIMESTAMP())", [v.userId, v.title, mysqlDate(v.startsAt), mysqlDate(v.endsAt), v.timezone ?? 'UTC', v.recurrenceRule ?? null, k, receipt(v), v.userId, v.deviceId, v.sessionId, v.operation, hash]);
            id = String(r.insertId);
        }
        else {
            if (!id)
                throw new common_1.BadRequestException('eventId required');
            const [rows] = await c.execute('SELECT id,user_id,title,description,location,start_at,end_at,timezone,recurrence_rule,recurrence_exceptions,status,deleted_at,voice_mutation_receipts,' + exports.eventVersionSql + ' AS version FROM personal_events WHERE id=? AND user_id=? FOR UPDATE', [id, v.userId]);
            if (!rows[0] || (v.operation !== 'delete' && rows[0].deleted_at))
                throw new common_1.ConflictException('Event not found or not owned');
            if (rows[0].voice_mutation_receipts?.[receipt(v)]) {
                if (rows[0].voice_mutation_receipts[receipt(v)].payload_hash !== hash)
                    throw new common_1.ConflictException('Voice replay payload mismatch');
                await c.commit();
                return { id, replay: true, ...(v.operation === 'delete' ? { queued_deliveries: rows[0].voice_mutation_receipts[receipt(v)].queued_deliveries ?? 0 } : {}) };
            }
            if (rows[0].deleted_at || rows[0].version !== v.expectedVersion)
                throw new common_1.ConflictException('Calendar target changed; confirmation required again');
            if (v.operation === 'delete') {
                const result = await deleteCalendarTarget(c, v.userId, rows[0], v.editScope, v.occurrenceStart, true);
                const path = '$."' + receipt(v) + '"';
                const record = "voice_mutation_receipts=JSON_SET(COALESCE(voice_mutation_receipts,JSON_OBJECT()),?,JSON_OBJECT('user_id',?,'device_id',?,'session_id',?,'operation',?,'payload_hash',?,'status','committed','queued_deliveries',?)),updated_at=UTC_TIMESTAMP() WHERE id=? AND user_id=?";
                const args = [path, v.userId, v.deviceId, v.sessionId, v.operation, hash, result.queued_deliveries, id, v.userId];
                if (result.recurrence_exceptions)
                    await c.query('UPDATE personal_events SET recurrence_exceptions=?,' + record, [JSON.stringify(result.recurrence_exceptions), ...args]);
                else
                    await c.query("UPDATE personal_events SET status='cancelled',deleted_at=UTC_TIMESTAMP()," + record, args);
                await c.commit();
                return { id, replay: false, queued_deliveries: result.queued_deliveries };
            }
            if (v.operation === 'update') {
                const start = mysqlDate(v.startsAt), end = mysqlDate(v.endsAt);
                if (!start || !end || start >= end)
                    throw new common_1.BadRequestException('Invalid calendar range');
                const conflicts = await updateConflictSnapshot(c, v.userId, id, new Date(v.startsAt), new Date(v.endsAt), v.editScope, true, v.occurrenceStart, v);
                if (conflicts.conflict_version !== v.conflictVersion)
                    throw new common_1.ConflictException('Calendar conflicts changed; confirmation required again');
                if (conflicts.has_conflict !== (v.allowConflict === true))
                    throw new common_1.ConflictException('Explicit conflict consent is required');
                if (rows[0].recurrence_rule) {
                    const event = (0, recurrence_1.eventSeriesRow)(rows[0]), base = (0, recurrence_1.seriesTimes)(event);
                    let projected = event;
                    if (v.editScope === 'series')
                        projected = (0, recurrence_1.projectSeries)(event, new Date(v.startsAt), new Date(v.endsAt), v);
                    else {
                        const state = (0, recurrence_1.occurrenceExceptions)(event.recurrence_exceptions);
                        projected = { ...event, recurrence_exceptions: { ...state, overrides: { ...state.overrides,
                                    [v.occurrenceStart]: { ...state.overrides[v.occurrenceStart], start_at: new Date(v.startsAt).toISOString(), end_at: new Date(v.endsAt).toISOString() } } } };
                    }
                    const old = v.occurrenceStart ? (0, recurrence_1.originalOccurrence)(event, v.occurrenceStart).start_at : base.start_at;
                    const changed = Date.parse(old) !== Date.parse(v.startsAt) ||
                        (v.editScope === 'series' && v.exceptionsPolicy === 'apply' && Date.parse(base.end_at) !== Date.parse(v.endsAt));
                    await (0, reminder_storage_1.eventReminderChanges)(c, v.userId, id, new Date(v.startsAt), changed, true, true, { event, projected, original: v.occurrenceStart });
                }
                else {
                    const [current] = await c.execute('SELECT start_at FROM personal_events WHERE id=? AND user_id=?', [id, v.userId]);
                    await (0, reminder_storage_1.eventReminderChanges)(c, v.userId, id, new Date(v.startsAt), new Date(current[0].start_at).getTime() !== new Date(v.startsAt).getTime(), true, true);
                }
            }
            const path = '$."' + receipt(v) + '"';
            if (v.occurrenceStart) {
                if (v.timezone && v.timezone !== rows[0].timezone)
                    throw new common_1.BadRequestException('An occurrence inherits the series timezone');
                const existing = (0, recurrence_1.occurrenceExceptions)(rows[0].recurrence_exceptions);
                const exceptions = { ...existing, overrides: { ...existing.overrides } };
                const patch = { ...exceptions.overrides[v.occurrenceStart], start_at: new Date(v.startsAt).toISOString(), end_at: new Date(v.endsAt).toISOString(),
                    ...(v.title !== undefined ? { title: v.title } : {}), ...(v.description !== undefined ? { description: v.description } : {}), ...(v.location !== undefined ? { location: v.location } : {}) };
                exceptions.overrides[v.occurrenceStart] = patch;
                (0, recurrence_1.occurrenceExceptions)(exceptions);
                await c.query("UPDATE personal_events SET recurrence_exceptions=?,voice_mutation_receipts=JSON_SET(COALESCE(voice_mutation_receipts,JSON_OBJECT()),?,JSON_OBJECT('user_id',?,'device_id',?,'session_id',?,'operation',?,'payload_hash',?,'status','committed')),updated_at=UTC_TIMESTAMP() WHERE id=? AND user_id=?", [JSON.stringify(exceptions), path, v.userId, v.deviceId, v.sessionId, v.operation, hash, id, v.userId]);
            }
            else if (rows[0].recurrence_rule) {
                const projected = (0, recurrence_1.projectSeries)((0, recurrence_1.eventSeriesRow)(rows[0]), new Date(v.startsAt), new Date(v.endsAt), v);
                await c.query("UPDATE personal_events SET title=?,description=COALESCE(?,description),location=COALESCE(?,location),recurrence_exceptions=?,voice_mutation_receipts=JSON_SET(COALESCE(voice_mutation_receipts,JSON_OBJECT()),?,JSON_OBJECT('user_id',?,'device_id',?,'session_id',?,'operation',?,'payload_hash',?,'status','committed')),updated_at=UTC_TIMESTAMP() WHERE id=? AND user_id=?", [v.title, v.description ?? null, v.location ?? null, JSON.stringify(projected.recurrence_exceptions), path, v.userId, v.deviceId, v.sessionId, v.operation, hash, id, v.userId]);
            }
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