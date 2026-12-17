import { habitColumns } from './habit-details';
import { eventReminderChanges, cancelEventReminders } from '../calendar/reminder-storage';
import { taskReviewExpiresSql, taskReviewNoticeSql, dailyReviewDue, dailyCompletionDue, deadlineConfig, deadlineRevision, saveDeadlineConfig, syncDeadlineWarnings, syncPlanDeadlineWarnings, planBehind, planBehindTag, planBehindMessage, PlanSession, warningDisplayMessage, deadlineDeliverySql, deadlineMessage, DEADLINE_CONFIG, PLAN_DEADLINE } from '../calendar/deadline-warning';
import { executeCalendarDelete,eventVersionSql } from '../calendar/voice-mutation';
import { hasEquivalentReminder, insertScheduledReminder, reminderTitle, boundReminderEvent, reminderBindingSql, reminderStartSql, reminderOccurrenceActiveSql } from '../calendar/reminder-storage';
import { deadlineReceiptTargets, recordReminderReceipt } from '../calendar/reminder-receipt';
import { createHash, randomUUID } from 'node:crypto';
import { ConflictException, Inject, Injectable } from '@nestjs/common';
import { Pool, PoolConnection, ResultSetHeader, RowDataPacket } from 'mysql2/promise';
import { MYSQL_POOL } from '../../database/database.constants';
import {
  ALLOWED_TASK_PRIORITIES,
  EventStatus,
  ReminderChannel,
  ReminderStatus,
  TaskPriority,
  TaskSortMode,
  TaskStatus,
} from './dto/personal-assistant.dto';
import {
  EventSeriesRow,
  RecurrenceRule,
  expandRecurringEvents,
  eventSeriesRow,
  overlappingOccurrences,
  occurrenceExceptions, originalOccurrence, seriesTimes,
  normalizeTimezone,
  localDate, localDateStart,
  parseRecurrenceRule,
} from './recurrence';

export interface PersonalTaskRecord {
  id: string;
  user_id: string;
  plan_id: string | null;
  plan_title: string | null;
  event_id: string | null;
  event_title?: string | null;
  parent_task_id: string | null;
  parent_task_title: string | null;
  session_number: number | null;
  title: string;
  description: string | null;
  status: TaskStatus;
  priority: TaskPriority;
  progress_percent: number;
  aggregated_progress_percent?: number | null;
  effective_progress_percent?: number;
  active_subtask_count?: number;
  due_at: string | null;
  completed_at: string | null;
  cancelled_at: string | null;
  cancel_reason: string | null;
  can_cancel: boolean;
  can_delete: boolean;
  subtask_count?: number;
  subtasks?: PersonalTaskRecord[];
  created_at: string;
  updated_at: string;
  already_completed?: boolean;
  already_reopened?: boolean;
  daily_outcome?: 'completed' | 'not_completed' | null;
}

export interface PersonalPlanSessionRecord {
  daily_outcome?: 'completed' | 'not_completed' | null;
  id: string;
  task_id: string;
  session_number: number;
  title: string;
  description: string | null;
  status: TaskStatus;
  priority: TaskPriority;
  progress_percent: number;
  completed_at: string | null;
  updated_at: string;
}

export interface PersonalPlanRecord {
  id: string;
  user_id: string;
  title: string;
  description: string | null;
  goal: string | null;
  status: string;
  total_sessions: number;
  completed_sessions: number;
  remaining_sessions: number;
  cancelled_sessions?: number;
  progress_percent: number;
  start_date: string | null;
  end_date: string | null;
  created_at: string;
  updated_at: string;
  sessions: PersonalPlanSessionRecord[];
  already_completed?: boolean;
}

export interface TaskSummaryRecord {
  completed_tasks: number;
  pending_tasks: number;
  cancelled_tasks: number;
  total_tasks: number;
  completion_percent: number;
}

export interface PersonalEventRecord {
  id: string;
  user_id: string;
  plan_id: string | null;
  plan_title: string | null;
  title: string;
  description: string | null;
  location: string | null;
  start_at: string;
  end_at: string | null;
  status: EventStatus;
  timezone: string;
  series_id: string | null;
  recurrence_rule: RecurrenceRule | null;
  recurrence_index: number | null;
  recurrence_exception: boolean;
  occurrence_id?: string;
  original_start_at?: string;
  version?:string;
  is_recurring?: boolean;
  has_conflict: boolean;
  conflicting_event_ids: string[];
  created_at: string;
  updated_at: string;
}

export interface ReminderDeliveryRecord {
  id: string;
  reminder_id: string;
  device_id: string | null;
  channel: string;
  status: string;
  attempt_count: number;
  next_retry_at: string | null;
  delivered_at: string | null;
  acknowledged_at: string | null;
  error_message: string | null;
  created_at: string;
}

export interface PersonalReminderRecord {
  original_start_at?: string;
  id: string;
  user_id: string;
  task_id: string | null;
  task_title: string | null;
  event_id: string | null;
  event_title: string | null;
  remind_at: string;
  timezone: string;
  is_overdue: boolean;
  revision?: string;
  advance_minutes?: number | null;
  event_version?: string;
  event_starts_at?: string | null;
  immediate?: boolean;
  message: string;
  channel: ReminderChannel;
  status: ReminderStatus;
  deliveries: ReminderDeliveryRecord[];
  created_at: string;
  updated_at: string;
}

export interface PersonalMemoryRecord {
  revision: string;
  id: string;
  user_id: string;
  memory_key: string;
  memory_value: string;
  category: string | null;
  confidence: number | null;
  source_conversation_id: string | null;
  created_at: string;
  updated_at: string;
}

function isoOrNull(value: unknown): string | null {
  if (!value) return null;
  if (value instanceof Date) return value.toISOString();
  const parsed = new Date(String(value));
  return Number.isNaN(parsed.getTime()) ? String(value) : parsed.toISOString();
}

function dateOnlyOrNull(value: unknown): string | null {
  if (!value) return null;
  if (value instanceof Date) return value.toISOString().slice(0, 10);
  return String(value).slice(0, 10);
}

/** Timestamp plans use [start_at,target_end_at); legacy DATE columns are literal. */
export function planDates(row:Record<string,any>) {
  return {
    start_date:row.start_at!=null ? localDate(row.start_at) : dateOnlyOrNull(row.start_date),
    end_date:row.target_end_at!=null ? localDate(+new Date(row.target_end_at)-1) : dateOnlyOrNull(row.end_date),
  };
}

const TASK_SUBTASK_METRICS_SELECT = `
  (SELECT COUNT(*) FROM personal_tasks st WHERE st.parent_task_id = t.id AND st.user_id = t.user_id) AS subtask_count,
  (SELECT COUNT(*) FROM personal_tasks st WHERE st.parent_task_id = t.id AND st.user_id = t.user_id AND st.status <> 'cancelled') AS active_subtask_count,
  (SELECT AVG(st.progress_percent) FROM personal_tasks st WHERE st.parent_task_id = t.id AND st.user_id = t.user_id AND st.status <> 'cancelled') AS aggregated_progress_percent
`;

const taskEventLinkSql = (hasEventId:boolean) => hasEventId
  ? "COALESCE(t.event_id,CAST(JSON_UNQUOTE(JSON_EXTRACT(t.result,'$.pa06_event_id')) AS UNSIGNED))"
  : "CAST(JSON_UNQUOTE(JSON_EXTRACT(t.result,'$.pa06_event_id')) AS UNSIGNED)";

function mapTaskRow(row: RowDataPacket): PersonalTaskRecord {
  const status = String(row.status ?? 'pending') as TaskStatus;
  const completed = status === 'completed';
  const cancelled = status === 'cancelled';
  const ownProgress = Number(row.progress_percent ?? (completed ? 100 : 0));
  const rawAgg = row.aggregated_progress_percent;
  const aggregatedProgressPercent =
    rawAgg === undefined || rawAgg === null
      ? null
      : Math.min(100, Math.max(0, Math.round(Number(rawAgg))));
  const effectiveProgressPercent =
    aggregatedProgressPercent !== null ? aggregatedProgressPercent : ownProgress;
  return {
    id: String(row.id),
    user_id: String(row.user_id),
    plan_id: row.plan_id === null || row.plan_id === undefined ? null : String(row.plan_id),
    plan_title: row.plan_title ? String(row.plan_title) : null,
    event_id: row.event_id === null || row.event_id === undefined ? null : String(row.event_id),
    event_title: row.event_title ? String(row.event_title) : null,
    parent_task_id:
      row.parent_task_id === null || row.parent_task_id === undefined
        ? null
        : String(row.parent_task_id),
    parent_task_title: row.parent_task_title ? String(row.parent_task_title) : null,
    session_number:
      row.session_number !== null && row.session_number !== undefined
        ? Number(row.session_number)
        : row.step_order !== null && row.step_order !== undefined
          ? Number(row.step_order)
          : null,
    title: String(row.title),
    description: row.description === null || row.description === undefined ? null : String(row.description),
    status,
    priority: (ALLOWED_TASK_PRIORITIES.includes(row.priority) ? row.priority : 'MEDIUM') as TaskPriority,
    progress_percent: ownProgress,
    aggregated_progress_percent: aggregatedProgressPercent,
    effective_progress_percent: effectiveProgressPercent,
    ...(row.active_subtask_count !== undefined && row.active_subtask_count !== null
      ? { active_subtask_count: Number(row.active_subtask_count) }
      : {}),
    due_at: isoOrNull(row.due_at),
    completed_at: isoOrNull(row.completed_at),
    daily_outcome: row.status === 'completed' ? 'completed'
      : row.result?.daily_completion?.outcome === 'not_completed' ? 'not_completed' : null,
    cancelled_at: isoOrNull(row.cancelled_at),
    cancel_reason:
      row.cancel_reason === null || row.cancel_reason === undefined
        ? null
        : String(row.cancel_reason),
    can_cancel: !completed && !cancelled,
    can_delete: true,
    ...(row.subtask_count !== undefined && row.subtask_count !== null
      ? { subtask_count: Number(row.subtask_count) }
      : {}),
    created_at: isoOrNull(row.created_at) ?? new Date(0).toISOString(),
    updated_at: isoOrNull(row.updated_at) ?? new Date(0).toISOString(),
  };
}

@Injectable()
export class PersonalAssistantRepository {
  constructor(@Inject(MYSQL_POOL) private readonly pool: Pool) {}

  async withTransaction<T>(work: (conn: PoolConnection) => Promise<T>): Promise<T> {
    const conn = await this.pool.getConnection();
    let commitStarted=false;
    try {
      await conn.beginTransaction();
      const result = await work(conn);
      commitStarted=true;
      await conn.commit();
      return result;
    } catch (error) {
      await conn.rollback();
      if (!commitStarted && error && typeof error==='object' && Object.isExtensible(error))
        Object.defineProperty(error,'transactionRolledBack',{value:true,configurable:true});
      throw error;
    } finally {
      conn.release();
    }
  }

  async findTaskByIdRaw(
    taskId: string,
    conn?: PoolConnection,
    forUpdate = false
  ): Promise<(PersonalTaskRecord & { deleted_at: string | null }) | null> {
    const executor = conn ?? this.pool;
    const lockClause = forUpdate ? ' FOR UPDATE' : '';
    const [rows] = await executor.execute<RowDataPacket[]>(
      `SELECT t.*, p.title AS plan_title, pt.title AS parent_task_title,
              ${TASK_SUBTASK_METRICS_SELECT}
       FROM personal_tasks t
       LEFT JOIN personal_plans p ON p.id = t.plan_id
       LEFT JOIN personal_tasks pt ON pt.id = t.parent_task_id
       WHERE t.id = ?
       LIMIT 1${lockClause}`,
      [taskId]
    );
    if (!rows[0]) return null;
    return {
      ...mapTaskRow(rows[0]),
      deleted_at: isoOrNull(rows[0].deleted_at),
    };
  }

  async findSubtasksByParentId(
    userId: string,
    parentTaskId: string,
    conn?: PoolConnection
  ): Promise<PersonalTaskRecord[]> {
    const executor = conn ?? this.pool;
    const schema = await this.taskPlanSchema();
    const [rows] = await executor.execute<RowDataPacket[]>(
      `SELECT t.*, p.title AS plan_title, pt.title AS parent_task_title, ${schema.taskHasEventId ? 'ev.title' : 'NULL'} AS event_title,
              ${TASK_SUBTASK_METRICS_SELECT}
       FROM personal_tasks t
       LEFT JOIN personal_plans p ON p.id = t.plan_id AND p.user_id = t.user_id${schema.planHasDeletedAt ? ' AND p.deleted_at IS NULL' : ''}
       LEFT JOIN personal_tasks pt ON pt.id = t.parent_task_id AND pt.deleted_at IS NULL
       ${schema.taskHasEventId ? 'LEFT JOIN personal_events ev ON ev.id = t.event_id AND ev.user_id = t.user_id' : ''}
       WHERE t.parent_task_id = ? AND t.user_id = ? AND t.deleted_at IS NULL
       ORDER BY
         CASE t.status WHEN 'cancelled' THEN 3 WHEN 'completed' THEN 2 ELSE 1 END ASC,
         CASE t.priority WHEN 'HIGH' THEN 1 WHEN 'MEDIUM' THEN 2 WHEN 'LOW' THEN 3 ELSE 4 END ASC,
         t.due_at IS NULL ASC,
         t.due_at ASC,
         t.id DESC`,
      [parentTaskId, userId]
    );
    return rows.map(mapTaskRow);
  }

