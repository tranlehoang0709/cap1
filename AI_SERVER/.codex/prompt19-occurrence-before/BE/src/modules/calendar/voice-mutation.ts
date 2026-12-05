import { createHash, createHmac, timingSafeEqual } from 'node:crypto';
import { BadRequestException, ConflictException, ForbiddenException } from '@nestjs/common';
import { Pool, PoolConnection, RowDataPacket } from 'mysql2/promise';
import { parseRecurrenceRule, generateOccurrenceStartMs } from '../personal-assistant/recurrence';
import { eventReminderChanges } from './reminder-storage';

export type VoiceMutation = { userId:string; deviceId:string; sessionId:string; operation:'create'|'update'|'delete'; operationId:string; eventId?:string; title?:string; startsAt?:string; endsAt?:string; timezone?:string; conflictVersion?:string; allowConflict?:boolean; editScope?:'single'|'series'; description?:string; location?:string };
export type SavedVoiceMutation = VoiceMutation & { expectedVersion?: string; conflictVersion?: string };
export const eventVersionSql = "SHA2(JSON_ARRAY(title,description,location,start_at,end_at,timezone,recurrence_rule,recurrence_exceptions,status,updated_at,deleted_at),256)";
export function conflictVersion(rows: {id: string; version: string}[]) {
  return createHash('sha256').update(JSON.stringify(rows.map(r => [String(r.id), r.version]))).digest('hex');
}
const mysqlDate=(s?:string)=>s?new Date(s).toISOString().slice(0,19).replace('T',' '):null;
export function payloadText(v:VoiceMutation){return JSON.stringify(v,Object.keys(v).sort());}
export function payloadHash(v:VoiceMutation){return createHash('sha256').update(payloadText(v)).digest('hex');}
export function verifyConfirmationProof(proof:string,v:VoiceMutation,secret:string){const expected=Buffer.from(createHmac('sha256',secret).update(payloadText(v)).digest('base64url'));const actual=Buffer.from(proof);if(!/^[A-Za-z0-9_-]{43,128}$/.test(proof)||actual.length!==expected.length||!timingSafeEqual(actual,expected))throw new ForbiddenException('Confirmation proof mismatch');}
const receipt=(v:VoiceMutation)=>createHash('sha256').update(`${v.operation}:${v.operationId}`).digest('hex');

