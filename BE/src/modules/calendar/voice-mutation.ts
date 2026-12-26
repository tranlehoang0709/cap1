import { createHash, createHmac, timingSafeEqual } from 'node:crypto';
import { BadRequestException, ConflictException, ForbiddenException } from '@nestjs/common';
import { Pool, PoolConnection, RowDataPacket } from 'mysql2/promise';
import { parseRecurrenceRule, generateOccurrenceStartMs, occurrenceExceptions, originalOccurrence, eventSeriesRow, expandRecurringEvents, overlappingOccurrences, projectSeries, SeriesChanges, seriesTimes } from '../personal-assistant/recurrence';
import { eventReminderChanges, cancelEventReminders } from './reminder-storage';

export type VoiceMutation = { recurrenceRule?:string; userId:string; deviceId:string; sessionId:string; operation:'create'|'update'|'delete'; operationId:string; eventId?:string; title?:string; startsAt?:string; endsAt?:string; timezone?:string; conflictVersion?:string; allowConflict?:boolean; editScope?:'single'|'series'; description?:string; location?:string; occurrenceStart?:string; exceptionsPolicy?:'keep'|'apply' };
export type SavedVoiceMutation = VoiceMutation & { recurrenceRule?: string; expectedVersion?: string; conflictVersion?: string; exceptionsPolicy?:'keep'|'apply' };
export const eventVersionSql = "SHA2(JSON_ARRAY(title,description,location,start_at,end_at,timezone,recurrence_rule,recurrence_exceptions,status,updated_at,deleted_at),256)";
export function conflictVersion(rows: {id: string; version: string}[]) {
  return createHash('sha256').update(JSON.stringify(rows.map(r => [String(r.id), r.version]))).digest('hex');
}
const mysqlDate=(s?:string)=>s?new Date(s).toISOString().slice(0,19).replace('T',' '):null;
export function payloadText(v:VoiceMutation){return JSON.stringify(v,Object.keys(v).sort());}
export function payloadHash(v:VoiceMutation){return createHash('sha256').update(payloadText(v)).digest('hex');}
export function verifyConfirmationProof(proof:string,v:VoiceMutation,secret:string){const expected=Buffer.from(createHmac('sha256',secret).update(payloadText(v)).digest('base64url'));const actual=Buffer.from(proof);if(!/^[A-Za-z0-9_-]{43,128}$/.test(proof)||actual.length!==expected.length||!timingSafeEqual(actual,expected))throw new ForbiddenException('Confirmation proof mismatch');}
const receipt=(v:VoiceMutation)=>createHash('sha256').update(`${v.operation}:${v.operationId}`).digest('hex');

export function voiceMutationInput(userId:string,deviceId:string,sessionId:string,scope:string,body:any):SavedVoiceMutation {
  const operation=scope.slice(6) as VoiceMutation['operation'];
  if (!['create','update','delete'].includes(operation)) throw new BadRequestException('Invalid operation');
  return {userId,deviceId,sessionId,operation,operationId:body.idempotency_key,
    ...(operation==='create' ? {recurrenceRule:body.recurrence_rule} : {eventId:body.event_id,expectedVersion:body.expected_version,
      editScope:body.edit_scope,occurrenceStart:body.occurrence_start}),
    title:body.title,startsAt:body.starts_at,endsAt:body.ends_at,timezone:body.timezone ?? (operation==='delete'?undefined:'UTC'),
    ...(operation==='delete' ? {} : {conflictVersion:body.conflict_version,allowConflict:body.allow_conflict}),
    ...(operation==='update' ? {description:body.description,location:body.location,exceptionsPolicy:body.exceptions_policy} : {})};
}