  async listTasks(
    userId: string,
    filters: {
      page: number;
      limit: number;
      search?: string;
      status?: string;
      priority?: string;
      plan_id?: string;
      parent_task_id?: string;
      sort_by?: TaskSortMode;
    }
  ): Promise<{
    items: PersonalTaskRecord[];
    total: number;
    summary: TaskSummaryRecord;
  }> {
    const where: string[] = ['t.user_id = ?', 't.deleted_at IS NULL'];
    const params: (string | number)[] = [userId];

    if (filters.search?.trim()) {
      where.push('(t.title LIKE ? OR t.description LIKE ?)');
      const like = `%${filters.search.trim()}%`;
      params.push(like, like);
    }
    if (filters.status?.trim()) {
      where.push('t.status = ?');
      params.push(filters.status.trim());
    }
    if (filters.priority?.trim()) {
      where.push('t.priority = ?');
      params.push(filters.priority.trim());
    }
    if (filters.plan_id?.trim()) {
      where.push('t.plan_id = ?');
      params.push(filters.plan_id.trim());
    }
    if (filters.parent_task_id?.trim()) {
      where.push('t.parent_task_id = ?');
      params.push(filters.parent_task_id.trim());
    }

    const whereSql = where.join(' AND ');
    const offset = (filters.page - 1) * filters.limit;

    const orderBySql =
      filters.sort_by === 'priority_desc'
        ? `CASE t.priority WHEN 'HIGH' THEN 1 WHEN 'MEDIUM' THEN 2 WHEN 'LOW' THEN 3 ELSE 4 END ASC,
           CASE t.status WHEN 'cancelled' THEN 3 WHEN 'completed' THEN 2 ELSE 1 END ASC,
           t.due_at IS NULL ASC,
           t.due_at ASC,
           t.id DESC`
        : filters.sort_by === 'priority_asc'
          ? `CASE t.priority WHEN 'LOW' THEN 1 WHEN 'MEDIUM' THEN 2 WHEN 'HIGH' THEN 3 ELSE 4 END ASC,
             CASE t.status WHEN 'cancelled' THEN 3 WHEN 'completed' THEN 2 ELSE 1 END ASC,
             t.due_at IS NULL ASC,
             t.due_at ASC,
             t.id DESC`
          : `CASE t.status WHEN 'cancelled' THEN 3 WHEN 'completed' THEN 2 ELSE 1 END ASC,
             CASE t.priority WHEN 'HIGH' THEN 1 WHEN 'MEDIUM' THEN 2 WHEN 'LOW' THEN 3 ELSE 4 END ASC,
             t.due_at IS NULL ASC,
             t.due_at ASC,
             t.id DESC`;

    const [countRows] = await this.pool.execute<RowDataPacket[]>(
      `SELECT COUNT(*) AS total FROM personal_tasks t WHERE ${whereSql}`,
      params
    );
    const total = Number(countRows[0]?.total ?? 0);

    const schema = await this.taskPlanSchema();
    const [rows] = await this.pool.execute<RowDataPacket[]>(
      `SELECT t.*, p.title AS plan_title, pt.title AS parent_task_title, ${schema.taskHasEventId ? 'ev.title' : 'NULL'} AS event_title,
              ${TASK_SUBTASK_METRICS_SELECT}
       FROM personal_tasks t
       LEFT JOIN personal_plans p ON p.id = t.plan_id AND p.user_id = t.user_id${schema.planHasDeletedAt ? ' AND p.deleted_at IS NULL' : ''}
       LEFT JOIN personal_tasks pt ON pt.id = t.parent_task_id AND pt.deleted_at IS NULL
       ${schema.taskHasEventId ? 'LEFT JOIN personal_events ev ON ev.id = t.event_id AND ev.user_id = t.user_id' : ''}
       WHERE ${whereSql}
       ORDER BY ${orderBySql}
       LIMIT ? OFFSET ?`,
      [...params, filters.limit, offset]
    );

    const summary = await this.getUserTaskSummary(userId);
    return {
      items: rows.map(mapTaskRow),
      total,
      summary,
    };
  }

  async getUserTaskSummary(userId: string, conn?: PoolConnection): Promise<TaskSummaryRecord> {
    const executor = conn ?? this.pool;
    const [rows] = await executor.execute<RowDataPacket[]>(
      `SELECT
         COALESCE(SUM(CASE WHEN status = 'completed' THEN 1 ELSE 0 END), 0) AS completed_tasks,
         COALESCE(SUM(CASE WHEN status NOT IN ('completed', 'cancelled') THEN 1 ELSE 0 END), 0) AS pending_tasks,
         COALESCE(SUM(CASE WHEN status = 'cancelled' THEN 1 ELSE 0 END), 0) AS cancelled_tasks,
         COUNT(*) AS total_tasks
       FROM personal_tasks
       WHERE user_id = ? AND deleted_at IS NULL`,
      [userId]
    );
    const completed = Number(rows[0]?.completed_tasks ?? 0);
    const pending = Number(rows[0]?.pending_tasks ?? 0);
    const cancelled = Number(rows[0]?.cancelled_tasks ?? 0);
    const total = Number(rows[0]?.total_tasks ?? 0);
    const activeTotal = completed + pending;
    const completionPercent = activeTotal > 0 ? Math.round((completed / activeTotal) * 100) : 0;

    return {
      completed_tasks: completed,
      pending_tasks: pending,
      cancelled_tasks: cancelled,
      total_tasks: total,
      completion_percent: completionPercent,
    };
  }

  async listIncompleteTasks(userId: string, page: number, limit: number) {
    const where = "t.user_id = ? AND t.deleted_at IS NULL AND t.status IN ('pending', 'in_progress', 'partial')";
    const [counts] = await this.pool.execute<RowDataPacket[]>(
      `SELECT COUNT(*) AS total FROM personal_tasks t WHERE ${where}`, [userId]
    );
    const schema = await this.taskPlanSchema();
    const [rows] = await this.pool.execute<RowDataPacket[]>(
      `SELECT t.*, p.title AS plan_title, ${schema.taskHasEventId ? 'ev.title' : 'NULL'} AS event_title
       FROM personal_tasks t
       LEFT JOIN personal_plans p ON p.id = t.plan_id AND p.user_id = t.user_id${schema.planHasDeletedAt ? ' AND p.deleted_at IS NULL' : ''}
       ${schema.taskHasEventId ? 'LEFT JOIN personal_events ev ON ev.id = t.event_id AND ev.user_id = t.user_id' : ''}
       WHERE ${where}
       ORDER BY t.due_at IS NULL, t.due_at, t.id DESC LIMIT ? OFFSET ?`,
      [userId, limit, (page - 1) * limit]
    );
    return { items: rows.map(mapTaskRow), total: Number(counts[0]?.total ?? 0) };
  }

  async getMissedPlanSessions(userId: string, now: Date, conn?: PoolConnection) {
    const schema=await this.taskPlanSchema();
    const [rows] = await (conn ?? this.pool).execute<RowDataPacket[]>(
      `SELECT t.id, t.plan_id, t.${schema.taskOrderCol} AS session_number, t.status, t.due_at,
        JSON_UNQUOTE(JSON_EXTRACT(t.result,'$.daily_completion.outcome')) AS daily_outcome
       FROM personal_tasks t
       LEFT JOIN personal_events ev ON ev.id=${taskEventLinkSql(schema.taskHasEventId)} AND ev.user_id=t.user_id AND ev.deleted_at IS NULL
       JOIN personal_plans p ON p.id = t.plan_id AND p.user_id = t.user_id${schema.planHasDeletedAt ? ' AND p.deleted_at IS NULL' : ''} AND p.status<>'cancelled'
       WHERE t.user_id = ? AND t.deleted_at IS NULL AND t.${schema.taskOrderCol} IS NOT NULL
         AND CONVERT_TZ(TIMESTAMP(DATE(CONVERT_TZ(COALESCE(ev.start_at,t.due_at),'+00:00','+07:00')),'23:00:00'),'+07:00','+00:00') <= ?
       ORDER BY t.plan_id, t.${schema.taskOrderCol}, t.id`, [userId, now]
    );
    const warnings: { plan_id: string; consecutive_missed_sessions: number; first_missed_task_id: string }[] = [];
    let planId = '', streak = 0, lastSession = 0, firstTaskId = '';
    const flush = () => {
      if (streak >= 3) warnings.push({ plan_id: planId, consecutive_missed_sessions: streak, first_missed_task_id: firstTaskId });
    };
    for (const row of rows) {
      const currentPlan = String(row.plan_id);
      if (currentPlan !== planId) { flush(); planId = currentPlan; streak = 0; lastSession = 0; }
      const session = Number(row.session_number);
      const missed = row.status!=='completed' && row.status!=='cancelled' && row.daily_outcome==='not_completed';
      if (!missed || session !== lastSession + 1) { streak = 0; firstTaskId = ''; }
      if (missed) { if (streak === 0) firstTaskId = String(row.id); streak += 1; }
      lastSession = session;
    }
    flush();
    return warnings;
  }

  /** PA-12: active plans whose completed sessions lag the sessions due by now by 30% of the plan. */
  async getBehindPlans(userId: string, now: Date, conn?: PoolConnection) {
    const schema=await this.taskPlanSchema();
    // Same day cut-off as PA-15: a session is due once its local day reached 23:00.
    const [rows] = await (conn ?? this.pool).execute<RowDataPacket[]>(
      `SELECT t.id, t.plan_id, t.status, p.title AS plan_title,
        CONVERT_TZ(TIMESTAMP(DATE(CONVERT_TZ(COALESCE(ev.start_at,t.due_at),'+00:00','+07:00')),'23:00:00'),'+07:00','+00:00') <= ? AS due
       FROM personal_tasks t
       LEFT JOIN personal_events ev ON ev.id=${taskEventLinkSql(schema.taskHasEventId)} AND ev.user_id=t.user_id AND ev.deleted_at IS NULL
       JOIN personal_plans p ON p.id = t.plan_id AND p.user_id = t.user_id${schema.planHasDeletedAt ? ' AND p.deleted_at IS NULL' : ''} AND p.status='active'
       WHERE t.user_id = ? AND t.deleted_at IS NULL AND t.${schema.taskOrderCol} IS NOT NULL
       ORDER BY t.plan_id, t.${schema.taskOrderCol}, t.id`, [now, userId]
    );
    const plans = new Map<string, { title: string; anchor: string; sessions: PlanSession[] }>();
    for (const row of rows) {
      const id = String(row.plan_id);
      const plan = plans.get(id) ?? { title: String(row.plan_title), anchor: '', sessions: [] };
      plan.sessions.push({ status: String(row.status), due: Number(row.due) === 1 });
      // Bound to the first unfinished due session, the same task binding PA-15 alerts use.
      if (!plan.anchor && Number(row.due) === 1 && !['completed', 'cancelled'].includes(String(row.status))) plan.anchor = String(row.id);
      plans.set(id, plan);
    }
    return [...plans].map(([plan_id, plan]) => ({ plan_id, title: plan.title, anchor: plan.anchor, ...planBehind(plan.sessions) }))
      .filter(plan => plan.behind && plan.anchor);
  }

  async getTaskReport(userId: string, start: Date, end: Date) {
    const [rows] = await this.pool.execute<RowDataPacket[]>(
      `SELECT COALESCE(SUM(status <> 'cancelled'),0) AS total_tasks,
              COALESCE(SUM(status = 'cancelled'),0) AS cancelled_tasks,
              COALESCE(SUM(status = 'completed' AND completed_at < ?), 0) AS completed_tasks,
              COALESCE(SUM(status <> 'cancelled' AND (status <> 'completed' OR completed_at >= ? OR completed_at IS NULL)), 0) AS incomplete_tasks
       FROM personal_tasks
       WHERE user_id = ? AND deleted_at IS NULL
         AND due_at >= ? AND due_at < ?`, [end, end, userId, start, end]
    );
    const total = Number(rows[0]?.total_tasks ?? 0);
    const completed = Number(rows[0]?.completed_tasks ?? 0);
    return { total_tasks: total, completed_tasks: completed, cancelled_tasks:Number(rows[0]?.cancelled_tasks ?? 0),
      incomplete_tasks: Number(rows[0]?.incomplete_tasks ?? 0),
      completion_percent: total ? Math.round(completed * 100 / total) : 0 };
  }

  async getTaskDeadlines(userId: string, now: Date) {
    const schema=await this.taskPlanSchema();
    const [rows] = await this.pool.execute<RowDataPacket[]>(
      `SELECT t.*, p.title AS plan_title, ${schema.taskHasEventId?'ev.title':'NULL'} AS event_title
       FROM personal_tasks t
       LEFT JOIN personal_plans p ON p.id = t.plan_id AND p.deleted_at IS NULL
       ${schema.taskHasEventId?'LEFT JOIN personal_events ev ON ev.id=t.event_id AND ev.user_id=t.user_id':''}
       WHERE t.user_id = ? AND t.deleted_at IS NULL
         AND t.status IN ('pending', 'in_progress', 'partial') AND t.due_at IS NOT NULL
         AND t.due_at < DATE_ADD(?, INTERVAL 3 DAY)
       ORDER BY t.due_at, t.id`, [userId, now]
    );
    return rows.map((row) => ({ ...mapTaskRow(row), deadline_state:
      new Date(row.due_at).getTime() < now.getTime() ? 'overdue' :
      new Date(row.due_at).getTime() < now.getTime() + 86400000 ? 'within_1_day' : 'within_3_days' }));
  }

  async taskWarningConfiguration(userId:string,taskId:string,change?:{
    expected_revision:string;enabled?:boolean;minutes?:number[];timezone:string}) {
    return this.withTransaction(async conn=>{
      const [owners]=await conn.execute<RowDataPacket[]>('SELECT id FROM users WHERE id=? FOR UPDATE',[userId]);
      if(!owners[0]) throw new ConflictException('Owner unavailable');
      const task=await this.findTaskByIdRaw(taskId,conn,true);
      if(!task||task.user_id!==userId||task.deleted_at) throw new ConflictException('Task unavailable');
      if(change) return saveDeadlineConfig(conn,userId,task,change.expected_revision,change,new Date());
      const {config}=await deadlineConfig(conn,userId,taskId);
      return {id:taskId,user_id:userId,title:task.title,due_at:task.due_at,...config,
        revision:deadlineRevision(task,config)};
    });
  }

