import { createHash } from 'node:crypto';
import { BadRequestException, ConflictException, ServiceUnavailableException } from '@nestjs/common';
import { Pool, PoolConnection, ResultSetHeader, RowDataPacket } from 'mysql2/promise';
import type { CalendarRepository } from './calendar.repository';
import { localDate } from '../personal-assistant/recurrence';
import { syncPlanDeadlineWarnings } from './deadline-warning';

type ReadContext = CalendarRepository['listPlanningContext'];
export type PlanningConflictSnapshot = {
  fingerprint: string; conflict_version: string; conflicting_sessions: number; total_sessions: number;
};
export type PlanningCommitOptions = {
  preview?: boolean;
  binding?: {deviceId:string;sessionId:string};
  authorizeConflict?: (pendingId:string,snapshot:PlanningConflictSnapshot)=>void;
};

function invalid(): never {
  throw new BadRequestException('Invalid confirmed planning draft');
}

function date(value: unknown) {
  if (typeof value !== 'string' || !/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,3})?(Z|[+-]\d\d:\d\d)$/.test(value)) {
    return invalid();
  }
  const result = new Date(value);
  if (!Number.isFinite(result.getTime()) || result.getUTCMilliseconds()) return invalid();
  return result;
}

function text(value: unknown, max: number) {
  if (typeof value !== 'string' || !value.trim() || value.length > max || /[\p{Cc}\p{Cf}]/u.test(value)) return invalid();
  return value.trim();
}

function object(value: unknown, fields: string[]) {
  if (!value || typeof value !== 'object' || Array.isArray(value)
      || Object.keys(value).some(key => !fields.includes(key))) return invalid();
  return value as Record<string, unknown>;
}

function parse(input: unknown) {
  const body = object(input, ['confirmed', 'operation_id', 'revision', 'context_version',
    'title', 'goal', 'timezone', 'period_start', 'period_end', 'sessions']);
  const operationId = text(body.operation_id, 128);
  if (body.confirmed !== true || !/^[a-f0-9]{32}-[1-9]\d*$/.test(operationId)
      || !Number.isSafeInteger(body.revision) || !operationId.endsWith('-' + body.revision)
      || typeof body.context_version !== 'string' || !/^[a-f0-9]{64}$/.test(body.context_version)
      || !Array.isArray(body.sessions) || !body.sessions.length || body.sessions.length > 365) return invalid();
  const start = date(body.period_start), end = date(body.period_end);
  const zone = text(body.timezone, 80);
  try {
    new Intl.DateTimeFormat('en-CA', { timeZone: zone });
  } catch {
    return invalid();
  }
  const sessions = body.sessions.map(value => {
    const slot = object(value, ['title', 'starts_at', 'ends_at']);
    return { title: text(slot.title, 255), startsAt: date(slot.starts_at), endsAt: date(slot.ends_at) };
  });
  let cursor = start;
  for (const slot of sessions) {
    if (slot.startsAt < cursor || slot.startsAt >= slot.endsAt || slot.endsAt > end) return invalid();
    cursor = slot.endsAt;
  }
  return { operationId, revision: body.revision, contextVersion: body.context_version,
    title: text(body.title, 255), goal: text(body.goal, 500), zone, start, end, sessions,
    startDate: localDate(start,zone), endDate: localDate(end.getTime()-1,zone) };
}

async function layout(connection: PoolConnection) {
  // Read the deployed column names. The canonical 37-table bootstrap and the
  // current PA repository expose different plan/date and task/session columns.
  const [rows] = await connection.query<RowDataPacket[]>(
    `SELECT TABLE_NAME AS table_name, COLUMN_NAME AS column_name
     FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE()
       AND TABLE_NAME IN ('personal_plans', 'personal_tasks', 'personal_events')`);
  const has = (table: string, ...columns: string[]) => columns.every(column =>
    rows.some(row => row.table_name === table && row.column_name === column));
  const original = has('personal_plans', 'start_date', 'end_date', 'total_sessions');
  const current = has('personal_plans', 'start_at', 'target_end_at', 'confirmed_at');
  const taskNumber = has('personal_tasks', 'step_order') ? 'step_order'
    : has('personal_tasks', 'session_number') ? 'session_number' : null;
  if ((!original && !current) || !taskNumber) {
    throw new ServiceUnavailableException('Unsupported planning storage layout');
  }
  return { current, taskNumber, taskEvent: has('personal_tasks', 'event_id'),
    taskResult: has('personal_tasks', 'result'),
    eventPlan: has('personal_events', 'plan_id'), eventZone: has('personal_events', 'timezone') };
}

