import { BadRequestException, ConflictException } from '@nestjs/common';
import { createHash } from 'node:crypto';
import { PoolConnection, ResultSetHeader, RowDataPacket } from 'mysql2/promise';
import { eventSeriesRow, originalOccurrence, occurrenceExceptions, EventSeriesRow } from '../personal-assistant/recurrence';

// All channels use the same server-owned occurrence/delivery binding.
const bindingPath = `CONCAT('$.bindings."',CAST(r.id AS CHAR),'"')`;
export const reminderBindingSql = `(e.recurrence_rule IS NULL OR JSON_CONTAINS(
  JSON_EXTRACT(e.recurrence_exceptions,CONCAT(${bindingPath},'.delivery_ids')),JSON_QUOTE(CAST(d.id AS CHAR)))=1)`;
const originalSql = `JSON_UNQUOTE(JSON_EXTRACT(e.recurrence_exceptions,CONCAT(${bindingPath},'.original_start_at')))`;
export const reminderOccurrenceActiveSql = `(e.recurrence_rule IS NULL OR COALESCE(JSON_UNQUOTE(
  JSON_EXTRACT(e.recurrence_exceptions,CONCAT('$.overrides."',${originalSql},'".cancelled'))),'false')<>'true')`;
const instantSql = (value:string) => `STR_TO_DATE(${value},'%Y-%m-%dT%H:%i:%s.%fZ')`;
export const reminderStartSql = `IF(e.recurrence_rule IS NULL,e.start_at,COALESCE(
  ${instantSql(`JSON_UNQUOTE(JSON_EXTRACT(e.recurrence_exceptions,CONCAT('$.overrides."',${originalSql},'".start_at')))` )},
  TIMESTAMPADD(MICROSECOND,TIMESTAMPDIFF(MICROSECOND,e.start_at,COALESCE(
    ${instantSql("JSON_UNQUOTE(JSON_EXTRACT(e.recurrence_exceptions,'$.series.start_at'))")},e.start_at)),${instantSql(originalSql)})))`;

export function boundReminderEvent(event:Record<string,any>, reminderId:string, deliveryId?:string) {
  if (!event.recurrence_rule) return event;
  const binding=occurrenceExceptions(event?.recurrence_exceptions).bindings?.[reminderId];
  if (!binding || (deliveryId && !binding.delivery_ids.includes(deliveryId)))
    throw new ConflictException('Reminder occurrence/delivery binding is unavailable');
  const occurrence=originalOccurrence(eventSeriesRow(event),binding.original_start_at);
  return {...event,title:occurrence.title,start_at:occurrence.start_at,end_at:occurrence.end_at,
    original_start_at:binding.original_start_at};
}

type Channel = 'WEB' | 'VOICE' | 'BOTH';

export function reminderTitle(value: string): string {
  const title = value.trim().normalize('NFC');
  if (!title || [...title].length > 200) {
    throw new BadRequestException('Reminder title must contain between 1 and 200 characters');
  }
  return title;
}

export function reminderChannels(channel: Channel): ('WEB' | 'VOICE')[] {
  return channel === 'BOTH' ? ['WEB', 'VOICE'] : [channel];
}

export interface ReminderInsert {
  user_id: string;
  task_id: string | null;
  event_id: string | null;
  remind_at: Date;
  timezone: string;
  message: string;
  channel: Channel;
  device_id?: string | null;
  advance_minutes?: number;
  occurrence_start?: string;
}

function reminderInstant(instant: Date): Date {
  // The stored DATETIME has second precision. Round up to avoid sending early.
  return new Date(Math.ceil(instant.getTime() / 1000) * 1000);
}

export async function hasEquivalentReminder(conn: PoolConnection, input: ReminderInsert, excludeId?: string) {
  const channels = reminderChannels(input.channel);
  const [rows] = await conn.execute<RowDataPacket[]>(`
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
    LIMIT 1`, [input.user_id, input.task_id, input.event_id, excludeId ?? null, excludeId ?? null,input.occurrence_start ?? null,input.occurrence_start ?? null, reminderInstant(input.remind_at),
    reminderTitle(input.message), channels.length, ...channels]);
  return rows.length > 0;
}