  async sweepTaskAlerts(now: Date, daily?:{enabled:boolean;reviewTime:string;ownerId?:string;taskIds?:string[]}): Promise<void> {
    const schema=await this.taskPlanSchema();
    const enabled=daily?.enabled ?? process.env.TASK_DAILY_COMPLETION_ENABLED==='true';
    const reviewTime=daily?.reviewTime ?? process.env.TASK_DAILY_REVIEW_TIME ?? '22:30';
    const scope=daily?.taskIds?.length ? daily.taskIds : null;
    const marks=scope?.map(()=>'?').join(',');
    const [users] = await this.pool.execute<RowDataPacket[]>(
      `SELECT DISTINCT user_id FROM personal_tasks WHERE deleted_at IS NULL AND due_at IS NOT NULL
        ${daily?.ownerId ? 'AND user_id=?' : ''} ${scope ? `AND id IN (${marks})` : ''}`,
      [...(daily?.ownerId ? [daily.ownerId] : []),...(scope ?? [])]
    );
    for (const user of users) {
      const userId = String(user.user_id);
      await this.withTransaction(async (conn) => {
        // Serializes reminder creation across Backend instances without changing the schema.
        const [owners] = await conn.execute<RowDataPacket[]>(
          `SELECT id FROM users WHERE id = ? FOR UPDATE`, [userId]
        );
        if (!owners[0]) return;
        const [tasks] = await conn.execute<RowDataPacket[]>(
          `SELECT t.*,ev.start_at AS event_session_start FROM personal_tasks t
            LEFT JOIN personal_events ev ON ev.id=${taskEventLinkSql(schema.taskHasEventId)} AND ev.user_id=t.user_id AND ev.deleted_at IS NULL
            WHERE t.user_id=? ${scope ? `AND t.id IN (${marks})` : ''} FOR UPDATE`, [userId,...(scope ?? [])]);
        // Owner/task locks make daily finalization and alert creation one atomic decision.
        if (enabled) {
          const affectedPlans=new Set<string>();
          for (const task of tasks) {
            if (!dailyCompletionDue(task,now)) continue;
            const settled=await this.markTaskNotCompleted(conn,String(task.id));
            Object.assign(task,settled);
            if (task.plan_id) affectedPlans.add(String(task.plan_id));
          }
          for (const planId of affectedPlans) await this.syncPlanCompletionStatus(conn,planId);
        }
        for(const task of tasks) await syncDeadlineWarnings(conn,userId,task,now);
        const unconfirmed=enabled ? tasks.filter(task=>dailyReviewDue(task,now,reviewTime)) : [];
        for (const task of unconfirmed) {
          const day=localDate(now,'Asia/Ho_Chi_Minh');
          await this.insertTaskAlertIfAbsent(conn,userId,String(task.id),`[PA-DAILY:${task.id}:${day}]`,
            `Nhắc cập nhật: ${unconfirmed.length} việc chưa hoàn thành. ${String(task.title).slice(0,35)}. Website hoặc giọng nói trước 23:00. [PA-DAILY:${task.id}:${day}]`,now,'BOTH');
        }
        const [plans]=await conn.execute<RowDataPacket[]>(`SELECT * FROM personal_plans WHERE user_id=?
          ${scope ? `AND id IN (SELECT plan_id FROM personal_tasks WHERE user_id=? AND id IN (${marks}))` : ''} FOR UPDATE`,
          [userId,...(scope ? [userId,...scope] : [])]);
        for(const plan of plans)await syncPlanDeadlineWarnings(conn,userId,plan,now);
        // PA-12 progress needs only completed sessions, so it runs without the daily-completion switch.
        if (!scope) await this.syncBehindPlanAlerts(conn, userId, now);
        if (!enabled) return;
        const missedPlans = await this.getMissedPlanSessions(userId, now, conn);
        const activeMisses = new Set(missedPlans.map(item => item.first_missed_task_id));
        const [oldAlerts] = await conn.execute<RowDataPacket[]>(
          `SELECT r.id, r.task_id, r.title AS message, t.status, t.deleted_at, t.due_at
           FROM personal_reminders r LEFT JOIN personal_tasks t ON t.id = r.task_id
           WHERE r.user_id = ? AND r.status IN ('scheduled','pending')
             AND r.title LIKE '%[PA-15:%' ${scope ? `AND r.task_id IN (${marks})` : ''}`, [userId,...(scope ?? [])]
        );
        for (const alert of oldAlerts) {
          const active = !alert.deleted_at && ['pending', 'in_progress', 'partial'].includes(String(alert.status));
          const keep = active && activeMisses.has(String(alert.task_id));
          if (!keep) {
            await conn.execute(`UPDATE personal_reminders SET status = 'cancelled', updated_at = UTC_TIMESTAMP() WHERE id = ?`, [alert.id]);
            await conn.execute(`UPDATE reminder_deliveries SET status = 'cancelled' WHERE reminder_id = ? AND status = 'pending'`, [alert.id]);
          }
        }
        for (const missed of missedPlans) {
          if (scope && !scope.includes(String(missed.first_missed_task_id))) continue;
          const tag = `[PA-15:${missed.first_missed_task_id}]`;
          const message = `Plan ${missed.plan_id}: 3 consecutive sessions missed ${tag}`;
          await this.insertTaskAlertIfAbsent(conn, userId, missed.first_missed_task_id, tag, message, now,'BOTH');
        }
      });
    }
  }

  /** One reminder per plan and completed count; a plan that caught up or ended cancels its undelivered one. */
  private async syncBehindPlanAlerts(conn: PoolConnection, userId: string, now: Date) {
    const behind = await this.getBehindPlans(userId, now, conn);
    const current = new Set(behind.map(plan => planBehindTag(plan.plan_id, plan.completed)));
    const [oldAlerts] = await conn.execute<RowDataPacket[]>(
      `SELECT r.id, r.task_id, r.title AS message FROM personal_reminders r
       WHERE r.user_id = ? AND r.status IN ('scheduled','pending') AND r.title LIKE '%[PA-12:%'`, [userId]);
    for (const alert of oldAlerts) {
      const tag = String(alert.message).slice(String(alert.message).lastIndexOf(' [PA-12:') + 1);
      if (current.has(tag)) continue;
      await conn.execute(`UPDATE personal_reminders SET status = 'cancelled', updated_at = UTC_TIMESTAMP() WHERE id = ?`, [alert.id]);
      await conn.execute(`UPDATE reminder_deliveries SET status = 'cancelled' WHERE reminder_id = ? AND status = 'pending'`, [alert.id]);
    }
    for (const plan of behind) {
      const tag = planBehindTag(plan.plan_id, plan.completed);
      // Deduplicate by plan tag across every outcome, whichever session anchors it.
      const [existing] = await conn.execute<RowDataPacket[]>(
        `SELECT id FROM personal_reminders WHERE user_id = ? AND title LIKE ? LIMIT 1`, [userId, `%${tag}`]);
      if (existing[0]) continue;
      await this.insertReminder(conn, { user_id: userId, task_id: plan.anchor, event_id: null, remind_at: now,
        message: planBehindMessage(plan.title, plan, plan.plan_id), channel: 'BOTH' });
    }
  }

  private async insertTaskAlertIfAbsent(conn: PoolConnection, userId: string, taskId: string,
    tag: string, message: string, now: Date, channel:ReminderChannel='WEB'): Promise<void> {
    const [existing] = await conn.execute<RowDataPacket[]>(
      `SELECT id FROM personal_reminders WHERE user_id = ? AND task_id = ? AND title LIKE ? LIMIT 1`,
      [userId, taskId, `%${tag}`]
    );
    if (!existing[0]) await this.insertReminder(conn, {
      user_id: userId, task_id: taskId, event_id: null, remind_at: now,
      message, channel,
    });
  }

  async findPlanByIdRaw(
    planId: string,
    conn?: PoolConnection,
    forUpdate = false
  ): Promise<RowDataPacket | null> {
    const executor = conn ?? this.pool;
    const lockClause = forUpdate ? ' FOR UPDATE' : '';
    const [rows] = await executor.execute<RowDataPacket[]>(
      `SELECT * FROM personal_plans WHERE id = ? LIMIT 1${lockClause}`,
      [planId]
    );
    return rows[0] ?? null;
  }

  private taskPlanSchemaPromise?: Promise<{
    taskOrderCol: 'session_number' | 'step_order';
    taskHasEventId: boolean;
    taskCancellationDetails: boolean;
    planStyle: 'dates' | 'timestamps';
    planHasTotalSessions: boolean;
    planHasDeletedAt: boolean;
  }>;

  private taskPlanSchema() {
    if (!this.taskPlanSchemaPromise) {
      if (typeof this.pool?.execute !== 'function') {
        this.taskPlanSchemaPromise = Promise.resolve({
          taskOrderCol: 'session_number',
          taskHasEventId: true,
          taskCancellationDetails: true,
          planStyle: 'dates',
          planHasTotalSessions: true,
          planHasDeletedAt: true,
        });
        return this.taskPlanSchemaPromise;
      }
      this.taskPlanSchemaPromise = this.pool
        .execute<RowDataPacket[]>(
          `SELECT TABLE_NAME, COLUMN_NAME
           FROM information_schema.COLUMNS
           WHERE TABLE_SCHEMA = DATABASE()
             AND TABLE_NAME IN ('personal_tasks', 'personal_plans')
             AND COLUMN_NAME IN ('session_number', 'step_order', 'event_id', 'start_date', 'end_date', 'total_sessions', 'start_at', 'target_end_at', 'confirmed_at', 'cancelled_at', 'cancel_reason', 'deleted_at')`
        )
        .then(([rows]) => {
          const has = (table: string, col: string) =>
            rows.some((r) => String(r.TABLE_NAME) === table && String(r.COLUMN_NAME) === col);
          return {
            taskOrderCol: has('personal_tasks', 'session_number') ? 'session_number' : 'step_order',
            taskHasEventId: has('personal_tasks', 'event_id'),
            taskCancellationDetails: has('personal_tasks','cancelled_at') && has('personal_tasks','cancel_reason'),
            planStyle: has('personal_plans', 'start_date') ? 'dates' : 'timestamps',
            planHasTotalSessions: has('personal_plans', 'total_sessions'),
            planHasDeletedAt: has('personal_plans', 'deleted_at'),
          };
        });
    }
    return this.taskPlanSchemaPromise;
  }

  async findSessionTaskByPlanAndNumber(
    planId: string,
    sessionNumber: number,
    conn?: PoolConnection,
    forUpdate = false
  ): Promise<PersonalTaskRecord | null> {
    const schema = await this.taskPlanSchema();
    const executor = conn ?? this.pool;
    const lockClause = forUpdate ? ' FOR UPDATE' : '';
    const [rows] = await executor.execute<RowDataPacket[]>(
      `SELECT t.*, p.title AS plan_title
       FROM personal_tasks t
       LEFT JOIN personal_plans p ON p.id = t.plan_id
       WHERE t.plan_id = ? AND t.${schema.taskOrderCol} = ? AND t.deleted_at IS NULL
       ORDER BY t.id ASC
       LIMIT 1${lockClause}`,
      [planId, sessionNumber]
    );
    return rows[0] ? mapTaskRow(rows[0]) : null;
  }

  async insertTask(
    conn: PoolConnection,
    input: {
      user_id: string;
      plan_id: string | null;
      session_number: number | null;
      title: string;
      description: string | null;
      status: TaskStatus;
      priority: TaskPriority;
      progress_percent: number;
      due_at: Date | null;
      completed_at?: Date | null;
      event_id?: string | null;
      parent_task_id?: string | null;
    }
  ): Promise<PersonalTaskRecord> {
    const schema = await this.taskPlanSchema();
    const cols = [
      'user_id',
      'plan_id',
      ...(schema.taskHasEventId ? ['event_id'] : []),
      'parent_task_id',
      schema.taskOrderCol,
      'title',
      'description',
      'status',
      'priority',
      'progress_percent',
      'due_at',
      'completed_at',
    ];
    const values = [
      input.user_id,
      input.plan_id,
      ...(schema.taskHasEventId ? [input.event_id ?? null] : []),
      input.parent_task_id ?? null,
      input.session_number,
      input.title,
      input.description,
      input.status,
      input.priority,
      input.progress_percent,
      input.due_at,
      input.completed_at ?? null,
    ];
    const [res] = await conn.execute<ResultSetHeader>(
      `INSERT INTO personal_tasks
        (${cols.join(', ')}, created_at, updated_at)
       VALUES (${cols.map(() => '?').join(', ')}, UTC_TIMESTAMP(), UTC_TIMESTAMP())`,
      values
    );
    const created = await this.findTaskByIdRaw(String(res.insertId), conn);
    if (!created) throw new Error('Created task could not be reloaded');
    await syncDeadlineWarnings(conn,created.user_id,created,new Date());
    const { deleted_at: _deleted, ...publicTask } = created;
    void _deleted;
    return publicTask;
  }

  async updateTaskFields(
    conn: PoolConnection,
    taskId: string,
    fields: {
      event_id: string | null;
      parent_task_id: string | null;
      title: string;
      description: string | null;
      due_at: Date | null;
      priority: TaskPriority;
      status: TaskStatus;
      progress_percent: number;
      plan_id: string | null;
      session_number: number | null;
    }
  ): Promise<PersonalTaskRecord> {
    const schema = await this.taskPlanSchema();
    const setClauses = [
      'title = ?',
      'description = ?',
      'due_at = ?',
      'priority = ?',
      'status = ?',
      'progress_percent = ?',
      'plan_id = ?',
      `${schema.taskOrderCol} = ?`,
      ...(schema.taskHasEventId ? ['event_id = ?'] : []),
      'parent_task_id = ?',
      'updated_at = UTC_TIMESTAMP()',
    ];
    const params = [
      fields.title,
      fields.description,
      fields.due_at,
      fields.priority,
      fields.status,
      fields.progress_percent,
      fields.plan_id,
      fields.session_number,
      ...(schema.taskHasEventId ? [fields.event_id ?? null] : []),
      fields.parent_task_id ?? null,
      taskId,
    ];
    await conn.execute(
      `UPDATE personal_tasks
       SET ${setClauses.join(', ')}
       WHERE id = ? AND deleted_at IS NULL`,
      params
    );
    const updated = await this.findTaskByIdRaw(taskId, conn);
    if (!updated) throw new Error('Updated task could not be reloaded');
    await syncDeadlineWarnings(conn,updated.user_id,updated,new Date());
    const { deleted_at: _deleted, ...publicTask } = updated;
    void _deleted;
    return publicTask;
  }

  async updateTaskPriorityOnly(
    conn: PoolConnection,
    taskId: string,
    priority: TaskPriority
  ): Promise<PersonalTaskRecord> {
    await conn.execute(
      `UPDATE personal_tasks
       SET priority = ?, updated_at = UTC_TIMESTAMP()
       WHERE id = ? AND deleted_at IS NULL`,
      [priority, taskId]
    );
    const updated = await this.findTaskByIdRaw(taskId, conn);
    if (!updated) throw new Error('Updated task could not be reloaded');
    await syncDeadlineWarnings(conn,updated.user_id,updated,new Date());
    const { deleted_at: _deleted, ...publicTask } = updated;
    void _deleted;
    return publicTask;
  }

  async markTaskCompleted(conn: PoolConnection, taskId: string): Promise<PersonalTaskRecord> {
    await conn.execute(
      `UPDATE personal_tasks
       SET status = 'completed',
           progress_percent = 100,
           result = JSON_SET(COALESCE(result, JSON_OBJECT()), '$.daily_completion',
             JSON_OBJECT('outcome','completed','confirmed_at',UTC_TIMESTAMP(3))),
           completed_at = COALESCE(completed_at, UTC_TIMESTAMP()),
           updated_at = UTC_TIMESTAMP()
       WHERE id = ?`,
      [taskId]
    );
    const updated = await this.findTaskByIdRaw(taskId, conn);
    if (!updated) throw new Error('Completed task could not be reloaded');
    await syncDeadlineWarnings(conn,updated.user_id,updated,new Date());
    await cancelEventReminders(conn,updated.user_id,null,undefined,true,String(updated.id));
    const { deleted_at: _deleted, ...publicTask } = updated;
    void _deleted;
    return publicTask;
  }

