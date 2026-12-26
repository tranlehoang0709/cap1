import { NotFoundException, ConflictException } from '@nestjs/common';
import { hasEquivalentReminder, insertScheduledReminder, ReminderInsert } from './reminder-storage';
import { normalizeTimezone } from '../personal-assistant/recurrence';
import { Inject, Injectable } from '@nestjs/common';
import { recordReminderReceipt } from './reminder-receipt';
import { Pool, PoolConnection, RowDataPacket, ResultSetHeader } from 'mysql2/promise';
import { MYSQL_POOL } from '../../database/database.constants';
import { createConflictSnapshot, eventVersionSql, updateConflictSnapshot,executeCalendarDelete } from './voice-mutation';
import { createHash } from 'node:crypto';
import { planningOccurrences } from './planning-occurrences';
import { eventSeriesRow, expandRecurringEvents, overlappingOccurrences, seriesTimes, SeriesChanges } from '../personal-assistant/recurrence';

export interface CalendarEventRow extends RowDataPacket {
  id: string; user_id: string; title: string; description: string | null; starts_at: Date; ends_at: Date | null;
  timezone: string; recurrence_rule: string | null; created_at: Date; updated_at: Date;
}
export interface ReminderRow extends RowDataPacket {
  id: string; delivery_id?: string; user_id: string; calendar_event_id: string | null; device_id: string | null; message: string;
  remind_at: Date; timezone: string; status: string; attempt_count: number; next_attempt_at: Date | null;
  acknowledged_at: Date | null; last_error: string | null; created_at: Date; updated_at: Date;
}

@Injectable()
export class CalendarRepository {
  async deleteScoped(userId:string,id:string,scope?:'single'|'series',original?:string,version?:string,preview=false) {
    return executeCalendarDelete(this.pool,userId,id,scope,original,version,preview);
  }
  constructor(@Inject(MYSQL_POOL) private readonly pool: Pool) {}
  async executionReceipt(userId:string,deviceId:string,sessionId:string,scope:string,args:Record<string,unknown>) {
    if (scope==='planning.commit') {
      const {readPlanningReceipt}=await import('./planning-commit');
      return readPlanningReceipt(this.pool,userId,args,{deviceId,sessionId});
    }
    try {
      const {readVoiceReceipt,voiceMutationInput}=await import('./voice-mutation');
      return await readVoiceReceipt(this.pool,voiceMutationInput(userId,deviceId,sessionId,scope,args));
    } catch {return {status:'UNKNOWN'};}
  }
  async executeVoiceMutation(input: import('./voice-mutation').SavedVoiceMutation, quota?: import('./voice-mutation').CalendarCreateQuota) {
    return import('./voice-mutation').then(({ executeVoiceMutation }) => executeVoiceMutation(this.pool, input, quota));
  }

  async overlaps(userId: string, startsAt: Date, endsAt: Date, excludeId?: string): Promise<boolean> {
    const [rows] = await this.pool.execute<RowDataPacket[]>(
      'SELECT * FROM personal_events WHERE user_id=? AND deleted_at IS NULL ORDER BY id', [userId],
    );
    return overlappingOccurrences(rows,startsAt,endsAt,excludeId).length > 0;
  }

  async voiceEventState(userId: string, id: string) {
    const [rows] = await this.pool.execute<RowDataPacket[]>(
      `SELECT CAST(id AS CHAR) AS id, title, start_at AS starts_at, end_at AS ends_at, timezone,
        status, recurrence_rule, recurrence_exceptions, description, location, deleted_at, ${eventVersionSql} AS version
        FROM personal_events WHERE user_id=? AND id=? LIMIT 1`, [userId, id]);
    const row=rows[0];
    if (row?.recurrence_rule) {const base=seriesTimes(eventSeriesRow(row));return {...row,starts_at:base.start_at,ends_at:base.end_at};}
    return row ?? null;
  }

  async voiceUpdateConflict(userId: string, id: string, start: Date, end: Date, scope?: string, original?:string, changes:SeriesChanges={}) {
    return updateConflictSnapshot(this.pool,userId,id,start,end,scope,false,original,changes);
  }

  async voiceCreateConflict(userId: string, start: Date, end: Date, recurrenceRule?:string, timezone?:string) {
    const [rows] = await this.pool.execute<(RowDataPacket & {id:string; version:string})[]>(
      'SELECT *,' + eventVersionSql + ' AS version FROM personal_events WHERE user_id=? AND deleted_at IS NULL ORDER BY id',
      [userId]);
    return createConflictSnapshot(rows,start,end,recurrenceRule,timezone);
  }