async function readback(connection:PoolConnection,userId:string,planId:string,proposal:ReturnType<typeof parse>,
  eventIds:string[],schema:Awaited<ReturnType<typeof layout>>) {
    const [storedPlans] = await connection.execute<RowDataPacket[]>(
      `SELECT title,goal,status,${schema.current ? 'start_at,target_end_at' : 'start_date,end_date'} FROM personal_plans WHERE user_id=? AND id=?`, [userId,planId]);
    const [storedTasks] = await connection.execute<RowDataPacket[]>(
      `SELECT ${schema.taskNumber} AS step,title,due_at,status,
         ${schema.taskEvent ? 'event_id' : schema.taskResult ? "JSON_UNQUOTE(JSON_EXTRACT(result,'$.pa06_event_id'))" : 'NULL'} AS linked_event
       FROM personal_tasks WHERE user_id=? AND plan_id=? ORDER BY ${schema.taskNumber}`, [userId,planId]);
    const [storedEvents] = await connection.execute<RowDataPacket[]>(
      `SELECT id,title,start_at,end_at,status FROM personal_events
       WHERE user_id=? AND id IN (${eventIds.map(()=>'?').join(',')})`, [userId,...eventIds]);
    const storedPlan = storedPlans[0];
    const dateColumn=(value:unknown)=>value instanceof Date ? localDate(value,'UTC') : String(value).slice(0,10);
    const storedStart=storedPlan && (schema.current ? +new Date(storedPlan.start_at) : dateColumn(storedPlan.start_date));
    const storedEnd=storedPlan && (schema.current ? +new Date(storedPlan.target_end_at) : dateColumn(storedPlan.end_date));
    if (storedPlan?.title!==proposal.title || storedPlan.goal!==proposal.goal || storedPlan.status!=='active'
        || storedStart!==(schema.current ? +proposal.start : proposal.startDate)
        || storedEnd!==(schema.current ? +proposal.end : proposal.endDate)
        || storedTasks.length!==proposal.sessions.length || storedEvents.length!==eventIds.length
        || proposal.sessions.some((slot,index)=>{
          const task=storedTasks[index];
          const event=storedEvents.find(row=>String(row.id)===eventIds[index]);
          return Number(task.step)!==index+1 || task.title!==slot.title || task.status!=='pending'
            || +new Date(task.due_at)!==+slot.endsAt || String(task.linked_event)!==eventIds[index]
            || !event || event.title!==slot.title || event.status!=='scheduled'
            || +new Date(event.start_at)!==+slot.startsAt || +new Date(event.end_at)!==+slot.endsAt;
        })) {
      throw new ConflictException('Planning commit readback mismatch');
    }
    return proposal.sessions.map((slot,index)=>({
      id:eventIds[index],title:slot.title,starts_at:slot.startsAt.toISOString(),ends_at:slot.endsAt.toISOString(),
    }));
}

export async function appendPlanningSessions(connection:PoolConnection,userId:string,planId:string,
  sessions:{title:string;startsAt:Date;endsAt:Date}[],zone:string,offset=0) {
    const schema=await layout(connection);
    const eventIds: string[] = [];
    for (const [index, slot] of sessions.entries()) {
      const [event] = await connection.execute<ResultSetHeader>(
        `INSERT INTO personal_events (user_id,title,start_at,end_at,status,created_at,updated_at${schema.eventPlan ? ',plan_id' : ''}${schema.eventZone ? ',timezone' : ''})
         VALUES (?, ?, ?, ?, 'scheduled', UTC_TIMESTAMP(), UTC_TIMESTAMP()${schema.eventPlan ? ',?' : ''}${schema.eventZone ? ',?' : ''})`,
        [userId, slot.title, slot.startsAt, slot.endsAt, ...(schema.eventPlan ? [planId] : []),
          ...(schema.eventZone ? [zone] : [])]);
      eventIds.push(String(event.insertId));
      const linkColumn = schema.taskEvent ? ',event_id' : schema.taskResult ? ',result' : '';
      const eventId = String(event.insertId);
      const linkValue = schema.taskEvent ? [eventId] : schema.taskResult
        ? [JSON.stringify({ pa06_event_id: eventId })] : [];
      await connection.execute(
        `INSERT INTO personal_tasks (user_id,plan_id,${schema.taskNumber},title,status,priority,progress_percent,due_at,created_at,updated_at${linkColumn})
         VALUES (?, ?, ?, ?, 'pending', 'MEDIUM', 0, ?, UTC_TIMESTAMP(), UTC_TIMESTAMP()${linkColumn ? ',?' : ''})`,
        [userId, planId, offset + index + 1, slot.title, slot.endsAt, ...linkValue]);
    }
    return eventIds;
}