  async markTaskNotCompleted(conn: PoolConnection, taskId: string): Promise<PersonalTaskRecord> {
    await conn.execute(`UPDATE personal_tasks SET status='pending',progress_percent=0,completed_at=NULL,
      result=JSON_SET(COALESCE(result, JSON_OBJECT()),'$.daily_completion',
        JSON_OBJECT('outcome','not_completed','confirmed_at',UTC_TIMESTAMP(3))),
      updated_at=UTC_TIMESTAMP() WHERE id=? AND deleted_at IS NULL`, [taskId]);
    const updated=await this.findTaskByIdRaw(taskId,conn);
    if (!updated) throw new Error('Task result could not be reloaded');
    await syncDeadlineWarnings(conn,updated.user_id,updated,new Date());
    await cancelEventReminders(conn,updated.user_id,null,undefined,true,String(updated.id));
    const {deleted_at:_deleted,...publicTask}=updated;
    return publicTask;
  }

  async markTaskReopened(
    conn: PoolConnection,
    taskId: string,
    status: 'pending' | 'in_progress',
    progressPercent: number
  ): Promise<PersonalTaskRecord> {
    await conn.execute(
      `UPDATE personal_tasks
       SET status = ?,
           progress_percent = ?,
           completed_at = NULL,
           result = JSON_REMOVE(COALESCE(result, JSON_OBJECT()), '$.daily_completion'),
           updated_at = UTC_TIMESTAMP()
       WHERE id = ? AND deleted_at IS NULL`,
      [status, progressPercent, taskId]
    );
    const updated = await this.findTaskByIdRaw(taskId, conn);
    if (!updated) throw new Error('Reopened task could not be reloaded');
    await syncDeadlineWarnings(conn,updated.user_id,updated,new Date());
    const { deleted_at: _deleted, ...publicTask } = updated;
    void _deleted;
    return publicTask;
  }

  async detachSubtasksOnParentDelete(
    conn: PoolConnection,
    userId: string,
    parentTaskId: string
  ): Promise<void> {
    await conn.execute(
      `UPDATE personal_tasks
       SET parent_task_id = NULL, updated_at = UTC_TIMESTAMP()
       WHERE parent_task_id = ? AND user_id = ?`,
      [parentTaskId, userId]
    );
  }

  async markTaskCancelled(
    conn: PoolConnection,
    taskId: string,
    reason: string | null
  ): Promise<PersonalTaskRecord> {
    const schema=await this.taskPlanSchema();
    await conn.execute(
      `UPDATE personal_tasks
       SET status = 'cancelled',
           ${schema.taskCancellationDetails?'cancelled_at=COALESCE(cancelled_at,UTC_TIMESTAMP()),cancel_reason=?,':''}
           updated_at = UTC_TIMESTAMP()
       WHERE id = ? AND deleted_at IS NULL`,
      schema.taskCancellationDetails?[reason,taskId]:[taskId]
    );
    const updated = await this.findTaskByIdRaw(taskId, conn);
    if (!updated) throw new Error('Cancelled task could not be reloaded');
    await syncDeadlineWarnings(conn,updated.user_id,updated,new Date());
    const { deleted_at: _deleted, ...publicTask } = updated;
    void _deleted;
    return publicTask;
  }

  async softDeleteTask(conn: PoolConnection, userId: string, taskId: string): Promise<void> {
    const task=await this.findTaskByIdRaw(taskId,conn,true);
    if(task?.user_id===userId) await syncDeadlineWarnings(conn,userId,{...task,deleted_at:new Date()},new Date());
    await conn.execute('UPDATE personal_tasks SET deleted_at=UTC_TIMESTAMP(),updated_at=UTC_TIMESTAMP() WHERE id=? AND user_id=? AND deleted_at IS NULL', [taskId,userId]);
  }

  async findTasksByTitleReference(
    userId: string,
    reference: string,
    range:{start_at?:string;end_at?:string;start_time?:string;session_number?:number}={}
  ): Promise<PersonalTaskRecord[]> {
    const trimmed = reference.trim();
    const schema = await this.taskPlanSchema();
    const bounds:string[]=[];const boundValues:(Date|string)[]=[];
    if (range.start_at) {bounds.push('COALESCE(ev.start_at,t.due_at)>=?');boundValues.push(new Date(range.start_at));}
    if (range.end_at) {bounds.push('COALESCE(ev.start_at,t.due_at)<?');boundValues.push(new Date(range.end_at));}
    if (range.start_time) {bounds.push("DATE_FORMAT(CONVERT_TZ(COALESCE(ev.start_at,t.due_at),'+00:00','+07:00'),'%H:%i')=?");boundValues.push(range.start_time);}
    if (range.session_number) {bounds.push(`t.${schema.taskOrderCol}=?`);boundValues.push(String(range.session_number));}
    const [rows] = await this.pool.execute<RowDataPacket[]>(
      `SELECT t.*, p.title AS plan_title, pt.title AS parent_task_title, ${schema.taskHasEventId ? 'ev.title' : 'NULL'} AS event_title,
              ${TASK_SUBTASK_METRICS_SELECT}
       FROM personal_tasks t
       LEFT JOIN personal_plans p ON p.id = t.plan_id AND p.user_id = t.user_id${schema.planHasDeletedAt ? ' AND p.deleted_at IS NULL' : ''}
       LEFT JOIN personal_tasks pt ON pt.id = t.parent_task_id AND pt.deleted_at IS NULL
       LEFT JOIN personal_events ev ON ev.id = ${taskEventLinkSql(schema.taskHasEventId)} AND ev.user_id=t.user_id AND ev.deleted_at IS NULL
       WHERE t.user_id = ?
         AND t.deleted_at IS NULL
         AND t.status != 'cancelled'
         AND (t.title LIKE ? OR ? LIKE CONCAT('%',t.title,'%') ${range.session_number ? "OR p.title LIKE ? OR ? LIKE CONCAT('%',p.title,'%')" : ''})
         ${bounds.length ? 'AND '+bounds.join(' AND ') : ''}
       ORDER BY
         CASE WHEN LOWER(t.title) = LOWER(?) THEN 0 ELSE 1 END ASC,
         t.id DESC
       LIMIT 10`,
      [userId, `%${trimmed}%`, trimmed, ...(range.session_number ? [`%${trimmed}%`,trimmed] : []), ...boundValues, trimmed]
    );
    return rows.map(mapTaskRow);
  }

  async buildPlanRecord(
    planRow: RowDataPacket,
    conn?: PoolConnection
  ): Promise<PersonalPlanRecord> {
    const executor = conn ?? this.pool;
    const planId = String(planRow.id);
    const [taskRows] = await executor.execute<RowDataPacket[]>(
      `SELECT *
       FROM personal_tasks
       WHERE plan_id = ? AND user_id = ?
       ORDER BY id ASC`,
      [planId, String(planRow.user_id)]
    );
    const rawSessionNum = (row: RowDataPacket) =>
      row.session_number !== null && row.session_number !== undefined
        ? Number(row.session_number)
        : row.step_order !== null && row.step_order !== undefined
          ? Number(row.step_order)
          : null;
    const activeRows = taskRows
      .filter((row) => !row.deleted_at)
      .sort((a, b) => Number(rawSessionNum(a) ?? Infinity) - Number(rawSessionNum(b) ?? Infinity));
    const deletedCount = taskRows.length - activeRows.length;
    const sessionKey = (row: RowDataPacket) => {
      const num = rawSessionNum(row);
      return num === null ? `task:${row.id}` : `session:${num}`;
    };
    const activeSessionCount = new Set(activeRows.map(sessionKey)).size;
    const declaredTotal = Math.max(0, Number(planRow.total_sessions ?? 0));
    const totalSessions = Math.max(activeSessionCount, declaredTotal - deletedCount);
    const sessions: PersonalPlanSessionRecord[] = activeRows.map((r, idx) => {
      const status = String(r.status ?? 'pending') as TaskStatus;
      const completed = status === 'completed';
      const num = rawSessionNum(r);
      return {
        id: String(r.id),
        task_id: String(r.id),
        session_number: num !== null ? num : idx + 1,
        title: String(r.title),
        description: r.description === null || r.description === undefined ? null : String(r.description),
        status,
        priority: (ALLOWED_TASK_PRIORITIES.includes(r.priority) ? r.priority : 'MEDIUM') as TaskPriority,
        progress_percent: Number(r.progress_percent ?? (completed ? 100 : 0)),
        completed_at: isoOrNull(r.completed_at),
        daily_outcome: completed ? 'completed' : r.result?.daily_completion?.outcome==='not_completed' ? 'not_completed' : null,
        updated_at: isoOrNull(r.updated_at) ?? new Date(0).toISOString(),
      };
    });

    // Authoritative PA-12 rule:
    // Only sessions with status === 'completed' count as completed.
    // Partial progress ('in_progress' / 'partial' / progress_percent < 100) NEVER counts as completed.
    // Distinct session keys prevent duplicate completion of the same session number from counting twice.
    const completedSessionKeys = new Set<string>();
    for (const row of activeRows) {
      if (row.status === 'completed') completedSessionKeys.add(sessionKey(row));
    }

    const completedSessions = Math.min(totalSessions, completedSessionKeys.size);
    const cancelledSessions = new Set(activeRows.filter(row=>row.status==='cancelled').map(sessionKey)).size;
    const remainingSessions = Math.max(0, totalSessions - completedSessions - cancelledSessions);
    const progressPercent =
      totalSessions > 0 ? Math.round((completedSessions / totalSessions) * 100) : 0;

    return {
      id: planId,
      user_id: String(planRow.user_id),
      title: String(planRow.title),
      description:
        planRow.description === null || planRow.description === undefined
          ? null
          : String(planRow.description),
      goal: planRow.goal === null || planRow.goal === undefined ? null : String(planRow.goal),
      status: String(planRow.status ?? 'active'),
      total_sessions: totalSessions,
      completed_sessions: completedSessions,
      remaining_sessions: remainingSessions,
      cancelled_sessions: cancelledSessions,
      progress_percent: progressPercent,
      ...planDates(planRow),
      created_at: isoOrNull(planRow.created_at) ?? new Date(0).toISOString(),
      updated_at: isoOrNull(planRow.updated_at) ?? new Date(0).toISOString(),
      sessions,
    };
  }

  async listPlans(
    userId: string,
    filters: { page: number; limit: number; status?: string }
  ): Promise<{ items: PersonalPlanRecord[]; total: number }> {
    const where: string[] = ['user_id = ?'];
    const params: (string | number)[] = [userId];
    if (filters.status?.trim()) {
      where.push('status = ?');
      params.push(filters.status.trim());
    }
    const whereSql = where.join(' AND ');
    const offset = (filters.page - 1) * filters.limit;

    const [countRows] = await this.pool.execute<RowDataPacket[]>(
      `SELECT COUNT(*) AS total FROM personal_plans WHERE ${whereSql}`,
      params
    );
    const total = Number(countRows[0]?.total ?? 0);

    const [planRows] = await this.pool.execute<RowDataPacket[]>(
      `SELECT *
       FROM personal_plans
       WHERE ${whereSql}
       ORDER BY id DESC
       LIMIT ? OFFSET ?`,
      [...params, filters.limit, offset]
    );

    const items: PersonalPlanRecord[] = [];
    for (const row of planRows) {
      items.push(await this.buildPlanRecord(row));
    }
    return { items, total };
  }

  async insertPlan(
    conn: PoolConnection,
    input: {
      user_id: string;
      title: string;
      description: string | null;
      goal: string | null;
      total_sessions: number;
      start_date: string | null;
      end_date: string | null;
    }
  ): Promise<string> {
    const schema = await this.taskPlanSchema();
    if (schema.planStyle === 'dates') {
      const [res] = await conn.execute<ResultSetHeader>(
        `INSERT INTO personal_plans
          (user_id, title, description, goal, total_sessions, status, start_date, end_date, created_at, updated_at)
         VALUES (?, ?, ?, ?, ?, 'active', ?, ?, UTC_TIMESTAMP(), UTC_TIMESTAMP())`,
        [
          input.user_id,
          input.title,
          input.description,
          input.goal,
          input.total_sessions,
          input.start_date,
          input.end_date,
        ]
      );
      return String(res.insertId);
    }
    const [res] = await conn.execute<ResultSetHeader>(
      `INSERT INTO personal_plans
        (user_id, title, description, goal, status, start_at, target_end_at, confirmed_at, created_at, updated_at)
       VALUES (?, ?, ?, ?, 'active', ?, ?, UTC_TIMESTAMP(), UTC_TIMESTAMP(), UTC_TIMESTAMP())`,
      [
        input.user_id,
        input.title,
        input.description,
        input.goal,
        input.start_date ? localDateStart(input.start_date) : null,
        input.end_date ? localDateStart(input.end_date,undefined,1) : null,
      ]
    );
    return String(res.insertId);
  }

  async updatePlanFields(
    conn: PoolConnection,
    planId: string,
    userId: string,
    fields: {
      title: string;
      description: string | null;
      goal: string | null;
      total_sessions: number;
      status: string;
      start_date: string | Date | null;
      end_date: string | Date | null;
    }
  ): Promise<void> {
    const schema = await this.taskPlanSchema();
    if (schema.planStyle === 'dates') {
      await conn.execute(
        `UPDATE personal_plans
         SET title = ?,
             description = ?,
             goal = ?,
             total_sessions = ?,
             status = ?,
             start_date = ?,
             end_date = ?,
             updated_at = UTC_TIMESTAMP()
         WHERE id = ? AND user_id = ?`,
        [
          fields.title,
          fields.description,
          fields.goal,
          fields.total_sessions,
          fields.status,
          fields.start_date,
          fields.end_date,
          planId,
          userId,
        ]
      );
      await syncPlanDeadlineWarnings(conn,userId,{id:planId,user_id:userId,...fields},new Date());
      return;
    }
    await conn.execute(
      `UPDATE personal_plans
       SET title = ?,
           description = ?,
           goal = ?,
           status = ?,
           start_at = ?,
           target_end_at = ?,
           updated_at = UTC_TIMESTAMP()
       WHERE id = ? AND user_id = ?`,
      [
        fields.title,
        fields.description,
        fields.goal,
        fields.status,
        fields.start_date,
        fields.end_date,
        planId,
        userId,
      ]
    );
    await syncPlanDeadlineWarnings(conn,userId,{id:planId,user_id:userId,title:fields.title,status:fields.status,
      start_at:fields.start_date,target_end_at:fields.end_date},new Date());
  }