  async listEvents(userId: string, from?: Date, to?: Date, voice = false): Promise<CalendarEventRow[]> {
    const clauses = ['user_id = ?']; const values: unknown[] = [userId];
    if (from) { clauses.push('(recurrence_rule IS NOT NULL OR end_at > ? OR (end_at IS NULL AND start_at >= ?))'); values.push(from, from); }
    if (to) { clauses.push('(recurrence_rule IS NOT NULL OR start_at < ?)'); values.push(to); }
    const version = ', status, location, recurrence_exceptions, ' + eventVersionSql + ' AS version';
    const [rows] = await this.pool.execute<CalendarEventRow[]>(`SELECT id,user_id,title,description,start_at AS starts_at,end_at AS ends_at,timezone,recurrence_rule,created_at,updated_at${version} FROM personal_events WHERE ${clauses.join(' AND ')} AND deleted_at IS NULL ORDER BY start_at ASC, id ASC`, values as never[]);
    // No range means a series selector; dated reads expand the same engine used by the website.
    if (!from && !to && (voice || !rows.some(r=>r.recurrence_rule || r.recurrence_exceptions)))
      return rows.map(r=>{if(!r.recurrence_rule)return r;const base=seriesTimes(eventSeriesRow(r));return {...r,starts_at:new Date(base.start_at),ends_at:new Date(base.end_at)};});
    const left=from ?? new Date(Date.now()-30*86400000),right=to ?? new Date(Date.now()+90*86400000);
    return expandRecurringEvents(rows.map(eventSeriesRow),left,right).filter(o=>
      new Date(o.start_at)<right && new Date(o.end_at ?? o.start_at)>left).map(o=>({
      ...o,starts_at:new Date(o.start_at),ends_at:o.end_at ? new Date(o.end_at):null,
      recurrence_rule:rows.find(r=>String(r.id)===o.id)?.recurrence_rule ?? null,
      version:rows.find(r=>String(r.id)===o.id)?.version,
      created_at:new Date(o.created_at || 0),updated_at:new Date(o.updated_at || 0),
      master:((r)=>r && ({title:r.title,description:r.description,location:r.location,
        starts_at:seriesTimes(eventSeriesRow(r)).start_at,ends_at:seriesTimes(eventSeriesRow(r)).end_at}))(rows.find(r=>String(r.id)===o.id)),
    })) as CalendarEventRow[];
  }

  async listAssistantTasks(userId: string, mode: 'date'|'overdue'|'incomplete', from?: Date, to?: Date) {
    const clauses = ['user_id = ?', 'deleted_at IS NULL']; const values: unknown[] = [userId];
    if (mode === 'overdue') {
      clauses.push("status NOT IN ('completed','cancelled')", 'due_at IS NOT NULL', 'due_at < UTC_TIMESTAMP()');
    } else if (mode === 'incomplete') {
      clauses.push("status NOT IN ('completed','cancelled')");
    } else {
      clauses.push("status NOT IN ('completed','cancelled')");
      if (from) { clauses.push('due_at >= ?'); values.push(from); }
      if (to) { clauses.push('due_at < ?'); values.push(to); }
    }
    const [rows] = await this.pool.execute<RowDataPacket[]>(
      `SELECT id,user_id,title,priority,status,progress_percent,due_at,completed_at
       FROM personal_tasks WHERE ${clauses.join(' AND ')} ORDER BY due_at IS NULL,due_at,id`, values as never[]);
    return rows;
  }

  async getAssistantTaskReport(userId: string, from: Date, to: Date) {
    const [rows] = await this.pool.execute<RowDataPacket[]>(
      `SELECT id,user_id,title,priority,status,progress_percent,due_at,completed_at
       FROM personal_tasks WHERE user_id = ? AND deleted_at IS NULL AND due_at >= ? AND due_at < ?
       ORDER BY due_at,id`, [userId, from, to]);
    const items = rows.map(row => ({ ...row, id: String(row.id), user_id: String(row.user_id) }));
    const completed = rows.filter(row => String(row.status) === 'completed').length;
    const total = rows.length;
    return { items, total_tasks: total, completed_tasks: completed,
      incomplete_tasks: total - completed,
      completion_percent: total ? Math.round(completed * 100 / total) : 0 };
  }