export async function readVoiceReceipt(pool:Pool,v:SavedVoiceMutation) {
  const [rows]=await pool.execute<RowDataPacket[]>(v.operation==='create'
    ? 'SELECT * FROM personal_events WHERE user_id=? AND voice_create_key=? LIMIT 1'
    : 'SELECT * FROM personal_events WHERE user_id=? AND id=? LIMIT 1',
    [v.userId,v.operation==='create' ? createHash('sha256').update(`${v.userId}:${v.operationId}`).digest() : v.eventId ?? null]);
  const row=rows[0];
  const receipts=typeof row?.voice_mutation_receipts==='string' ? JSON.parse(row.voice_mutation_receipts) : row?.voice_mutation_receipts;
  const saved=receipts?.[receipt(v)];
  if (!saved || saved.status!=='committed' || saved.payload_hash!==payloadHash(v)
      || saved.user_id!==v.userId || saved.device_id!==v.deviceId || saved.session_id!==v.sessionId)
    return {status:'UNKNOWN'};
  const event=eventSeriesRow(row);
  const occurrence=v.occurrenceStart ? occurrenceExceptions(event.recurrence_exceptions).overrides[v.occurrenceStart] : null;
  const actual=occurrence ? {...row,...occurrence} : row;
  const deleted=v.occurrenceStart ? occurrence?.cancelled===true : !!row.deleted_at;
  if (v.operation==='delete' ? !deleted : !!row.deleted_at || actual.title!==v.title
      || +new Date(actual.start_at)!==+new Date(v.startsAt!) || +new Date(actual.end_at)!==+new Date(v.endsAt!)
      || row.timezone!==v.timezone
      || (v.description!==undefined && actual.description!==v.description)
      || (v.location!==undefined && actual.location!==v.location)) return {status:'UNKNOWN'};
  return {status:'SUCCESS',execution_id:v.operationId,data:{id:String(row.id),replay:true}};
}

export async function deleteCalendarTarget(conn:Pick<PoolConnection,'execute'>,userId:string,row:Record<string,any>,
  scope?:'single'|'series',original?:string,apply=false) {
  if (scope!==undefined && scope!=='single' && scope!=='series') throw new BadRequestException('Invalid deletion scope');
  const event=eventSeriesRow(row);
  let state=occurrenceExceptions(event.recurrence_exceptions);
  if (event.recurrence_rule) {
    if (!scope) throw new BadRequestException('Choose one occurrence or the whole series');
    if (scope==='single') {
      if (!original) throw new BadRequestException('An immutable original occurrence is required');
      let selected:ReturnType<typeof originalOccurrence>;
      try {selected=originalOccurrence(event,original);} catch {throw new ConflictException('Occurrence does not belong to this series');}
      state={...state,overrides:{...state.overrides,[original]:{...state.overrides[original],
        start_at:selected.start_at,...(selected.end_at?{end_at:selected.end_at}:{}),cancelled:true}}};
      occurrenceExceptions(state);
    } else if (original) throw new BadRequestException('A series deletion must not select one occurrence');
  } else if (original || scope==='series') throw new BadRequestException('Target is not a recurring series');
  const reminders=await cancelEventReminders(conn,userId,event,event.recurrence_rule && scope==='single'?original:undefined,apply);
  return {...reminders,scope:scope ?? 'single',occurrence_start:original,
    ...(event.recurrence_rule && scope==='single'?{recurrence_exceptions:state}:{})};
}