  async resolveSavedPlan(userId:string,reference:string) {
    const schema = await this.taskPlanSchema();
    const [rows] = await this.pool.execute<RowDataPacket[]>(`
      SELECT *,CAST(id AS CHAR) AS id FROM personal_plans
      WHERE user_id=?${schema.planHasDeletedAt ? ' AND deleted_at IS NULL' : ''}
        AND title=? ORDER BY id LIMIT 11`, [userId,reference]);
    return rows.map(row=>({id:row.id,title:row.title,...planDates(row)}));
  }

  async savedPlanSchedule(conn: PoolConnection, userId: string, planId: string) {
    const [tasks] = await conn.execute<RowDataPacket[]>(
      'SELECT * FROM personal_tasks WHERE user_id=? AND plan_id=? AND deleted_at IS NULL ORDER BY id FOR UPDATE',
      [userId, planId]);
    const [events] = await conn.execute<RowDataPacket[]>(
      'SELECT * FROM personal_events WHERE user_id=? AND deleted_at IS NULL ORDER BY id FOR UPDATE', [userId]);
    const [receipts] = await conn.execute<RowDataPacket[]>(`
      SELECT metadata FROM audit_logs WHERE actor_user_id=? AND entity_id=?
        AND action='pa06.plan.commit' AND entity_type='personal_plan' ORDER BY id FOR UPDATE`, [userId,planId]);
    return {tasks,events, eventIds: receipts.length === 1 ? receipts[0].metadata?.event_ids ?? [] : []};
  }

  async applySavedPlanSlot(conn: PoolConnection, userId: string, task: RowDataPacket,
    event: RowDataPacket, start: Date, end: Date, due: Date | null) {
    const startChanged = +new Date(event.start_at) !== +start;
    await eventReminderChanges(conn,userId,String(event.id),start,startChanged,true,true,undefined,true);
    const [changed] = await conn.execute<ResultSetHeader>(`
      UPDATE personal_events SET start_at=?,end_at=?,updated_at=UTC_TIMESTAMP()
      WHERE id=? AND user_id=? AND status='scheduled' AND deleted_at IS NULL`, [start,end,event.id,userId]);
    if (changed.affectedRows !== 1) throw new ConflictException('Linked event changed');
    await this.updateSavedPlanTask(conn,userId,task,due);
  }

  async updateSavedPlanTask(conn: PoolConnection,userId: string,task: RowDataPacket,due: Date | null) {
    const [changed] = await conn.execute<ResultSetHeader>(`
      UPDATE personal_tasks SET due_at=?,updated_at=UTC_TIMESTAMP()
      WHERE id=? AND user_id=? AND status IN ('pending','in_progress','partial') AND deleted_at IS NULL`,
      [due,task.id,userId]);
    if (changed.affectedRows !== 1) throw new ConflictException('Linked task changed');
    await syncDeadlineWarnings(conn,userId,{...task,due_at:due},new Date());
  }

  async markSavedPlanCancelled(conn:PoolConnection,userId:string,planId:string) {
    await conn.execute("UPDATE personal_plans SET status='cancelled',updated_at=UTC_TIMESTAMP() WHERE id=? AND user_id=?",
      [planId,userId]);
    await syncPlanDeadlineWarnings(conn,userId,{id:planId,user_id:userId,status:'cancelled'},new Date());
  }

  async planCancellationTasks(conn:PoolConnection,userId:string,planId:string,roots:string[]) {
    const [rows]=await conn.execute<RowDataPacket[]>(`
      SELECT * FROM personal_tasks WHERE user_id=? AND deleted_at IS NULL ORDER BY id FOR UPDATE`,[userId]);
    const included=new Set(roots);
    for (let changed=true;changed;) {
      changed=false;
      for (const row of rows) {
        if ((row.plan_id==null || String(row.plan_id)===planId) && included.has(String(row.parent_task_id))
            && !included.has(String(row.id))) {
          included.add(String(row.id));
          changed=true;
        }
      }
    }
    return rows.filter(row=>included.has(String(row.id)));
  }

  async syncPlanCompletionStatus(conn: PoolConnection, planId: string): Promise<void> {
    const planRow = await this.findPlanByIdRaw(planId, conn, true);
    if (!planRow || planRow.deleted_at) return;
    const plan = await this.buildPlanRecord(planRow, conn);
    const targetStatus =
      plan.completed_sessions >= plan.total_sessions && plan.total_sessions > 0
        ? 'completed'
        : plan.status === 'completed'
          ? 'active'
          : plan.status;
    if (targetStatus !== plan.status) {
      await conn.execute(
        `UPDATE personal_plans SET status = ?, updated_at = UTC_TIMESTAMP() WHERE id = ?`,
        [targetStatus, planId]
      );
      await syncPlanDeadlineWarnings(conn,String(planRow.user_id),{...planRow,status:targetStatus},new Date());
    } else {
      await conn.execute(
        `UPDATE personal_plans SET updated_at = UTC_TIMESTAMP() WHERE id = ?`,
        [planId]
      );
    }
  }

  // =========================================================================
  // Personal schedule events.
  // =========================================================================

  private async eventColumns(executor: Pick<PoolConnection,'execute'> = this.pool) {
    const [columns] = await executor.execute<RowDataPacket[]>(`SELECT COLUMN_NAME AS name
      FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='personal_events'`);
    return new Set(columns.map(column=>column.name));
  }

  async deleteEventScope(userId:string,id:string,scope?:'single'|'series',original?:string,version?:string) {
    return executeCalendarDelete(this.pool,userId,id,scope,original,version);
  }

  private mapEventRow(row: RowDataPacket, conflictingIds: string[] = []): PersonalEventRecord {
    const rule = parseRecurrenceRule(row.recurrence_rule);
    return {
      id: String(row.id),
      user_id: String(row.user_id),
      plan_id: row.plan_id === null || row.plan_id === undefined ? null : String(row.plan_id),
      plan_title: row.plan_title ? String(row.plan_title) : null,
      title: String(row.title),
      description:
        row.description === null || row.description === undefined ? null : String(row.description),
      location:
        row.location === null || row.location === undefined ? null : String(row.location),
      start_at: isoOrNull(row.start_at) ?? new Date(0).toISOString(),
      end_at: isoOrNull(row.end_at),
      status: String(row.status ?? 'scheduled') as EventStatus,
      timezone: normalizeTimezone(row.timezone ? String(row.timezone) : null),
      series_id: row.series_id ? String(row.series_id) : null,
      recurrence_rule: rule,
      recurrence_index:
        row.recurrence_index === null || row.recurrence_index === undefined
          ? null
          : Number(row.recurrence_index),
      recurrence_exception: Boolean(row.recurrence_exception),
      is_recurring: Boolean(rule || row.series_id),
      has_conflict: conflictingIds.length > 0,
      conflicting_event_ids: conflictingIds,
      created_at: isoOrNull(row.created_at) ?? new Date(0).toISOString(),
      updated_at: isoOrNull(row.updated_at) ?? new Date(0).toISOString(),
    };
  }

  async findConflictingEventIds(
    userId: string,
    startAt: Date,
    endAt: Date | null,
    excludeEventId?: string,
    conn?: PoolConnection
  ): Promise<string[]> {
    const executor = conn ?? this.pool;
    const effectiveEnd=endAt ?? new Date(startAt.getTime()+60*60*1000);
    const [rows]=await executor.execute<RowDataPacket[]>(
      'SELECT * FROM personal_events WHERE user_id=? AND deleted_at IS NULL ORDER BY id',[userId]);
    return overlappingOccurrences(rows,startAt,effectiveEnd,excludeEventId).map(o=>o.occurrence_id);
  }

  async findEventByIdRaw(
    eventId: string,
    conn?: PoolConnection,
    forUpdate = false
  ): Promise<PersonalEventRecord | null> {
    const executor = conn ?? this.pool;
    const lockClause = forUpdate ? ' FOR UPDATE' : '';
    const names=await this.eventColumns(executor);
    const [rows] = await executor.execute<RowDataPacket[]>(
      `SELECT e.*, ${names.has('plan_id') ? 'p.title' : 'NULL'} AS plan_title
       FROM personal_events e
       ${names.has('plan_id') ? 'LEFT JOIN personal_plans p ON p.id=e.plan_id AND p.deleted_at IS NULL' : ''}
       WHERE e.id = ? AND e.deleted_at IS NULL
       LIMIT 1${lockClause}`,
      [eventId]
    );
    if (!rows[0]) return null;
    const startAt = new Date(rows[0].start_at);
    const endAt = rows[0].end_at ? new Date(rows[0].end_at) : null;
    const conflicts =
      String(rows[0].status) === 'scheduled'
        ? await this.findConflictingEventIds(
            String(rows[0].user_id),
            startAt,
            endAt,
            String(rows[0].id),
            conn
          )
        : [];
    return this.mapEventRow(rows[0], conflicts);
  }

  async listEvents(
    userId: string,
    filters: {
      page: number;
      limit: number;
      search?: string;
      status?: string;
      plan_id?: string;
      from?: Date | null;
      to?: Date | null;
    }
  ): Promise<{ items: PersonalEventRecord[]; total: number }> {
    const names = await this.eventColumns();
    if (filters.plan_id && !names.has('plan_id')) return {items:[],total:0};
    const [rows] = await this.pool.execute<RowDataPacket[]>(
      `SELECT e.*, ${eventVersionSql.replace(/\b(title|description|location|start_at|end_at|timezone|recurrence_rule|recurrence_exceptions|status|updated_at|deleted_at)\b/g,'e.$1')} AS version, ${names.has('plan_id') ? 'p.title' : 'NULL'} AS plan_title
       FROM personal_events e ${names.has('plan_id') ? 'LEFT JOIN personal_plans p ON p.id=e.plan_id AND p.deleted_at IS NULL' : ''}
       WHERE e.user_id=? AND ${names.has('recurrence_exception') ? '(e.deleted_at IS NULL OR e.recurrence_exception=1)' : 'e.deleted_at IS NULL'}
       ORDER BY e.start_at,e.id`, [userId]);
    const recurring=rows.some(r=>r.recurrence_rule || r.recurrence_exception);
    const from=filters.from ?? new Date(recurring ? Date.now()-30*86400000 : -8.64e15);
    const to=filters.to ?? new Date(recurring ? Date.now()+90*86400000 : 8.64e15);
    const expanded=expandRecurringEvents(rows.map(eventSeriesRow),from,to);
    const selected=expanded.filter(o=>(!filters.status || o.status===filters.status) &&
      (!filters.plan_id || String(o.plan_id)===filters.plan_id) &&
      (!filters.search?.trim() || [o.title,o.description,o.location].some(v=>
        (v ?? '').toLocaleLowerCase().includes(filters.search!.trim().toLocaleLowerCase()))));
    const offset=(filters.page-1)*filters.limit;
    const items=selected.slice(offset,offset+filters.limit).map(o=>{
      const conflicts=o.status==='scheduled' ? expanded.filter(other=>other.status==='scheduled' &&
        other.occurrence_id!==o.occurrence_id && Date.parse(other.start_at)<Date.parse(o.end_at ?? o.start_at) &&
        Date.parse(other.end_at ?? other.start_at)>Date.parse(o.start_at)).map(other=>other.occurrence_id) : [];
      return {...o,has_conflict:!!conflicts.length,conflicting_event_ids:conflicts} as PersonalEventRecord;
    });
    return {items,total:selected.length};
  }

  async insertEvent(
    conn: PoolConnection,
    input: {
      user_id: string;
      plan_id: string | null;
      title: string;
      description: string | null;
      location: string | null;
      start_at: Date;
      end_at: Date | null;
      timezone?: string;
      series_id?: string | null;
      recurrence_rule?: RecurrenceRule | null;
      recurrence_index?: number | null;
      recurrence_exception?: boolean;
      status?: EventStatus;
    }
  ): Promise<PersonalEventRecord> {
    const tz = normalizeTimezone(input.timezone);
    const seriesId = input.series_id ?? (input.recurrence_rule ? randomUUID() : null);
    const recurrenceIndex =
      input.recurrence_index !== undefined
        ? input.recurrence_index
        : input.recurrence_rule
          ? 0
          : null;
    const names = await this.eventColumns(conn);
    if ((input.plan_id != null && !names.has('plan_id')) ||
        (input.series_id != null && !names.has('series_id')) ||
        (input.recurrence_index != null && !names.has('recurrence_index')) ||
        (input.recurrence_exception && !names.has('recurrence_exception'))) {
      throw new ConflictException('Event linkage cannot be represented in the current schema');
    }
    // Only application-defined identifiers. The compact schema stores recurrence in the rule.
    const fields = {
      user_id: input.user_id,
      ...(names.has('plan_id') ? { plan_id: input.plan_id } : {}),
      title: input.title, description: input.description, location: input.location,
      start_at: input.start_at, end_at: input.end_at, status: input.status ?? 'scheduled',
      timezone: tz,
      ...(names.has('series_id') ? { series_id: seriesId } : {}),
      recurrence_rule: input.recurrence_rule ? JSON.stringify(input.recurrence_rule) : null,
      ...(names.has('recurrence_index') ? { recurrence_index: recurrenceIndex } : {}),
      ...(names.has('recurrence_exception') ? { recurrence_exception: input.recurrence_exception ? 1 : 0 } : {}),
    };
    const columns = Object.keys(fields);
    const [res] = await conn.execute<ResultSetHeader>(
      `INSERT INTO personal_events (${columns.join(', ')}, created_at, updated_at)
       VALUES (${columns.map(() => '?').join(', ')}, UTC_TIMESTAMP(), UTC_TIMESTAMP())`,
      Object.values(fields)
    );
    const created = await this.findEventByIdRaw(String(res.insertId), conn);
    if (!created) throw new Error('Created event could not be reloaded');
    return created;
  }

  async findSeriesException(
    conn: PoolConnection,
    seriesId: string,
    occurrenceIndex: number
  ): Promise<RowDataPacket | null> {
    const [rows] = await conn.execute<RowDataPacket[]>(
      `SELECT * FROM personal_events WHERE series_id = ? AND recurrence_index = ? AND recurrence_exception = 1 LIMIT 1 FOR UPDATE`,
      [seriesId, occurrenceIndex]
    );
    return rows[0] ?? null;
  }