export async function commitPlanningDraft(pool: Pool, readContext: ReadContext,
  userId: string, input: unknown, options:PlanningCommitOptions={}) {
  const {conflict_pending_id:pendingId,...body} = object(input, [
    'confirmed','operation_id','revision','context_version','title','goal','timezone',
    'period_start','period_end','sessions','conflict_pending_id',
  ]);
  if (pendingId!==undefined && (options.preview || typeof pendingId!=='string' ||
      !/^[a-f0-9-]{36}$/.test(pendingId) || !options.binding || !options.authorizeConflict)) return invalid();
  const proposal = parse(body);
  const { contextVersion, ...payload } = proposal;
  const fingerprint = createHash('sha256').update(JSON.stringify(payload)).digest('hex');
  const receiptFingerprint = pendingId===undefined ? fingerprint : createHash('sha256')
    .update(JSON.stringify([fingerprint,contextVersion,pendingId,options.binding])).digest('hex');
  const connection = await pool.getConnection();
  try {
    await connection.beginTransaction();
    const [owners] = await connection.execute<RowDataPacket[]>('SELECT id FROM users WHERE id=? FOR UPDATE', [userId]);
    if (!owners.length) throw new ConflictException('Planning owner is unavailable');
    const [receipts] = await connection.execute<RowDataPacket[]>(
      `SELECT entity_id, metadata FROM audit_logs
       WHERE actor_user_id = ? AND action = 'pa06.plan.commit' AND entity_type = 'personal_plan'
         AND JSON_UNQUOTE(JSON_EXTRACT(metadata, '$.operation_id')) = ? LIMIT 1 FOR UPDATE`,
      [userId, proposal.operationId]);
    if (receipts[0]) {
      const receipt = receipts[0].metadata;
      if (options.preview || receipt?.fingerprint !== receiptFingerprint)
        throw new ConflictException('Planning replay payload differs');
      if (receipt.binding && (receipt.binding.deviceId!==options.binding?.deviceId
          || receipt.binding.sessionId!==options.binding?.sessionId))
        throw new ConflictException('Planning replay session changed');
      await connection.commit();
      return { plan_id: String(receipts[0].entity_id), replay: true, events:receipt.events ?? [] };
    }

    const context = await readContext(userId, proposal.start, proposal.end, connection);
    if (context.version !== contextVersion) throw new ConflictException('Planning context changed');
    if (proposal.sessions[0].startsAt.getTime() <= Date.now()) throw new ConflictException('Planning slot is in the past');
    if (context.blockers.length) {
      throw new ConflictException('Calendar coverage is incomplete for this plan');
    }
    const overlaps = proposal.sessions.map(slot => context.occurrences
      .filter(row=>new Date(row.starts_at)<slot.endsAt && new Date(row.ends_at)>slot.startsAt)
      .map(row=>JSON.stringify([row.key,new Date(row.starts_at).toISOString(),new Date(row.ends_at).toISOString()]))
      .sort());
    const conflict:PlanningConflictSnapshot = {
      fingerprint,
      conflict_version:createHash('sha256').update(JSON.stringify([contextVersion,overlaps])).digest('hex'),
      conflicting_sessions:overlaps.filter(rows=>rows.length>0).length,
      total_sessions:proposal.sessions.length,
    };
    const goal = proposal.goal.toLocaleLowerCase('vi');
    if (context.plans.some(plan => !['completed', 'cancelled', 'canceled'].includes(plan.status)
        && [plan.goal, plan.title].some(value => typeof value === 'string' && value.trim().toLocaleLowerCase('vi') === goal))) {
      throw new ConflictException('A matching active plan already exists');
    }

    if (options.preview) {
      await connection.commit();
      return conflict;
    }
    if (conflict.conflicting_sessions) {
      if (!pendingId || !options.authorizeConflict)
        throw new ConflictException('Planning slot overlaps the current calendar');
      options.authorizeConflict(pendingId,conflict);
    } else if (pendingId) {
      throw new ConflictException('Planning conflicts changed');
    }
    const schema = await layout(connection);
    const [plan] = await connection.execute<ResultSetHeader>(schema.current
      ? `INSERT INTO personal_plans (user_id,title,goal,status,start_at,target_end_at,confirmed_at,created_at,updated_at)
         VALUES (?, ?, ?, 'active', ?, ?, UTC_TIMESTAMP(), UTC_TIMESTAMP(), UTC_TIMESTAMP())`
      : `INSERT INTO personal_plans (user_id,title,goal,status,start_date,end_date,total_sessions,created_at,updated_at)
         VALUES (?, ?, ?, 'active', ?, ?, ?, UTC_TIMESTAMP(), UTC_TIMESTAMP())`,
      schema.current ? [userId, proposal.title, proposal.goal, proposal.start, proposal.end]
        : [userId, proposal.title, proposal.goal, proposal.startDate, proposal.endDate, proposal.sessions.length]);
    const planId = String(plan.insertId);
    const eventIds = await appendPlanningSessions(connection,userId,planId,proposal.sessions,proposal.zone);
    const verifiedEvents = await readback(connection,userId,planId,proposal,eventIds,schema);
    await syncPlanDeadlineWarnings(connection,userId,{id:planId,user_id:userId,title:proposal.title,
      status:'active',target_end_at:proposal.end},new Date());
    await connection.execute(
      `INSERT INTO audit_logs (actor_user_id,action,entity_type,entity_id,metadata,occurred_at)
       VALUES (?, 'pa06.plan.commit', 'personal_plan', ?, JSON_OBJECT('operation_id', ?, 'fingerprint', ?,
         'event_ids', CAST(? AS JSON),'events',CAST(? AS JSON),'binding',CAST(? AS JSON)), UTC_TIMESTAMP())`,
      [userId, planId, proposal.operationId, receiptFingerprint, JSON.stringify(eventIds),JSON.stringify(verifiedEvents),
        JSON.stringify(options.binding ?? null)]);
    await connection.commit();
    return { plan_id: planId, replay: false,events:verifiedEvents };
  } catch (error) {
    await connection.rollback();
    throw error;
  } finally {
    connection.release();
  }
}