/** Same transaction and storage contract for authenticated website and delegated voice DELETE. */
export async function executeCalendarDelete(pool:Pool,userId:string,id:string,scope?:'single'|'series',original?:string,
  expectedVersion?:string,preview=false) {
  const c=await pool.getConnection();
  try {
    await c.beginTransaction();await c.execute('SELECT id FROM users WHERE id=? FOR UPDATE',[userId]);
    const [rows]=await c.execute<RowDataPacket[]>('SELECT *,'+eventVersionSql+' AS version FROM personal_events WHERE id=? AND user_id=? FOR UPDATE',[id,userId]);
    if (!rows[0]) throw new ConflictException('Calendar target not found or not owned');
    if (rows[0].recurrence_rule && !expectedVersion) throw new BadRequestException('Recurring deletion requires a version');
    if (expectedVersion && rows[0].version!==expectedVersion) throw new ConflictException('Calendar target changed; confirm again');
    const result=await deleteCalendarTarget(c,userId,rows[0],scope,original,!preview);
    if (!preview) {
      if (result.recurrence_exceptions) await c.execute(
        'UPDATE personal_events SET recurrence_exceptions=?,updated_at=UTC_TIMESTAMP() WHERE id=? AND user_id=?',
        [JSON.stringify(result.recurrence_exceptions),id,userId]);
      else await c.execute("UPDATE personal_events SET status='cancelled',deleted_at=COALESCE(deleted_at,UTC_TIMESTAMP()),updated_at=UTC_TIMESTAMP() WHERE id=? AND user_id=?",[id,userId]);
      const [read]=await c.execute<RowDataPacket[]>('SELECT deleted_at,recurrence_exceptions FROM personal_events WHERE id=? AND user_id=?',[id,userId]);
      if (!read[0] || (original ? (!!read[0].deleted_at || !occurrenceExceptions(read[0].recurrence_exceptions).overrides[original]?.cancelled) : !read[0].deleted_at))
        throw new ConflictException('Calendar delete readback mismatch');
    }
    await c.commit();return {id,success:true as const,scope:result.scope,occurrence_start:original,queued_deliveries:result.queued_deliveries};
  } catch(error) {await c.rollback();throw error;} finally {c.release();}
}

  const json = (value:string) => {
    try {return JSON.parse(value);} catch {throw new ConflictException('Invalid stored recurrence encoding');}
  };
function expandConflictOccurrences(r:RowDataPacket, left:Date, right:Date, limit:number, complete=false) {
    if (!Number.isFinite(left.getTime()) || !Number.isFinite(right.getTime()) || right < left ||
        (r.recurrence_rule && right.getTime() === left.getTime()))
      throw new ConflictException('Calendar occurrence has no verified duration');
    try {occurrenceExceptions(r.recurrence_exceptions);} catch {throw new ConflictException('Unsupported occurrence exception contract');}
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
    const normalized = eventSeriesRow({...r,start_at:left,end_at:right});
    return expandRecurringEvents([normalized],new Date(-8.64e15),new Date(limit)).map(o=>({
      startMs:Date.parse(o.start_at),endMs:Date.parse(o.end_at!),original:o.original_start_at}));
  }

export function createConflictSnapshot(rows: RowDataPacket[], start: Date, end: Date,
  recurrenceRule?: string, timezone = 'UTC') {
  if (!Number.isFinite(start.getTime()) || !Number.isFinite(end.getTime()) || start >= end)
    throw new BadRequestException('Invalid calendar range');
  let proposed = [{startMs:start.getTime(),endMs:end.getTime()}];
  if (recurrenceRule !== undefined) {
    try { new Intl.DateTimeFormat('en', {timeZone:timezone}); }
    catch { throw new BadRequestException('Invalid calendar timezone'); }
    proposed = expandConflictOccurrences({id:'candidate',title:'',status:'scheduled',
      recurrence_rule:recurrenceRule,timezone} as RowDataPacket,start,end,8.64e15,true);
    if (!proposed.length || proposed.some((slot,index)=>index>0 && slot.startMs<proposed[index-1].endMs))
      throw new ConflictException('Invalid or overlapping proposed occurrences');
  }
  const overlaps = proposed.map(slot=>overlappingOccurrences(rows,new Date(slot.startMs),new Date(slot.endMs)));
  const hits = overlaps.map(matches=>matches.map(o=>({id:o.occurrence_id,version:rows.find(row=>String(row.id)===o.id)!.version})));
  const conflicts = overlaps.flatMap((matches,index)=>matches.map(o=>({
    event_id:o.id,occurrence_id:o.occurrence_id,title:o.title,starts_at:o.start_at,ends_at:o.end_at,timezone:o.timezone,
    proposed_starts_at:new Date(proposed[index].startMs).toISOString(),
    proposed_ends_at:new Date(proposed[index].endMs).toISOString()})));
  const count = hits.filter(matches=>matches.length>0).length;
  const ratio = count/proposed.length;
  return {conflicts,has_conflict:count>0,conflicting_occurrences:count,total_occurrences:proposed.length,
    conflict_ratio:ratio,suggest_alternative:ratio>0.3,
    conflict_version:recurrenceRule === undefined ? conflictVersion(hits[0]) :
      createHash('sha256').update(JSON.stringify([recurrenceRule,timezone,proposed,hits])).digest('hex')};
}