  async updateEventFields(
    conn: PoolConnection,
    eventId: string,
    fields: {
      title: string;
      description: string | null;
      location: string | null;
      start_at: Date;
      end_at: Date | null;
      status: EventStatus;
      plan_id: string | null;
      timezone?: string;
      recurrence_rule?: RecurrenceRule | null;
    }
  ): Promise<PersonalEventRecord> {
    await conn.execute(
      `UPDATE personal_events
       SET title = ?,
           description = ?,
           location = ?,
           start_at = ?,
           end_at = ?,
           status = ?,
           plan_id = ?,
           recurrence_rule = ?,
           updated_at = UTC_TIMESTAMP()
       WHERE id = ?`,
      [
        fields.title,
        fields.description,
        fields.location,
        fields.start_at,
        fields.end_at,
        fields.status,
        fields.plan_id,
        fields.recurrence_rule !== undefined
          ? fields.recurrence_rule
            ? JSON.stringify(fields.recurrence_rule)
            : null
          : null,
        eventId,
      ]
    );
    const updated = await this.findEventByIdRaw(eventId, conn);
    if (!updated) throw new Error('Updated event could not be reloaded');
    return updated;
  }

  async softDeleteFutureExceptions(
    conn: PoolConnection,
    userId: string,
    seriesId: string,
    fromIndex: number
  ): Promise<void> {
    await conn.execute(
      `UPDATE personal_events SET deleted_at = UTC_TIMESTAMP(), status = 'cancelled', updated_at = UTC_TIMESTAMP()
       WHERE user_id = ? AND series_id = ? AND recurrence_exception = 1 AND recurrence_index >= ?`,
      [userId, seriesId, fromIndex]
    );
  }


  // =========================================================================
  // Reminders and delivery history.
  // =========================================================================

  private mapDeliveryRow(row: RowDataPacket): ReminderDeliveryRecord {
    return {
      id: String(row.id),
      reminder_id: String(row.reminder_id),
      device_id: row.device_id === null || row.device_id === undefined ? null : String(row.device_id),
      channel: String(row.delivery_channel),
      status: String(row.status ?? 'pending'),
      attempt_count: Number(row.attempt_count ?? 0),
      next_retry_at: isoOrNull(row.next_retry_at),
      delivered_at: isoOrNull(row.delivered_at),
      acknowledged_at: isoOrNull(row.acknowledged_at),
      error_message:
        row.last_error === null || row.last_error === undefined
          ? null
          : String(row.last_error),
      created_at: isoOrNull(row.created_at) ?? new Date(0).toISOString(),
    };
  }

  private mapReminderRow(
    row: RowDataPacket,
    deliveries: ReminderDeliveryRecord[] = []
  ): PersonalReminderRecord {
    const remindAt = isoOrNull(row.remind_at) ?? new Date(0).toISOString();
    const status = (row.status === 'scheduled' ? 'pending' : String(row.status ?? 'pending')) as ReminderStatus;
    const isOverdue = status === 'pending' && new Date(remindAt).getTime() < Date.now();
    let bound:Record<string,any>|undefined;
    if (row.event_recurrence_rule && occurrenceExceptions(row.event_recurrence_exceptions).bindings?.[String(row.id)])
      bound=boundReminderEvent({title:row.event_title,start_at:row.event_starts_at,end_at:row.event_ends_at,
        timezone:row.event_timezone ?? row.timezone,recurrence_rule:row.event_recurrence_rule,recurrence_exceptions:row.event_recurrence_exceptions},String(row.id));
    return {
      id: String(row.id),
      user_id: String(row.user_id),
      task_id: row.task_id === null || row.task_id === undefined ? null : String(row.task_id),
      task_title: row.task_title ? String(row.task_title) : null,
      event_id: row.event_id === null || row.event_id === undefined ? null : String(row.event_id),
      event_title: bound?.title ?? (row.event_title ? String(row.event_title) : null),
      event_starts_at: isoOrNull(bound?.start_at ?? row.event_starts_at),
      original_start_at:bound?.original_start_at,
      remind_at: remindAt,
      timezone: normalizeTimezone(row.timezone ? String(row.timezone) : null),
      is_overdue: isOverdue,
      advance_minutes: row.advance_minutes == null ? null : Number(row.advance_minutes),
      revision: createHash('sha256').update(JSON.stringify([
        String(row.id), String(row.user_id), row.title, remindAt, row.status,
        row.advance_minutes, row.timezone, row.event_id, row.task_id, row.updated_at,
        bound?.original_start_at,
        deliveries.map(d => [d.id, d.channel, d.device_id, d.status, d.attempt_count,
          d.delivered_at, d.acknowledged_at]),
      ])).digest('hex'),
      message: warningDisplayMessage(String(row.title)),
      channel: deliveries.some(d => d.channel === 'WEB')
        ? (deliveries.some(d => d.channel === 'VOICE') ? 'BOTH' : 'WEB')
        : 'VOICE',
      status,
      deliveries,
      created_at: isoOrNull(row.created_at) ?? new Date(0).toISOString(),
      updated_at: isoOrNull(row.updated_at) ?? new Date(0).toISOString(),
    };
  }

  async listDeliveriesForReminder(
    reminderId: string,
    conn?: PoolConnection,
    forUpdate = false
  ): Promise<ReminderDeliveryRecord[]> {
    const executor = conn ?? this.pool;
    const [rows] = await executor.execute<RowDataPacket[]>(
      `SELECT * FROM reminder_deliveries WHERE reminder_id = ? ORDER BY id DESC${forUpdate ? ' FOR UPDATE' : ''}`,
      [reminderId]
    );
    return rows.map((r) => this.mapDeliveryRow(r));
  }

  async findReminderByIdRaw(
    reminderId: string,
    conn?: PoolConnection,
    forUpdate = false,
    ownerId?: string
  ): Promise<PersonalReminderRecord | null> {
    const executor = conn ?? this.pool;
    const lockClause = forUpdate ? ' FOR UPDATE' : '';
    const [rows] = await executor.execute<RowDataPacket[]>(
      `SELECT r.*, t.title AS task_title, e.title AS event_title, e.start_at AS event_starts_at,
       e.end_at AS event_ends_at,e.timezone AS event_timezone,e.recurrence_rule AS event_recurrence_rule,e.recurrence_exceptions AS event_recurrence_exceptions
       FROM personal_reminders r
       LEFT JOIN personal_tasks t ON t.id = r.task_id AND t.user_id = r.user_id AND t.deleted_at IS NULL
       LEFT JOIN personal_events e ON e.id = r.event_id AND e.user_id = r.user_id
       WHERE r.id = ?${ownerId ? ' AND r.user_id=?' : ''}
       LIMIT 1${lockClause}`,
      ownerId ? [reminderId, ownerId] : [reminderId]
    );
    if (!rows[0]) return null;
    const deliveries = await this.listDeliveriesForReminder(String(rows[0].id), conn, forUpdate);
    return this.mapReminderRow(rows[0], deliveries);
  }

  async listReminders(
    userId: string,
    filters: {
      page: number;
      limit: number;
      status?: string;
      channel?: string;
      task_id?: string;
      event_id?: string;
      overdue?: string;
    }
  ): Promise<{ items: PersonalReminderRecord[]; total: number }> {
    const where: string[] = ['r.user_id = ?', `(r.event_id IS NOT NULL OR r.title NOT LIKE '[PA-22:config:v1]%')`];
    const params: (string | number)[] = [userId];

    if (filters.status?.trim()) {
      where.push(filters.status.trim() === 'pending' ? "r.status IN ('scheduled','pending')" : 'r.status = ?');
      if (filters.status.trim() !== 'pending') params.push(filters.status.trim());
    }
    if (filters.channel?.trim()) {
      const channel = filters.channel.trim();
      where.push(`(SELECT COUNT(DISTINCT d.delivery_channel) FROM reminder_deliveries d
        WHERE d.reminder_id=r.id AND d.delivery_channel IN ('WEB','VOICE')) = ?`);
      params.push(channel === 'BOTH' ? 2 : 1);
      if (channel !== 'BOTH') {
        where.push('EXISTS (SELECT 1 FROM reminder_deliveries d WHERE d.reminder_id=r.id AND d.delivery_channel=?)');
        params.push(channel);
      }
    }
    if (filters.task_id?.trim()) {
      where.push('r.task_id = ?');
      params.push(filters.task_id.trim());
    }
    if (filters.event_id?.trim()) {
      where.push('r.event_id = ?');
      params.push(filters.event_id.trim());
    }
    if (filters.overdue === 'true') {
      where.push(`r.status IN ('scheduled','pending') AND r.remind_at < UTC_TIMESTAMP()`);
    } else if (filters.overdue === 'false') {
      where.push(`NOT (r.status IN ('scheduled','pending') AND r.remind_at < UTC_TIMESTAMP())`);
    }

    const whereSql = where.join(' AND ');
    const offset = (filters.page - 1) * filters.limit;

    const [countRows] = await this.pool.execute<RowDataPacket[]>(
      `SELECT COUNT(*) AS total FROM personal_reminders r WHERE ${whereSql}`,
      params
    );
    const total = Number(countRows[0]?.total ?? 0);

    const [rows] = await this.pool.execute<RowDataPacket[]>(
      `SELECT r.*, t.title AS task_title, e.title AS event_title,e.start_at AS event_starts_at,
        e.end_at AS event_ends_at,e.timezone AS event_timezone,e.recurrence_rule AS event_recurrence_rule,e.recurrence_exceptions AS event_recurrence_exceptions
       FROM personal_reminders r
       LEFT JOIN personal_tasks t ON t.id = r.task_id AND t.user_id = r.user_id AND t.deleted_at IS NULL
       LEFT JOIN personal_events e ON e.id = r.event_id AND e.user_id = r.user_id
       WHERE ${whereSql}
       ORDER BY
         CASE r.status WHEN 'scheduled' THEN 1 WHEN 'pending' THEN 1 WHEN 'delivered' THEN 2 WHEN 'acknowledged' THEN 3 ELSE 4 END ASC,
         r.remind_at ASC,
         r.id DESC
       LIMIT ? OFFSET ?`,
      [...params, filters.limit, offset]
    );

    const items: PersonalReminderRecord[] = [];
    for (const row of rows) {
      const deliveries = await this.listDeliveriesForReminder(String(row.id));
      items.push(this.mapReminderRow(row, deliveries));
    }

    return { items, total };
  }

  buildReminderIdempotencyKey(input: {
    user_id: string;
    task_id: string | null;
    event_id: string | null;
    remind_at: Date;
    message: string;
    channel: ReminderChannel;
  }): string {
    const raw = [
      input.user_id,
      input.event_id ?? 'none',
      input.task_id ?? 'none',
      input.remind_at.toISOString(),
      input.channel,
      input.message.trim().normalize('NFC'),
    ].join(':');
    return createHash('sha256').update(raw).digest('hex');
  }

  async findDuplicateActiveReminder(conn: PoolConnection, userId: string, input: {
    task_id: string | null; event_id: string | null; remind_at: Date; message: string; channel: ReminderChannel; exclude_id?: string; occurrence_start?:string;
  }): Promise<boolean> {
    return hasEquivalentReminder(conn, { ...input, user_id: userId, timezone: 'UTC' }, input.exclude_id);
  }

  async reminderEvents(userId: string, filters: { event_id?: string; from?: Date; to?: Date; occurrence_start?:string },
    conn?: PoolConnection) {
    const executor = conn ?? this.pool;
    const names = await this.eventColumns(executor);
    const optional = (name: string) => names.has(name) ? name : 'NULL';
    const terms = ['user_id=?'];
    const args: (string | Date)[] = [userId];
    if (names.has('deleted_at')) terms.push('deleted_at IS NULL');
    if (filters.event_id) { terms.push('id=?'); args.push(filters.event_id); }
    if (filters.from) { terms.push('(recurrence_rule IS NOT NULL OR start_at>=?)'); args.push(filters.from); }
    if (filters.to) { terms.push('(recurrence_rule IS NOT NULL OR start_at<?)'); args.push(filters.to); }
    const [rows] = await executor.execute<RowDataPacket[]>(`
      SELECT CAST(id AS CHAR) AS id, CAST(user_id AS CHAR) AS user_id,title,status,
        start_at AS starts_at,end_at AS ends_at,${optional('timezone')} AS timezone,
        ${optional('recurrence_rule')} AS recurrence_rule,${optional('series_id')} AS series_id,
        ${optional('recurrence_exceptions')} AS recurrence_exceptions,
        SHA2(JSON_ARRAY(title,start_at,end_at,status,updated_at,${optional('timezone')},
          ${optional('recurrence_rule')},${optional('series_id')},${optional('recurrence_exceptions')}),256) AS version
      FROM personal_events WHERE ${terms.join(' AND ')}
      ORDER BY start_at,id${conn ? ' FOR UPDATE' : ''}`, args);
    return rows.flatMap(row=>{
      if (!row.recurrence_rule) {
        if (filters.occurrence_start) throw new ConflictException('Target is not a recurring occurrence');
        return [row];
      }
      const event=eventSeriesRow(row);
      if (filters.occurrence_start) {
        const occurrence=originalOccurrence(event,filters.occurrence_start);
        return [{...row,title:occurrence.title,starts_at:occurrence.start_at,ends_at:occurrence.end_at,status:occurrence.status,original_start_at:filters.occurrence_start}];
      }
      if (filters.from || filters.to) return expandRecurringEvents([event],filters.from ?? new Date(Date.now()),filters.to ?? new Date(Date.now()+90*86400000))
        .map(o=>({...row,title:o.title,starts_at:o.start_at,ends_at:o.end_at,original_start_at:o.original_start_at}));
      const base=seriesTimes(event);return [{...row,starts_at:base.start_at,ends_at:base.end_at}];
    });
  }

  async insertReminder(
    conn: PoolConnection,
    input: {
      user_id: string;
      task_id: string | null;
      event_id: string | null;
      remind_at: Date;
      timezone?: string;
      message: string;
      channel: ReminderChannel;
      device_id?: string | null;
      idempotency_key?: string;
      advance_minutes?: number;
      occurrence_start?:string;
    }
  ): Promise<PersonalReminderRecord> {
    const reminderId = await insertScheduledReminder(conn, {
      ...input, timezone: normalizeTimezone(input.timezone),
    });
    const created = await this.findReminderByIdRaw(reminderId, conn);
    if (!created) throw new Error('Created reminder could not be reloaded');
    if (input.occurrence_start && created.original_start_at!==input.occurrence_start)
      throw new ConflictException('Created occurrence binding could not be verified');
    return created;
  }

