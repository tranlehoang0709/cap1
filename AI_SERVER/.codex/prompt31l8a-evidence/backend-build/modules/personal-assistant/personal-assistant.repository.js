"use strict";
var __decorate = (this && this.__decorate) || function (decorators, target, key, desc) {
    var c = arguments.length, r = c < 3 ? target : desc === null ? desc = Object.getOwnPropertyDescriptor(target, key) : desc, d;
    if (typeof Reflect === "object" && typeof Reflect.decorate === "function") r = Reflect.decorate(decorators, target, key, desc);
    else for (var i = decorators.length - 1; i >= 0; i--) if (d = decorators[i]) r = (c < 3 ? d(r) : c > 3 ? d(target, key, r) : d(target, key)) || r;
    return c > 3 && r && Object.defineProperty(target, key, r), r;
};
var __metadata = (this && this.__metadata) || function (k, v) {
    if (typeof Reflect === "object" && typeof Reflect.metadata === "function") return Reflect.metadata(k, v);
};
var __param = (this && this.__param) || function (paramIndex, decorator) {
    return function (target, key) { decorator(target, key, paramIndex); }
};
Object.defineProperty(exports, "__esModule", { value: true });
exports.PersonalAssistantRepository = void 0;
const reminder_storage_1 = require("../calendar/reminder-storage");
const deadline_warning_1 = require("../calendar/deadline-warning");
const voice_mutation_1 = require("../calendar/voice-mutation");
const reminder_storage_2 = require("../calendar/reminder-storage");
const reminder_receipt_1 = require("../calendar/reminder-receipt");
const node_crypto_1 = require("node:crypto");
const common_1 = require("@nestjs/common");
const database_constants_1 = require("../../database/database.constants");
const personal_assistant_dto_1 = require("./dto/personal-assistant.dto");
const recurrence_1 = require("./recurrence");
function isoOrNull(value) {
    if (!value)
        return null;
    if (value instanceof Date)
        return value.toISOString();
    const parsed = new Date(String(value));
    return Number.isNaN(parsed.getTime()) ? String(value) : parsed.toISOString();
}
function dateOnlyOrNull(value) {
    if (!value)
        return null;
    if (value instanceof Date)
        return value.toISOString().slice(0, 10);
    return String(value).slice(0, 10);
}
const TASK_SUBTASK_METRICS_SELECT = `
  (SELECT COUNT(*) FROM personal_tasks st WHERE st.parent_task_id = t.id AND st.user_id = t.user_id) AS subtask_count,
  (SELECT COUNT(*) FROM personal_tasks st WHERE st.parent_task_id = t.id AND st.user_id = t.user_id AND st.status <> 'cancelled') AS active_subtask_count,
  (SELECT AVG(st.progress_percent) FROM personal_tasks st WHERE st.parent_task_id = t.id AND st.user_id = t.user_id AND st.status <> 'cancelled') AS aggregated_progress_percent
`;
function mapTaskRow(row) {
    const status = String(row.status ?? 'pending');
    const completed = status === 'completed';
    const cancelled = status === 'cancelled';
    const ownProgress = Number(row.progress_percent ?? (completed ? 100 : 0));
    const rawAgg = row.aggregated_progress_percent;
    const aggregatedProgressPercent = rawAgg === undefined || rawAgg === null
        ? null
        : Math.min(100, Math.max(0, Math.round(Number(rawAgg))));
    const effectiveProgressPercent = aggregatedProgressPercent !== null ? aggregatedProgressPercent : ownProgress;
    return {
        id: String(row.id),
        user_id: String(row.user_id),
        plan_id: row.plan_id === null || row.plan_id === undefined ? null : String(row.plan_id),
        plan_title: row.plan_title ? String(row.plan_title) : null,
        event_id: row.event_id === null || row.event_id === undefined ? null : String(row.event_id),
        event_title: row.event_title ? String(row.event_title) : null,
        parent_task_id: row.parent_task_id === null || row.parent_task_id === undefined
            ? null
            : String(row.parent_task_id),
        parent_task_title: row.parent_task_title ? String(row.parent_task_title) : null,
        session_number: row.session_number !== null && row.session_number !== undefined
            ? Number(row.session_number)
            : row.step_order !== null && row.step_order !== undefined
                ? Number(row.step_order)
                : null,
        title: String(row.title),
        description: row.description === null || row.description === undefined ? null : String(row.description),
        status,
        priority: (personal_assistant_dto_1.ALLOWED_TASK_PRIORITIES.includes(row.priority) ? row.priority : 'MEDIUM'),
        progress_percent: ownProgress,
        aggregated_progress_percent: aggregatedProgressPercent,
        effective_progress_percent: effectiveProgressPercent,
        ...(row.active_subtask_count !== undefined && row.active_subtask_count !== null
            ? { active_subtask_count: Number(row.active_subtask_count) }
            : {}),
        due_at: isoOrNull(row.due_at),
        completed_at: isoOrNull(row.completed_at),
        cancelled_at: isoOrNull(row.cancelled_at),
        cancel_reason: row.cancel_reason === null || row.cancel_reason === undefined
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
let PersonalAssistantRepository = class PersonalAssistantRepository {
    pool;
    constructor(pool) {
        this.pool = pool;
    }
    async withTransaction(work) {
        const conn = await this.pool.getConnection();
        let commitStarted = false;
        try {
            await conn.beginTransaction();
            const result = await work(conn);
            commitStarted = true;
            await conn.commit();
            return result;
        }
        catch (error) {
            await conn.rollback();
            if (!commitStarted && error && typeof error === 'object' && Object.isExtensible(error))
                Object.defineProperty(error, 'transactionRolledBack', { value: true, configurable: true });
            throw error;
        }
        finally {
            conn.release();
        }
    }
    async findTaskByIdRaw(taskId, conn, forUpdate = false) {
        const executor = conn ?? this.pool;
        const lockClause = forUpdate ? ' FOR UPDATE' : '';
        const [rows] = await executor.execute(`SELECT t.*, p.title AS plan_title, pt.title AS parent_task_title,
              ${TASK_SUBTASK_METRICS_SELECT}
       FROM personal_tasks t
       LEFT JOIN personal_plans p ON p.id = t.plan_id
       LEFT JOIN personal_tasks pt ON pt.id = t.parent_task_id
       WHERE t.id = ?
       LIMIT 1${lockClause}`, [taskId]);
        if (!rows[0])
            return null;
        return {
            ...mapTaskRow(rows[0]),
            deleted_at: isoOrNull(rows[0].deleted_at),
        };
    }
    async findSubtasksByParentId(userId, parentTaskId, conn) {
        const executor = conn ?? this.pool;
        const schema = await this.taskPlanSchema();
        const [rows] = await executor.execute(`SELECT t.*, p.title AS plan_title, pt.title AS parent_task_title, ${schema.taskHasEventId ? 'ev.title' : 'NULL'} AS event_title,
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
         t.id DESC`, [parentTaskId, userId]);
        return rows.map(mapTaskRow);
    }
    async listTasks(userId, filters) {
        const where = ['t.user_id = ?', 't.deleted_at IS NULL'];
        const params = [userId];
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
        const orderBySql = filters.sort_by === 'priority_desc'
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
        const [countRows] = await this.pool.execute(`SELECT COUNT(*) AS total FROM personal_tasks t WHERE ${whereSql}`, params);
        const total = Number(countRows[0]?.total ?? 0);
        const schema = await this.taskPlanSchema();
        const [rows] = await this.pool.execute(`SELECT t.*, p.title AS plan_title, pt.title AS parent_task_title, ${schema.taskHasEventId ? 'ev.title' : 'NULL'} AS event_title,
              ${TASK_SUBTASK_METRICS_SELECT}
       FROM personal_tasks t
       LEFT JOIN personal_plans p ON p.id = t.plan_id AND p.user_id = t.user_id${schema.planHasDeletedAt ? ' AND p.deleted_at IS NULL' : ''}
       LEFT JOIN personal_tasks pt ON pt.id = t.parent_task_id AND pt.deleted_at IS NULL
       ${schema.taskHasEventId ? 'LEFT JOIN personal_events ev ON ev.id = t.event_id AND ev.user_id = t.user_id' : ''}
       WHERE ${whereSql}
       ORDER BY ${orderBySql}
       LIMIT ? OFFSET ?`, [...params, filters.limit, offset]);
        const summary = await this.getUserTaskSummary(userId);
        return {
            items: rows.map(mapTaskRow),
            total,
            summary,
        };
    }
    async getUserTaskSummary(userId, conn) {
        const executor = conn ?? this.pool;
        const [rows] = await executor.execute(`SELECT
         COALESCE(SUM(CASE WHEN status = 'completed' THEN 1 ELSE 0 END), 0) AS completed_tasks,
         COALESCE(SUM(CASE WHEN status NOT IN ('completed', 'cancelled') THEN 1 ELSE 0 END), 0) AS pending_tasks,
         COALESCE(SUM(CASE WHEN status = 'cancelled' THEN 1 ELSE 0 END), 0) AS cancelled_tasks,
         COUNT(*) AS total_tasks
       FROM personal_tasks
       WHERE user_id = ? AND deleted_at IS NULL`, [userId]);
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
    async listIncompleteTasks(userId, page, limit) {
        const where = "t.user_id = ? AND t.deleted_at IS NULL AND t.status IN ('pending', 'in_progress', 'partial')";
        const [counts] = await this.pool.execute(`SELECT COUNT(*) AS total FROM personal_tasks t WHERE ${where}`, [userId]);
        const schema = await this.taskPlanSchema();
        const [rows] = await this.pool.execute(`SELECT t.*, p.title AS plan_title, ${schema.taskHasEventId ? 'ev.title' : 'NULL'} AS event_title
       FROM personal_tasks t
       LEFT JOIN personal_plans p ON p.id = t.plan_id AND p.user_id = t.user_id${schema.planHasDeletedAt ? ' AND p.deleted_at IS NULL' : ''}
       ${schema.taskHasEventId ? 'LEFT JOIN personal_events ev ON ev.id = t.event_id AND ev.user_id = t.user_id' : ''}
       WHERE ${where}
       ORDER BY t.due_at IS NULL, t.due_at, t.id DESC LIMIT ? OFFSET ?`, [userId, limit, (page - 1) * limit]);
        return { items: rows.map(mapTaskRow), total: Number(counts[0]?.total ?? 0) };
    }
    async getMissedPlanSessions(userId, now, conn) {
        const schema = await this.taskPlanSchema();
        const [rows] = await (conn ?? this.pool).execute(`SELECT t.id, t.plan_id, t.${schema.taskOrderCol} AS session_number, t.status, t.due_at
       FROM personal_tasks t
       JOIN personal_plans p ON p.id = t.plan_id AND p.user_id = t.user_id${schema.planHasDeletedAt ? ' AND p.deleted_at IS NULL' : ''} AND p.status<>'cancelled'
       WHERE t.user_id = ? AND t.deleted_at IS NULL AND t.${schema.taskOrderCol} IS NOT NULL
         AND t.due_at < ?
       ORDER BY t.plan_id, t.${schema.taskOrderCol}, t.id`, [userId, now]);
        const warnings = [];
        let planId = '', streak = 0, lastSession = 0, firstTaskId = '';
        const flush = () => {
            if (streak >= 3)
                warnings.push({ plan_id: planId, consecutive_missed_sessions: streak, first_missed_task_id: firstTaskId });
        };
        for (const row of rows) {
            const currentPlan = String(row.plan_id);
            if (currentPlan !== planId) {
                flush();
                planId = currentPlan;
                streak = 0;
                lastSession = 0;
            }
            const session = Number(row.session_number);
            const missed = ['pending', 'in_progress', 'partial'].includes(String(row.status));
            if (!missed || session !== lastSession + 1) {
                streak = 0;
                firstTaskId = '';
            }
            if (missed) {
                if (streak === 0)
                    firstTaskId = String(row.id);
                streak += 1;
            }
            lastSession = session;
        }
        flush();
        return warnings;
    }
    async getTaskReport(userId, start, end) {
        const [rows] = await this.pool.execute(`SELECT COALESCE(SUM(status <> 'cancelled'),0) AS total_tasks,
              COALESCE(SUM(status = 'cancelled'),0) AS cancelled_tasks,
              COALESCE(SUM(status = 'completed' AND completed_at < ?), 0) AS completed_tasks,
              COALESCE(SUM(status <> 'cancelled' AND (status <> 'completed' OR completed_at >= ? OR completed_at IS NULL)), 0) AS incomplete_tasks
       FROM personal_tasks
       WHERE user_id = ? AND deleted_at IS NULL
         AND due_at >= ? AND due_at < ?`, [end, end, userId, start, end]);
        const total = Number(rows[0]?.total_tasks ?? 0);
        const completed = Number(rows[0]?.completed_tasks ?? 0);
        return { total_tasks: total, completed_tasks: completed, cancelled_tasks: Number(rows[0]?.cancelled_tasks ?? 0),
            incomplete_tasks: Number(rows[0]?.incomplete_tasks ?? 0),
            completion_percent: total ? Math.round(completed * 100 / total) : 0 };
    }
    async getTaskDeadlines(userId, now) {
        const schema = await this.taskPlanSchema();
        const [rows] = await this.pool.execute(`SELECT t.*, p.title AS plan_title, ${schema.taskHasEventId ? 'ev.title' : 'NULL'} AS event_title
       FROM personal_tasks t
       LEFT JOIN personal_plans p ON p.id = t.plan_id AND p.deleted_at IS NULL
       ${schema.taskHasEventId ? 'LEFT JOIN personal_events ev ON ev.id=t.event_id AND ev.user_id=t.user_id' : ''}
       WHERE t.user_id = ? AND t.deleted_at IS NULL
         AND t.status IN ('pending', 'in_progress', 'partial') AND t.due_at IS NOT NULL
         AND t.due_at < DATE_ADD(?, INTERVAL 3 DAY)
       ORDER BY t.due_at, t.id`, [userId, now]);
        return rows.map((row) => ({ ...mapTaskRow(row), deadline_state: new Date(row.due_at).getTime() < now.getTime() ? 'overdue' :
                new Date(row.due_at).getTime() < now.getTime() + 86400000 ? 'within_1_day' : 'within_3_days' }));
    }
    async taskWarningConfiguration(userId, taskId, change) {
        return this.withTransaction(async (conn) => {
            const [owners] = await conn.execute('SELECT id FROM users WHERE id=? FOR UPDATE', [userId]);
            if (!owners[0])
                throw new common_1.ConflictException('Owner unavailable');
            const task = await this.findTaskByIdRaw(taskId, conn, true);
            if (!task || task.user_id !== userId || task.deleted_at)
                throw new common_1.ConflictException('Task unavailable');
            if (change)
                return (0, deadline_warning_1.saveDeadlineConfig)(conn, userId, task, change.expected_revision, change, new Date());
            const { config } = await (0, deadline_warning_1.deadlineConfig)(conn, userId, taskId);
            return { id: taskId, user_id: userId, title: task.title, due_at: task.due_at, ...config,
                revision: (0, deadline_warning_1.deadlineRevision)(task, config) };
        });
    }
    async sweepTaskAlerts(now) {
        const [users] = await this.pool.execute(`SELECT DISTINCT user_id FROM personal_tasks WHERE deleted_at IS NULL AND due_at IS NOT NULL`);
        for (const user of users) {
            const userId = String(user.user_id);
            await this.withTransaction(async (conn) => {
                const [owners] = await conn.execute(`SELECT id FROM users WHERE id = ? FOR UPDATE`, [userId]);
                if (!owners[0])
                    return;
                const [tasks] = await conn.execute(`SELECT * FROM personal_tasks WHERE user_id=? FOR UPDATE`, [userId]);
                for (const task of tasks)
                    await (0, deadline_warning_1.syncDeadlineWarnings)(conn, userId, task, now);
                const missedPlans = await this.getMissedPlanSessions(userId, now, conn);
                const activeMisses = new Set(missedPlans.map(item => item.first_missed_task_id));
                const [oldAlerts] = await conn.execute(`SELECT r.id, r.task_id, r.title AS message, t.status, t.deleted_at, t.due_at
           FROM personal_reminders r LEFT JOIN personal_tasks t ON t.id = r.task_id
           WHERE r.user_id = ? AND r.status IN ('scheduled','pending')
             AND r.title LIKE '%[PA-15:%'`, [userId]);
                for (const alert of oldAlerts) {
                    const active = !alert.deleted_at && ['pending', 'in_progress', 'partial'].includes(String(alert.status));
                    const keep = active && activeMisses.has(String(alert.task_id));
                    if (!keep) {
                        await conn.execute(`UPDATE personal_reminders SET status = 'cancelled', updated_at = UTC_TIMESTAMP() WHERE id = ?`, [alert.id]);
                        await conn.execute(`UPDATE reminder_deliveries SET status = 'cancelled' WHERE reminder_id = ? AND status = 'pending'`, [alert.id]);
                    }
                }
                for (const missed of missedPlans) {
                    const tag = `[PA-15:${missed.first_missed_task_id}]`;
                    const message = `Plan ${missed.plan_id}: 3 consecutive sessions missed ${tag}`;
                    await this.insertTaskAlertIfAbsent(conn, userId, missed.first_missed_task_id, tag, message, now);
                }
            });
        }
    }
    async insertTaskAlertIfAbsent(conn, userId, taskId, tag, message, now) {
        const [existing] = await conn.execute(`SELECT id FROM personal_reminders WHERE user_id = ? AND task_id = ? AND title LIKE ? LIMIT 1`, [userId, taskId, `%${tag}`]);
        if (!existing[0])
            await this.insertReminder(conn, {
                user_id: userId, task_id: taskId, event_id: null, remind_at: now,
                message, channel: 'WEB',
            });
    }
    async findPlanByIdRaw(planId, conn, forUpdate = false) {
        const executor = conn ?? this.pool;
        const lockClause = forUpdate ? ' FOR UPDATE' : '';
        const [rows] = await executor.execute(`SELECT * FROM personal_plans WHERE id = ? LIMIT 1${lockClause}`, [planId]);
        return rows[0] ?? null;
    }
    taskPlanSchemaPromise;
    taskPlanSchema() {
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
                .execute(`SELECT TABLE_NAME, COLUMN_NAME
           FROM information_schema.COLUMNS
           WHERE TABLE_SCHEMA = DATABASE()
             AND TABLE_NAME IN ('personal_tasks', 'personal_plans')
             AND COLUMN_NAME IN ('session_number', 'step_order', 'event_id', 'start_date', 'end_date', 'total_sessions', 'start_at', 'target_end_at', 'confirmed_at', 'cancelled_at', 'cancel_reason', 'deleted_at')`)
                .then(([rows]) => {
                const has = (table, col) => rows.some((r) => String(r.TABLE_NAME) === table && String(r.COLUMN_NAME) === col);
                return {
                    taskOrderCol: has('personal_tasks', 'session_number') ? 'session_number' : 'step_order',
                    taskHasEventId: has('personal_tasks', 'event_id'),
                    taskCancellationDetails: has('personal_tasks', 'cancelled_at') && has('personal_tasks', 'cancel_reason'),
                    planStyle: has('personal_plans', 'start_date') ? 'dates' : 'timestamps',
                    planHasTotalSessions: has('personal_plans', 'total_sessions'),
                    planHasDeletedAt: has('personal_plans', 'deleted_at'),
                };
            });
        }
        return this.taskPlanSchemaPromise;
    }
    async findSessionTaskByPlanAndNumber(planId, sessionNumber, conn, forUpdate = false) {
        const schema = await this.taskPlanSchema();
        const executor = conn ?? this.pool;
        const lockClause = forUpdate ? ' FOR UPDATE' : '';
        const [rows] = await executor.execute(`SELECT t.*, p.title AS plan_title
       FROM personal_tasks t
       LEFT JOIN personal_plans p ON p.id = t.plan_id
       WHERE t.plan_id = ? AND t.${schema.taskOrderCol} = ? AND t.deleted_at IS NULL
       ORDER BY t.id ASC
       LIMIT 1${lockClause}`, [planId, sessionNumber]);
        return rows[0] ? mapTaskRow(rows[0]) : null;
    }
    async insertTask(conn, input) {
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
        const [res] = await conn.execute(`INSERT INTO personal_tasks
        (${cols.join(', ')}, created_at, updated_at)
       VALUES (${cols.map(() => '?').join(', ')}, UTC_TIMESTAMP(), UTC_TIMESTAMP())`, values);
        const created = await this.findTaskByIdRaw(String(res.insertId), conn);
        if (!created)
            throw new Error('Created task could not be reloaded');
        await (0, deadline_warning_1.syncDeadlineWarnings)(conn, created.user_id, created, new Date());
        const { deleted_at: _deleted, ...publicTask } = created;
        void _deleted;
        return publicTask;
    }
    async updateTaskFields(conn, taskId, fields) {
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
        await conn.execute(`UPDATE personal_tasks
       SET ${setClauses.join(', ')}
       WHERE id = ? AND deleted_at IS NULL`, params);
        const updated = await this.findTaskByIdRaw(taskId, conn);
        if (!updated)
            throw new Error('Updated task could not be reloaded');
        await (0, deadline_warning_1.syncDeadlineWarnings)(conn, updated.user_id, updated, new Date());
        const { deleted_at: _deleted, ...publicTask } = updated;
        void _deleted;
        return publicTask;
    }
    async updateTaskPriorityOnly(conn, taskId, priority) {
        await conn.execute(`UPDATE personal_tasks
       SET priority = ?, updated_at = UTC_TIMESTAMP()
       WHERE id = ? AND deleted_at IS NULL`, [priority, taskId]);
        const updated = await this.findTaskByIdRaw(taskId, conn);
        if (!updated)
            throw new Error('Updated task could not be reloaded');
        await (0, deadline_warning_1.syncDeadlineWarnings)(conn, updated.user_id, updated, new Date());
        const { deleted_at: _deleted, ...publicTask } = updated;
        void _deleted;
        return publicTask;
    }
    async markTaskCompleted(conn, taskId) {
        await conn.execute(`UPDATE personal_tasks
       SET status = 'completed',
           progress_percent = 100,
           completed_at = COALESCE(completed_at, UTC_TIMESTAMP()),
           updated_at = UTC_TIMESTAMP()
       WHERE id = ?`, [taskId]);
        const updated = await this.findTaskByIdRaw(taskId, conn);
        if (!updated)
            throw new Error('Completed task could not be reloaded');
        await (0, deadline_warning_1.syncDeadlineWarnings)(conn, updated.user_id, updated, new Date());
        const { deleted_at: _deleted, ...publicTask } = updated;
        void _deleted;
        return publicTask;
    }
    async markTaskReopened(conn, taskId, status, progressPercent) {
        await conn.execute(`UPDATE personal_tasks
       SET status = ?,
           progress_percent = ?,
           completed_at = NULL,
           updated_at = UTC_TIMESTAMP()
       WHERE id = ? AND deleted_at IS NULL`, [status, progressPercent, taskId]);
        const updated = await this.findTaskByIdRaw(taskId, conn);
        if (!updated)
            throw new Error('Reopened task could not be reloaded');
        await (0, deadline_warning_1.syncDeadlineWarnings)(conn, updated.user_id, updated, new Date());
        const { deleted_at: _deleted, ...publicTask } = updated;
        void _deleted;
        return publicTask;
    }
    async detachSubtasksOnParentDelete(conn, userId, parentTaskId) {
        await conn.execute(`UPDATE personal_tasks
       SET parent_task_id = NULL, updated_at = UTC_TIMESTAMP()
       WHERE parent_task_id = ? AND user_id = ?`, [parentTaskId, userId]);
    }
    async markTaskCancelled(conn, taskId, reason) {
        const schema = await this.taskPlanSchema();
        await conn.execute(`UPDATE personal_tasks
       SET status = 'cancelled',
           ${schema.taskCancellationDetails ? 'cancelled_at=COALESCE(cancelled_at,UTC_TIMESTAMP()),cancel_reason=?,' : ''}
           updated_at = UTC_TIMESTAMP()
       WHERE id = ? AND deleted_at IS NULL`, schema.taskCancellationDetails ? [reason, taskId] : [taskId]);
        const updated = await this.findTaskByIdRaw(taskId, conn);
        if (!updated)
            throw new Error('Cancelled task could not be reloaded');
        await (0, deadline_warning_1.syncDeadlineWarnings)(conn, updated.user_id, updated, new Date());
        const { deleted_at: _deleted, ...publicTask } = updated;
        void _deleted;
        return publicTask;
    }
    async softDeleteTask(conn, userId, taskId) {
        const task = await this.findTaskByIdRaw(taskId, conn, true);
        if (task?.user_id === userId)
            await (0, deadline_warning_1.syncDeadlineWarnings)(conn, userId, { ...task, deleted_at: new Date() }, new Date());
        await conn.execute('UPDATE personal_tasks SET deleted_at=UTC_TIMESTAMP(),updated_at=UTC_TIMESTAMP() WHERE id=? AND user_id=? AND deleted_at IS NULL', [taskId, userId]);
    }
    async findTasksByTitleReference(userId, reference) {
        const trimmed = reference.trim();
        const schema = await this.taskPlanSchema();
        const [rows] = await this.pool.execute(`SELECT t.*, p.title AS plan_title, pt.title AS parent_task_title, ${schema.taskHasEventId ? 'ev.title' : 'NULL'} AS event_title,
              ${TASK_SUBTASK_METRICS_SELECT}
       FROM personal_tasks t
       LEFT JOIN personal_plans p ON p.id = t.plan_id AND p.user_id = t.user_id${schema.planHasDeletedAt ? ' AND p.deleted_at IS NULL' : ''}
       LEFT JOIN personal_tasks pt ON pt.id = t.parent_task_id AND pt.deleted_at IS NULL
       ${schema.taskHasEventId ? 'LEFT JOIN personal_events ev ON ev.id = t.event_id AND ev.user_id = t.user_id' : ''}
       WHERE t.user_id = ?
         AND t.deleted_at IS NULL
         AND t.status != 'cancelled'
         AND t.title LIKE ?
       ORDER BY
         CASE WHEN LOWER(t.title) = LOWER(?) THEN 0 ELSE 1 END ASC,
         t.id DESC
       LIMIT 10`, [userId, `%${trimmed}%`, trimmed]);
        return rows.map(mapTaskRow);
    }
    async buildPlanRecord(planRow, conn) {
        const executor = conn ?? this.pool;
        const planId = String(planRow.id);
        const [taskRows] = await executor.execute(`SELECT *
       FROM personal_tasks
       WHERE plan_id = ? AND user_id = ?
       ORDER BY id ASC`, [planId, String(planRow.user_id)]);
        const rawSessionNum = (row) => row.session_number !== null && row.session_number !== undefined
            ? Number(row.session_number)
            : row.step_order !== null && row.step_order !== undefined
                ? Number(row.step_order)
                : null;
        const activeRows = taskRows
            .filter((row) => !row.deleted_at)
            .sort((a, b) => Number(rawSessionNum(a) ?? Infinity) - Number(rawSessionNum(b) ?? Infinity));
        const deletedCount = taskRows.length - activeRows.length;
        const sessionKey = (row) => {
            const num = rawSessionNum(row);
            return num === null ? `task:${row.id}` : `session:${num}`;
        };
        const activeSessionCount = new Set(activeRows.map(sessionKey)).size;
        const declaredTotal = Math.max(0, Number(planRow.total_sessions ?? 0));
        const totalSessions = Math.max(activeSessionCount, declaredTotal - deletedCount);
        const sessions = activeRows.map((r, idx) => {
            const status = String(r.status ?? 'pending');
            const completed = status === 'completed';
            const num = rawSessionNum(r);
            return {
                id: String(r.id),
                task_id: String(r.id),
                session_number: num !== null ? num : idx + 1,
                title: String(r.title),
                description: r.description === null || r.description === undefined ? null : String(r.description),
                status,
                priority: (personal_assistant_dto_1.ALLOWED_TASK_PRIORITIES.includes(r.priority) ? r.priority : 'MEDIUM'),
                progress_percent: Number(r.progress_percent ?? (completed ? 100 : 0)),
                completed_at: isoOrNull(r.completed_at),
                updated_at: isoOrNull(r.updated_at) ?? new Date(0).toISOString(),
            };
        });
        const completedSessionKeys = new Set();
        for (const row of activeRows) {
            if (row.status === 'completed')
                completedSessionKeys.add(sessionKey(row));
        }
        const completedSessions = Math.min(totalSessions, completedSessionKeys.size);
        const cancelledSessions = new Set(activeRows.filter(row => row.status === 'cancelled').map(sessionKey)).size;
        const remainingSessions = Math.max(0, totalSessions - completedSessions - cancelledSessions);
        const progressPercent = totalSessions > 0 ? Math.round((completedSessions / totalSessions) * 100) : 0;
        return {
            id: planId,
            user_id: String(planRow.user_id),
            title: String(planRow.title),
            description: planRow.description === null || planRow.description === undefined
                ? null
                : String(planRow.description),
            goal: planRow.goal === null || planRow.goal === undefined ? null : String(planRow.goal),
            status: String(planRow.status ?? 'active'),
            total_sessions: totalSessions,
            completed_sessions: completedSessions,
            remaining_sessions: remainingSessions,
            cancelled_sessions: cancelledSessions,
            progress_percent: progressPercent,
            start_date: dateOnlyOrNull(planRow.start_at ?? planRow.start_date),
            end_date: dateOnlyOrNull(planRow.target_end_at ?? planRow.end_date),
            created_at: isoOrNull(planRow.created_at) ?? new Date(0).toISOString(),
            updated_at: isoOrNull(planRow.updated_at) ?? new Date(0).toISOString(),
            sessions,
        };
    }
    async listPlans(userId, filters) {
        const where = ['user_id = ?'];
        const params = [userId];
        if (filters.status?.trim()) {
            where.push('status = ?');
            params.push(filters.status.trim());
        }
        const whereSql = where.join(' AND ');
        const offset = (filters.page - 1) * filters.limit;
        const [countRows] = await this.pool.execute(`SELECT COUNT(*) AS total FROM personal_plans WHERE ${whereSql}`, params);
        const total = Number(countRows[0]?.total ?? 0);
        const [planRows] = await this.pool.execute(`SELECT *
       FROM personal_plans
       WHERE ${whereSql}
       ORDER BY id DESC
       LIMIT ? OFFSET ?`, [...params, filters.limit, offset]);
        const items = [];
        for (const row of planRows) {
            items.push(await this.buildPlanRecord(row));
        }
        return { items, total };
    }
    async insertPlan(conn, input) {
        const schema = await this.taskPlanSchema();
        if (schema.planStyle === 'dates') {
            const [res] = await conn.execute(`INSERT INTO personal_plans
          (user_id, title, description, goal, total_sessions, status, start_date, end_date, created_at, updated_at)
         VALUES (?, ?, ?, ?, ?, 'active', ?, ?, UTC_TIMESTAMP(), UTC_TIMESTAMP())`, [
                input.user_id,
                input.title,
                input.description,
                input.goal,
                input.total_sessions,
                input.start_date,
                input.end_date,
            ]);
            return String(res.insertId);
        }
        const [res] = await conn.execute(`INSERT INTO personal_plans
        (user_id, title, description, goal, status, start_at, target_end_at, confirmed_at, created_at, updated_at)
       VALUES (?, ?, ?, ?, 'active', ?, ?, UTC_TIMESTAMP(), UTC_TIMESTAMP(), UTC_TIMESTAMP())`, [
            input.user_id,
            input.title,
            input.description,
            input.goal,
            input.start_date,
            input.end_date,
        ]);
        return String(res.insertId);
    }
    async updatePlanFields(conn, planId, userId, fields) {
        const schema = await this.taskPlanSchema();
        if (schema.planStyle === 'dates') {
            await conn.execute(`UPDATE personal_plans
         SET title = ?,
             description = ?,
             goal = ?,
             total_sessions = ?,
             status = ?,
             start_date = ?,
             end_date = ?,
             updated_at = UTC_TIMESTAMP()
         WHERE id = ? AND user_id = ?`, [
                fields.title,
                fields.description,
                fields.goal,
                fields.total_sessions,
                fields.status,
                fields.start_date,
                fields.end_date,
                planId,
                userId,
            ]);
            return;
        }
        await conn.execute(`UPDATE personal_plans
       SET title = ?,
           description = ?,
           goal = ?,
           status = ?,
           start_at = ?,
           target_end_at = ?,
           updated_at = UTC_TIMESTAMP()
       WHERE id = ? AND user_id = ?`, [
            fields.title,
            fields.description,
            fields.goal,
            fields.status,
            fields.start_date,
            fields.end_date,
            planId,
            userId,
        ]);
    }
    async resolveSavedPlan(userId, reference) {
        const schema = await this.taskPlanSchema();
        const [rows] = await this.pool.execute(`
      SELECT *,CAST(id AS CHAR) AS id FROM personal_plans
      WHERE user_id=?${schema.planHasDeletedAt ? ' AND deleted_at IS NULL' : ''}
        AND title=? ORDER BY id LIMIT 11`, [userId, reference]);
        return rows.map(row => ({ id: row.id, title: row.title,
            start_date: dateOnlyOrNull(row.start_at ?? row.start_date), end_date: dateOnlyOrNull(row.target_end_at ?? row.end_date) }));
    }
    async savedPlanSchedule(conn, userId, planId) {
        const [tasks] = await conn.execute('SELECT * FROM personal_tasks WHERE user_id=? AND plan_id=? AND deleted_at IS NULL ORDER BY id FOR UPDATE', [userId, planId]);
        const [events] = await conn.execute('SELECT * FROM personal_events WHERE user_id=? AND deleted_at IS NULL ORDER BY id FOR UPDATE', [userId]);
        const [receipts] = await conn.execute(`
      SELECT metadata FROM audit_logs WHERE actor_user_id=? AND entity_id=?
        AND action='pa06.plan.commit' AND entity_type='personal_plan' ORDER BY id FOR UPDATE`, [userId, planId]);
        return { tasks, events, eventIds: receipts.length === 1 ? receipts[0].metadata?.event_ids ?? [] : [] };
    }
    async applySavedPlanSlot(conn, userId, task, event, start, end, due) {
        const startChanged = +new Date(event.start_at) !== +start;
        await (0, reminder_storage_1.eventReminderChanges)(conn, userId, String(event.id), start, startChanged, true, true, undefined, true);
        const [changed] = await conn.execute(`
      UPDATE personal_events SET start_at=?,end_at=?,updated_at=UTC_TIMESTAMP()
      WHERE id=? AND user_id=? AND status='scheduled' AND deleted_at IS NULL`, [start, end, event.id, userId]);
        if (changed.affectedRows !== 1)
            throw new common_1.ConflictException('Linked event changed');
        await this.updateSavedPlanTask(conn, userId, task, due);
    }
    async updateSavedPlanTask(conn, userId, task, due) {
        const [changed] = await conn.execute(`
      UPDATE personal_tasks SET due_at=?,updated_at=UTC_TIMESTAMP()
      WHERE id=? AND user_id=? AND status IN ('pending','in_progress','partial') AND deleted_at IS NULL`, [due, task.id, userId]);
        if (changed.affectedRows !== 1)
            throw new common_1.ConflictException('Linked task changed');
        await (0, deadline_warning_1.syncDeadlineWarnings)(conn, userId, { ...task, due_at: due }, new Date());
    }
    async markSavedPlanCancelled(conn, userId, planId) {
        await conn.execute("UPDATE personal_plans SET status='cancelled',updated_at=UTC_TIMESTAMP() WHERE id=? AND user_id=?", [planId, userId]);
    }
    async planCancellationTasks(conn, userId, planId, roots) {
        const [rows] = await conn.execute(`
      SELECT * FROM personal_tasks WHERE user_id=? AND deleted_at IS NULL ORDER BY id FOR UPDATE`, [userId]);
        const included = new Set(roots);
        for (let changed = true; changed;) {
            changed = false;
            for (const row of rows) {
                if ((row.plan_id == null || String(row.plan_id) === planId) && included.has(String(row.parent_task_id))
                    && !included.has(String(row.id))) {
                    included.add(String(row.id));
                    changed = true;
                }
            }
        }
        return rows.filter(row => included.has(String(row.id)));
    }
    async syncPlanCompletionStatus(conn, planId) {
        const planRow = await this.findPlanByIdRaw(planId, conn, true);
        if (!planRow || planRow.deleted_at)
            return;
        const plan = await this.buildPlanRecord(planRow, conn);
        const targetStatus = plan.completed_sessions >= plan.total_sessions && plan.total_sessions > 0
            ? 'completed'
            : plan.status === 'completed'
                ? 'active'
                : plan.status;
        if (targetStatus !== plan.status) {
            await conn.execute(`UPDATE personal_plans SET status = ?, updated_at = UTC_TIMESTAMP() WHERE id = ?`, [targetStatus, planId]);
        }
        else {
            await conn.execute(`UPDATE personal_plans SET updated_at = UTC_TIMESTAMP() WHERE id = ?`, [planId]);
        }
    }
    async eventColumns(executor = this.pool) {
        const [columns] = await executor.execute(`SELECT COLUMN_NAME AS name
      FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='personal_events'`);
        return new Set(columns.map(column => column.name));
    }
    async deleteEventScope(userId, id, scope, original, version) {
        return (0, voice_mutation_1.executeCalendarDelete)(this.pool, userId, id, scope, original, version);
    }
    mapEventRow(row, conflictingIds = []) {
        const rule = (0, recurrence_1.parseRecurrenceRule)(row.recurrence_rule);
        return {
            id: String(row.id),
            user_id: String(row.user_id),
            plan_id: row.plan_id === null || row.plan_id === undefined ? null : String(row.plan_id),
            plan_title: row.plan_title ? String(row.plan_title) : null,
            title: String(row.title),
            description: row.description === null || row.description === undefined ? null : String(row.description),
            location: row.location === null || row.location === undefined ? null : String(row.location),
            start_at: isoOrNull(row.start_at) ?? new Date(0).toISOString(),
            end_at: isoOrNull(row.end_at),
            status: String(row.status ?? 'scheduled'),
            timezone: (0, recurrence_1.normalizeTimezone)(row.timezone ? String(row.timezone) : null),
            series_id: row.series_id ? String(row.series_id) : null,
            recurrence_rule: rule,
            recurrence_index: row.recurrence_index === null || row.recurrence_index === undefined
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
    async findConflictingEventIds(userId, startAt, endAt, excludeEventId, conn) {
        const executor = conn ?? this.pool;
        const effectiveEnd = endAt ?? new Date(startAt.getTime() + 60 * 60 * 1000);
        const [rows] = await executor.execute('SELECT * FROM personal_events WHERE user_id=? AND deleted_at IS NULL ORDER BY id', [userId]);
        return (0, recurrence_1.overlappingOccurrences)(rows, startAt, effectiveEnd, excludeEventId).map(o => o.occurrence_id);
    }
    async findEventByIdRaw(eventId, conn, forUpdate = false) {
        const executor = conn ?? this.pool;
        const lockClause = forUpdate ? ' FOR UPDATE' : '';
        const names = await this.eventColumns(executor);
        const [rows] = await executor.execute(`SELECT e.*, ${names.has('plan_id') ? 'p.title' : 'NULL'} AS plan_title
       FROM personal_events e
       ${names.has('plan_id') ? 'LEFT JOIN personal_plans p ON p.id=e.plan_id AND p.deleted_at IS NULL' : ''}
       WHERE e.id = ? AND e.deleted_at IS NULL
       LIMIT 1${lockClause}`, [eventId]);
        if (!rows[0])
            return null;
        const startAt = new Date(rows[0].start_at);
        const endAt = rows[0].end_at ? new Date(rows[0].end_at) : null;
        const conflicts = String(rows[0].status) === 'scheduled'
            ? await this.findConflictingEventIds(String(rows[0].user_id), startAt, endAt, String(rows[0].id), conn)
            : [];
        return this.mapEventRow(rows[0], conflicts);
    }
    async listEvents(userId, filters) {
        const names = await this.eventColumns();
        if (filters.plan_id && !names.has('plan_id'))
            return { items: [], total: 0 };
        const [rows] = await this.pool.execute(`SELECT e.*, ${voice_mutation_1.eventVersionSql.replace(/\b(title|description|location|start_at|end_at|timezone|recurrence_rule|recurrence_exceptions|status|updated_at|deleted_at)\b/g, 'e.$1')} AS version, ${names.has('plan_id') ? 'p.title' : 'NULL'} AS plan_title
       FROM personal_events e ${names.has('plan_id') ? 'LEFT JOIN personal_plans p ON p.id=e.plan_id AND p.deleted_at IS NULL' : ''}
       WHERE e.user_id=? AND ${names.has('recurrence_exception') ? '(e.deleted_at IS NULL OR e.recurrence_exception=1)' : 'e.deleted_at IS NULL'}
       ORDER BY e.start_at,e.id`, [userId]);
        const recurring = rows.some(r => r.recurrence_rule || r.recurrence_exception);
        const from = filters.from ?? new Date(recurring ? Date.now() - 30 * 86400000 : -8.64e15);
        const to = filters.to ?? new Date(recurring ? Date.now() + 90 * 86400000 : 8.64e15);
        const expanded = (0, recurrence_1.expandRecurringEvents)(rows.map(recurrence_1.eventSeriesRow), from, to);
        const selected = expanded.filter(o => (!filters.status || o.status === filters.status) &&
            (!filters.plan_id || String(o.plan_id) === filters.plan_id) &&
            (!filters.search?.trim() || [o.title, o.description, o.location].some(v => (v ?? '').toLocaleLowerCase().includes(filters.search.trim().toLocaleLowerCase()))));
        const offset = (filters.page - 1) * filters.limit;
        const items = selected.slice(offset, offset + filters.limit).map(o => {
            const conflicts = o.status === 'scheduled' ? expanded.filter(other => other.status === 'scheduled' &&
                other.occurrence_id !== o.occurrence_id && Date.parse(other.start_at) < Date.parse(o.end_at ?? o.start_at) &&
                Date.parse(other.end_at ?? other.start_at) > Date.parse(o.start_at)).map(other => other.occurrence_id) : [];
            return { ...o, has_conflict: !!conflicts.length, conflicting_event_ids: conflicts };
        });
        return { items, total: selected.length };
    }
    async insertEvent(conn, input) {
        const tz = (0, recurrence_1.normalizeTimezone)(input.timezone);
        const seriesId = input.series_id ?? (input.recurrence_rule ? (0, node_crypto_1.randomUUID)() : null);
        const recurrenceIndex = input.recurrence_index !== undefined
            ? input.recurrence_index
            : input.recurrence_rule
                ? 0
                : null;
        const [res] = await conn.execute(`INSERT INTO personal_events
        (user_id, plan_id, title, description, location, start_at, end_at, status, timezone, series_id, recurrence_rule, recurrence_index, recurrence_exception, created_at, updated_at)
       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, UTC_TIMESTAMP(), UTC_TIMESTAMP())`, [
            input.user_id,
            input.plan_id,
            input.title,
            input.description,
            input.location,
            input.start_at,
            input.end_at,
            input.status ?? 'scheduled',
            tz,
            seriesId,
            input.recurrence_rule ? JSON.stringify(input.recurrence_rule) : null,
            recurrenceIndex,
            input.recurrence_exception ? 1 : 0,
        ]);
        const created = await this.findEventByIdRaw(String(res.insertId), conn);
        if (!created)
            throw new Error('Created event could not be reloaded');
        return created;
    }
    async findSeriesException(conn, seriesId, occurrenceIndex) {
        const [rows] = await conn.execute(`SELECT * FROM personal_events WHERE series_id = ? AND recurrence_index = ? AND recurrence_exception = 1 LIMIT 1 FOR UPDATE`, [seriesId, occurrenceIndex]);
        return rows[0] ?? null;
    }
    async updateEventFields(conn, eventId, fields) {
        await conn.execute(`UPDATE personal_events
       SET title = ?,
           description = ?,
           location = ?,
           start_at = ?,
           end_at = ?,
           status = ?,
           plan_id = ?,
           recurrence_rule = ?,
           updated_at = UTC_TIMESTAMP()
       WHERE id = ?`, [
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
        ]);
        const updated = await this.findEventByIdRaw(eventId, conn);
        if (!updated)
            throw new Error('Updated event could not be reloaded');
        return updated;
    }
    async softDeleteFutureExceptions(conn, userId, seriesId, fromIndex) {
        await conn.execute(`UPDATE personal_events SET deleted_at = UTC_TIMESTAMP(), status = 'cancelled', updated_at = UTC_TIMESTAMP()
       WHERE user_id = ? AND series_id = ? AND recurrence_exception = 1 AND recurrence_index >= ?`, [userId, seriesId, fromIndex]);
    }
    mapDeliveryRow(row) {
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
            error_message: row.last_error === null || row.last_error === undefined
                ? null
                : String(row.last_error),
            created_at: isoOrNull(row.created_at) ?? new Date(0).toISOString(),
        };
    }
    mapReminderRow(row, deliveries = []) {
        const remindAt = isoOrNull(row.remind_at) ?? new Date(0).toISOString();
        const status = (row.status === 'scheduled' ? 'pending' : String(row.status ?? 'pending'));
        const isOverdue = status === 'pending' && new Date(remindAt).getTime() < Date.now();
        let bound;
        if (row.event_recurrence_rule && (0, recurrence_1.occurrenceExceptions)(row.event_recurrence_exceptions).bindings?.[String(row.id)])
            bound = (0, reminder_storage_2.boundReminderEvent)({ title: row.event_title, start_at: row.event_starts_at, end_at: row.event_ends_at,
                timezone: row.event_timezone ?? row.timezone, recurrence_rule: row.event_recurrence_rule, recurrence_exceptions: row.event_recurrence_exceptions }, String(row.id));
        return {
            id: String(row.id),
            user_id: String(row.user_id),
            task_id: row.task_id === null || row.task_id === undefined ? null : String(row.task_id),
            task_title: row.task_title ? String(row.task_title) : null,
            event_id: row.event_id === null || row.event_id === undefined ? null : String(row.event_id),
            event_title: bound?.title ?? (row.event_title ? String(row.event_title) : null),
            event_starts_at: isoOrNull(bound?.start_at ?? row.event_starts_at),
            original_start_at: bound?.original_start_at,
            remind_at: remindAt,
            timezone: (0, recurrence_1.normalizeTimezone)(row.timezone ? String(row.timezone) : null),
            is_overdue: isOverdue,
            advance_minutes: row.advance_minutes == null ? null : Number(row.advance_minutes),
            revision: (0, node_crypto_1.createHash)('sha256').update(JSON.stringify([
                String(row.id), String(row.user_id), row.title, remindAt, row.status,
                row.advance_minutes, row.timezone, row.event_id, row.task_id, row.updated_at,
                bound?.original_start_at,
                deliveries.map(d => [d.id, d.channel, d.device_id, d.status, d.attempt_count,
                    d.delivered_at, d.acknowledged_at]),
            ])).digest('hex'),
            message: String(row.title),
            channel: deliveries.some(d => d.channel === 'WEB')
                ? (deliveries.some(d => d.channel === 'VOICE') ? 'BOTH' : 'WEB')
                : 'VOICE',
            status,
            deliveries,
            created_at: isoOrNull(row.created_at) ?? new Date(0).toISOString(),
            updated_at: isoOrNull(row.updated_at) ?? new Date(0).toISOString(),
        };
    }
    async listDeliveriesForReminder(reminderId, conn, forUpdate = false) {
        const executor = conn ?? this.pool;
        const [rows] = await executor.execute(`SELECT * FROM reminder_deliveries WHERE reminder_id = ? ORDER BY id DESC${forUpdate ? ' FOR UPDATE' : ''}`, [reminderId]);
        return rows.map((r) => this.mapDeliveryRow(r));
    }
    async findReminderByIdRaw(reminderId, conn, forUpdate = false, ownerId) {
        const executor = conn ?? this.pool;
        const lockClause = forUpdate ? ' FOR UPDATE' : '';
        const [rows] = await executor.execute(`SELECT r.*, t.title AS task_title, e.title AS event_title, e.start_at AS event_starts_at,
       e.end_at AS event_ends_at,e.timezone AS event_timezone,e.recurrence_rule AS event_recurrence_rule,e.recurrence_exceptions AS event_recurrence_exceptions
       FROM personal_reminders r
       LEFT JOIN personal_tasks t ON t.id = r.task_id AND t.user_id = r.user_id AND t.deleted_at IS NULL
       LEFT JOIN personal_events e ON e.id = r.event_id AND e.user_id = r.user_id
       WHERE r.id = ?${ownerId ? ' AND r.user_id=?' : ''}
       LIMIT 1${lockClause}`, ownerId ? [reminderId, ownerId] : [reminderId]);
        if (!rows[0])
            return null;
        const deliveries = await this.listDeliveriesForReminder(String(rows[0].id), conn, forUpdate);
        return this.mapReminderRow(rows[0], deliveries);
    }
    async listReminders(userId, filters) {
        const where = ['r.user_id = ?', `(r.event_id IS NOT NULL OR r.title NOT LIKE '[PA-22:config:v1]%')`];
        const params = [userId];
        if (filters.status?.trim()) {
            where.push(filters.status.trim() === 'pending' ? "r.status IN ('scheduled','pending')" : 'r.status = ?');
            if (filters.status.trim() !== 'pending')
                params.push(filters.status.trim());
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
        }
        else if (filters.overdue === 'false') {
            where.push(`NOT (r.status IN ('scheduled','pending') AND r.remind_at < UTC_TIMESTAMP())`);
        }
        const whereSql = where.join(' AND ');
        const offset = (filters.page - 1) * filters.limit;
        const [countRows] = await this.pool.execute(`SELECT COUNT(*) AS total FROM personal_reminders r WHERE ${whereSql}`, params);
        const total = Number(countRows[0]?.total ?? 0);
        const [rows] = await this.pool.execute(`SELECT r.*, t.title AS task_title, e.title AS event_title,e.start_at AS event_starts_at,
        e.end_at AS event_ends_at,e.timezone AS event_timezone,e.recurrence_rule AS event_recurrence_rule,e.recurrence_exceptions AS event_recurrence_exceptions
       FROM personal_reminders r
       LEFT JOIN personal_tasks t ON t.id = r.task_id AND t.user_id = r.user_id AND t.deleted_at IS NULL
       LEFT JOIN personal_events e ON e.id = r.event_id AND e.user_id = r.user_id
       WHERE ${whereSql}
       ORDER BY
         CASE r.status WHEN 'scheduled' THEN 1 WHEN 'pending' THEN 1 WHEN 'delivered' THEN 2 WHEN 'acknowledged' THEN 3 ELSE 4 END ASC,
         r.remind_at ASC,
         r.id DESC
       LIMIT ? OFFSET ?`, [...params, filters.limit, offset]);
        const items = [];
        for (const row of rows) {
            const deliveries = await this.listDeliveriesForReminder(String(row.id));
            items.push(this.mapReminderRow(row, deliveries));
        }
        return { items, total };
    }
    buildReminderIdempotencyKey(input) {
        const raw = [
            input.user_id,
            input.event_id ?? 'none',
            input.task_id ?? 'none',
            input.remind_at.toISOString(),
            input.channel,
            input.message.trim().normalize('NFC'),
        ].join(':');
        return (0, node_crypto_1.createHash)('sha256').update(raw).digest('hex');
    }
    async findDuplicateActiveReminder(conn, userId, input) {
        return (0, reminder_storage_2.hasEquivalentReminder)(conn, { ...input, user_id: userId, timezone: 'UTC' }, input.exclude_id);
    }
    async reminderEvents(userId, filters, conn) {
        const executor = conn ?? this.pool;
        const names = await this.eventColumns(executor);
        const optional = (name) => names.has(name) ? name : 'NULL';
        const terms = ['user_id=?'];
        const args = [userId];
        if (names.has('deleted_at'))
            terms.push('deleted_at IS NULL');
        if (filters.event_id) {
            terms.push('id=?');
            args.push(filters.event_id);
        }
        if (filters.from) {
            terms.push('(recurrence_rule IS NOT NULL OR start_at>=?)');
            args.push(filters.from);
        }
        if (filters.to) {
            terms.push('(recurrence_rule IS NOT NULL OR start_at<?)');
            args.push(filters.to);
        }
        const [rows] = await executor.execute(`
      SELECT CAST(id AS CHAR) AS id, CAST(user_id AS CHAR) AS user_id,title,status,
        start_at AS starts_at,end_at AS ends_at,${optional('timezone')} AS timezone,
        ${optional('recurrence_rule')} AS recurrence_rule,${optional('series_id')} AS series_id,
        ${optional('recurrence_exceptions')} AS recurrence_exceptions,
        SHA2(JSON_ARRAY(title,start_at,end_at,status,updated_at,${optional('timezone')},
          ${optional('recurrence_rule')},${optional('series_id')},${optional('recurrence_exceptions')}),256) AS version
      FROM personal_events WHERE ${terms.join(' AND ')}
      ORDER BY start_at,id${conn ? ' FOR UPDATE' : ''}`, args);
        return rows.flatMap(row => {
            if (!row.recurrence_rule) {
                if (filters.occurrence_start)
                    throw new common_1.ConflictException('Target is not a recurring occurrence');
                return [row];
            }
            const event = (0, recurrence_1.eventSeriesRow)(row);
            if (filters.occurrence_start) {
                const occurrence = (0, recurrence_1.originalOccurrence)(event, filters.occurrence_start);
                return [{ ...row, title: occurrence.title, starts_at: occurrence.start_at, ends_at: occurrence.end_at, status: occurrence.status, original_start_at: filters.occurrence_start }];
            }
            if (filters.from || filters.to)
                return (0, recurrence_1.expandRecurringEvents)([event], filters.from ?? new Date(Date.now()), filters.to ?? new Date(Date.now() + 90 * 86400000))
                    .map(o => ({ ...row, title: o.title, starts_at: o.start_at, ends_at: o.end_at, original_start_at: o.original_start_at }));
            const base = (0, recurrence_1.seriesTimes)(event);
            return [{ ...row, starts_at: base.start_at, ends_at: base.end_at }];
        });
    }
    async insertReminder(conn, input) {
        const reminderId = await (0, reminder_storage_2.insertScheduledReminder)(conn, {
            ...input, timezone: (0, recurrence_1.normalizeTimezone)(input.timezone),
        });
        const created = await this.findReminderByIdRaw(reminderId, conn);
        if (!created)
            throw new Error('Created reminder could not be reloaded');
        if (input.occurrence_start && created.original_start_at !== input.occurrence_start)
            throw new common_1.ConflictException('Created occurrence binding could not be verified');
        return created;
    }
    async updateReminderFields(conn, reminderId, fields) {
        await conn.execute(`UPDATE personal_reminders SET title=?,remind_at=?,timezone=?,
      status=?,advance_minutes=?,updated_at=UTC_TIMESTAMP() WHERE id=? AND user_id=?`, [(0, reminder_storage_2.reminderTitle)(fields.message), fields.remind_at, fields.timezone, fields.status,
            fields.advance_minutes, reminderId, fields.user_id]);
        if (fields.status === 'cancelled' || fields.status === 'disabled') {
            await conn.execute(`UPDATE reminder_deliveries SET status='cancelled',next_retry_at=NULL
        WHERE reminder_id=? AND status IN ('pending','failed')`, [reminderId]);
        }
        else if (fields.reset_delivery) {
            await conn.execute(`UPDATE reminder_deliveries SET status='pending',last_error=NULL,
        next_retry_at=NULL WHERE reminder_id=? AND attempt_count=0
        AND status IN ('pending','cancelled','failed')`, [reminderId]);
        }
        const updated = await this.findReminderByIdRaw(reminderId, conn, false, fields.user_id);
        if (!updated || updated.user_id !== fields.user_id)
            throw new Error('Reminder readback failed');
        return updated;
    }
    async claimWebReminderDeliveries(userId) {
        const { planHasDeletedAt } = await this.taskPlanSchema();
        return this.withTransaction(async (conn) => {
            const [rows] = await conn.execute(`
        SELECT CAST(d.id AS CHAR) AS delivery_id, CAST(r.id AS CHAR) AS id,
               COALESCE(e.title,t.title,r.title) AS message, COALESCE(${reminder_storage_2.reminderStartSql},t.due_at) AS start_at,
               r.timezone AS warning_timezone,IF(r.event_id IS NULL AND r.title LIKE '[PA-22:%','deadline','calendar') AS kind,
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
          AND r.remind_at <= UTC_TIMESTAMP() AND ${deadline_warning_1.deadlineDeliverySql}
          AND (r.task_id IS NULL OR (t.id IS NOT NULL AND t.deleted_at IS NULL AND t.status<>'cancelled'))
          AND (r.title NOT LIKE '%[PA-15:%' OR (p.id IS NOT NULL AND p.status<>'cancelled'${planHasDeletedAt ? ' AND p.deleted_at IS NULL' : ''}))
          AND (r.event_id IS NOT NULL OR r.title NOT LIKE '[PA-22:%' OR d.acknowledged_at IS NULL)
          AND (r.event_id IS NULL OR (e.status='scheduled' AND e.deleted_at IS NULL
               AND ${reminder_storage_2.reminderBindingSql} AND ${reminder_storage_2.reminderOccurrenceActiveSql} AND ${reminder_storage_2.reminderStartSql} > UTC_TIMESTAMP()))
        ORDER BY r.remind_at,d.id LIMIT 5 FOR UPDATE`, [userId]);
            for (const row of rows) {
                if (row.recurrence_rule) {
                    const event = (0, reminder_storage_2.boundReminderEvent)({ ...row, start_at: row.anchor_start_at }, String(row.id), String(row.delivery_id));
                    row.message = event.title;
                }
                await conn.execute("UPDATE reminder_deliveries SET status='queued', attempt_count=attempt_count+1 WHERE id=? AND status='pending'", [row.delivery_id]);
            }
            return rows.map(row => ({ id: row.id, delivery_id: row.delivery_id,
                message: row.kind === 'deadline' ? (0, deadline_warning_1.deadlineMessage)(String(row.message), row.start_at, row.warning_timezone) : String(row.message), kind: row.kind, timezone: row.warning_timezone, starts_at: isoOrNull(row.start_at) }));
        });
    }
    async voiceReminderDelivery(userId, deviceId, attempt) {
        return this.withTransaction(async (conn) => {
            const [rows] = await conn.execute(`
        SELECT CAST(d.id AS CHAR) AS delivery_id, CAST(r.id AS CHAR) AS reminder_id,
               COALESCE(e.title,t.title) AS title, COALESCE(${reminder_storage_2.reminderStartSql},t.due_at) AS start_at,
               r.timezone AS warning_timezone,IF(r.event_id IS NULL AND r.title LIKE '[PA-22:%','deadline','calendar') AS kind, e.start_at AS anchor_start_at,e.end_at,e.timezone,
               e.recurrence_rule,e.recurrence_exceptions, UTC_TIMESTAMP() AS checked_at
        FROM reminder_deliveries d JOIN personal_reminders r ON r.id=d.reminder_id
        LEFT JOIN personal_events e ON e.id=r.event_id AND e.user_id=r.user_id
        LEFT JOIN personal_tasks t ON t.id=r.task_id AND t.user_id=r.user_id
        WHERE r.user_id=? AND (d.device_id=? OR (d.device_id IS NULL AND r.task_id IS NOT NULL AND r.title LIKE '[PA-22:%')) AND d.delivery_channel='VOICE' AND d.status=?
          AND r.status IN ('scheduled','pending','delivered') AND r.remind_at<=UTC_TIMESTAMP() AND ${deadline_warning_1.deadlineDeliverySql}
          AND (r.event_id IS NOT NULL OR r.title NOT LIKE '[PA-22:%' OR d.acknowledged_at IS NULL)
          AND (r.event_id IS NULL OR (e.status='scheduled' AND e.deleted_at IS NULL
          AND ${reminder_storage_2.reminderBindingSql} AND ${reminder_storage_2.reminderOccurrenceActiveSql} AND ${reminder_storage_2.reminderStartSql}>UTC_TIMESTAMP()))
          ${attempt ? 'AND d.id=? AND r.id=?' : ''}
        ORDER BY r.remind_at,d.id LIMIT 1 FOR UPDATE`, attempt ? [userId, deviceId, 'queued', attempt.delivery, attempt.reminder] : [userId, deviceId, 'pending']);
            const row = rows[0];
            if (!row)
                return null;
            if (row.recurrence_rule)
                row.title = (0, reminder_storage_2.boundReminderEvent)({ ...row, start_at: row.anchor_start_at }, String(row.reminder_id), String(row.delivery_id)).title;
            if (!attempt)
                await conn.execute("UPDATE reminder_deliveries SET status='queued', device_id=?,attempt_count=attempt_count+1 WHERE id=? AND status='pending'", [deviceId, row.delivery_id]);
            return { delivery_id: row.delivery_id, reminder_id: row.reminder_id, title: String(row.title),
                message: row.kind === 'deadline' ? (0, deadline_warning_1.deadlineMessage)(String(row.title), row.start_at, row.warning_timezone) : undefined, kind: row.kind, timezone: row.warning_timezone, starts_at: isoOrNull(row.start_at), checked_at: isoOrNull(row.checked_at) };
        });
    }
    async completeVoiceReminderDelivery(userId, deviceId, delivery, reminder) {
        const [result] = await this.pool.execute(`
      UPDATE reminder_deliveries d JOIN personal_reminders r ON r.id=d.reminder_id
      LEFT JOIN personal_events e ON e.id=r.event_id AND e.user_id=r.user_id
      SET d.status='delivered', d.delivered_at=UTC_TIMESTAMP(),
          d.last_error=NULL, d.next_retry_at=NULL
      WHERE d.id=? AND r.id=? AND r.user_id=? AND d.device_id=?
        AND (r.event_id IS NULL OR ${reminder_storage_2.reminderBindingSql}) AND d.delivery_channel='VOICE' AND d.status='queued'`, [delivery, reminder, userId, deviceId]);
        return result.affectedRows === 1;
    }
    async markWebReminderDisplayed(userId, deliveryId) {
        const [result] = await this.pool.execute(`
      UPDATE reminder_deliveries d JOIN personal_reminders r ON r.id=d.reminder_id
      LEFT JOIN personal_events e ON e.id=r.event_id AND e.user_id=r.user_id
      SET d.status='delivered', d.delivered_at=UTC_TIMESTAMP(),
          d.last_error=NULL, d.next_retry_at=NULL
      WHERE d.id=? AND r.user_id=? AND (r.event_id IS NULL OR ${reminder_storage_2.reminderBindingSql}) AND d.delivery_channel='WEB' AND d.status='queued'`, [deliveryId, userId]);
        return result.affectedRows === 1;
    }
    async acknowledgeWebReminderDelivery(userId, deliveryId) {
        await this.withTransaction(conn => (0, reminder_receipt_1.recordReminderReceipt)(conn, userId, null, deliveryId, undefined, 'web'));
        return true;
    }
    deadlineReceiptTargets(userId, deviceId) {
        return (0, reminder_receipt_1.deadlineReceiptTargets)(this.pool, userId, deviceId);
    }
    acknowledgeDeadlineWarning(userId, deviceId, reminderId, deliveryId) {
        return this.withTransaction(conn => (0, reminder_receipt_1.recordReminderReceipt)(conn, userId, reminderId, deliveryId, deviceId, 'deadline'));
    }
    async processDueWebReminders(_limit = 50) {
        return { processed: 0, delivered: 0, retried: 0 };
    }
    async acknowledgeReminder(conn, reminderId, channel, deviceId) {
        const [existing] = await conn.execute(`SELECT id FROM reminder_deliveries WHERE reminder_id=? AND delivery_channel=?
         AND status IN ('delivered','acknowledged') AND (? IS NULL OR device_id=?)
       ORDER BY id DESC LIMIT 1 FOR UPDATE`, [reminderId, channel, deviceId, deviceId]);
        if (!existing[0])
            throw new common_1.ConflictException('Reminder delivery has not been delivered');
        const [owners] = await conn.execute('SELECT user_id FROM personal_reminders WHERE id=?', [reminderId]);
        if (!owners[0])
            throw new common_1.ConflictException('Reminder unavailable');
        await (0, reminder_receipt_1.recordReminderReceipt)(conn, String(owners[0].user_id), reminderId, String(existing[0].id), channel === 'VOICE' ? deviceId ?? undefined : undefined);
        await conn.execute(`UPDATE personal_reminders SET status='acknowledged',updated_at=UTC_TIMESTAMP()
      WHERE id=? AND NOT EXISTS (SELECT 1 FROM reminder_deliveries WHERE reminder_id=?
      AND status NOT IN ('acknowledged','cancelled'))`, [reminderId, reminderId]);
        const updated = await this.findReminderByIdRaw(reminderId, conn);
        if (!updated)
            throw new Error('Acknowledged reminder could not be reloaded');
        return updated;
    }
    memorySchemaPromise;
    memorySchema() {
        if (!this.memorySchemaPromise) {
            this.memorySchemaPromise = this.pool.execute(`SELECT COLUMN_NAME FROM information_schema.COLUMNS
         WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='personal_memories'
           AND COLUMN_NAME IN ('memory_key','memory_type')`).then(([rows]) => rows.some(row => row.COLUMN_NAME === 'memory_type') ? 'consent' : 'v15');
        }
        return this.memorySchemaPromise;
    }
    mapMemoryRow(row) {
        const memoryKey = String(row.memory_type ?? row.memory_key);
        const record = {
            id: String(row.id),
            user_id: String(row.user_id),
            memory_key: memoryKey,
            memory_value: String(row.content ?? row.memory_value),
            category: row.category === null || row.category === undefined
                ? (memoryKey === 'profile.name' || memoryKey === 'profile.residence' ? 'personal_information' : null)
                : String(row.category),
            confidence: row.confidence !== null && row.confidence !== undefined ? Number(row.confidence)
                : row.importance === null || row.importance === undefined ? null : Number(row.importance) / 5,
            source_conversation_id: row.source_conversation_id === null || row.source_conversation_id === undefined
                ? null : String(row.source_conversation_id),
            created_at: isoOrNull(row.created_at) ?? new Date(0).toISOString(),
            updated_at: isoOrNull(row.updated_at) ?? new Date(0).toISOString(),
        };
        return { ...record, revision: (0, node_crypto_1.createHash)('sha256').update(JSON.stringify(record)).digest('hex') };
    }
    async findMemoryByIdRaw(memoryId, conn, forUpdate = false) {
        const executor = conn ?? this.pool;
        const lockClause = forUpdate ? ' FOR UPDATE' : '';
        if (await this.memorySchema() === 'v15') {
            const [rows] = await executor.execute(`SELECT * FROM personal_memories WHERE id = ? LIMIT 1${lockClause}`, [memoryId]);
            return rows[0] ? this.mapMemoryRow(rows[0]) : null;
        }
        const [rows] = await executor.execute(`SELECT * FROM personal_memories
       WHERE id = ? AND deleted_at IS NULL AND consent_revoked_at IS NULL
         AND (expires_at IS NULL OR expires_at > UTC_TIMESTAMP())
       LIMIT 1${lockClause}`, [memoryId]);
        return rows[0] ? this.mapMemoryRow(rows[0]) : null;
    }
    async findMemoryByKey(userId, memoryKey, conn, forUpdate = false) {
        const executor = conn ?? this.pool;
        const lockClause = forUpdate ? ' FOR UPDATE' : '';
        if (await this.memorySchema() === 'v15') {
            const [rows] = await executor.execute(`SELECT * FROM personal_memories WHERE user_id = ? AND memory_key = ? LIMIT 1${lockClause}`, [userId, memoryKey]);
            return rows[0] ? this.mapMemoryRow(rows[0]) : null;
        }
        const [rows] = await executor.execute(`SELECT * FROM personal_memories
       WHERE user_id = ? AND memory_type = ? AND deleted_at IS NULL AND consent_revoked_at IS NULL
         AND (expires_at IS NULL OR expires_at > UTC_TIMESTAMP())
       ORDER BY updated_at DESC, id DESC LIMIT 1${lockClause}`, [userId, memoryKey]);
        return rows[0] ? this.mapMemoryRow(rows[0]) : null;
    }
    async listMemories(userId, filters) {
        const schema = await this.memorySchema();
        const where = ['user_id = ?', 'deleted_at IS NULL', 'consent_revoked_at IS NULL',
            '(expires_at IS NULL OR expires_at > UTC_TIMESTAMP())'];
        if (schema === 'v15')
            where.splice(1);
        const params = [userId];
        if (filters.search?.trim()) {
            where.push(schema === 'v15' ? '(memory_key LIKE ? OR memory_value LIKE ?)' : '(memory_type LIKE ? OR content LIKE ?)');
            const like = `%${filters.search.trim()}%`;
            params.push(like, like);
        }
        if (filters.category?.trim()) {
            if (schema === 'v15') {
                where.push('category = ?');
                params.push(filters.category.trim());
            }
            else if (filters.category.trim() === 'personal_information') {
                where.push("memory_type IN ('profile.name','profile.residence')");
            }
            else {
                where.push('memory_type LIKE ?');
                params.push(`${filters.category.trim()}.%`);
            }
        }
        const whereSql = where.join(' AND ');
        const offset = (filters.page - 1) * filters.limit;
        const [countRows] = await this.pool.execute(`SELECT COUNT(*) AS total FROM personal_memories WHERE ${whereSql}`, params);
        const total = Number(countRows[0]?.total ?? 0);
        const [rows] = await this.pool.execute(`SELECT *
       FROM personal_memories
       WHERE ${whereSql}
       ORDER BY updated_at DESC, id DESC
       LIMIT ? OFFSET ?`, [...params, filters.limit, offset]);
        return { items: rows.map((r) => this.mapMemoryRow(r)), total };
    }
    async upsertMemory(conn, input) {
        if (await this.memorySchema() === 'v15') {
            await conn.execute(`INSERT INTO personal_memories
          (user_id,memory_key,memory_value,category,confidence,source_conversation_id,created_at,updated_at)
         VALUES (?,?,?,?,?,?,UTC_TIMESTAMP(),UTC_TIMESTAMP())
         ON DUPLICATE KEY UPDATE memory_value=VALUES(memory_value),category=COALESCE(VALUES(category),category),
          confidence=COALESCE(VALUES(confidence),confidence),source_conversation_id=COALESCE(VALUES(source_conversation_id),source_conversation_id),
          updated_at=UTC_TIMESTAMP()`, [input.user_id, input.memory_key, input.memory_value, input.category, input.confidence, input.source_conversation_id]);
            const legacy = await this.findMemoryByKey(input.user_id, input.memory_key, conn);
            if (!legacy)
                throw new Error('Saved memory could not be reloaded');
            return legacy;
        }
        const current = await this.findMemoryByKey(input.user_id, input.memory_key, conn, true);
        const importance = input.confidence === null ? null : Math.max(1, Math.min(5, Math.round(input.confidence * 5)));
        if (current) {
            await conn.execute(`UPDATE personal_memories SET content=?,source='personal_assistant',importance=?,
         consented_at=UTC_TIMESTAMP(),consent_revoked_at=NULL,expires_at=NULL,deleted_at=NULL,updated_at=UTC_TIMESTAMP()
         WHERE id=?`, [input.memory_value, importance, current.id]);
        }
        else {
            await conn.execute(`INSERT INTO personal_memories
         (user_id,memory_type,content,source,importance,consented_at,created_at,updated_at)
         VALUES (?,?,?,'personal_assistant',?,UTC_TIMESTAMP(),UTC_TIMESTAMP(),UTC_TIMESTAMP())`, [input.user_id, input.memory_key, input.memory_value, importance]);
        }
        const saved = await this.findMemoryByKey(input.user_id, input.memory_key, conn);
        if (!saved)
            throw new Error('Saved memory could not be reloaded');
        return saved;
    }
    async updateMemoryFields(conn, memoryId, fields) {
        if (await this.memorySchema() === 'v15') {
            await conn.execute(`UPDATE personal_memories SET memory_key=?,memory_value=?,category=?,confidence=?,updated_at=UTC_TIMESTAMP() WHERE id=?`, [fields.memory_key, fields.memory_value, fields.category, fields.confidence, memoryId]);
            const legacy = await this.findMemoryByIdRaw(memoryId, conn);
            if (!legacy)
                throw new Error('Updated memory could not be reloaded');
            return legacy;
        }
        await conn.execute(`UPDATE personal_memories
       SET memory_type = ?,
           content = ?,
           importance = ?,
           consented_at = UTC_TIMESTAMP(),
           updated_at = UTC_TIMESTAMP()
       WHERE id = ?`, [fields.memory_key, fields.memory_value,
            fields.confidence === null ? null : Math.max(1, Math.min(5, Math.round(fields.confidence * 5))), memoryId]);
        const updated = await this.findMemoryByIdRaw(memoryId, conn);
        if (!updated)
            throw new Error('Updated memory could not be reloaded');
        return updated;
    }
    async deleteMemoryById(conn, memoryId) {
        if (await this.memorySchema() === 'v15') {
            await conn.execute(`DELETE FROM personal_memories WHERE id = ?`, [memoryId]);
            return;
        }
        await conn.execute(`UPDATE personal_memories SET consent_revoked_at=UTC_TIMESTAMP(),deleted_at=UTC_TIMESTAMP(),updated_at=UTC_TIMESTAMP()
       WHERE id = ?`, [memoryId]);
    }
    async verifyUserDeviceOwnership(userId, deviceId, conn) {
        const executor = conn ?? this.pool;
        const [rows] = await executor.execute(`SELECT device_id FROM device_assignments WHERE user_id = ? AND device_id = ? LIMIT 1`, [userId, deviceId]);
        return Boolean(rows[0]);
    }
    async verifyUserConversationOwnership(userId, conversationId, conn) {
        const executor = conn ?? this.pool;
        const [rows] = await executor.execute(`SELECT id FROM conversations WHERE id = ? AND user_id = ? AND deleted_at IS NULL LIMIT 1`, [conversationId, userId]);
        return Boolean(rows[0]);
    }
};
exports.PersonalAssistantRepository = PersonalAssistantRepository;
exports.PersonalAssistantRepository = PersonalAssistantRepository = __decorate([
    (0, common_1.Injectable)(),
    __param(0, (0, common_1.Inject)(database_constants_1.MYSQL_POOL)),
    __metadata("design:paramtypes", [Object])
], PersonalAssistantRepository);
//# sourceMappingURL=personal-assistant.repository.js.map