export async function updateConflictSnapshot(conn: Pick<PoolConnection,'execute'>, userId:string,
  id:string, start:Date, end:Date, scope?:string, lock=false, original?:string, changes:SeriesChanges={}) {
  const [rows] = await conn.execute<RowDataPacket[]>(
    `SELECT id,user_id,title,description,location,start_at,end_at,timezone,recurrence_rule,recurrence_exceptions,
      status,${eventVersionSql} AS version FROM personal_events
     WHERE user_id=? AND deleted_at IS NULL ORDER BY id${lock ? ' FOR UPDATE' : ''}`, [userId]);
  const target = rows.find(r => String(r.id) === id);
  if (!target) throw new ConflictException('Calendar target unavailable');
  if (target.status !== 'scheduled') throw new ConflictException('Calendar target is not scheduled');
  let selected:ReturnType<typeof originalOccurrence> | undefined;
  if (target.recurrence_rule && scope === 'single' && original) {
    try {selected=originalOccurrence(eventSeriesRow(target),original);} catch {throw new ConflictException('Original occurrence is not in the series');}
    if (selected.status==='cancelled') throw new ConflictException('Cancelled occurrence cannot be updated');
  } else if (target.recurrence_rule && scope !== 'series')
    throw new ConflictException('A single occurrence needs its verified original start');
  if (original && !selected) throw new ConflictException('Occurrence does not belong to a recurring target');
  if (!target.recurrence_rule && scope === 'series') throw new ConflictException('Target is not a recurring series');
  const targetEvent=eventSeriesRow(target);
  let projected=targetEvent;
  if (scope==='series') {
    try {projected=projectSeries(targetEvent,start,end,changes);} catch (error) {
      if (error instanceof Error && error.message==='RECURRENCE_POLICY_REQUIRED')
        throw new ConflictException({code:'RECURRENCE_POLICY_REQUIRED',message:'Choose keep or apply for existing overrides'});
      throw new ConflictException('Invalid recurrence projection');
    }
  } else if (selected) {
    const state=occurrenceExceptions(target.recurrence_exceptions);
    projected={...targetEvent,recurrence_exceptions:{...state,overrides:{...state.overrides,
      [original!]:{...state.overrides[original!],start_at:start.toISOString(),end_at:end.toISOString()}}}};
  }
  const projectedRaw={...target,recurrence_exceptions:projected.recurrence_exceptions};
  const proposed = selected ? [{startMs:start.getTime(),endMs:end.getTime()}] : scope==='series' ?
    expandConflictOccurrences(projectedRaw,new Date(target.start_at),new Date(target.end_at),8.64e15,true) : expandConflictOccurrences(target,start,end,8.64e15,true);
  if (!proposed.length) throw new ConflictException('No occurrences in update scope');
  const limit = Math.max(...proposed.map(o => o.endMs));
  const others = rows.filter(r=>r!==target && r.status === 'scheduled').flatMap(r =>
    expandConflictOccurrences(r,new Date(r.start_at),new Date(r.end_at ?? r.start_at),limit));
  if (selected) others.push(...expandConflictOccurrences(target,new Date(target.start_at),new Date(target.end_at),limit)
    .filter(o=>o.original!==original));
  const overlaps = (a:{startMs:number;endMs:number},b:{startMs:number;endMs:number}) =>
    a.startMs < b.endMs && b.startMs < a.endMs;
  const count = proposed.filter((a,i) => others.some(b=>overlaps(a,b)) ||
    proposed.some((b,j)=>i!==j && overlaps(a,b))).length;
  const base=target.recurrence_rule ? seriesTimes(targetEvent) : {start_at:target.start_at,end_at:target.end_at};
  const changed = selected ? start.getTime()!==Date.parse(selected.start_at) :
    start.getTime()!==new Date(base.start_at).getTime() ||
    (scope==='series' && changes.exceptionsPolicy==='apply' && end.getTime()!==Date.parse(base.end_at));
  const reminderVersion=await eventReminderChanges(conn,userId,id,start,changed,lock,false,
    target.recurrence_rule ? {event:targetEvent,projected,original} : undefined);
  return {has_conflict:count>0,conflicting_occurrences:count,total_occurrences:proposed.length,
    conflict_ratio:count/proposed.length,suggest_alternative:count/proposed.length>0.3,
    conflict_version:createHash('sha256').update(JSON.stringify([rows.map(r=>[String(r.id),r.version]),
      proposed,scope ?? 'single',original,changes.exceptionsPolicy,reminderVersion])).digest('hex')};
}