  async updateReminderFields(
    conn: PoolConnection, reminderId: string,
    fields: { user_id: string; message: string; remind_at: Date; timezone: string;
      status: ReminderStatus; advance_minutes: number | null; reset_delivery: boolean },
  ): Promise<PersonalReminderRecord> {
    await conn.execute(`UPDATE personal_reminders SET title=?,remind_at=?,timezone=?,
      status=?,advance_minutes=?,updated_at=UTC_TIMESTAMP() WHERE id=? AND user_id=?`,
      [reminderTitle(fields.message), fields.remind_at, fields.timezone, fields.status,
        fields.advance_minutes, reminderId, fields.user_id]);
    if (fields.status === 'cancelled' || fields.status === 'disabled') {
      // Queued deliveries may already be playing/displayed. Retain their evidence.
      await conn.execute(`UPDATE reminder_deliveries SET status='cancelled',next_retry_at=NULL
        WHERE reminder_id=? AND status IN ('pending','failed')`, [reminderId]);
    } else if (fields.reset_delivery) {
      // Only never-attempted, explicitly re-authorized deliveries can be rearmed.
      await conn.execute(`UPDATE reminder_deliveries SET status='pending',last_error=NULL,
        next_retry_at=NULL WHERE reminder_id=? AND attempt_count=0
        AND status IN ('pending','cancelled','failed')`, [reminderId]);
    }
    const updated = await this.findReminderByIdRaw(reminderId, conn, false, fields.user_id);
    if (!updated || updated.user_id !== fields.user_id) throw new Error('Reminder readback failed');
    return updated;
  }

  async claimWebReminderDeliveries(userId: string) {
    const { planHasDeletedAt } = await this.taskPlanSchema();
    return this.withTransaction(async (conn) => {
      const [rows] = await conn.execute<RowDataPacket[]>(`
        SELECT CAST(d.id AS CHAR) AS delivery_id, CAST(r.id AS CHAR) AS id,
               CASE WHEN ${taskReviewNoticeSql} THEN r.title ELSE COALESCE(e.title,t.title,r.title) END AS message, CASE WHEN ${taskReviewNoticeSql} THEN NULL ELSE COALESCE(${reminderStartSql},t.due_at,TIMESTAMPADD(MINUTE,COALESCE(r.advance_minutes,0),r.remind_at),r.remind_at) END AS start_at,
               r.timezone AS warning_timezone,IF(${taskReviewNoticeSql},'task_result',IF(r.event_id IS NULL AND r.title LIKE '[PA-22:%','deadline','calendar')) AS kind, ${taskReviewExpiresSql} AS expires_at,
               e.title,e.start_at AS anchor_start_at,e.end_at,e.timezone,e.recurrence_rule,e.recurrence_exceptions
        FROM reminder_deliveries d
        JOIN personal_reminders r ON r.id=d.reminder_id
        LEFT JOIN personal_events e ON e.id=r.event_id AND e.user_id=r.user_id
        LEFT JOIN personal_tasks t ON t.id=r.task_id AND t.user_id=r.user_id
        LEFT JOIN personal_plans p ON p.id=t.plan_id AND p.user_id=r.user_id
        WHERE r.user_id=? AND r.status IN ('scheduled','pending','delivered')
          AND d.delivery_channel='WEB' AND d.status='pending'
          AND NOT EXISTS (SELECT 1 FROM reminder_deliveries prior
            WHERE prior.reminder_id=r.id AND prior.delivery_channel='WEB' AND prior.id<d.id
              AND prior.status IN ('pending','queued','delivered','acknowledged'))
          AND r.remind_at <= UTC_TIMESTAMP() AND ${deadlineDeliverySql}
          AND (r.task_id IS NULL OR (t.id IS NOT NULL AND t.deleted_at IS NULL AND t.status<>'cancelled'))
          AND (r.title NOT LIKE '%[PA-15:%' OR (p.id IS NOT NULL AND p.status<>'cancelled'${planHasDeletedAt ? ' AND p.deleted_at IS NULL' : ''}))
          AND (r.event_id IS NOT NULL OR r.title NOT LIKE '[PA-22:%' OR d.acknowledged_at IS NULL)
          AND (r.event_id IS NULL OR (e.status='scheduled' AND e.deleted_at IS NULL
               AND ${reminderBindingSql} AND ${reminderOccurrenceActiveSql} AND ${reminderStartSql} > UTC_TIMESTAMP()))
        ORDER BY r.remind_at,d.id LIMIT 5 FOR UPDATE`, [userId]);
      for (const row of rows) {
        if (row.recurrence_rule) {const event=boundReminderEvent({...row,start_at:row.anchor_start_at},String(row.id),String(row.delivery_id));row.message=event.title;}
        await conn.execute("UPDATE reminder_deliveries SET status='queued', attempt_count=attempt_count+1 WHERE id=? AND status='pending'",
          [row.delivery_id]);
      }
      return rows.map(row => ({ id: row.id, delivery_id: row.delivery_id,
        message: row.kind==='deadline'?deadlineMessage(String(row.message),row.start_at,row.warning_timezone):warningDisplayMessage(String(row.message)), kind:row.kind,expires_at:isoOrNull(row.expires_at),timezone:row.warning_timezone,starts_at: isoOrNull(row.start_at) }));
    });
  }

  async voiceReminderDelivery(userId: string, deviceId: string, attempt?: { delivery: string; reminder: string }) {
    return this.withTransaction(async (conn) => {
      const [rows] = await conn.execute<RowDataPacket[]>(`
        SELECT CAST(d.id AS CHAR) AS delivery_id, CAST(r.id AS CHAR) AS reminder_id,
               CASE WHEN ${taskReviewNoticeSql} THEN r.title ELSE COALESCE(e.title,t.title,r.title) END AS title, CASE WHEN ${taskReviewNoticeSql} THEN NULL ELSE COALESCE(${reminderStartSql},t.due_at,TIMESTAMPADD(MINUTE,COALESCE(r.advance_minutes,0),r.remind_at),r.remind_at) END AS start_at,
               r.timezone AS warning_timezone,IF(${taskReviewNoticeSql},'task_result',IF(r.event_id IS NULL AND r.title LIKE '[PA-22:%','deadline','calendar')) AS kind, ${taskReviewExpiresSql} AS expires_at, e.start_at AS anchor_start_at,e.end_at,e.timezone,
               e.recurrence_rule,e.recurrence_exceptions, UTC_TIMESTAMP() AS checked_at
        FROM reminder_deliveries d JOIN personal_reminders r ON r.id=d.reminder_id
        LEFT JOIN personal_events e ON e.id=r.event_id AND e.user_id=r.user_id
        LEFT JOIN personal_tasks t ON t.id=r.task_id AND t.user_id=r.user_id
        WHERE r.user_id=? AND (d.device_id=? OR d.device_id IS NULL) AND d.delivery_channel='VOICE' AND d.status=?
          AND r.status IN ('scheduled','pending','delivered') AND r.remind_at<=UTC_TIMESTAMP() AND ${deadlineDeliverySql}
          AND (r.event_id IS NOT NULL OR r.title NOT LIKE '[PA-22:%' OR d.acknowledged_at IS NULL)
          AND (r.event_id IS NULL OR (e.status='scheduled' AND e.deleted_at IS NULL
          AND ${reminderBindingSql} AND ${reminderOccurrenceActiveSql} AND ${reminderStartSql}>DATE_SUB(UTC_TIMESTAMP(), INTERVAL 15 MINUTE)))
          ${attempt ? 'AND d.id=? AND r.id=?' : ''}
        ORDER BY r.remind_at,d.id LIMIT 1 FOR UPDATE`,
        attempt ? [userId,deviceId,'queued',attempt.delivery,attempt.reminder] : [userId,deviceId,'pending']);
      const row = rows[0];
      if (!row) return null;
      if (row.recurrence_rule) row.title=boundReminderEvent({...row,start_at:row.anchor_start_at},String(row.reminder_id),String(row.delivery_id)).title;
      if (!attempt) await conn.execute("UPDATE reminder_deliveries SET status='queued', device_id=?,attempt_count=attempt_count+1 WHERE id=? AND status='pending'",
        [deviceId,row.delivery_id]);
      return { delivery_id: row.delivery_id, reminder_id: row.reminder_id, title: warningDisplayMessage(String(row.title)),
        message:row.kind==='deadline'?deadlineMessage(String(row.title),row.start_at,row.warning_timezone):row.kind==='task_result'?warningDisplayMessage(String(row.title)):undefined,kind:row.kind,expires_at:isoOrNull(row.expires_at),timezone:row.warning_timezone,starts_at: isoOrNull(row.start_at), checked_at: isoOrNull(row.checked_at) };
    });
  }

  async completeVoiceReminderDelivery(userId: string, deviceId: string, delivery: string, reminder: string) {
    const [result] = await this.pool.execute<ResultSetHeader>(`
      UPDATE reminder_deliveries d JOIN personal_reminders r ON r.id=d.reminder_id
      LEFT JOIN personal_events e ON e.id=r.event_id AND e.user_id=r.user_id
      SET d.status='delivered', d.delivered_at=UTC_TIMESTAMP(),
          d.last_error=NULL, d.next_retry_at=NULL
      WHERE d.id=? AND r.id=? AND r.user_id=? AND d.device_id=?
        AND (r.event_id IS NULL OR ${reminderBindingSql}) AND d.delivery_channel='VOICE' AND d.status='queued'`, [delivery, reminder, userId, deviceId]);
    if (result.affectedRows === 1) {
      await this.pool.execute(
        `UPDATE personal_reminders SET status='delivered', updated_at=UTC_TIMESTAMP()
         WHERE id=? AND user_id=? AND status IN ('scheduled','pending')`,
        [reminder, userId]
      );
    }
    return result.affectedRows === 1;
  }

  async failVoiceReminderDelivery(
    userId: string,
    deviceId: string,
    delivery: string,
    reminder: string,
    reason = 'playback_failed'
  ) {
    const safeReason = String(reason || 'playback_failed').slice(0, 200);
    const [result] = await this.pool.execute<ResultSetHeader>(`
      UPDATE reminder_deliveries d JOIN personal_reminders r ON r.id=d.reminder_id
      SET d.status='failed',
          d.last_error=?,
          d.next_retry_at=CASE WHEN d.attempt_count < 3 THEN DATE_ADD(UTC_TIMESTAMP(), INTERVAL 15 SECOND) ELSE NULL END
      WHERE d.id=? AND r.id=? AND r.user_id=? AND d.device_id=?
        AND d.delivery_channel='VOICE' AND d.status='queued'`, [safeReason, delivery, reminder, userId, deviceId]);
    return result.affectedRows === 1;
  }

  async markWebReminderDisplayed(userId: string, deliveryId: string) {
    const [result] = await this.pool.execute<ResultSetHeader>(`
      UPDATE reminder_deliveries d JOIN personal_reminders r ON r.id=d.reminder_id
      LEFT JOIN personal_events e ON e.id=r.event_id AND e.user_id=r.user_id
      SET d.status='delivered', d.delivered_at=UTC_TIMESTAMP(),
          d.last_error=NULL, d.next_retry_at=NULL
      WHERE d.id=? AND r.user_id=? AND (r.event_id IS NULL OR ${reminderBindingSql}) AND d.delivery_channel='WEB' AND d.status='queued'`, [deliveryId, userId]);
    return result.affectedRows === 1;
  }

  async acknowledgeWebReminderDelivery(userId: string, deliveryId: string) {
    await this.withTransaction(conn => recordReminderReceipt(conn,userId,null,deliveryId,undefined,'web'));
    return true;
  }

  deadlineReceiptTargets(userId: string, deviceId: string) {
    return deadlineReceiptTargets(this.pool,userId,deviceId);
  }

  acknowledgeDeadlineWarning(userId: string, deviceId: string, reminderId: string, deliveryId: string) {
    return this.withTransaction(conn => recordReminderReceipt(conn,userId,reminderId,deliveryId,deviceId,'deadline'));
  }

  /** Updates candidate rows without ever waiting: rows locked elsewhere are left for the next tick. */
  private async updateUnlockedRows(conn: PoolConnection, table: 'personal_reminders' | 'reminder_deliveries',
    candidates: string, stillDue: string, changes: string): Promise<number> {
    const [found] = await conn.execute<RowDataPacket[]>(candidates);
    if (!found.length) return 0;
    const marks = (rows: RowDataPacket[]) => rows.map(() => '?').join(',');
    const [locked] = await conn.execute<RowDataPacket[]>(
      `SELECT id FROM ${table} WHERE id IN (${marks(found)}) AND ${stillDue} FOR UPDATE SKIP LOCKED`,
      found.map(row => String(row.id)));
    if (!locked.length) return 0;
    const [result] = await conn.execute<ResultSetHeader>(
      `UPDATE ${table} SET ${changes} WHERE id IN (${marks(locked)})`, locked.map(row => String(row.id)));
    return result.affectedRows;
  }

  async processDueWebReminders(limit = 50): Promise<{ processed: number; delivered: number; retried: number }> {
    const boundedLimit = Math.max(1, Math.min(200, Math.floor(limit)));
    return this.withTransaction(async (conn) => {
      // Each step finds its rows with a non-locking read, then locks only those rows. A direct
      // UPDATE scans and locks the whole table, which deadlocked with the task alert sweep.
      // 1. Detect due scheduled reminders and promote them to pending so active WEB/VOICE
      //    clients can claim them without replaying already-delivered or historical items.
      const processed = await this.updateUnlockedRows(conn, 'personal_reminders',
        `SELECT id FROM personal_reminders
         WHERE status='scheduled' AND remind_at <= UTC_TIMESTAMP()
         ORDER BY remind_at ASC
         LIMIT ${boundedLimit}`,
        "status='scheduled' AND remind_at <= UTC_TIMESTAMP()",
        "status='pending', updated_at=UTC_TIMESTAMP()");
      // 2. Re-arm failed deliveries whose retry backoff has elapsed (bounded to < 3 attempts).
      const retryable = `status='failed' AND next_retry_at IS NOT NULL AND next_retry_at <= UTC_TIMESTAMP()
           AND attempt_count < 3 AND delivered_at IS NULL AND acknowledged_at IS NULL`;
      const retriedFailed = await this.updateUnlockedRows(conn, 'reminder_deliveries',
        `SELECT id FROM reminder_deliveries WHERE ${retryable} LIMIT ${boundedLimit}`,
        retryable, "status='pending', next_retry_at=NULL");
      // 3. Recover recently-stuck VOICE queued deliveries (e.g. client disconnect or service restart
      //    after the 120s playback grant expired), strictly bounded to the recent 15-minute window
      //    so historical queued rows are never replayed.
      const recoveredQueued = await this.updateUnlockedRows(conn, 'reminder_deliveries',
        `SELECT d.id FROM reminder_deliveries d
         JOIN personal_reminders r ON r.id=d.reminder_id
         WHERE d.delivery_channel='VOICE' AND d.status='queued'
           AND d.delivered_at IS NULL AND d.acknowledged_at IS NULL
           AND d.attempt_count < 3
           AND r.remind_at <= DATE_SUB(UTC_TIMESTAMP(), INTERVAL 130 SECOND)
           AND r.remind_at >= DATE_SUB(UTC_TIMESTAMP(), INTERVAL 15 MINUTE)
           AND r.status IN ('scheduled','pending','delivered')`,
        `delivery_channel='VOICE' AND status='queued' AND delivered_at IS NULL
           AND acknowledged_at IS NULL AND attempt_count < 3`,
        "status='pending', next_retry_at=NULL, last_error='recovered_after_stale_queue'");
      const retried = retriedFailed + recoveredQueued;
      return { processed, delivered: 0, retried };
    });
  }