export async function readPlanningReceipt(pool:Pool,userId:string,input:Record<string,unknown>,binding:{deviceId:string;sessionId:string}) {
  const {conflict_pending_id:pendingId,...body}=input;
  const proposal=parse(body);
  const {contextVersion,...payload}=proposal;
  const fingerprint=createHash('sha256').update(JSON.stringify(payload)).digest('hex');
  const expected=pendingId===undefined ? fingerprint : createHash('sha256')
    .update(JSON.stringify([fingerprint,contextVersion,pendingId,binding])).digest('hex');
  const connection=await pool.getConnection();
  try {
    const [rows]=await connection.execute<RowDataPacket[]>(
      `SELECT entity_id, metadata FROM audit_logs WHERE actor_user_id=? AND action='pa06.plan.commit'
       AND entity_type='personal_plan' AND JSON_UNQUOTE(JSON_EXTRACT(metadata,'$.operation_id'))=? LIMIT 1`,
      [userId,proposal.operationId]);
    const receipt=typeof rows[0]?.metadata==='string' ? JSON.parse(rows[0].metadata) : rows[0]?.metadata;
    if (!receipt || receipt.fingerprint!==expected || !receipt.binding
        || receipt.binding.deviceId!==binding.deviceId || receipt.binding.sessionId!==binding.sessionId
        || !Array.isArray(receipt.event_ids) || receipt.event_ids.length!==proposal.sessions.length)
      return {status:'UNKNOWN'};
    const events=await readback(connection,userId,String(rows[0].entity_id),proposal,receipt.event_ids,await layout(connection));
    return {status:'SUCCESS',execution_id:proposal.operationId,data:{plan_id:String(rows[0].entity_id),replay:true,events}};
  } catch {return {status:'UNKNOWN'};}
  finally {connection.release();}
}
