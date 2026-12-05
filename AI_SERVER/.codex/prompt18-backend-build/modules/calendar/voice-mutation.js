"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.updateConflictSql = exports.eventVersionSql = void 0;
exports.conflictVersion = conflictVersion;
exports.payloadText = payloadText;
exports.payloadHash = payloadHash;
exports.verifyConfirmationProof = verifyConfirmationProof;
exports.executeVoiceMutation = executeVoiceMutation;
const node_crypto_1 = require("node:crypto");
const common_1 = require("@nestjs/common");
exports.eventVersionSql = "SHA2(JSON_ARRAY(title,description,start_at,end_at,timezone,recurrence_rule,updated_at,deleted_at),256)";
exports.updateConflictSql = ' FROM personal_events WHERE user_id=? AND id<>? AND deleted_at IS NULL AND start_at < ? AND COALESCE(end_at,start_at) > ? ORDER BY id';
function conflictVersion(rows) {
    return (0, node_crypto_1.createHash)('sha256').update(JSON.stringify(rows.map(r => [String(r.id), r.version]))).digest('hex');
}
const mysqlDate = (s) => s ? new Date(s).toISOString().slice(0, 19).replace('T', ' ') : null;
function payloadText(v) { return JSON.stringify(v, Object.keys(v).sort()); }
function payloadHash(v) { return (0, node_crypto_1.createHash)('sha256').update(payloadText(v)).digest('hex'); }
function verifyConfirmationProof(proof, v, secret) { const expected = Buffer.from((0, node_crypto_1.createHmac)('sha256', secret).update(payloadText(v)).digest('base64url')); const actual = Buffer.from(proof); if (!/^[A-Za-z0-9_-]{43,128}$/.test(proof) || actual.length !== expected.length || !(0, node_crypto_1.timingSafeEqual)(actual, expected))
    throw new common_1.ForbiddenException('Confirmation proof mismatch'); }
const receipt = (v) => (0, node_crypto_1.createHash)('sha256').update(`${v.operation}:${v.operationId}`).digest('hex');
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
                const [conflicts] = await c.execute('SELECT id,' + exports.eventVersionSql + ' AS version' + exports.updateConflictSql + ' FOR UPDATE', [v.userId, id, end, start]);
                if (conflicts.length && conflictVersion(conflicts) !== v.conflictVersion)
                    throw new common_1.ConflictException('Calendar conflicts changed; confirmation required again');
            }
            const path = '$."' + receipt(v) + '"';
            if (v.operation === 'delete')
                await c.query("UPDATE personal_events SET deleted_at=UTC_TIMESTAMP(),voice_mutation_receipts=JSON_SET(COALESCE(voice_mutation_receipts,JSON_OBJECT()),?,JSON_OBJECT('user_id',?,'device_id',?,'session_id',?,'operation',?,'payload_hash',?,'status','committed')),updated_at=UTC_TIMESTAMP() WHERE id=? AND user_id=?", [path, v.userId, v.deviceId, v.sessionId, v.operation, hash, id, v.userId]);
            else
                await c.query("UPDATE personal_events SET title=?,start_at=?,end_at=?,timezone=?,voice_mutation_receipts=JSON_SET(COALESCE(voice_mutation_receipts,JSON_OBJECT()),?,JSON_OBJECT('user_id',?,'device_id',?,'session_id',?,'operation',?,'payload_hash',?,'status','committed')),updated_at=UTC_TIMESTAMP() WHERE id=? AND user_id=?", [v.title, mysqlDate(v.startsAt), mysqlDate(v.endsAt), v.timezone ?? 'UTC', path, v.userId, v.deviceId, v.sessionId, v.operation, hash, id, v.userId]);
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