export type CalendarCreateQuota = {userId:string;deviceId:string;sessionId:string;expiresAt:string;maxCreates:number};
export async function executeVoiceMutation(pool:Pool,v:SavedVoiceMutation,quota?:CalendarCreateQuota){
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
      if (quota) {
        if (quota.userId!==v.userId || quota.deviceId!==v.deviceId || quota.sessionId!==v.sessionId
          || quota.maxCreates!==10 || !Number.isFinite(Date.parse(quota.expiresAt)) || Date.now()>=Date.parse(quota.expiresAt))
          throw new ForbiddenException('Calendar CREATE grant expired or mismatched');
        // The user row is locked above: quota check and insert serialize with
        // every other voice mutation for this owner. Replays returned earlier.
        const [used]=await c.execute<any[]>(`SELECT COUNT(*) AS used FROM personal_events
          WHERE user_id=? AND created_at>=UTC_TIMESTAMP()-INTERVAL 60 MINUTE
          AND voice_create_key IS NOT NULL
          AND JSON_SEARCH(voice_mutation_receipts,'one',?,NULL,'$.*.device_id') IS NOT NULL`,[v.userId,v.deviceId]);
        if (Number(used[0].used)>=quota.maxCreates) throw new ForbiddenException('Calendar CREATE test quota exhausted');
      }
      const [overlaps]=await c.execute<any[]>(
        'SELECT *,' + eventVersionSql + ' AS version FROM personal_events WHERE user_id=? AND deleted_at IS NULL ORDER BY id FOR UPDATE',
        [v.userId]);
      const checked=createConflictSnapshot(overlaps,new Date(v.startsAt!),new Date(v.endsAt!),v.recurrenceRule,v.timezone);
      if (checked.conflict_version !== v.conflictVersion)
        throw new ConflictException({code:'CALENDAR_CONFLICT_CHANGED',message:'Calendar conflicts changed; confirmation required again'});
      if (checked.has_conflict !== v.allowConflict)
        throw new ConflictException(checked.has_conflict
          ? 'Calendar event conflicts with an existing event'
          : 'Calendar conflict override no longer applies');
      const [r]=await c.query<any>("INSERT INTO personal_events(user_id,title,start_at,end_at,timezone,recurrence_rule,voice_create_key,voice_mutation_receipts,created_at,updated_at) VALUES(?,?,?,?,?,?,?,JSON_OBJECT(?,JSON_OBJECT('user_id',?,'device_id',?,'session_id',?,'operation',?,'payload_hash',?,'status','committed')),UTC_TIMESTAMP(),UTC_TIMESTAMP())",[v.userId,v.title,mysqlDate(v.startsAt),mysqlDate(v.endsAt),v.timezone??'UTC',v.recurrenceRule??null,k,receipt(v),v.userId,v.deviceId,v.sessionId,v.operation,hash]);
      id=String(r.insertId);
    } else {
      if(!id)throw new BadRequestException('eventId required');
      const [rows]=await c.execute<any[]>('SELECT id,user_id,title,description,location,start_at,end_at,timezone,recurrence_rule,recurrence_exceptions,status,deleted_at,voice_mutation_receipts,' + eventVersionSql + ' AS version FROM personal_events WHERE id=? AND user_id=? FOR UPDATE',[id,v.userId]);
      if(!rows[0] || (v.operation!=='delete' && rows[0].deleted_at))throw new ConflictException('Event not found or not owned');
      if(rows[0].voice_mutation_receipts?.[receipt(v)]){
        if(rows[0].voice_mutation_receipts[receipt(v)].payload_hash!==hash)throw new ConflictException('Voice replay payload mismatch');
        await c.commit(); return{id,replay:true,...(v.operation==='delete'?{queued_deliveries:rows[0].voice_mutation_receipts[receipt(v)].queued_deliveries ?? 0}:{})};
      }
      if (rows[0].deleted_at || rows[0].version !== v.expectedVersion)
        throw new ConflictException('Calendar target changed; confirmation required again');
      if (v.operation==='delete') {
        const result=await deleteCalendarTarget(c,v.userId,rows[0],v.editScope,v.occurrenceStart,true);
        const path='$."'+receipt(v)+'"';
        const record="voice_mutation_receipts=JSON_SET(COALESCE(voice_mutation_receipts,JSON_OBJECT()),?,JSON_OBJECT('user_id',?,'device_id',?,'session_id',?,'operation',?,'payload_hash',?,'status','committed','queued_deliveries',?)),updated_at=UTC_TIMESTAMP() WHERE id=? AND user_id=?";
        const args=[path,v.userId,v.deviceId,v.sessionId,v.operation,hash,result.queued_deliveries,id,v.userId];
        if (result.recurrence_exceptions) await c.query('UPDATE personal_events SET recurrence_exceptions=?,'+record,[JSON.stringify(result.recurrence_exceptions),...args]);
        else await c.query("UPDATE personal_events SET status='cancelled',deleted_at=UTC_TIMESTAMP(),"+record,args);
        await c.commit();return {id,replay:false,queued_deliveries:result.queued_deliveries};
      }
      if (v.operation === 'update') {
        const start = mysqlDate(v.startsAt), end = mysqlDate(v.endsAt);
        if (!start || !end || start >= end) throw new BadRequestException('Invalid calendar range');
        const conflicts = await updateConflictSnapshot(c,v.userId,id,new Date(v.startsAt!),new Date(v.endsAt!),v.editScope,true,v.occurrenceStart,v);
        if (conflicts.conflict_version !== v.conflictVersion)
          throw new ConflictException('Calendar conflicts changed; confirmation required again');
        if (conflicts.has_conflict !== (v.allowConflict === true))
          throw new ConflictException('Explicit conflict consent is required');
        // Revalidated under the same transaction and event/reminder locks.
        if (rows[0].recurrence_rule) {
          const event=eventSeriesRow(rows[0]),base=seriesTimes(event);
          let projected=event;
          if (v.editScope==='series') projected=projectSeries(event,new Date(v.startsAt!),new Date(v.endsAt!),v);
          else {
            const state=occurrenceExceptions(event.recurrence_exceptions);
            projected={...event,recurrence_exceptions:{...state,overrides:{...state.overrides,
              [v.occurrenceStart!]:{...state.overrides[v.occurrenceStart!],start_at:new Date(v.startsAt!).toISOString(),end_at:new Date(v.endsAt!).toISOString()}}}};
          }
          const old=v.occurrenceStart ? originalOccurrence(event,v.occurrenceStart).start_at : base.start_at;
          const changed=Date.parse(old)!==Date.parse(v.startsAt!) ||
            (v.editScope==='series' && v.exceptionsPolicy==='apply' && Date.parse(base.end_at)!==Date.parse(v.endsAt!));
          await eventReminderChanges(c,v.userId,id,new Date(v.startsAt!),changed,true,true,{event,projected,original:v.occurrenceStart});
        } else {
          const [current] = await c.execute<any[]>('SELECT start_at FROM personal_events WHERE id=? AND user_id=?',[id,v.userId]);
          await eventReminderChanges(c,v.userId,id,new Date(v.startsAt!),
            new Date(current[0].start_at).getTime() !== new Date(v.startsAt!).getTime(),true,true);
        }
      }
      const path='$."'+receipt(v)+'"';
      if (v.occurrenceStart) {
        if (v.timezone && v.timezone!==rows[0].timezone) throw new BadRequestException('An occurrence inherits the series timezone');
        const existing=occurrenceExceptions(rows[0].recurrence_exceptions);
        const exceptions={...existing,overrides:{...existing.overrides}};
        const patch={...exceptions.overrides[v.occurrenceStart],start_at:new Date(v.startsAt!).toISOString(),end_at:new Date(v.endsAt!).toISOString(),
          ...(v.title!==undefined?{title:v.title}:{}),...(v.description!==undefined?{description:v.description}:{}),...(v.location!==undefined?{location:v.location}:{})};
        exceptions.overrides[v.occurrenceStart]=patch;
        occurrenceExceptions(exceptions);
        await c.query("UPDATE personal_events SET recurrence_exceptions=?,voice_mutation_receipts=JSON_SET(COALESCE(voice_mutation_receipts,JSON_OBJECT()),?,JSON_OBJECT('user_id',?,'device_id',?,'session_id',?,'operation',?,'payload_hash',?,'status','committed')),updated_at=UTC_TIMESTAMP() WHERE id=? AND user_id=?",
          [JSON.stringify(exceptions),path,v.userId,v.deviceId,v.sessionId,v.operation,hash,id,v.userId]);
      } else if (rows[0].recurrence_rule) {
        const projected=projectSeries(eventSeriesRow(rows[0]),new Date(v.startsAt!),new Date(v.endsAt!),v);
        await c.query("UPDATE personal_events SET title=?,description=COALESCE(?,description),location=COALESCE(?,location),recurrence_exceptions=?,voice_mutation_receipts=JSON_SET(COALESCE(voice_mutation_receipts,JSON_OBJECT()),?,JSON_OBJECT('user_id',?,'device_id',?,'session_id',?,'operation',?,'payload_hash',?,'status','committed')),updated_at=UTC_TIMESTAMP() WHERE id=? AND user_id=?",
          [v.title,v.description??null,v.location??null,JSON.stringify(projected.recurrence_exceptions),path,v.userId,v.deviceId,v.sessionId,v.operation,hash,id,v.userId]);
      } else await c.query("UPDATE personal_events SET title=?,description=COALESCE(?,description),location=COALESCE(?,location),start_at=?,end_at=?,duration_minutes=TIMESTAMPDIFF(MINUTE,?,?),timezone=?,voice_mutation_receipts=JSON_SET(COALESCE(voice_mutation_receipts,JSON_OBJECT()),?,JSON_OBJECT('user_id',?,'device_id',?,'session_id',?,'operation',?,'payload_hash',?,'status','committed')),updated_at=UTC_TIMESTAMP() WHERE id=? AND user_id=?",[v.title,v.description??null,v.location??null,mysqlDate(v.startsAt),mysqlDate(v.endsAt),mysqlDate(v.startsAt),mysqlDate(v.endsAt),v.timezone??'UTC',path,v.userId,v.deviceId,v.sessionId,v.operation,hash,id,v.userId]);
    }
    await c.commit(); return{id,replay:false};
  } catch(e){await c.rollback();throw e;} finally{c.release();}
}