  async listAssistantPlanProgress(userId: string) {
    const [plans] = await this.pool.execute<RowDataPacket[]>(
      `SELECT p.id,p.user_id,p.title,p.goal,p.description,p.status,p.start_at,p.target_end_at,
              COUNT(t.id) AS total_sessions,
              COALESCE(SUM(t.status = 'completed'),0) AS completed_sessions
       FROM personal_plans p LEFT JOIN personal_tasks t ON t.plan_id=p.id AND t.user_id=p.user_id
       WHERE p.user_id=? GROUP BY p.id ORDER BY p.id DESC`, [userId]);
    return plans.map(row => {
      const total=Number(row.total_sessions??0), completed=Number(row.completed_sessions??0);
      return { ...row, id:String(row.id), user_id:String(row.user_id), total_sessions:total,
        completed_sessions:completed, remaining_sessions:Math.max(0,total-completed),
        progress_percent:total?Math.round(completed*100/total):0 };
    });
  }

  async listPlanningContext(userId: string, from: Date, to: Date, connection?: PoolConnection) {
    const executor = connection ?? this.pool;
    const lock = connection ? ' FOR UPDATE' : '';
    const [events] = await executor.execute<RowDataPacket[]>(
      `SELECT e.* FROM personal_events e WHERE e.user_id = ?
       ORDER BY e.start_at, e.id${lock}`, [userId]);
    const [tasks] = await executor.execute<RowDataPacket[]>(
      `SELECT t.* FROM personal_tasks t
       WHERE t.user_id = ?
       ORDER BY t.due_at, t.id${lock}`, [userId]);
    const [plans] = await executor.execute<RowDataPacket[]>(
      `SELECT p.* FROM personal_plans p WHERE p.user_id = ? ORDER BY p.id${lock}`, [userId]);
    const links = new Map<string, string>();
    const linksByStep = new Map<string, string>();
    const taskLinks = new Map<string, string>();
    const planIds = new Set(plans.filter(row => !row.deleted_at).map(row => String(row.id)));
    const eventIds = new Set(events.map(row => String(row.id)));
    const removedSteps = new Set<string>();
    const currentSteps = new Set<string>();
    const explicitSteps = new Set<string>();
    for (const row of tasks) {
      const planId = String(row.plan_id);
      const step = row.step_order ?? row.session_number;
      if (!planIds.has(planId) || step == null) continue;
      const key = `${planId}:${step}`;
      if (row.deleted_at || row.status === 'cancelled') {
        removedSteps.add(key);
        continue;
      }
      if (currentSteps.has(key)) removedSteps.add(key);
      currentSteps.add(key);
      const eventId = row.result?.pa06_event_id;
      if (eventId !== undefined) explicitSteps.add(key);
      if (typeof eventId === 'string' && eventIds.has(eventId)) {
        links.set(eventId, planId);
        taskLinks.set(String(row.id), eventId);
      }
    }
    if (events.length && !('plan_id' in events[0]) && plans.length) {
      const [receipts] = await executor.execute<RowDataPacket[]>(
        `SELECT entity_id, metadata FROM audit_logs WHERE actor_user_id = ?
         AND action = 'pa06.plan.commit' AND entity_type = 'personal_plan' ORDER BY id${lock}`, [userId]);
      for (const row of receipts) {
        const planId = String(row.entity_id);
        if (!planIds.has(planId) || !Array.isArray(row.metadata?.event_ids)) continue;
        for (const [index, eventId] of row.metadata.event_ids.entries()) {
          const key = `${planId}:${index + 1}`;
          if (typeof eventId !== 'string' || !eventIds.has(eventId) ||
              linksByStep.has(key) || explicitSteps.has(key) || links.has(eventId) || removedSteps.has(key)) continue;
          links.set(eventId, planId);
          linksByStep.set(key, eventId);
        }
      }
    }
    const context = {
      events: events.filter(row => row.recurrence_rule || row.recurrence_exception ||
        row.recurrence_exceptions != null || row.plan_id != null || links.has(String(row.id)) ||
        new Date(row.start_at) < to).map(row => ({
        id: String(row.id), user_id: String(row.user_id),
        plan_id: row.plan_id == null ? links.get(String(row.id)) ?? null : String(row.plan_id),
        starts_at: row.start_at, ends_at: row.end_at, timezone: row.timezone,
        status: row.status, deleted_at: row.deleted_at, recurrence_rule: row.recurrence_rule,
        series_id: row.series_id, recurrence_index: row.recurrence_index,
        recurrence_exception: row.recurrence_exception,
        recurrence_exceptions: row.recurrence_exceptions,
      })),
      tasks: tasks.filter(row => !row.deleted_at && !['completed', 'cancelled'].includes(row.status)).map(row => ({
        id: String(row.id), user_id: String(row.user_id), title: row.title,
        plan_id: row.plan_id == null ? null : String(row.plan_id),
        event_id: row.event_id == null
          ? taskLinks.get(String(row.id)) ?? linksByStep.get(`${row.plan_id}:${row.step_order ?? row.session_number}`) ?? null
          : String(row.event_id),
        priority: row.priority, status: row.status, progress_percent: row.progress_percent,
        due_at: row.due_at, remaining_minutes: row.remaining_minutes ?? null,
      })),
      plans: plans.filter(row => !row.deleted_at).map(row => ({
        id: String(row.id), user_id: String(row.user_id), title: row.title, goal: row.goal,
        status: row.status, start_at: row.start_at ?? row.start_date,
        target_end_at: row.target_end_at ?? row.end_date,
      })),
    };
    const version = createHash('sha256').update(JSON.stringify(context)).digest('hex');
    return { ...context, ...planningOccurrences(context.events, from, to), version };
  }