export async function updateConflictSnapshot(conn: Pick<PoolConnection,'execute'>, userId:string,
  id:string, start:Date, end:Date, scope?:string, lock=false) {
  const [rows] = await conn.execute<RowDataPacket[]>(
    `SELECT id,title,description,location,start_at,end_at,timezone,recurrence_rule,recurrence_exceptions,
      status,${eventVersionSql} AS version FROM personal_events
     WHERE user_id=? AND deleted_at IS NULL ORDER BY id${lock ? ' FOR UPDATE' : ''}`, [userId]);
  const target = rows.find(r => String(r.id) === id);
  if (!target) throw new ConflictException('Calendar target unavailable');
  if (target.status !== 'scheduled') throw new ConflictException('Calendar target is not scheduled');
  const json = (value:string) => {
    try {return JSON.parse(value);} catch {throw new ConflictException('Invalid stored recurrence encoding');}
  };
  const exceptions = (r:RowDataPacket) => {
    const value = typeof r.recurrence_exceptions === 'string' ? json(r.recurrence_exceptions) : r.recurrence_exceptions;
    if (value && Object.keys(value).length) throw new ConflictException('Occurrence exception encoding is unsupported by the runtime contract');
  };
  const expand = (r:RowDataPacket, left:Date, right:Date, limit:number, complete=false) => {
    if (!Number.isFinite(left.getTime()) || !Number.isFinite(right.getTime()) || right < left ||
        (r.recurrence_rule && right.getTime() === left.getTime()))
      throw new ConflictException('Calendar occurrence has no verified duration');
    exceptions(r);
    if (!r.recurrence_rule) return [{startMs:left.getTime(),endMs:right.getTime()}];
    const raw = String(r.recurrence_rule).trim();
    let declaredUntil: unknown;
    if (!raw.startsWith('{')) {
      const tokens = raw.replace(/^RRULE:/i,'').toUpperCase().split(';');
      const keys = tokens.map(token=>token.split('=')[0]);
      if (new Set(keys).size !== keys.length || tokens.some(token =>
        !/^(?:FREQ|INTERVAL|COUNT|UNTIL|BYDAY)=.+$/.test(token)))
        throw new ConflictException('Unsupported recurrence option');
      for (const token of tokens) {
        const [key,value] = token.split('=');
        if (['COUNT','INTERVAL'].includes(key) && (!/^\d+$/.test(value) || !Number.isSafeInteger(Number(value)) || Number(value)<1))
          throw new ConflictException('Invalid recurrence integer');
        if (key==='BYDAY' && value.split(',').some(v=>!['MO','TU','WE','TH','FR','SA','SU'].includes(v)))
          throw new ConflictException('Unsupported recurrence weekday');
        if (key==='UNTIL') declaredUntil=value;
      }
    }
    if (raw.startsWith('{')) {
      const config = json(raw);
      if (Object.keys(config).some(k=>!['freq','interval','count','until','byweekday','timezone'].includes(k)))
        throw new ConflictException('Unsupported recurrence option');
      if ((config.count != null && (!Number.isSafeInteger(config.count) || config.count<1 || config.count>500)) ||
          (config.interval != null && (!Number.isSafeInteger(config.interval) || config.interval<1 || config.interval>365)))
        throw new ConflictException('Recurrence limits cannot be represented without truncation');
      declaredUntil=config.until;
      if (config.byweekday && (!Array.isArray(config.byweekday) || !config.byweekday.length ||
          config.byweekday.some((v:unknown)=>!['MO','TU','WE','TH','FR','SA','SU'].includes(String(v)))))
        throw new ConflictException('Unsupported recurrence weekday');
    }
    const rule = parseRecurrenceRule(r.recurrence_rule);
    if (!rule) throw new ConflictException('Unsupported recurrence rule');
    if (declaredUntil && !rule.until) throw new ConflictException('Invalid recurrence limit');
    if (rule.byweekday?.length && !['WEEKLY'].includes(rule.freq))
      throw new ConflictException('Weekday selection is only supported for weekly recurrence');
    if (complete && !rule.count && !rule.until) throw new ConflictException('A finite recurrence scope is required');
    const values = generateOccurrenceStartMs(left.getTime(),rule,limit,r.timezone);
    if (values.length >= 1999 || (complete && rule.count && !rule.until && values.length !== rule.count))
      throw new ConflictException('Recurrence expansion is incomplete');
    return values.map(v => ({startMs:v.startMs,endMs:v.startMs+right.getTime()-left.getTime()}));
  };
  if (target.recurrence_rule && scope !== 'series')
    throw new ConflictException('Choose whole series; isolated occurrence edits require an unavailable occurrence contract');
  if (!target.recurrence_rule && scope === 'series') throw new ConflictException('Target is not a recurring series');
  const proposed = expand(target,start,end,8.64e15,true);
  if (!proposed.length) throw new ConflictException('No occurrences in update scope');
  const limit = Math.max(...proposed.map(o => o.endMs));
  const others = rows.filter(r=>r!==target && r.status === 'scheduled').flatMap(r =>
    expand(r,new Date(r.start_at),new Date(r.end_at ?? r.start_at),limit));
  const overlaps = (a:{startMs:number;endMs:number},b:{startMs:number;endMs:number}) =>
    a.startMs < b.endMs && b.startMs < a.endMs;
  const count = proposed.filter((a,i) => others.some(b=>overlaps(a,b)) ||
    proposed.some((b,j)=>i!==j && overlaps(a,b))).length;
  const changed = start.getTime() !== new Date(target.start_at).getTime();
  const reminderVersion = await eventReminderChanges(conn,userId,id,start,changed,lock);
  return {has_conflict:count>0,conflicting_occurrences:count,total_occurrences:proposed.length,
    conflict_ratio:count/proposed.length,suggest_alternative:count/proposed.length>0.3,
    conflict_version:createHash('sha256').update(JSON.stringify([rows.map(r=>[String(r.id),r.version]),
      proposed,scope ?? 'single',reminderVersion])).digest('hex')};
}