  async acknowledgeReminder(
    conn: PoolConnection,
    reminderId: string,
    channel: string,
    deviceId: string | null
  ): Promise<PersonalReminderRecord> {
    const [existing] = await conn.execute<RowDataPacket[]>(
      `SELECT id FROM reminder_deliveries WHERE reminder_id=? AND delivery_channel=?
         AND status IN ('delivered','acknowledged') AND (? IS NULL OR device_id=?)
       ORDER BY id DESC LIMIT 1 FOR UPDATE`, [reminderId,channel,deviceId,deviceId]
    );
    if (!existing[0]) throw new ConflictException('Reminder delivery has not been delivered');
    const [owners]=await conn.execute<RowDataPacket[]>('SELECT user_id FROM personal_reminders WHERE id=?',[reminderId]);
    if (!owners[0]) throw new ConflictException('Reminder unavailable');
    await recordReminderReceipt(conn,String(owners[0].user_id),reminderId,String(existing[0].id),channel==='VOICE'?deviceId ?? undefined:undefined);
    await conn.execute(`UPDATE personal_reminders SET status='acknowledged',updated_at=UTC_TIMESTAMP()
      WHERE id=? AND NOT EXISTS (SELECT 1 FROM reminder_deliveries WHERE reminder_id=?
      AND status NOT IN ('acknowledged','cancelled'))`, [reminderId,reminderId]);
    const updated = await this.findReminderByIdRaw(reminderId, conn);
    if (!updated) throw new Error('Acknowledged reminder could not be reloaded');
    return updated;
  }



  // =========================================================================
  // Personal memories.
  // =========================================================================

  private memorySchemaPromise?: Promise<'v15' | 'consent'>;

  private memorySchema(): Promise<'v15' | 'consent'> {
    if (!this.memorySchemaPromise) {
      this.memorySchemaPromise = this.pool.execute<RowDataPacket[]>(
        `SELECT COLUMN_NAME FROM information_schema.COLUMNS
         WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='personal_memories'
           AND COLUMN_NAME IN ('memory_key','memory_type')`
      ).then(([rows]) => rows.some(row => row.COLUMN_NAME === 'memory_type') ? 'consent' : 'v15');
    }
    return this.memorySchemaPromise;
  }

  private mapMemoryRow(row: RowDataPacket): PersonalMemoryRecord {
    const memoryKey = String(row.memory_type ?? row.memory_key);
    const record = {
      id: String(row.id),
      user_id: String(row.user_id),
      memory_key: memoryKey,
      memory_value: String(row.content ?? row.memory_value),
      ...(memoryKey.startsWith('habit.item.') ? {
        habit_time: row.habit_time ?? null, habit_period: row.habit_period ?? null,
        habit_frequency: row.habit_frequency ?? null,
      } : {}),
      category: row.category === null || row.category === undefined
        ? (['profile.name', 'profile.residence', 'profile.education'].includes(memoryKey) ? 'personal_information' : null)
        : String(row.category),
      confidence:
        row.confidence !== null && row.confidence !== undefined ? Number(row.confidence)
        : row.importance === null || row.importance === undefined ? null : Number(row.importance) / 5,
      source_conversation_id: row.source_conversation_id === null || row.source_conversation_id === undefined
        ? null : String(row.source_conversation_id),
      created_at: isoOrNull(row.created_at) ?? new Date(0).toISOString(),
      updated_at: isoOrNull(row.updated_at) ?? new Date(0).toISOString(),
    };
    return { ...record, revision: createHash('sha256').update(JSON.stringify(record)).digest('hex') };
  }

  async findMemoryByIdRaw(
    memoryId: string,
    conn?: PoolConnection,
    forUpdate = false
  ): Promise<PersonalMemoryRecord | null> {
    const executor = conn ?? this.pool;
    const lockClause = forUpdate ? ' FOR UPDATE' : '';
    if (await this.memorySchema() === 'v15') {
      const [rows] = await executor.execute<RowDataPacket[]>(
        `SELECT * FROM personal_memories WHERE id = ? LIMIT 1${lockClause}`, [memoryId]);
      return rows[0] ? this.mapMemoryRow(rows[0]) : null;
    }
    const [rows] = await executor.execute<RowDataPacket[]>(
      `SELECT * FROM personal_memories
       WHERE id = ? AND deleted_at IS NULL AND consent_revoked_at IS NULL
         AND (expires_at IS NULL OR expires_at > UTC_TIMESTAMP())
       LIMIT 1${lockClause}`,
      [memoryId]
    );
    return rows[0] ? this.mapMemoryRow(rows[0]) : null;
  }

  async findMemoryByKey(
    userId: string,
    memoryKey: string,
    conn?: PoolConnection,
    forUpdate = false
  ): Promise<PersonalMemoryRecord | null> {
    const executor = conn ?? this.pool;
    const lockClause = forUpdate ? ' FOR UPDATE' : '';
    if (await this.memorySchema() === 'v15') {
      const [rows] = await executor.execute<RowDataPacket[]>(
        `SELECT * FROM personal_memories WHERE user_id = ? AND memory_key = ? LIMIT 1${lockClause}`,
        [userId, memoryKey]);
      return rows[0] ? this.mapMemoryRow(rows[0]) : null;
    }
    const [rows] = await executor.execute<RowDataPacket[]>(
      `SELECT * FROM personal_memories
       WHERE user_id = ? AND memory_type = ? AND deleted_at IS NULL AND consent_revoked_at IS NULL
         AND (expires_at IS NULL OR expires_at > UTC_TIMESTAMP())
       ORDER BY updated_at DESC, id DESC LIMIT 1${lockClause}`,
      [userId, memoryKey]
    );
    return rows[0] ? this.mapMemoryRow(rows[0]) : null;
  }

  async listMemories(
    userId: string,
    filters: {
      page: number;
      limit: number;
      search?: string;
      category?: string;
    }
  ): Promise<{ items: PersonalMemoryRecord[]; total: number }> {
    const schema = await this.memorySchema();
    const where: string[] = ['user_id = ?', 'deleted_at IS NULL', 'consent_revoked_at IS NULL',
      '(expires_at IS NULL OR expires_at > UTC_TIMESTAMP())'];
    if (schema === 'v15') where.splice(1);
    const params: (string | number)[] = [userId];

    if (filters.search?.trim()) {
      where.push(schema === 'v15' ? '(memory_key LIKE ? OR memory_value LIKE ?)' : '(memory_type LIKE ? OR content LIKE ?)');
      const like = `%${filters.search.trim()}%`;
      params.push(like, like);
    }
    if (filters.category?.trim()) {
      if (schema === 'v15') {
        where.push('category = ?');
        params.push(filters.category.trim());
      } else if (filters.category.trim() === 'personal_information') {
        where.push("memory_type IN ('profile.name','profile.residence','profile.education')");
      } else {
        where.push('memory_type LIKE ?');
        params.push(`${filters.category.trim()}.%`);
      }
    }

    const whereSql = where.join(' AND ');
    const offset = (filters.page - 1) * filters.limit;

    const [countRows] = await this.pool.execute<RowDataPacket[]>(
      `SELECT COUNT(*) AS total FROM personal_memories WHERE ${whereSql}`,
      params
    );
    const total = Number(countRows[0]?.total ?? 0);

    const [rows] = await this.pool.execute<RowDataPacket[]>(
      `SELECT *
       FROM personal_memories
       WHERE ${whereSql}
       ORDER BY updated_at DESC, id DESC
       LIMIT ? OFFSET ?`,
      [...params, filters.limit, offset]
    );

    return { items: rows.map((r) => this.mapMemoryRow(r)), total };
  }

  async upsertMemory(
    conn: PoolConnection,
    input: {
      user_id: string;
      memory_key: string;
      memory_value: string;
      category: string | null;
      confidence: number | null;
      source_conversation_id: string | null;
    }
  ): Promise<PersonalMemoryRecord> {
    if (await this.memorySchema() === 'v15') {
      await conn.execute(
        `INSERT INTO personal_memories
          (user_id,memory_key,memory_value,category,confidence,source_conversation_id,created_at,updated_at)
         VALUES (?,?,?,?,?,?,UTC_TIMESTAMP(),UTC_TIMESTAMP())
         ON DUPLICATE KEY UPDATE memory_value=VALUES(memory_value),category=COALESCE(VALUES(category),category),
          confidence=COALESCE(VALUES(confidence),confidence),source_conversation_id=COALESCE(VALUES(source_conversation_id),source_conversation_id),
          updated_at=UTC_TIMESTAMP()`,
        [input.user_id,input.memory_key,input.memory_value,input.category,input.confidence,input.source_conversation_id]);
      const legacy = await this.findMemoryByKey(input.user_id,input.memory_key,conn);
      if (!legacy) throw new Error('Saved memory could not be reloaded');
      return legacy;
    }
    const current = await this.findMemoryByKey(input.user_id, input.memory_key, conn, true);
    const importance = input.confidence === null ? null : Math.max(1, Math.min(5, Math.round(input.confidence * 5)));
    if (current) {
      const changeHabit = input.memory_key.startsWith('habit.item.') && current.memory_value !== input.memory_value;
      await conn.execute(
        `UPDATE personal_memories SET content=?,source='personal_assistant',importance=?,
         ${changeHabit ? 'habit_period=?,habit_time=?,habit_frequency=?,habit_recurrence=?,' : ''}
         consented_at=UTC_TIMESTAMP(),consent_revoked_at=NULL,expires_at=NULL,deleted_at=NULL,updated_at=UTC_TIMESTAMP()
         WHERE id=?`, [input.memory_value, importance, ...(changeHabit ? habitColumns(input.memory_key,input.memory_value) : []), current.id]);
    } else {
      await conn.execute(
        `INSERT INTO personal_memories
         (user_id,memory_type,content,source,importance,habit_period,habit_time,habit_frequency,habit_recurrence,consented_at,created_at,updated_at)
         VALUES (?,?,?,'personal_assistant',?,?,?,?,?,UTC_TIMESTAMP(),UTC_TIMESTAMP(),UTC_TIMESTAMP())`,
        [input.user_id, input.memory_key, input.memory_value, importance, ...habitColumns(input.memory_key,input.memory_value)]);
    }
    const saved = await this.findMemoryByKey(input.user_id, input.memory_key, conn);
    if (!saved) throw new Error('Saved memory could not be reloaded');
    return saved;
  }

  async updateMemoryFields(
    conn: PoolConnection,
    memoryId: string,
    fields: {
      memory_key: string;
      memory_value: string;
      category: string | null;
      confidence: number | null;
    }
  ): Promise<PersonalMemoryRecord> {
    if (await this.memorySchema() === 'v15') {
      await conn.execute(
        `UPDATE personal_memories SET memory_key=?,memory_value=?,category=?,confidence=?,updated_at=UTC_TIMESTAMP() WHERE id=?`,
        [fields.memory_key,fields.memory_value,fields.category,fields.confidence,memoryId]);
      const legacy = await this.findMemoryByIdRaw(memoryId,conn);
      if (!legacy) throw new Error('Updated memory could not be reloaded');
      return legacy;
    }
    const before = await this.findMemoryByIdRaw(memoryId, conn);
    const changeHabit = (before?.memory_key.startsWith('habit.item.') || fields.memory_key.startsWith('habit.item.'))
      && (before?.memory_key !== fields.memory_key || before.memory_value !== fields.memory_value);
    await conn.execute(
      `UPDATE personal_memories
       SET ${changeHabit ? 'habit_period=?,habit_time=?,habit_frequency=?,habit_recurrence=?,' : ''} memory_type = ?,
           content = ?,
           importance = ?,
           consented_at = UTC_TIMESTAMP(),
           updated_at = UTC_TIMESTAMP()
       WHERE id = ?`,
      [...(changeHabit ? habitColumns(fields.memory_key,fields.memory_value) : []), fields.memory_key, fields.memory_value,
       fields.confidence === null ? null : Math.max(1, Math.min(5, Math.round(fields.confidence * 5))), memoryId]
    );
    const updated = await this.findMemoryByIdRaw(memoryId, conn);
    if (!updated) throw new Error('Updated memory could not be reloaded');
    return updated;
  }

  async deleteMemoryById(conn: PoolConnection, memoryId: string): Promise<void> {
    if (await this.memorySchema() === 'v15') {
      await conn.execute(`DELETE FROM personal_memories WHERE id = ?`, [memoryId]);
      return;
    }
    await conn.execute(
      `UPDATE personal_memories SET consent_revoked_at=UTC_TIMESTAMP(),deleted_at=UTC_TIMESTAMP(),updated_at=UTC_TIMESTAMP()
       WHERE id = ?`, [memoryId]);
  }

  async verifyUserDeviceOwnership(
    userId: string,
    deviceId: string,
    conn?: PoolConnection
  ): Promise<boolean> {
    const executor = conn ?? this.pool;
    const [rows] = await executor.execute<RowDataPacket[]>(
      `SELECT device_id FROM device_assignments WHERE user_id = ? AND device_id = ? LIMIT 1`,
      [userId, deviceId]
    );
    return Boolean(rows[0]);
  }

  async verifyUserConversationOwnership(
    userId: string,
    conversationId: string,
    conn?: PoolConnection
  ): Promise<boolean> {
    const executor = conn ?? this.pool;
    const [rows] = await executor.execute<RowDataPacket[]>(
      `SELECT id FROM conversations WHERE id = ? AND user_id = ? AND deleted_at IS NULL LIMIT 1`,
      [conversationId, userId]
    );
    return Boolean(rows[0]);
  }
}