  async commitPlanningDraft(userId: string, input: unknown,
    options?: import('./planning-commit').PlanningCommitOptions) {
    const { commitPlanningDraft } = await import('./planning-commit');
    return commitPlanningDraft(this.pool, this.listPlanningContext.bind(this), userId, input, options);
  }

  async findEvent(userId: string, id: string): Promise<CalendarEventRow | null> {
    const [rows] = await this.pool.execute<CalendarEventRow[]>('SELECT id,user_id,title,description,start_at AS starts_at,end_at AS ends_at,timezone,recurrence_rule,created_at,updated_at FROM personal_events WHERE user_id = ? AND id = ? AND deleted_at IS NULL LIMIT 1', [userId, id]);
    return rows[0] ?? null;
  }

  async createEvent(userId: string, data: Record<string, unknown>): Promise<string> {
    const [result] = await this.pool.execute<ResultSetHeader>(
      `INSERT INTO personal_events (user_id,title,description,start_at,end_at,timezone,recurrence_rule,created_at,updated_at)
       VALUES (?,?,?,?,?,?,?,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)`,
      [userId, data.title, data.description ?? null, data.starts_at, data.ends_at, data.timezone ?? 'UTC', data.recurrence_rule ?? null] as never[],
    );
    return String(result.insertId);
  }

  /**
   * Serialize calendar writes per user using the existing users row.  This
   * closes the check-then-insert race without adding a table or index.
   * Idempotency remains deliberately gated until a persistent key can be
   * stored in the fixed schema.
   */
  async createEventAtomic(userId: string, data: Record<string, unknown>): Promise<string> {
    const connection = await this.pool.getConnection();
    try {
      await connection.beginTransaction();
      await connection.execute('SELECT id FROM users WHERE id = ? FOR UPDATE', [userId]);
      const [rows] = await connection.query<RowDataPacket[]>(
        'SELECT * FROM personal_events WHERE user_id=? AND deleted_at IS NULL ORDER BY id FOR UPDATE',
        [userId],
      );
      if (overlappingOccurrences(rows,data.starts_at as Date,data.ends_at as Date).length > 0) {
        const error = new Error('CALENDAR_CONFLICT');
        (error as Error & { code?: string }).code = 'CALENDAR_CONFLICT';
        throw error;
      }
      const [result] = await connection.execute<ResultSetHeader>(
        `INSERT INTO personal_events (user_id,title,description,start_at,end_at,timezone,recurrence_rule,created_at,updated_at)
         VALUES (?,?,?,?,?,?,?,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)`,
        [userId, data.title, data.description ?? null, data.starts_at, data.ends_at, data.timezone ?? 'UTC', data.recurrence_rule ?? null] as never[],
      );
      await connection.commit();
      return String(result.insertId);
    } catch (error) {
      await connection.rollback();
      throw error;
    } finally {
      connection.release();
    }
  }

