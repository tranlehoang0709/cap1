"use strict";
var __createBinding = (this && this.__createBinding) || (Object.create ? (function(o, m, k, k2) {
    if (k2 === undefined) k2 = k;
    var desc = Object.getOwnPropertyDescriptor(m, k);
    if (!desc || ("get" in desc ? !m.__esModule : desc.writable || desc.configurable)) {
      desc = { enumerable: true, get: function() { return m[k]; } };
    }
    Object.defineProperty(o, k2, desc);
}) : (function(o, m, k, k2) {
    if (k2 === undefined) k2 = k;
    o[k2] = m[k];
}));
var __setModuleDefault = (this && this.__setModuleDefault) || (Object.create ? (function(o, v) {
    Object.defineProperty(o, "default", { enumerable: true, value: v });
}) : function(o, v) {
    o["default"] = v;
});
var __decorate = (this && this.__decorate) || function (decorators, target, key, desc) {
    var c = arguments.length, r = c < 3 ? target : desc === null ? desc = Object.getOwnPropertyDescriptor(target, key) : desc, d;
    if (typeof Reflect === "object" && typeof Reflect.decorate === "function") r = Reflect.decorate(decorators, target, key, desc);
    else for (var i = decorators.length - 1; i >= 0; i--) if (d = decorators[i]) r = (c < 3 ? d(r) : c > 3 ? d(target, key, r) : d(target, key)) || r;
    return c > 3 && r && Object.defineProperty(target, key, r), r;
};
var __importStar = (this && this.__importStar) || (function () {
    var ownKeys = function(o) {
        ownKeys = Object.getOwnPropertyNames || function (o) {
            var ar = [];
            for (var k in o) if (Object.prototype.hasOwnProperty.call(o, k)) ar[ar.length] = k;
            return ar;
        };
        return ownKeys(o);
    };
    return function (mod) {
        if (mod && mod.__esModule) return mod;
        var result = {};
        if (mod != null) for (var k = ownKeys(mod), i = 0; i < k.length; i++) if (k[i] !== "default") __createBinding(result, mod, k[i]);
        __setModuleDefault(result, mod);
        return result;
    };
})();
var __metadata = (this && this.__metadata) || function (k, v) {
    if (typeof Reflect === "object" && typeof Reflect.metadata === "function") return Reflect.metadata(k, v);
};
var __param = (this && this.__param) || function (paramIndex, decorator) {
    return function (target, key) { decorator(target, key, paramIndex); }
};
Object.defineProperty(exports, "__esModule", { value: true });
exports.CalendarRepository = void 0;
const common_1 = require("@nestjs/common");
const reminder_storage_1 = require("./reminder-storage");
const recurrence_1 = require("../personal-assistant/recurrence");
const common_2 = require("@nestjs/common");
const reminder_receipt_1 = require("./reminder-receipt");
const database_constants_1 = require("../../database/database.constants");
const voice_mutation_1 = require("./voice-mutation");
const node_crypto_1 = require("node:crypto");
const planning_occurrences_1 = require("./planning-occurrences");
const recurrence_2 = require("../personal-assistant/recurrence");
let CalendarRepository = class CalendarRepository {
    pool;
    async deleteScoped(userId, id, scope, original, version, preview = false) {
        return (0, voice_mutation_1.executeCalendarDelete)(this.pool, userId, id, scope, original, version, preview);
    }
    constructor(pool) {
        this.pool = pool;
    }
    async executionReceipt(userId, deviceId, sessionId, scope, args) {
        if (scope === 'planning.commit') {
            const { readPlanningReceipt } = await Promise.resolve().then(() => __importStar(require('./planning-commit')));
            return readPlanningReceipt(this.pool, userId, args, { deviceId, sessionId });
        }
        try {
            const { readVoiceReceipt, voiceMutationInput } = await Promise.resolve().then(() => __importStar(require('./voice-mutation')));
            return await readVoiceReceipt(this.pool, voiceMutationInput(userId, deviceId, sessionId, scope, args));
        }
        catch {
            return { status: 'UNKNOWN' };
        }
    }
    async executeVoiceMutation(input) {
        return Promise.resolve().then(() => __importStar(require('./voice-mutation'))).then(({ executeVoiceMutation }) => executeVoiceMutation(this.pool, input));
    }
    async overlaps(userId, startsAt, endsAt, excludeId) {
        const [rows] = await this.pool.execute('SELECT * FROM personal_events WHERE user_id=? AND deleted_at IS NULL ORDER BY id', [userId]);
        return (0, recurrence_2.overlappingOccurrences)(rows, startsAt, endsAt, excludeId).length > 0;
    }
    async voiceEventState(userId, id) {
        const [rows] = await this.pool.execute(`SELECT CAST(id AS CHAR) AS id, title, start_at AS starts_at, end_at AS ends_at, timezone,
        status, recurrence_rule, recurrence_exceptions, description, location, deleted_at, ${voice_mutation_1.eventVersionSql} AS version
        FROM personal_events WHERE user_id=? AND id=? LIMIT 1`, [userId, id]);
        const row = rows[0];
        if (row?.recurrence_rule) {
            const base = (0, recurrence_2.seriesTimes)((0, recurrence_2.eventSeriesRow)(row));
            return { ...row, starts_at: base.start_at, ends_at: base.end_at };
        }
        return row ?? null;
    }
    async voiceUpdateConflict(userId, id, start, end, scope, original, changes = {}) {
        return (0, voice_mutation_1.updateConflictSnapshot)(this.pool, userId, id, start, end, scope, false, original, changes);
    }
    async voiceCreateConflict(userId, start, end) {
        const [rows] = await this.pool.execute('SELECT *,' + voice_mutation_1.eventVersionSql + ' AS version FROM personal_events WHERE user_id=? AND deleted_at IS NULL ORDER BY id', [userId]);
        const overlaps = (0, recurrence_2.overlappingOccurrences)(rows, start, end);
        return { has_conflict: overlaps.length > 0, conflict_version: (0, voice_mutation_1.conflictVersion)(overlaps.map(o => ({
                id: o.occurrence_id, version: rows.find(r => String(r.id) === o.id).version
            }))) };
    }
    async listEvents(userId, from, to, voice = false) {
        const clauses = ['user_id = ?'];
        const values = [userId];
        if (from) {
            clauses.push('(recurrence_rule IS NOT NULL OR end_at > ? OR (end_at IS NULL AND start_at >= ?))');
            values.push(from, from);
        }
        if (to) {
            clauses.push('(recurrence_rule IS NOT NULL OR start_at < ?)');
            values.push(to);
        }
        const version = ', status, location, recurrence_exceptions, ' + voice_mutation_1.eventVersionSql + ' AS version';
        const [rows] = await this.pool.execute(`SELECT id,user_id,title,description,start_at AS starts_at,end_at AS ends_at,timezone,recurrence_rule,created_at,updated_at${version} FROM personal_events WHERE ${clauses.join(' AND ')} AND deleted_at IS NULL ORDER BY start_at ASC, id ASC`, values);
        if (!from && !to && (voice || !rows.some(r => r.recurrence_rule || r.recurrence_exceptions)))
            return rows.map(r => { if (!r.recurrence_rule)
                return r; const base = (0, recurrence_2.seriesTimes)((0, recurrence_2.eventSeriesRow)(r)); return { ...r, starts_at: new Date(base.start_at), ends_at: new Date(base.end_at) }; });
        const left = from ?? new Date(Date.now() - 30 * 86400000), right = to ?? new Date(Date.now() + 90 * 86400000);
        return (0, recurrence_2.expandRecurringEvents)(rows.map(recurrence_2.eventSeriesRow), left, right).filter(o => new Date(o.start_at) < right && new Date(o.end_at ?? o.start_at) > left).map(o => ({
            ...o, starts_at: new Date(o.start_at), ends_at: o.end_at ? new Date(o.end_at) : null,
            recurrence_rule: rows.find(r => String(r.id) === o.id)?.recurrence_rule ?? null,
            version: rows.find(r => String(r.id) === o.id)?.version,
            created_at: new Date(o.created_at || 0), updated_at: new Date(o.updated_at || 0),
            master: ((r) => r && ({ title: r.title, description: r.description, location: r.location,
                starts_at: (0, recurrence_2.seriesTimes)((0, recurrence_2.eventSeriesRow)(r)).start_at, ends_at: (0, recurrence_2.seriesTimes)((0, recurrence_2.eventSeriesRow)(r)).end_at }))(rows.find(r => String(r.id) === o.id)),
        }));
    }
    async listAssistantTasks(userId, mode, from, to) {
        const clauses = ['user_id = ?', 'deleted_at IS NULL'];
        const values = [userId];
        if (mode === 'overdue') {
            clauses.push("status NOT IN ('completed','cancelled')", 'due_at IS NOT NULL', 'due_at < UTC_TIMESTAMP()');
        }
        else if (mode === 'incomplete') {
            clauses.push("status NOT IN ('completed','cancelled')");
        }
        else {
            clauses.push("status NOT IN ('completed','cancelled')");
            if (from) {
                clauses.push('due_at >= ?');
                values.push(from);
            }
            if (to) {
                clauses.push('due_at < ?');
                values.push(to);
            }
        }
        const [rows] = await this.pool.execute(`SELECT id,user_id,title,priority,status,progress_percent,due_at,completed_at
       FROM personal_tasks WHERE ${clauses.join(' AND ')} ORDER BY due_at IS NULL,due_at,id`, values);
        return rows;
    }
    async getAssistantTaskReport(userId, from, to) {
        const [rows] = await this.pool.execute(`SELECT id,user_id,title,priority,status,progress_percent,due_at,completed_at
       FROM personal_tasks WHERE user_id = ? AND deleted_at IS NULL AND due_at >= ? AND due_at < ?
       ORDER BY due_at,id`, [userId, from, to]);
        const items = rows.map(row => ({ ...row, id: String(row.id), user_id: String(row.user_id) }));
        const completed = rows.filter(row => String(row.status) === 'completed').length;
        const total = rows.length;
        return { items, total_tasks: total, completed_tasks: completed,
            incomplete_tasks: total - completed,
            completion_percent: total ? Math.round(completed * 100 / total) : 0 };
    }
    async listAssistantPlanProgress(userId) {
        const [plans] = await this.pool.execute(`SELECT p.id,p.user_id,p.title,p.goal,p.description,p.status,p.start_at,p.target_end_at,
              COUNT(t.id) AS total_sessions,
              COALESCE(SUM(t.status = 'completed'),0) AS completed_sessions
       FROM personal_plans p LEFT JOIN personal_tasks t ON t.plan_id=p.id AND t.user_id=p.user_id
       WHERE p.user_id=? GROUP BY p.id ORDER BY p.id DESC`, [userId]);
        return plans.map(row => {
            const total = Number(row.total_sessions ?? 0), completed = Number(row.completed_sessions ?? 0);
            return { ...row, id: String(row.id), user_id: String(row.user_id), total_sessions: total,
                completed_sessions: completed, remaining_sessions: Math.max(0, total - completed),
                progress_percent: total ? Math.round(completed * 100 / total) : 0 };
        });
    }
    async listPlanningContext(userId, from, to, connection) {
        const executor = connection ?? this.pool;
        const lock = connection ? ' FOR UPDATE' : '';
        const [events] = await executor.execute(`SELECT e.* FROM personal_events e WHERE e.user_id = ?
       ORDER BY e.start_at, e.id${lock}`, [userId]);
        const [tasks] = await executor.execute(`SELECT t.* FROM personal_tasks t
       WHERE t.user_id = ?
       ORDER BY t.due_at, t.id${lock}`, [userId]);
        const [plans] = await executor.execute(`SELECT p.* FROM personal_plans p WHERE p.user_id = ? ORDER BY p.id${lock}`, [userId]);
        const links = new Map();
        const linksByStep = new Map();
        const taskLinks = new Map();
        const planIds = new Set(plans.filter(row => !row.deleted_at).map(row => String(row.id)));
        const eventIds = new Set(events.map(row => String(row.id)));
        const removedSteps = new Set();
        const currentSteps = new Set();
        const explicitSteps = new Set();
        for (const row of tasks) {
            const planId = String(row.plan_id);
            const step = row.step_order ?? row.session_number;
            if (!planIds.has(planId) || step == null)
                continue;
            const key = `${planId}:${step}`;
            if (row.deleted_at || row.status === 'cancelled') {
                removedSteps.add(key);
                continue;
            }
            if (currentSteps.has(key))
                removedSteps.add(key);
            currentSteps.add(key);
            const eventId = row.result?.pa06_event_id;
            if (eventId !== undefined)
                explicitSteps.add(key);
            if (typeof eventId === 'string' && eventIds.has(eventId)) {
                links.set(eventId, planId);
                taskLinks.set(String(row.id), eventId);
            }
        }
        if (events.length && !('plan_id' in events[0]) && plans.length) {
            const [receipts] = await executor.execute(`SELECT entity_id, metadata FROM audit_logs WHERE actor_user_id = ?
         AND action = 'pa06.plan.commit' AND entity_type = 'personal_plan' ORDER BY id${lock}`, [userId]);
            for (const row of receipts) {
                const planId = String(row.entity_id);
                if (!planIds.has(planId) || !Array.isArray(row.metadata?.event_ids))
                    continue;
                for (const [index, eventId] of row.metadata.event_ids.entries()) {
                    const key = `${planId}:${index + 1}`;
                    if (typeof eventId !== 'string' || !eventIds.has(eventId) ||
                        linksByStep.has(key) || explicitSteps.has(key) || links.has(eventId) || removedSteps.has(key))
                        continue;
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
        const version = (0, node_crypto_1.createHash)('sha256').update(JSON.stringify(context)).digest('hex');
        return { ...context, ...(0, planning_occurrences_1.planningOccurrences)(context.events, from, to), version };
    }
    async commitPlanningDraft(userId, input, options) {
        const { commitPlanningDraft } = await Promise.resolve().then(() => __importStar(require('./planning-commit')));
        return commitPlanningDraft(this.pool, this.listPlanningContext.bind(this), userId, input, options);
    }
    async findEvent(userId, id) {
        const [rows] = await this.pool.execute('SELECT id,user_id,title,description,start_at AS starts_at,end_at AS ends_at,timezone,recurrence_rule,created_at,updated_at FROM personal_events WHERE user_id = ? AND id = ? AND deleted_at IS NULL LIMIT 1', [userId, id]);
        return rows[0] ?? null;
    }
    async createEvent(userId, data) {
        const [result] = await this.pool.execute(`INSERT INTO personal_events (user_id,title,description,start_at,end_at,timezone,recurrence_rule,created_at,updated_at)
       VALUES (?,?,?,?,?,?,?,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)`, [userId, data.title, data.description ?? null, data.starts_at, data.ends_at, data.timezone ?? 'UTC', data.recurrence_rule ?? null]);
        return String(result.insertId);
    }
    async createEventAtomic(userId, data) {
        const connection = await this.pool.getConnection();
        try {
            await connection.beginTransaction();
            await connection.execute('SELECT id FROM users WHERE id = ? FOR UPDATE', [userId]);
            const [rows] = await connection.query('SELECT * FROM personal_events WHERE user_id=? AND deleted_at IS NULL ORDER BY id FOR UPDATE', [userId]);
            if ((0, recurrence_2.overlappingOccurrences)(rows, data.starts_at, data.ends_at).length > 0) {
                const error = new Error('CALENDAR_CONFLICT');
                error.code = 'CALENDAR_CONFLICT';
                throw error;
            }
            const [result] = await connection.execute(`INSERT INTO personal_events (user_id,title,description,start_at,end_at,timezone,recurrence_rule,created_at,updated_at)
         VALUES (?,?,?,?,?,?,?,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)`, [userId, data.title, data.description ?? null, data.starts_at, data.ends_at, data.timezone ?? 'UTC', data.recurrence_rule ?? null]);
            await connection.commit();
            return String(result.insertId);
        }
        catch (error) {
            await connection.rollback();
            throw error;
        }
        finally {
            connection.release();
        }
    }
    async updateEvent(userId, id, data) {
        await this.pool.execute(`UPDATE personal_events SET title=?,description=?,start_at=?,end_at=?,timezone=?,recurrence_rule=?,updated_at=CURRENT_TIMESTAMP WHERE user_id=? AND id=? AND deleted_at IS NULL`, [data.title, data.description ?? null, data.starts_at, data.ends_at, data.timezone ?? 'UTC', data.recurrence_rule ?? null, userId, id]);
    }
    async ownsDevice(userId, deviceId) {
        const [rows] = await this.pool.execute(`SELECT 1 FROM device_assignments WHERE user_id = ? AND device_id = ? LIMIT 1`, [userId, deviceId]);
        return rows.length > 0;
    }
    async createReminder(userId, data) {
        const connection = await this.pool.getConnection();
        try {
            await connection.beginTransaction();
            await connection.execute('SELECT id FROM users WHERE id=? FOR UPDATE', [userId]);
            const eventId = data.calendar_event_id == null ? null : String(data.calendar_event_id);
            let eventTimezone;
            if (eventId) {
                const [events] = await connection.execute('SELECT timezone,recurrence_rule FROM personal_events WHERE user_id=? AND id=? AND deleted_at IS NULL FOR UPDATE', [userId, eventId]);
                if (!events[0])
                    throw new common_1.NotFoundException('Calendar event not found');
                if (events[0].recurrence_rule && !data.occurrence_start)
                    throw new common_1.ConflictException('Choose an exact occurrence');
                eventTimezone = events[0].timezone;
            }
            const input = {
                user_id: userId, task_id: null, event_id: eventId,
                remind_at: data.remind_at, message: String(data.message),
                timezone: (0, recurrence_1.normalizeTimezone)(eventTimezone ?? data.timezone),
                channel: data.device_id ? 'VOICE' : 'WEB',
                occurrence_start: typeof data.occurrence_start === 'string' ? data.occurrence_start : undefined,
                device_id: data.device_id ? String(data.device_id) : null,
            };
            if (await (0, reminder_storage_1.hasEquivalentReminder)(connection, input)) {
                throw Object.assign(new Error('Equivalent reminder exists'), { code: 'REMINDER_DUPLICATE' });
            }
            const id = await (0, reminder_storage_1.insertScheduledReminder)(connection, input);
            await connection.commit();
            return id;
        }
        catch (error) {
            await connection.rollback();
            throw error;
        }
        finally {
            connection.release();
        }
    }
    reminderProjection = `
    r.id,d.id AS delivery_id,r.user_id,r.event_id AS calendar_event_id,d.device_id,r.title AS message,r.remind_at,
    r.timezone,d.status,d.attempt_count,d.next_retry_at AS next_attempt_at,
    d.acknowledged_at,d.last_error,r.created_at,r.updated_at`;
    async listReminders(userId, status) {
        const [rows] = await this.pool.execute(`SELECT ${this.reminderProjection}
      FROM personal_reminders r JOIN reminder_deliveries d ON d.reminder_id=r.id
      WHERE r.user_id=?${status ? ' AND d.status=?' : ''} ORDER BY r.remind_at,r.id,d.id`, status ? [userId, status] : [userId]);
        return rows;
    }
    async findReminder(id) {
        const [rows] = await this.pool.execute(`SELECT ${this.reminderProjection}
      FROM personal_reminders r JOIN reminder_deliveries d ON d.reminder_id=r.id WHERE r.id=? LIMIT 1`, [id]);
        return rows[0] ?? null;
    }
    async confirmReceipt(userId, reminderId, deliveryId) {
        const connection = await this.pool.getConnection();
        try {
            await connection.beginTransaction();
            const result = await (0, reminder_receipt_1.recordReminderReceipt)(connection, userId, reminderId, deliveryId);
            await connection.commit();
            return result;
        }
        catch (error) {
            await connection.rollback();
            throw error;
        }
        finally {
            connection.release();
        }
    }
};
exports.CalendarRepository = CalendarRepository;
exports.CalendarRepository = CalendarRepository = __decorate([
    (0, common_2.Injectable)(),
    __param(0, (0, common_2.Inject)(database_constants_1.MYSQL_POOL)),
    __metadata("design:paramtypes", [Object])
], CalendarRepository);
//# sourceMappingURL=calendar.repository.js.map