export async function insertScheduledReminder(conn: PoolConnection, input: ReminderInsert) {
  const [result] = await conn.execute<ResultSetHeader>(`
    INSERT INTO personal_reminders
      (user_id,task_id,event_id,remind_at,title,timezone,advance_minutes)
    VALUES (?,?,?,?,?,?,?)`,
  [input.user_id, input.task_id, input.event_id, reminderInstant(input.remind_at),
    reminderTitle(input.message), input.timezone, input.advance_minutes ?? null]);
  const id = String(result.insertId);
  const deliveryIds:string[]=[];
  for (const channel of reminderChannels(input.channel)) {
    const device = channel === 'VOICE' ? input.device_id ?? null : null;
    const key = createHash('sha256').update(JSON.stringify(['pa02', id, channel, device])).digest('hex');
    const [delivery]=await conn.execute<ResultSetHeader>(`
      INSERT INTO reminder_deliveries (reminder_id,device_id,delivery_channel,idempotency_key)
      VALUES (?,?,?,?)`, [id, device, channel, key]);
    deliveryIds.push(String(delivery.insertId));
  }
  if (input.occurrence_start) {
    if (!input.event_id) throw new BadRequestException('Occurrence reminder requires an event');
    const [events]=await conn.execute<RowDataPacket[]>('SELECT * FROM personal_events WHERE id=? AND user_id=? AND deleted_at IS NULL FOR UPDATE',[input.event_id,input.user_id]);
    const event=events[0];
    if (!event || event.status!=='scheduled') throw new ConflictException('Occurrence event unavailable');
    const occurrence=originalOccurrence(eventSeriesRow(event),input.occurrence_start);
    if (occurrence.status!=='scheduled' || Date.parse(occurrence.start_at)<=Date.now() || input.remind_at.getTime()>Date.parse(occurrence.start_at))
      throw new ConflictException('Occurrence reminder time invalid');
    const previous=occurrenceExceptions(event.recurrence_exceptions);
    const state={...previous,bindings:{...previous.bindings,[id]:{original_start_at:input.occurrence_start,delivery_ids:deliveryIds}}};
    occurrenceExceptions(state);
    await conn.execute('UPDATE personal_events SET recurrence_exceptions=?,updated_at=UTC_TIMESTAMP() WHERE id=? AND user_id=?',
      [JSON.stringify(state),input.event_id,input.user_id]);
  }
  return id;
}

/** Preview and commit share the same locked snapshot; never rearm an attempted delivery. */
export async function eventReminderChanges(conn: Pick<PoolConnection, 'execute'>, userId: string,
  eventId: string, start: Date, changed: boolean, lock = false, apply = false,
  scope?:{event:EventSeriesRow;projected:EventSeriesRow;original?:string}, preserveFinished = false) {
  const [rows] = await conn.execute<RowDataPacket[]>(
    `SELECT * FROM personal_reminders WHERE user_id=? AND event_id=? ORDER BY id${lock ? ' FOR UPDATE' : ''}`,
    [userId, eventId]);
  const snapshots: unknown[] = [];
  for (const r of rows) {
    const [deliveries] = await conn.execute<RowDataPacket[]>(
      `SELECT * FROM reminder_deliveries WHERE reminder_id=? ORDER BY id${lock ? ' FOR UPDATE' : ''}`, [r.id]);
    snapshots.push([r, deliveries]);
    if (!changed || r.status === 'cancelled') continue;
    // Completed deliveries are immutable history, not a new reminder to schedule.
    if ((scope || preserveFinished) && deliveries.length && deliveries.every(d=>['delivered','acknowledged','cancelled'].includes(d.status)) &&
        deliveries.some(d=>['delivered','acknowledged'].includes(d.status))) continue;
    let effectiveStart=start;
    if (scope) {
      const binding=occurrenceExceptions(scope.event.recurrence_exceptions).bindings?.[String(r.id)];
      if (!binding) throw new ConflictException({code:'REMINDER_OCCURRENCE_UNBOUND',message:'Existing reminder has no verified occurrence binding'});
      if (scope.original && binding.original_start_at!==scope.original) continue;
      if (deliveries.some(d=>!binding.delivery_ids.includes(String(d.id))) ||
          binding.delivery_ids.some(id=>!deliveries.some(d=>String(d.id)===id)))
        throw new ConflictException('Reminder delivery binding changed');
      const old=originalOccurrence(scope.event,binding.original_start_at);
      const next=originalOccurrence(scope.projected,binding.original_start_at);
      if (old.start_at===next.start_at) continue;
      effectiveStart=new Date(next.start_at);
    }
    const due = r.advance_minutes == null ? new Date(r.remind_at) :
      new Date(effectiveStart.getTime() - Number(r.advance_minutes) * 60000);
    if (!Number.isFinite(due.getTime()) || (r.status !== 'disabled' && (due >= effectiveStart || due.getTime() <= Date.now())))
      throw new ConflictException({code:'REMINDER_TIME_INVALID',message:'Change the reminder time or disable it before moving the event'});
    if (due.getTime() === new Date(r.remind_at).getTime()) continue;
    if (['delivered','acknowledged'].includes(r.status) || !deliveries.length ||
        deliveries.some(d => d.attempt_count > 0 || ['queued','delivered','acknowledged'].includes(d.status)))
      throw new ConflictException({code:'REMINDER_DELIVERY_UNCERTAIN',message:'Reminder delivery attempted or outcome unknown; it cannot be rescheduled'});
    if (apply) {
      await conn.execute('UPDATE personal_reminders SET remind_at=?,updated_at=UTC_TIMESTAMP() WHERE id=? AND user_id=?',
        [due, r.id, userId]);
      // Both channels keep their IDs, idempotency keys, history and enabled/disabled state.
      if (r.status !== 'disabled') await conn.execute(
        `UPDATE reminder_deliveries SET status='pending',next_retry_at=NULL,last_error=NULL
         WHERE reminder_id=? AND attempt_count=0 AND status IN ('pending','failed')`, [r.id]);
    }
  }
  return createHash('sha256').update(JSON.stringify(snapshots)).digest('hex');
}