  async updateEvent(userId: string, id: string, data: Record<string, unknown>): Promise<void> {
    await this.pool.execute(
      `UPDATE personal_events SET title=?,description=?,start_at=?,end_at=?,timezone=?,recurrence_rule=?,updated_at=CURRENT_TIMESTAMP WHERE user_id=? AND id=? AND deleted_at IS NULL`,
      [data.title, data.description ?? null, data.starts_at, data.ends_at, data.timezone ?? 'UTC', data.recurrence_rule ?? null, userId, id] as never[],
    );
    if (data.starts_at instanceof Date) {
      await this.pool.execute(
        `UPDATE personal_reminders
         SET remind_at = DATE_SUB(?, INTERVAL advance_minutes MINUTE), updated_at = UTC_TIMESTAMP()
         WHERE user_id = ? AND event_id = ? AND advance_minutes IS NOT NULL AND status IN ('scheduled','pending')`,
        [data.starts_at, userId, id] as never[],
      );
    }
  }


  async ownsDevice(userId: string, deviceId: string): Promise<boolean> {
    const [rows] = await this.pool.execute<RowDataPacket[]>(
      `SELECT 1 FROM device_assignments WHERE user_id = ? AND device_id = ? LIMIT 1`,
      [userId, deviceId],
    );
    return rows.length > 0;
  }

  async createReminder(userId: string, data: Record<string, unknown>): Promise<string> {
    const connection = await this.pool.getConnection();
    try {
      await connection.beginTransaction();
      await connection.execute('SELECT id FROM users WHERE id=? FOR UPDATE', [userId]);
      const eventId = data.calendar_event_id == null ? null : String(data.calendar_event_id);
      let eventTimezone: string | undefined;
      if (eventId) {
        const [events] = await connection.execute<RowDataPacket[]>(
          'SELECT timezone,recurrence_rule FROM personal_events WHERE user_id=? AND id=? AND deleted_at IS NULL FOR UPDATE',
          [userId, eventId]);
        if (!events[0]) throw new NotFoundException('Calendar event not found');
        if (events[0].recurrence_rule && !data.occurrence_start) throw new ConflictException('Choose an exact occurrence');
        eventTimezone = events[0].timezone;
      }
      const input: ReminderInsert = {
        user_id: userId, task_id: null, event_id: eventId,
        remind_at: data.remind_at as Date, message: String(data.message),
        timezone: normalizeTimezone(eventTimezone ?? (data.timezone as string | undefined)),
        channel: data.device_id ? 'VOICE' : 'WEB',
        occurrence_start:typeof data.occurrence_start==='string'?data.occurrence_start:undefined,
        device_id: data.device_id ? String(data.device_id) : null,
      };
      if (await hasEquivalentReminder(connection, input)) {
        throw Object.assign(new Error('Equivalent reminder exists'), { code: 'REMINDER_DUPLICATE' });
      }
      const id = await insertScheduledReminder(connection, input);
      await connection.commit();
      return id;
    } catch (error) { await connection.rollback(); throw error; } finally { connection.release(); }
  }

  private readonly reminderProjection = `
    r.id,d.id AS delivery_id,r.user_id,r.event_id AS calendar_event_id,d.device_id,r.title AS message,r.remind_at,
    r.timezone,d.status,d.attempt_count,d.next_retry_at AS next_attempt_at,
    d.acknowledged_at,d.last_error,r.created_at,r.updated_at`;

  async listReminders(userId: string, status?: string): Promise<ReminderRow[]> {
    const [rows] = await this.pool.execute<ReminderRow[]>(`SELECT ${this.reminderProjection}
      FROM personal_reminders r JOIN reminder_deliveries d ON d.reminder_id=r.id
      WHERE r.user_id=?${status ? ' AND d.status=?' : ''} ORDER BY r.remind_at,r.id,d.id`,
      status ? [userId, status] : [userId]);
    return rows;
  }

  async findReminder(id: string): Promise<ReminderRow | null> {
    const [rows] = await this.pool.execute<ReminderRow[]>(`SELECT ${this.reminderProjection}
      FROM personal_reminders r JOIN reminder_deliveries d ON d.reminder_id=r.id WHERE r.id=? LIMIT 1`, [id]);
    return rows[0] ?? null;
  }

  async confirmReceipt(userId: string, reminderId: string, deliveryId: string) {
    const connection = await this.pool.getConnection();
    try {
      await connection.beginTransaction();
      const result = await recordReminderReceipt(connection, userId, reminderId, deliveryId);
      await connection.commit();
      return result;
    } catch (error) {
      await connection.rollback();
      throw error;
    } finally {
      connection.release();
    }
  }
}