export async function executeVoiceMutation(pool:Pool,v:SavedVoiceMutation){
  const c=await pool.getConnection(); const hash=payloadHash(v);
  try {
    await c.beginTransaction();
    await c.execute('SELECT id FROM users WHERE id=? FOR UPDATE',[v.userId]);
    let id=v.eventId??null;
    if(v.operation==='create'){
      const start = mysqlDate(v.startsAt), end = mysqlDate(v.endsAt);
      if (!start || !end || start >= end) throw new BadRequestException('Invalid calendar range');
      if (!/^[a-f0-9]{64}$/.test(v.conflictVersion ?? '') || typeof v.allowConflict !== 'boolean')
        throw new BadRequestException('Calendar conflict proof is required');
      const k=createHash('sha256').update(`${v.userId}:${v.operationId}`).digest();
      const [old]=await c.execute<any[]>('SELECT id,voice_mutation_receipts FROM personal_events WHERE user_id=? AND voice_create_key=? FOR UPDATE',[v.userId,k]);
      if(old[0]){
        if(old[0].voice_mutation_receipts?.[receipt(v)]?.payload_hash!==hash)throw new ConflictException('Voice replay payload mismatch');
        await c.commit(); return{id:String(old[0].id),replay:true};
      }
      const [overlaps]=await c.execute<any[]>(
        'SELECT id,' + eventVersionSql + ' AS version FROM personal_events WHERE user_id=? AND deleted_at IS NULL AND start_at < ? AND COALESCE(end_at,start_at) > ? ORDER BY id FOR UPDATE',
        [v.userId,end,start]);
      if (conflictVersion(overlaps) !== v.conflictVersion)
        throw new ConflictException('Calendar conflicts changed; confirmation required again');
      if ((overlaps.length > 0) !== v.allowConflict)
        throw new ConflictException(overlaps.length
          ? 'Calendar event conflicts with an existing event'
          : 'Calendar conflict override no longer applies');
      const [r]=await c.query<any>("INSERT INTO personal_events(user_id,title,start_at,end_at,timezone,voice_create_key,voice_mutation_receipts,created_at,updated_at) VALUES(?,?,?,?,?,?,JSON_OBJECT(?,JSON_OBJECT('user_id',?,'device_id',?,'session_id',?,'operation',?,'payload_hash',?,'status','committed')),UTC_TIMESTAMP(),UTC_TIMESTAMP())",[v.userId,v.title,mysqlDate(v.startsAt),mysqlDate(v.endsAt),v.timezone??'UTC',k,receipt(v),v.userId,v.deviceId,v.sessionId,v.operation,hash]);
      id=String(r.insertId);
    } else {
      if(!id)throw new BadRequestException('eventId required');
      const [rows]=await c.execute<any[]>('SELECT id,deleted_at,voice_mutation_receipts,' + eventVersionSql + ' AS version FROM personal_events WHERE id=? AND user_id=? FOR UPDATE',[id,v.userId]);
      if(!rows[0] || (v.operation!=='delete' && rows[0].deleted_at))throw new ConflictException('Event not found or not owned');
      if(rows[0].voice_mutation_receipts?.[receipt(v)]){
        if(rows[0].voice_mutation_receipts[receipt(v)].payload_hash!==hash)throw new ConflictException('Voice replay payload mismatch');
        await c.commit(); return{id,replay:true};
      }
      if (rows[0].deleted_at || rows[0].version !== v.expectedVersion)
        throw new ConflictException('Calendar target changed; confirmation required again');
      if (v.operation === 'update') {
        const start = mysqlDate(v.startsAt), end = mysqlDate(v.endsAt);
        if (!start || !end || start >= end) throw new BadRequestException('Invalid calendar range');
        const conflicts = await updateConflictSnapshot(c,v.userId,id,new Date(v.startsAt!),new Date(v.endsAt!),v.editScope,true);
        if (conflicts.conflict_version !== v.conflictVersion)
          throw new ConflictException('Calendar conflicts changed; confirmation required again');
        if (conflicts.has_conflict !== (v.allowConflict === true))
          throw new ConflictException('Explicit conflict consent is required');
        // Revalidated under the same transaction and event/reminder locks.
        const [current] = await c.execute<any[]>('SELECT start_at FROM personal_events WHERE id=? AND user_id=?',[id,v.userId]);
        await eventReminderChanges(c,v.userId,id,new Date(v.startsAt!),
          new Date(current[0].start_at).getTime() !== new Date(v.startsAt!).getTime(),true,true);
      }
      const path='$."'+receipt(v)+'"';
      if(v.operation==='delete')await c.query("UPDATE personal_events SET deleted_at=UTC_TIMESTAMP(),voice_mutation_receipts=JSON_SET(COALESCE(voice_mutation_receipts,JSON_OBJECT()),?,JSON_OBJECT('user_id',?,'device_id',?,'session_id',?,'operation',?,'payload_hash',?,'status','committed')),updated_at=UTC_TIMESTAMP() WHERE id=? AND user_id=?",[path,v.userId,v.deviceId,v.sessionId,v.operation,hash,id,v.userId]);
      else await c.query("UPDATE personal_events SET title=?,description=COALESCE(?,description),location=COALESCE(?,location),start_at=?,end_at=?,duration_minutes=TIMESTAMPDIFF(MINUTE,?,?),timezone=?,voice_mutation_receipts=JSON_SET(COALESCE(voice_mutation_receipts,JSON_OBJECT()),?,JSON_OBJECT('user_id',?,'device_id',?,'session_id',?,'operation',?,'payload_hash',?,'status','committed')),updated_at=UTC_TIMESTAMP() WHERE id=? AND user_id=?",[v.title,v.description??null,v.location??null,mysqlDate(v.startsAt),mysqlDate(v.endsAt),mysqlDate(v.startsAt),mysqlDate(v.endsAt),v.timezone??'UTC',path,v.userId,v.deviceId,v.sessionId,v.operation,hash,id,v.userId]);
    }
    await c.commit(); return{id,replay:false};
  } catch(e){await c.rollback();throw e;} finally{c.release();}
}