/** Cancellation changes eligibility only; queued and completed deliveries remain evidence. */
export async function cancelEventReminders(conn:Pick<PoolConnection,'execute'>,userId:string,event:EventSeriesRow|null,
  original?:string,apply=false, taskId?:string,serverPrefix?:string) {
  const [rows]=await conn.execute<RowDataPacket[]>(
    serverPrefix ? 'SELECT * FROM personal_reminders WHERE user_id=? AND task_id IS NULL AND event_id IS NULL AND title LIKE ? ORDER BY id FOR UPDATE'
      : taskId ? 'SELECT * FROM personal_reminders WHERE user_id=? AND task_id=? AND event_id IS NULL ORDER BY id FOR UPDATE'
      : 'SELECT * FROM personal_reminders WHERE user_id=? AND event_id=? ORDER BY id FOR UPDATE',
    [userId,serverPrefix ? serverPrefix+'%' : taskId ?? event!.id]);
  const bindings=occurrenceExceptions(event?.recurrence_exceptions).bindings ?? {};
  const selected:{row:RowDataPacket;deliveries:RowDataPacket[]}[]=[];
  for (const row of rows) {
    const [deliveries]=await conn.execute<RowDataPacket[]>('SELECT * FROM reminder_deliveries WHERE reminder_id=? ORDER BY id FOR UPDATE',[row.id]);
    const live=deliveries.some(d=>['pending','failed','queued','sent'].includes(d.status));
    if (original) {
      const binding=bindings[String(row.id)];
      if (!binding) {
        if (row.status!=='cancelled' && (live || !deliveries.length))
          throw new ConflictException({code:'REMINDER_OCCURRENCE_UNBOUND',message:'A live legacy reminder has no verified occurrence; nothing was cancelled'});
        continue;
      }
      if (binding.original_start_at!==original) continue;
      if (deliveries.some(d=>!binding.delivery_ids.includes(String(d.id))) ||
          binding.delivery_ids.some(id=>!deliveries.some(d=>String(d.id)===id)))
        throw new ConflictException('Reminder delivery binding changed');
    }
    selected.push({row,deliveries});
  }
  const queued=selected.reduce((n,s)=>n+s.deliveries.filter(d=>['queued','sent'].includes(d.status)).length,0);
  if (apply) for (const {row} of selected) {
    await conn.execute(`UPDATE personal_reminders SET status='cancelled',updated_at=UTC_TIMESTAMP()
      WHERE id=? AND user_id=? AND status NOT IN ('cancelled','delivered','acknowledged','completed')`,[row.id,userId]);
    await conn.execute(`UPDATE reminder_deliveries SET status='cancelled',next_retry_at=NULL
      WHERE reminder_id=? AND status IN ('pending','failed')`,[row.id]);
  }
  return {queued_deliveries:queued,reminder_ids:selected.map(s=>String(s.row.id)),
    delivery_version:createHash('sha256').update(JSON.stringify(selected)).digest('hex')};
}
