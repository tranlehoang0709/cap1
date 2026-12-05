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
var PersonalAssistantService_1;
Object.defineProperty(exports, "__esModule", { value: true });
exports.PersonalAssistantService = void 0;
const voice_mutation_1 = require("../calendar/voice-mutation");
const reminder_storage_1 = require("../calendar/reminder-storage");
const recurrence_1 = require("./recurrence");
const recurrence_2 = require("./recurrence");
const reminder_storage_2 = require("../calendar/reminder-storage");
const node_crypto_1 = require("node:crypto");
const common_1 = require("@nestjs/common");
const recurrence_3 = require("./recurrence");
const personal_assistant_dto_1 = require("./dto/personal-assistant.dto");
const personal_assistant_repository_1 = require("./personal-assistant.repository");
function assertBigintId(value, label = 'identifier') {
    const trimmed = String(value ?? '').trim();
    if (!/^[1-9]\d{0,18}$/.test(trimmed)) {
        throw new common_1.BadRequestException(`Invalid ${label}`);
    }
    return trimmed;
}
function parseOptionalDueAt(raw) {
    if (raw === undefined || raw === null || raw.trim() === '')
        return null;
    const parsed = new Date(raw.trim());
    if (Number.isNaN(parsed.getTime())) {
        throw new common_1.BadRequestException('Invalid due_at datetime value');
    }
    return parsed;
}
function parseOptionalDateOnly(raw, label) {
    if (raw === undefined || raw === null || raw.trim() === '')
        return null;
    const trimmed = raw.trim();
    const parsed = new Date(`${trimmed}T00:00:00Z`);
    if (!/^\d{4}-\d{2}-\d{2}$/.test(trimmed) || Number.isNaN(parsed.getTime()) || parsed.toISOString().slice(0, 10) !== trimmed) {
        throw new common_1.BadRequestException(`Invalid ${label} date value; expected YYYY-MM-DD`);
    }
    return trimmed;
}
function localMidnightUtc(date, timezone) {
    const desired = date.getTime();
    const formatter = new Intl.DateTimeFormat('en-US', {
        timeZone: timezone, year: 'numeric', month: '2-digit', day: '2-digit',
        hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
    });
    let instant = desired;
    for (let i = 0; i < 3; i++) {
        const fields = Object.fromEntries(formatter.formatToParts(new Date(instant)).map(p => [p.type, p.value]));
        const local = Date.UTC(Number(fields.year), Number(fields.month) - 1, Number(fields.day), Number(fields.hour), Number(fields.minute));
        instant += desired - local;
    }
    return new Date(instant);
}
function timestampsMatch(expectedIso, actualIso) {
    const expectedMs = Date.parse(expectedIso);
    const actualMs = Date.parse(actualIso);
    if (Number.isNaN(expectedMs) || Number.isNaN(actualMs)) {
        return expectedIso.trim() === actualIso.trim();
    }
    return Math.floor(expectedMs / 1000) === Math.floor(actualMs / 1000);
}
function taskAlertSweepDiagnostics(error) {
    if (!(error instanceof Error))
        return { message: 'Non-Error rejection (details withheld)' };
    const schemaError = /^Unknown column '(?:(?:t|p|r)\.)?(?:deleted_at|session_number|message|channel)' in '(?:where clause|field list|on clause|order clause)'$/.test(error.message);
    const invalidDate = error instanceof RangeError && error.message === 'Invalid time value';
    const message = schemaError || invalidDate ? error.message : 'Exception message withheld';
    const header = `${error.name}: ${error.message}\n`;
    const frames = error.stack?.startsWith(header) ? error.stack.slice(header.length) : undefined;
    return { message, stack: frames ? `Error: ${message}\n${frames}` : undefined };
}
let PersonalAssistantService = PersonalAssistantService_1 = class PersonalAssistantService {
    repo;
    constructor(repo) {
        this.repo = repo;
    }
    timer;
    running = null;
    logger = new common_1.Logger(PersonalAssistantService_1.name);
    onApplicationBootstrap() {
        if (process.env.NODE_ENV === 'test')
            return;
        const sweep = () => {
            if (!this.running)
                this.running = this.repo.sweepTaskAlerts(new Date())
                    .catch((error) => {
                    const { message, stack } = taskAlertSweepDiagnostics(error);
                    this.logger.error(`Personal task alert sweep failed; will retry. ${message}`, stack);
                })
                    .finally(() => { this.running = null; });
        };
        sweep();
        this.timer = setInterval(sweep, 60000);
        this.timer.unref();
    }
    async onApplicationShutdown() {
        if (this.timer)
            clearInterval(this.timer);
        if (this.running)
            await this.running;
    }
    async listTasks(userId, query) {
        const page = Math.max(1, Number(query.page ?? 1));
        const limit = Math.min(100, Math.max(1, Number(query.limit ?? 20)));
        if (query.plan_id)
            assertBigintId(query.plan_id, 'plan_id');
        if (query.parent_task_id)
            assertBigintId(query.parent_task_id, 'parent_task_id');
        const result = await this.repo.listTasks(userId, {
            page,
            limit,
            search: query.search,
            status: query.status,
            priority: query.priority,
            plan_id: query.plan_id,
            parent_task_id: query.parent_task_id,
            sort_by: query.sort_by,
        });
        return {
            ...result,
            page,
            limit,
            total_pages: Math.ceil(result.total / limit),
            allowed_priorities: [...personal_assistant_dto_1.ALLOWED_TASK_PRIORITIES],
        };
    }
    async listIncompleteTasks(userId, query) {
        const page = Math.max(1, Number(query.page ?? 1));
        const limit = Math.min(100, Math.max(1, Number(query.limit ?? 20)));
        const result = await this.repo.listIncompleteTasks(userId, page, limit);
        const missed_plans = await this.repo.getMissedPlanSessions(userId, new Date());
        return { ...result, page, limit, total_pages: Math.ceil(result.total / limit), missed_plans };
    }
    async missedPlanSessions(userId) {
        return this.repo.getMissedPlanSessions(userId, new Date());
    }
    async taskDeletionReceipt(userId, taskId) {
        const task = await this.repo.findTaskByIdRaw(assertBigintId(taskId, 'task id'));
        if (!task || task.user_id !== userId)
            throw new common_1.NotFoundException('Task was not found');
        return { id: String(task.id), deleted: Boolean(task.deleted_at) };
    }
    async taskReport(userId, period, date, timezone = 'UTC') {
        if (!['day', 'week', 'month'].includes(period))
            throw new common_1.BadRequestException('Invalid period');
        try {
            new Intl.DateTimeFormat('en-US', { timeZone: timezone });
        }
        catch {
            throw new common_1.BadRequestException('Invalid timezone');
        }
        const parsed = parseOptionalDateOnly(date, 'date');
        if (!parsed)
            throw new common_1.BadRequestException('date is required');
        const start = new Date(`${parsed}T00:00:00.000Z`);
        if (period === 'week')
            start.setUTCDate(start.getUTCDate() - ((start.getUTCDay() + 6) % 7));
        if (period === 'month')
            start.setUTCDate(1);
        const end = new Date(start);
        if (period === 'day')
            end.setUTCDate(end.getUTCDate() + 1);
        if (period === 'week')
            end.setUTCDate(end.getUTCDate() + 7);
        if (period === 'month')
            end.setUTCMonth(end.getUTCMonth() + 1);
        const startUtc = localMidnightUtc(start, timezone);
        const endUtc = localMidnightUtc(end, timezone);
        const counts = await this.repo.getTaskReport(userId, startUtc, endUtc);
        return { period, timezone, start_at: startUtc.toISOString(), end_at: endUtc.toISOString(), ...counts };
    }
    async taskDeadlines(userId) {
        return this.repo.getTaskDeadlines(userId, new Date());
    }
    async resolveValidParentTaskId(conn, userId, rawParentId, selfTaskId) {
        const parentId = assertBigintId(rawParentId, 'parent_task_id');
        if (selfTaskId && parentId === selfTaskId) {
            throw new common_1.BadRequestException('A task cannot be its own parent');
        }
        const parent = await this.repo.findTaskByIdRaw(parentId, conn, true);
        if (!parent || parent.deleted_at) {
            throw new common_1.NotFoundException('Parent personal task was not found');
        }
        if (parent.user_id !== userId) {
            throw new common_1.ForbiddenException('Parent personal task does not belong to the authenticated user');
        }
        if (selfTaskId) {
            const visited = new Set([selfTaskId, parentId]);
            let cursor = parent.parent_task_id;
            let steps = 0;
            while (cursor && steps < 64) {
                if (cursor === selfTaskId) {
                    throw new common_1.BadRequestException('Circular parent-child task relationship is not allowed');
                }
                if (visited.has(cursor)) {
                    break;
                }
                visited.add(cursor);
                const ancestor = await this.repo.findTaskByIdRaw(cursor, conn, true);
                if (!ancestor || ancestor.deleted_at || ancestor.user_id !== userId) {
                    break;
                }
                cursor = ancestor.parent_task_id;
                steps += 1;
            }
        }
        return parentId;
    }
    async getTask(userId, taskId) {
        const id = assertBigintId(taskId, 'task id');
        const row = await this.repo.findTaskByIdRaw(id);
        if (!row || row.deleted_at) {
            throw new common_1.NotFoundException('Task was not found');
        }
        if (row.user_id !== userId) {
            throw new common_1.ForbiddenException('Task does not belong to the authenticated user');
        }
        const subtasks = await this.repo.findSubtasksByParentId(userId, id);
        const { deleted_at: _deleted, ...task } = row;
        void _deleted;
        return {
            ...task,
            subtasks,
        };
    }
    async createTask(userId, dto) {
        const title = (dto.title ?? '').trim();
        if (!title) {
            throw new common_1.BadRequestException('Task title must not be empty');
        }
        const priority = dto.priority ?? 'MEDIUM';
        if (!personal_assistant_dto_1.ALLOWED_TASK_PRIORITIES.includes(priority)) {
            throw new common_1.BadRequestException(`Invalid priority; allowed values are ${personal_assistant_dto_1.ALLOWED_TASK_PRIORITIES.join(', ')}`);
        }
        const dueAt = parseOptionalDueAt(dto.due_at);
        const description = dto.description?.trim() ? dto.description.trim() : null;
        const planId = dto.plan_id ? assertBigintId(dto.plan_id, 'plan_id') : null;
        const eventId = dto.event_id ? assertBigintId(dto.event_id, 'event_id') : null;
        const sessionNumber = dto.session_number !== undefined && dto.session_number !== null
            ? Number(dto.session_number)
            : null;
        return this.repo.withTransaction(async (conn) => {
            if (planId) {
                const plan = await this.repo.findPlanByIdRaw(planId, conn, true);
                if (!plan || plan.deleted_at) {
                    throw new common_1.NotFoundException('Associated personal plan was not found');
                }
                if (String(plan.user_id) !== userId) {
                    throw new common_1.ForbiddenException('Personal plan does not belong to the authenticated user');
                }
                if (sessionNumber !== null) {
                    const totalSessions = Number(plan.total_sessions ?? 1);
                    if (sessionNumber < 1 || sessionNumber > totalSessions) {
                        throw new common_1.BadRequestException(`session_number must be between 1 and ${totalSessions} for this plan`);
                    }
                    const existingSession = await this.repo.findSessionTaskByPlanAndNumber(planId, sessionNumber, conn, true);
                    if (existingSession) {
                        throw new common_1.ConflictException(`Session ${sessionNumber} already exists in plan #${planId}`);
                    }
                }
            }
            if (eventId) {
                const event = await this.repo.findEventByIdRaw(eventId, conn);
                if (!event)
                    throw new common_1.NotFoundException('Associated personal event was not found');
                if (event.user_id !== userId)
                    throw new common_1.ForbiddenException('Personal event does not belong to the authenticated user');
            }
            const parentTaskId = dto.parent_task_id
                ? await this.resolveValidParentTaskId(conn, userId, dto.parent_task_id)
                : null;
            return this.repo.insertTask(conn, {
                user_id: userId,
                event_id: eventId,
                parent_task_id: parentTaskId,
                plan_id: planId,
                session_number: sessionNumber,
                title,
                description,
                status: 'pending',
                priority,
                progress_percent: 0,
                due_at: dueAt,
            });
        });
    }
    async taskWarningConfiguration(userId, taskId, change) {
        return this.repo.taskWarningConfiguration(userId, assertBigintId(taskId, 'task id'), change);
    }
    taskVersion(task) {
        return (0, node_crypto_1.createHash)('sha256').update(JSON.stringify([
            task.id, task.user_id, task.updated_at, task.title, task.description, task.due_at,
            task.priority, task.status, task.progress_percent, task.plan_id, task.event_id,
            task.parent_task_id, task.session_number, task.completed_at, task.cancelled_at, task.cancel_reason,
        ])).digest('hex');
    }
    async updateTask(userId, taskId, dto, expectedVersion) {
        const id = assertBigintId(taskId, 'task id');
        if (dto.title === undefined &&
            dto.description === undefined &&
            dto.due_at === undefined &&
            dto.priority === undefined &&
            dto.status === undefined &&
            dto.progress_percent === undefined &&
            dto.plan_id === undefined &&
            dto.event_id === undefined &&
            dto.parent_task_id === undefined &&
            dto.session_number === undefined) {
            throw new common_1.BadRequestException('At least one task field must be provided for update');
        }
        return this.repo.withTransaction(async (conn) => {
            const current = await this.repo.findTaskByIdRaw(id, conn, true);
            if (!current || current.deleted_at) {
                throw new common_1.NotFoundException('Task was not found');
            }
            if (current.user_id !== userId) {
                throw new common_1.ForbiddenException('Task does not belong to the authenticated user');
            }
            if (expectedVersion !== undefined && this.taskVersion(current) !== expectedVersion) {
                throw new common_1.ConflictException('Task was modified after confirmation preparation');
            }
            if (current.status === 'cancelled') {
                throw new common_1.ConflictException('Cancelled task cannot be edited');
            }
            if (current.status === 'completed' && (dto.status !== undefined || dto.progress_percent !== undefined)) {
                throw new common_1.ConflictException('Completed task progress cannot be changed');
            }
            if (dto.expected_updated_at &&
                !timestampsMatch(dto.expected_updated_at, current.updated_at)) {
                throw new common_1.ConflictException('Task was modified by another request');
            }
            const nextTitle = dto.title !== undefined ? dto.title.trim() : current.title;
            if (!nextTitle) {
                throw new common_1.BadRequestException('Task title must not be empty');
            }
            const nextDescription = dto.description !== undefined
                ? dto.description?.trim()
                    ? dto.description.trim()
                    : null
                : current.description;
            const nextDueAt = dto.due_at !== undefined
                ? parseOptionalDueAt(dto.due_at)
                : parseOptionalDueAt(current.due_at);
            const nextPriority = dto.priority ?? current.priority;
            if (!personal_assistant_dto_1.ALLOWED_TASK_PRIORITIES.includes(nextPriority)) {
                throw new common_1.BadRequestException(`Invalid priority; allowed values are ${personal_assistant_dto_1.ALLOWED_TASK_PRIORITIES.join(', ')}`);
            }
            let nextStatus = dto.status ?? current.status;
            let nextProgress = dto.progress_percent !== undefined ? Number(dto.progress_percent) : current.progress_percent;
            if (dto.status === 'pending' && dto.progress_percent === undefined) {
                nextProgress = 0;
            }
            if (nextProgress > 0 && nextProgress < 100 && nextStatus === 'pending') {
                nextStatus = 'in_progress';
            }
            if (nextStatus !== 'completed' && nextProgress >= 100) {
                nextProgress = 99;
            }
            const nextPlanId = dto.plan_id !== undefined
                ? dto.plan_id
                    ? assertBigintId(dto.plan_id, 'plan_id')
                    : null
                : current.plan_id;
            const nextSessionNumber = dto.session_number !== undefined ? dto.session_number : current.session_number;
            if (nextPlanId) {
                const plan = await this.repo.findPlanByIdRaw(nextPlanId, conn, true);
                if (!plan || plan.deleted_at) {
                    throw new common_1.NotFoundException('Associated personal plan was not found');
                }
                if (String(plan.user_id) !== userId) {
                    throw new common_1.ForbiddenException('Personal plan does not belong to the authenticated user');
                }
                if (nextSessionNumber !== null) {
                    const totalSessions = Number(plan.total_sessions ?? 1);
                    if (nextSessionNumber < 1 || nextSessionNumber > totalSessions) {
                        throw new common_1.BadRequestException(`session_number must be between 1 and ${totalSessions} for this plan`);
                    }
                    const existingSession = await this.repo.findSessionTaskByPlanAndNumber(nextPlanId, nextSessionNumber, conn, true);
                    if (existingSession && existingSession.id !== id) {
                        throw new common_1.ConflictException(`Session ${nextSessionNumber} already exists in plan #${nextPlanId}`);
                    }
                }
            }
            const nextEventId = dto.event_id === undefined ? current.event_id : dto.event_id ? assertBigintId(dto.event_id, 'event_id') : null;
            if (nextEventId) {
                const event = await this.repo.findEventByIdRaw(nextEventId, conn);
                if (!event)
                    throw new common_1.NotFoundException('Associated personal event was not found');
                if (event.user_id !== userId)
                    throw new common_1.ForbiddenException('Personal event does not belong to the authenticated user');
            }
            const nextParentTaskId = dto.parent_task_id === undefined
                ? current.parent_task_id
                : dto.parent_task_id
                    ? await this.resolveValidParentTaskId(conn, userId, dto.parent_task_id, id)
                    : null;
            const updated = await this.repo.updateTaskFields(conn, id, {
                event_id: nextEventId,
                parent_task_id: nextParentTaskId,
                title: nextTitle,
                description: nextDescription,
                due_at: nextDueAt,
                priority: nextPriority,
                status: nextStatus,
                progress_percent: nextProgress,
                plan_id: nextPlanId,
                session_number: nextSessionNumber,
            });
            if (current.plan_id)
                await this.repo.syncPlanCompletionStatus(conn, current.plan_id);
            if (nextPlanId && nextPlanId !== current.plan_id) {
                await this.repo.syncPlanCompletionStatus(conn, nextPlanId);
            }
            return updated;
        });
    }
    async updateTaskPriority(userId, taskId, dto, expectedVersion) {
        const id = assertBigintId(taskId, 'task id');
        if (!dto.priority || !personal_assistant_dto_1.ALLOWED_TASK_PRIORITIES.includes(dto.priority)) {
            throw new common_1.BadRequestException(`Invalid priority; allowed values are ${personal_assistant_dto_1.ALLOWED_TASK_PRIORITIES.join(', ')}`);
        }
        return this.repo.withTransaction(async (conn) => {
            const current = await this.repo.findTaskByIdRaw(id, conn, true);
            if (!current || current.deleted_at) {
                throw new common_1.NotFoundException('Task was not found');
            }
            if (current.user_id !== userId) {
                throw new common_1.ForbiddenException('Task does not belong to the authenticated user');
            }
            if (expectedVersion !== undefined && this.taskVersion(current) !== expectedVersion) {
                throw new common_1.ConflictException('Task was modified by another request');
            }
            if (current.status === 'cancelled') {
                throw new common_1.ConflictException('Cannot change priority of a cancelled task');
            }
            if (dto.expected_updated_at &&
                !timestampsMatch(dto.expected_updated_at, current.updated_at)) {
                throw new common_1.ConflictException('Conflicting priority update; task has been modified');
            }
            return this.repo.updateTaskPriorityOnly(conn, id, dto.priority);
        });
    }
    async completeTask(userId, taskId, dto, expectedVersion) {
        const id = assertBigintId(taskId, 'task id');
        return this.repo.withTransaction(async (conn) => {
            const current = await this.repo.findTaskByIdRaw(id, conn, true);
            if (!current || current.deleted_at) {
                throw new common_1.NotFoundException('Task was not found');
            }
            if (current.user_id !== userId) {
                throw new common_1.ForbiddenException('Task does not belong to the authenticated user');
            }
            if (expectedVersion !== undefined && this.taskVersion(current) !== expectedVersion) {
                throw new common_1.ConflictException('Task was modified by another request');
            }
            if (current.status === 'cancelled') {
                throw new common_1.ConflictException('Cannot complete a cancelled task');
            }
            if (current.status === 'completed') {
                const { deleted_at: _deleted, ...publicTask } = current;
                void _deleted;
                return {
                    ...publicTask,
                    already_completed: true,
                };
            }
            if (dto?.expected_updated_at &&
                !timestampsMatch(dto.expected_updated_at, current.updated_at)) {
                throw new common_1.ConflictException('Task was modified by another request');
            }
            const completed = await this.repo.markTaskCompleted(conn, id);
            if (completed.plan_id) {
                await this.repo.syncPlanCompletionStatus(conn, completed.plan_id);
            }
            return {
                ...completed,
                already_completed: false,
            };
        });
    }
    async reopenTask(userId, taskId, dto, expectedVersion) {
        const id = assertBigintId(taskId, 'task id');
        const nextStatus = dto?.status ?? 'pending';
        if (nextStatus !== 'pending' && nextStatus !== 'in_progress') {
            throw new common_1.BadRequestException('Reopened task status must be pending or in_progress');
        }
        const nextProgress = dto?.progress_percent !== undefined ? Number(dto.progress_percent) : 0;
        if (!Number.isInteger(nextProgress) || nextProgress < 0 || nextProgress >= 100) {
            throw new common_1.BadRequestException('Reopened task progress_percent must be between 0 and 99');
        }
        return this.repo.withTransaction(async (conn) => {
            const current = await this.repo.findTaskByIdRaw(id, conn, true);
            if (!current || current.deleted_at) {
                throw new common_1.NotFoundException('Task was not found');
            }
            if (current.user_id !== userId) {
                throw new common_1.ForbiddenException('Task does not belong to the authenticated user');
            }
            if (expectedVersion !== undefined && this.taskVersion(current) !== expectedVersion) {
                throw new common_1.ConflictException('Task was modified by another request');
            }
            if (current.status === 'cancelled') {
                throw new common_1.ConflictException('Cannot reopen a cancelled task');
            }
            if (current.status !== 'completed') {
                const { deleted_at: _deleted, ...publicTask } = current;
                void _deleted;
                return {
                    ...publicTask,
                    already_reopened: true,
                };
            }
            if (dto?.expected_updated_at &&
                !timestampsMatch(dto.expected_updated_at, current.updated_at)) {
                throw new common_1.ConflictException('Task was modified by another request');
            }
            const reopened = await this.repo.markTaskReopened(conn, id, nextStatus, nextProgress);
            if (reopened.plan_id) {
                await this.repo.syncPlanCompletionStatus(conn, reopened.plan_id);
            }
            return {
                ...reopened,
                already_reopened: false,
            };
        });
    }
    async cancelTask(userId, taskId, dto, expectedVersion) {
        const id = assertBigintId(taskId, 'task id');
        return this.repo.withTransaction(async (conn) => {
            const current = await this.repo.findTaskByIdRaw(id, conn, true);
            if (!current || current.deleted_at) {
                throw new common_1.NotFoundException('Task was not found');
            }
            if (current.user_id !== userId) {
                throw new common_1.ForbiddenException('Task does not belong to the authenticated user');
            }
            if (expectedVersion !== undefined && this.taskVersion(current) !== expectedVersion) {
                throw new common_1.ConflictException('Task was modified by another request');
            }
            if (current.status === 'completed' || current.status === 'cancelled') {
                throw new common_1.ConflictException(`Cannot cancel a ${current.status} task`);
            }
            if (dto?.expected_updated_at &&
                !timestampsMatch(dto.expected_updated_at, current.updated_at)) {
                throw new common_1.ConflictException('Task was modified by another request');
            }
            const cancelled = await this.repo.markTaskCancelled(conn, id, dto?.reason?.trim() ? dto.reason.trim() : null);
            if (cancelled.plan_id) {
                await this.repo.syncPlanCompletionStatus(conn, cancelled.plan_id);
            }
            return cancelled;
        });
    }
    async deleteTask(userId, taskId, expectedVersion) {
        const id = assertBigintId(taskId, 'task id');
        return this.repo.withTransaction(async (conn) => {
            const current = await this.repo.findTaskByIdRaw(id, conn, true);
            if (!current || current.deleted_at) {
                throw new common_1.NotFoundException('Task was not found');
            }
            if (current.user_id !== userId) {
                throw new common_1.ForbiddenException('Task does not belong to the authenticated user');
            }
            if (expectedVersion !== undefined && this.taskVersion(current) !== expectedVersion) {
                throw new common_1.ConflictException('Task was modified after delete confirmation preparation');
            }
            await this.repo.detachSubtasksOnParentDelete(conn, userId, id);
            await this.repo.softDeleteTask(conn, userId, id);
            if (current.plan_id) {
                await this.repo.syncPlanCompletionStatus(conn, current.plan_id);
            }
            return { success: true, id };
        });
    }
    async resolveTaskReference(userId, reference, titleOnly = false) {
        const trimmed = (reference ?? '').trim();
        if (!trimmed) {
            throw new common_1.BadRequestException('Task reference must not be empty');
        }
        if (!titleOnly && /^[1-9]\d{0,18}$/.test(trimmed)) {
            return this.getTask(userId, trimmed);
        }
        const matches = await this.repo.findTasksByTitleReference(userId, trimmed);
        if (matches.length === 0) {
            throw new common_1.NotFoundException(`No personal task matched reference "${trimmed}"`);
        }
        const exactMatches = matches.filter((t) => t.title.toLowerCase() === trimmed.toLowerCase());
        if (exactMatches.length === 1) {
            return exactMatches[0];
        }
        if (matches.length > 1) {
            throw new common_1.ConflictException({
                message: 'Ambiguous task reference; multiple personal tasks matched',
                error: 'AMBIGUOUS_TASK_REFERENCE',
                candidates: matches.map((t) => ({
                    id: t.id,
                    title: t.title,
                    status: t.status,
                    priority: t.priority,
                    due_at: t.due_at,
                    ...(titleOnly ? { parent_task_id: t.parent_task_id, parent_task_title: t.parent_task_title } : {}),
                })),
            });
        }
        return matches[0];
    }
    async listPlans(userId, query) {
        const page = Math.max(1, Number(query.page ?? 1));
        const limit = Math.min(100, Math.max(1, Number(query.limit ?? 20)));
        const result = await this.repo.listPlans(userId, {
            page,
            limit,
            status: query.status,
        });
        return {
            ...result,
            page,
            limit,
            total_pages: Math.ceil(result.total / limit),
        };
    }
    async getPlan(userId, planId) {
        const id = assertBigintId(planId, 'plan id');
        const row = await this.repo.findPlanByIdRaw(id);
        if (!row || row.deleted_at) {
            throw new common_1.NotFoundException('Personal plan was not found');
        }
        if (String(row.user_id) !== userId) {
            throw new common_1.ForbiddenException('Personal plan does not belong to the authenticated user');
        }
        return this.repo.buildPlanRecord(row);
    }
    async createPlan(userId, dto) {
        const title = (dto.title ?? '').trim();
        if (!title) {
            throw new common_1.BadRequestException('Plan title must not be empty');
        }
        const totalSessions = Number(dto.total_sessions);
        if (!Number.isInteger(totalSessions) || totalSessions < 1 || totalSessions > 365) {
            throw new common_1.BadRequestException('total_sessions must be an integer between 1 and 365');
        }
        if (dto.sessions !== undefined) {
            if (!Array.isArray(dto.sessions))
                throw new common_1.BadRequestException('Plan steps must be an array');
            if (dto.confirmed !== true)
                throw new common_1.BadRequestException('Confirm the plan before saving');
            if (!dto.goal?.trim())
                throw new common_1.BadRequestException('Plan goal must not be empty');
            if (!dto.sessions.length || dto.sessions.length !== totalSessions) {
                throw new common_1.BadRequestException('Explicit steps must match total_sessions');
            }
            const numbers = new Set();
            for (const [index, step] of dto.sessions.entries()) {
                const number = step.session_number ?? index + 1;
                if (!step.title?.trim())
                    throw new common_1.BadRequestException('Plan step title must not be empty');
                if (!Number.isInteger(number) || number < 1 || number > totalSessions || numbers.has(number)) {
                    throw new common_1.BadRequestException('Invalid or duplicate plan step number');
                }
                if (step.priority !== undefined && !personal_assistant_dto_1.ALLOWED_TASK_PRIORITIES.includes(step.priority)) {
                    throw new common_1.BadRequestException('Invalid plan step priority');
                }
                parseOptionalDueAt(step.due_at);
                numbers.add(number);
            }
        }
        const startDate = parseOptionalDateOnly(dto.start_date, 'start_date');
        const endDate = parseOptionalDateOnly(dto.end_date, 'end_date');
        if (startDate && endDate && startDate > endDate) {
            throw new common_1.BadRequestException('start_date must be less than or equal to end_date');
        }
        return this.repo.withTransaction(async (conn) => {
            const planId = await this.repo.insertPlan(conn, {
                user_id: userId,
                title,
                description: dto.description?.trim() ? dto.description.trim() : null,
                goal: dto.goal?.trim() ? dto.goal.trim() : null,
                total_sessions: totalSessions,
                start_date: startDate,
                end_date: endDate,
            });
            if (Array.isArray(dto.sessions) && dto.sessions.length > 0) {
                if (dto.sessions.length > totalSessions) {
                    throw new common_1.BadRequestException('Number of seeded sessions cannot exceed total_sessions');
                }
                const usedNumbers = new Set();
                for (let i = 0; i < dto.sessions.length; i++) {
                    const seed = dto.sessions[i];
                    const sessionNumber = seed.session_number ?? i + 1;
                    if (sessionNumber < 1 || sessionNumber > totalSessions || usedNumbers.has(sessionNumber)) {
                        throw new common_1.BadRequestException(`Invalid or duplicate session_number ${sessionNumber}`);
                    }
                    usedNumbers.add(sessionNumber);
                    await this.repo.insertTask(conn, {
                        user_id: userId,
                        plan_id: planId,
                        session_number: sessionNumber,
                        title: seed.title.trim(),
                        description: seed.description?.trim() ? seed.description.trim() : null,
                        status: 'pending',
                        priority: seed.priority ?? 'MEDIUM',
                        progress_percent: 0,
                        due_at: parseOptionalDueAt(seed.due_at),
                    });
                }
            }
            else {
                for (let sessionNumber = 1; sessionNumber <= totalSessions; sessionNumber++) {
                    await this.repo.insertTask(conn, {
                        user_id: userId,
                        plan_id: planId,
                        session_number: sessionNumber,
                        title: `${title} — Buổi ${sessionNumber}`,
                        description: null,
                        status: 'pending',
                        priority: 'MEDIUM',
                        progress_percent: 0,
                        due_at: null,
                    });
                }
            }
            const planRow = await this.repo.findPlanByIdRaw(planId, conn);
            if (!planRow)
                throw new Error('Created plan could not be reloaded');
            return this.repo.buildPlanRecord(planRow, conn);
        });
    }
    async resolveSavedPlan(userId, reference) {
        return this.repo.resolveSavedPlan(userId, reference);
    }
    savedPlanSourceVersion(plan, schedule) {
        const { tasks, events, eventIds } = schedule;
        return (0, node_crypto_1.createHash)('sha256').update(JSON.stringify([plan, tasks, events, eventIds])).digest('hex');
    }
    async reschedulingSnapshot(userId, planId) {
        return this.repo.withTransaction(async (conn) => {
            const plan = await this.repo.findPlanByIdRaw(planId, conn, true);
            if (!plan || plan.deleted_at || String(plan.user_id) !== userId)
                throw new common_1.NotFoundException('Plan unavailable');
            const schedule = await this.repo.savedPlanSchedule(conn, userId, planId);
            const sessions = schedule.tasks.map(task => {
                const number = Number(task.step_order ?? task.session_number);
                const eventId = task.event_id ?? task.result?.pa06_event_id ?? schedule.eventIds[number - 1];
                const event = schedule.events.find(row => String(row.id) === String(eventId));
                const verified = event && event.status === 'scheduled' && !event.recurrence_rule && !event.series_id &&
                    !event.recurrence_exception && (event.plan_id == null || String(event.plan_id) === planId);
                return { task_id: String(task.id), title: task.title, status: task.status, number,
                    due_at: task.due_at, event: verified ? { id: String(event.id), start_at: event.start_at, end_at: event.end_at, timezone: event.timezone } : null };
            });
            return { id: planId, title: plan.title, description: plan.description, goal: plan.goal,
                start: plan.start_at ?? plan.start_date, end: plan.target_end_at ?? plan.end_date,
                inclusive_end: !plan.target_end_at, sessions, version: this.savedPlanSourceVersion(plan, schedule) };
        });
    }
    async updatePlan(userId, planId, dto, preview = false) {
        const id = assertBigintId(planId, 'plan id');
        if (dto.title === undefined &&
            dto.description === undefined &&
            dto.goal === undefined &&
            dto.total_sessions === undefined &&
            dto.status === undefined &&
            dto.start_date === undefined &&
            dto.end_date === undefined &&
            dto.sessions === undefined && dto.slots === undefined) {
            throw new common_1.BadRequestException('At least one plan field must be provided for update');
        }
        return this.repo.withTransaction(async (conn) => {
            if (dto.slots && (!dto.slots.length || dto.slots.length > 365))
                throw new common_1.BadRequestException('One to 365 session slots are required');
            const current = await this.repo.findPlanByIdRaw(id, conn, true);
            if (!current || current.deleted_at) {
                throw new common_1.NotFoundException('Personal plan was not found');
            }
            if (String(current.user_id) !== userId) {
                throw new common_1.ForbiddenException('Personal plan does not belong to the authenticated user');
            }
            const nextTitle = dto.title !== undefined ? dto.title.trim() : String(current.title);
            if (!nextTitle) {
                throw new common_1.BadRequestException('Plan title must not be empty');
            }
            const nextDescription = dto.description !== undefined
                ? dto.description?.trim()
                    ? dto.description.trim()
                    : null
                : current.description === null || current.description === undefined
                    ? null
                    : String(current.description);
            const nextGoal = dto.goal !== undefined
                ? dto.goal?.trim()
                    ? dto.goal.trim()
                    : null
                : current.goal === null || current.goal === undefined
                    ? null
                    : String(current.goal);
            if (dto.status === 'cancelled' && current.status !== 'cancelled')
                throw new common_1.BadRequestException('Use confirmed plan cancellation');
            if (current.status === 'cancelled' && dto.status && dto.status !== 'cancelled')
                throw new common_1.ConflictException('Cancelled plan cannot be reopened by update');
            const nextStatus = (dto.status ?? current.status ?? 'active');
            if (!personal_assistant_dto_1.ALLOWED_PLAN_STATUSES.includes(nextStatus)) {
                throw new common_1.BadRequestException(`Invalid plan status; allowed values are ${personal_assistant_dto_1.ALLOWED_PLAN_STATUSES.join(', ')}`);
            }
            const rawStart = current.start_at ?? current.start_date;
            const rawEnd = current.target_end_at ?? current.end_date;
            const currentStartStr = rawStart
                ? rawStart instanceof Date
                    ? rawStart.toISOString().slice(0, 10)
                    : String(rawStart).slice(0, 10)
                : null;
            const currentEndStr = rawEnd
                ? rawEnd instanceof Date
                    ? rawEnd.toISOString().slice(0, 10)
                    : String(rawEnd).slice(0, 10)
                : null;
            const nextStartDate = dto.start_date !== undefined
                ? parseOptionalDateOnly(dto.start_date, 'start_date')
                : currentStartStr;
            const nextEndDate = dto.end_date !== undefined
                ? parseOptionalDateOnly(dto.end_date, 'end_date')
                : currentEndStr;
            if (nextStartDate && nextEndDate && nextStartDate > nextEndDate) {
                throw new common_1.BadRequestException('start_date must be less than or equal to end_date');
            }
            if (dto.sessions !== undefined || dto.total_sessions !== undefined)
                throw new common_1.BadRequestException('Saved plan updates preserve existing steps. Use slots to move existing sessions.');
            const schedule = await this.repo.savedPlanSchedule(conn, userId, id);
            if (dto.source_version && dto.source_version !== this.savedPlanSourceVersion(current, schedule))
                throw new common_1.ConflictException('Saved plan source changed');
            const { tasks, events, eventIds } = schedule;
            const nextTotalSessions = Number(current.total_sessions ?? Math.max(1, tasks.filter(t => t.step_order ?? t.session_number).length));
            const day = 86400000;
            const shift = dto.start_date !== undefined && currentStartStr && nextStartDate
                ? Date.parse(nextStartDate) - Date.parse(currentStartStr) : 0;
            if (dto.start_date !== undefined && (!nextStartDate || !currentStartStr))
                throw new common_1.ConflictException('Plan start date must exist before shifting the schedule');
            const slots = new Map((dto.slots ?? []).map(slot => [slot.task_id, slot]));
            if (slots.size !== (dto.slots?.length ?? 0))
                throw new common_1.BadRequestException('Duplicate session slot');
            const moves = [];
            const taskMoves = [];
            const ids = new Set();
            for (const task of tasks) {
                const taskId = String(task.id), slot = slots.get(taskId);
                const active = ['pending', 'in_progress', 'partial'].includes(task.status);
                if (slot && !active)
                    throw new common_1.ConflictException('Completed or cancelled sessions are immutable');
                if (!active)
                    continue;
                slots.delete(taskId);
                const step = Number(task.step_order ?? task.session_number);
                const linked = task.event_id ?? task.result?.pa06_event_id ?? eventIds[step - 1];
                const event = linked == null ? undefined : events.find(e => String(e.id) === String(linked));
                const due = task.due_at ? new Date(task.due_at) : null;
                if (linked != null && !event && (shift || slot))
                    throw new common_1.ConflictException('Linked event unavailable');
                if (slot && !event)
                    throw new common_1.ConflictException('Session has no verified linked event');
                if (shift && !event && step > 0 && events.some(e => String(e.plan_id) === id))
                    throw new common_1.ConflictException('Session event mapping is incomplete');
                if (event && (shift || slot)) {
                    if (event.status !== 'scheduled' || event.recurrence_rule || event.series_id ||
                        event.recurrence_exception || (event.plan_id != null && String(event.plan_id) !== id) ||
                        ids.has(String(event.id)) || tasks.some(other => other !== task &&
                        String(other.event_id ?? other.result?.pa06_event_id ?? eventIds[Number(other.step_order ?? other.session_number) - 1]) === String(event.id)))
                        throw new common_1.ConflictException('Linked event cannot be moved unambiguously');
                    const prior = new Date(event.start_at);
                    if (!Number.isFinite(+prior))
                        throw new common_1.ConflictException('Linked event has an invalid start');
                    const start = slot ? parseOptionalDueAt(slot.starts_at) : new Date(+prior + shift);
                    const end = slot ? parseOptionalDueAt(slot.ends_at) : event.end_at ? new Date(+new Date(event.end_at) + shift) : null;
                    if ((slot && ![slot.starts_at, slot.ends_at].every(value => /(?:Z|[+-]\d{2}:\d{2})$/.test(value))) ||
                        !start || !end || !Number.isFinite(+end) || +start <= Date.now() || start >= end)
                        throw new common_1.BadRequestException('Session requires a valid future interval and explicit timezone');
                    const priorEnd = event.end_at ? new Date(event.end_at) : null;
                    if (dto.source_version && (!priorEnd || +end - +start !== +priorEnd - +prior))
                        throw new common_1.ConflictException('Rescheduling must preserve the session duration');
                    const independentDue = dto.source_version && due && +due !== (priorEnd ? +priorEnd : null);
                    if (independentDue && end > due)
                        throw new common_1.ConflictException('Rescheduling exceeds the task deadline');
                    const nextDue = independentDue ? due : due
                        ? new Date(+due + (priorEnd ? +end - +priorEnd : +start - +prior)) : null;
                    if (nextStartDate && +start < Date.parse(nextStartDate) &&
                        (!current.start_at || +start < +new Date(current.start_at) + shift))
                        throw new common_1.ConflictException('Moved session would start before the plan');
                    if (nextDue && (!Number.isFinite(+nextDue) || +nextDue <= Date.now()))
                        throw new common_1.ConflictException('Linked task deadline would be invalid or in the past');
                    moves.push({ task, event, start, end, due: nextDue });
                    ids.add(String(event.id));
                }
                else if (shift && due) {
                    const nextDue = new Date(+due + shift);
                    if (+nextDue <= Date.now())
                        throw new common_1.ConflictException('Moved task deadline would be in the past');
                    taskMoves.push({ task, due: nextDue });
                }
            }
            if (slots.size)
                throw new common_1.NotFoundException('Session was not found in this plan');
            const movedById = new Map(moves.map(move => [String(move.event.id), move]));
            if (nextEndDate && (dto.end_date !== undefined || moves.length || taskMoves.length)) {
                const endLimit = current.target_end_at && dto.end_date === undefined
                    ? +new Date(current.target_end_at) : Date.parse(nextEndDate) + day;
                const beyond = tasks.some(task => {
                    if (['completed', 'cancelled'].includes(task.status))
                        return false;
                    const due = moves.find(move => move.task === task)?.due ?? taskMoves.find(move => move.task === task)?.due
                        ?? task.due_at;
                    return due && +new Date(due) > endLimit;
                }) || events.some(event => {
                    const move = movedById.get(String(event.id));
                    return (move || String(event.plan_id) === id || eventIds.includes(String(event.id))) &&
                        event.status === 'scheduled' && +(move?.end ?? new Date(event.end_at ?? event.start_at)) > endLimit;
                });
                if (beyond)
                    throw new common_1.ConflictException({
                        code: 'PLAN_END_BEFORE_SESSIONS',
                        message: 'Existing sessions exceed the proposed end date. Extend the plan or explicitly move those sessions.',
                    });
            }
            const untouched = events.filter(e => !ids.has(String(e.id)));
            const conflicts = moves.filter(move => (0, recurrence_2.overlappingOccurrences)(untouched, move.start, move.end).length ||
                moves.some(other => other !== move && other.start < move.end && other.end > move.start));
            const reminderVersions = [];
            for (const move of moves)
                reminderVersions.push(await (0, reminder_storage_2.eventReminderChanges)(conn, userId, String(move.event.id), move.start, +new Date(move.event.start_at) !== +move.start, true, false, undefined, true));
            const version = (0, node_crypto_1.createHash)('sha256').update(JSON.stringify([current, tasks, events, eventIds, reminderVersions,
                nextTitle, nextDescription, nextGoal, nextStatus, nextStartDate, nextEndDate,
                moves.map(m => [m.task.id, m.start, m.end, m.due]), taskMoves.map(m => [m.task.id, m.due])])).digest('hex');
            const conflictRatio = moves.length ? conflicts.length / moves.length : 0;
            if (preview)
                return { id, version, title: nextTitle, description: nextDescription, start_date: nextStartDate,
                    end_date: nextEndDate, moved_sessions: moves.length, moved_tasks: taskMoves.length + moves.length,
                    conflicting_sessions: conflicts.map(m => String(m.task.id)), conflict_ratio: conflictRatio,
                    suggest_alternative: conflictRatio > 0.30 };
            if (!dto.confirmed || !dto.expected_version || dto.expected_version !== version)
                throw new common_1.ConflictException('Confirm the current plan update preview before saving');
            if (conflicts.length && dto.allow_conflict !== true)
                throw new common_1.ConflictException('Confirm the reported conflicts before saving');
            for (const move of moves)
                await this.repo.applySavedPlanSlot(conn, userId, move.task, move.event, move.start, move.end, move.due);
            for (const move of taskMoves)
                await this.repo.updateSavedPlanTask(conn, userId, move.task, move.due);
            const storedStart = current.start_at && nextStartDate
                ? new Date(+new Date(current.start_at) + shift) : nextStartDate;
            const storedEnd = current.target_end_at
                ? dto.end_date === undefined ? current.target_end_at : nextEndDate ? new Date(Date.parse(nextEndDate) + day - 1000) : null
                : nextEndDate;
            await this.repo.updatePlanFields(conn, id, userId, {
                title: nextTitle,
                description: nextDescription,
                goal: nextGoal,
                total_sessions: nextTotalSessions,
                status: nextStatus,
                start_date: storedStart,
                end_date: storedEnd,
            });
            const refreshed = await this.repo.findPlanByIdRaw(id, conn);
            if (!refreshed)
                throw new Error('Updated plan could not be reloaded');
            const verified = await this.repo.savedPlanSchedule(conn, userId, id);
            const verifiedDay = (value) => value == null ? null :
                value instanceof Date ? value.toISOString().slice(0, 10) : String(value).slice(0, 10);
            if (String(refreshed.title) !== nextTitle || (refreshed.description ?? null) !== nextDescription ||
                verifiedDay(refreshed.start_at ?? refreshed.start_date) !== nextStartDate ||
                verifiedDay(refreshed.target_end_at ?? refreshed.end_date) !== nextEndDate || moves.some(move => !verified.events.some(event => String(event.id) === String(move.event.id) && +new Date(event.start_at) === +move.start &&
                +new Date(event.end_at) === +move.end)) || [...taskMoves, ...moves].some(move => !verified.tasks.some(task => String(task.id) === String(move.task.id) && (task.due_at ? +new Date(task.due_at) : null) === (move.due ? +move.due : null))))
                throw new common_1.ConflictException('Saved plan readback mismatch');
            return this.repo.buildPlanRecord(refreshed, conn);
        });
    }
    async completePlanSession(userId, planId, sessionId, dto) {
        const pId = assertBigintId(planId, 'plan id');
        const sId = assertBigintId(sessionId, 'session id');
        return this.repo.withTransaction(async (conn) => {
            const planRow = await this.repo.findPlanByIdRaw(pId, conn, true);
            if (!planRow || planRow.deleted_at) {
                throw new common_1.NotFoundException('Personal plan was not found');
            }
            if (String(planRow.user_id) !== userId) {
                throw new common_1.ForbiddenException('Personal plan does not belong to the authenticated user');
            }
            const totalSessions = Math.max(1, Number(planRow.total_sessions ?? 1));
            let sessionTask = await this.repo.findTaskByIdRaw(sId, conn, true);
            if (sessionTask?.deleted_at && sessionTask.plan_id === pId && sessionTask.user_id === userId) {
                throw new common_1.NotFoundException('Plan step has been deleted');
            }
            if (!sessionTask ||
                sessionTask.deleted_at ||
                sessionTask.plan_id !== pId ||
                sessionTask.user_id !== userId) {
                sessionTask = null;
                const numericSession = Number(sId);
                if (Number.isInteger(numericSession) && numericSession >= 1 && numericSession <= totalSessions) {
                    const byNum = await this.repo.findSessionTaskByPlanAndNumber(pId, numericSession, conn, true);
                    if (byNum) {
                        sessionTask = { ...byNum, deleted_at: null };
                    }
                    else {
                        await this.repo.insertTask(conn, {
                            user_id: userId,
                            plan_id: pId,
                            session_number: numericSession,
                            title: `${String(planRow.title)} — Buổi ${numericSession}`,
                            description: null,
                            status: 'completed',
                            priority: 'MEDIUM',
                            progress_percent: 100,
                            due_at: null,
                            completed_at: new Date(),
                        });
                        await this.repo.syncPlanCompletionStatus(conn, pId);
                        const refreshedPlan = await this.repo.findPlanByIdRaw(pId, conn);
                        const built = await this.repo.buildPlanRecord(refreshedPlan, conn);
                        return { ...built, already_completed: false };
                    }
                }
            }
            if (!sessionTask) {
                throw new common_1.NotFoundException('Session was not found in this personal plan');
            }
            if (sessionTask.status === 'cancelled') {
                throw new common_1.ConflictException('Cannot complete a cancelled plan session');
            }
            if (sessionTask.status === 'completed') {
                const built = await this.repo.buildPlanRecord(planRow, conn);
                return { ...built, already_completed: true };
            }
            if (dto?.expected_updated_at &&
                !timestampsMatch(dto.expected_updated_at, String(planRow.updated_at instanceof Date ? planRow.updated_at.toISOString() : planRow.updated_at))) {
                throw new common_1.ConflictException('Personal plan was modified by another request');
            }
            await this.repo.markTaskCompleted(conn, sessionTask.id);
            await this.repo.syncPlanCompletionStatus(conn, pId);
            const refreshedPlan = await this.repo.findPlanByIdRaw(pId, conn);
            const built = await this.repo.buildPlanRecord(refreshedPlan, conn);
            return { ...built, already_completed: false };
        });
    }
    async cancelSavedPlan(userId, planId, scope, sessionNumber, version) {
        const id = assertBigintId(planId, 'plan id');
        if (!['remaining', 'session'].includes(scope) || (scope === 'session'
            ? !Number.isInteger(sessionNumber) || sessionNumber < 1 : sessionNumber !== undefined))
            throw new common_1.BadRequestException('Choose one session or the remainder of the plan');
        const result = await this.repo.withTransaction(async (conn) => {
            await conn.execute('SELECT id FROM users WHERE id=? FOR UPDATE', [userId]);
            const plan = await this.repo.findPlanByIdRaw(id, conn, true);
            if (!plan || plan.deleted_at || String(plan.user_id) !== userId)
                throw new common_1.NotFoundException('Plan unavailable');
            const schedule = await this.repo.savedPlanSchedule(conn, userId, id);
            const active = (row) => ['pending', 'in_progress', 'partial'].includes(row.status);
            const number = (row) => Number(row.step_order ?? row.session_number);
            const selected = scope === 'session' ? schedule.tasks.filter(row => number(row) === sessionNumber) : schedule.tasks;
            if (scope === 'session' && selected.length !== 1)
                throw new common_1.ConflictException('Session is ambiguous or unavailable');
            if (['completed', 'cancelled'].includes(plan.status) || (scope === 'session' && !active(selected[0]))) {
                if (version)
                    throw new common_1.ConflictException('Plan or session status changed');
                return { id, title: plan.title, status: scope === 'session' ? selected[0].status : plan.status, unchanged: true };
            }
            const tasks = (await this.repo.planCancellationTasks(conn, userId, id, selected.filter(active).map(row => String(row.id))))
                .filter(active);
            const bound = (row) => row.event_id ?? row.result?.pa06_event_id ?? schedule.eventIds[number(row) - 1];
            const original = (row) => row.result?.pa06_occurrence_start;
            const eventTargets = [];
            for (const task of tasks) {
                const eventId = bound(task);
                if (eventId == null) {
                    if (number(task) > 0 && schedule.events.some(event => String(event.plan_id) === id))
                        throw new common_1.ConflictException('Plan event linkage is incomplete');
                    continue;
                }
                const event = schedule.events.find(row => String(row.id) === String(eventId));
                if (!event || (event.plan_id != null && String(event.plan_id) !== id) || event.series_id ||
                    event.recurrence_exception || (event.recurrence_rule && typeof original(task) !== 'string'))
                    throw new common_1.ConflictException('Plan session event or original occurrence is unverified');
                const occurrence = event.recurrence_rule ? original(task) : undefined;
                if (schedule.tasks.some(row => String(row.id) !== String(task.id) && String(bound(row)) === String(eventId)
                    && (!occurrence || !original(row) || original(row) === occurrence)))
                    throw new common_1.ConflictException('Plan session shares an event with another task');
                if (event.status === 'scheduled')
                    eventTargets.push({ event, occurrence });
                else if (event.status !== 'cancelled')
                    throw new common_1.ConflictException('Linked event is already complete or unavailable');
            }
            const reminderPreviews = [];
            for (const { event, occurrence } of eventTargets)
                reminderPreviews.push(await (0, voice_mutation_1.deleteCalendarTarget)(conn, userId, event, occurrence ? 'single' : undefined, occurrence));
            for (const task of tasks)
                reminderPreviews.push(await (0, reminder_storage_1.cancelEventReminders)(conn, userId, null, undefined, false, String(task.id)));
            const reminderIds = [...new Set(reminderPreviews.flatMap(item => item.reminder_ids))];
            const snapshot = (0, node_crypto_1.createHash)('sha256').update(JSON.stringify([
                this.savedPlanSourceVersion(plan, schedule), scope, sessionNumber, tasks, reminderPreviews,
            ])).digest('hex');
            const initial = await this.repo.buildPlanRecord(plan, conn);
            const preview = { id, title: String(plan.title), scope, status: String(plan.status), version: snapshot,
                completed_sessions: initial.completed_sessions, cancelling_sessions: selected.filter(row => active(row) && number(row) > 0).length,
                tasks: tasks.length, events: eventTargets.length, reminders: reminderIds.length,
                queued_deliveries: reminderPreviews.reduce((total, row) => total + row.queued_deliveries, 0) };
            if (!version)
                return preview;
            if (version !== snapshot)
                throw new common_1.ConflictException('Plan cancellation snapshot changed');
            for (const { event, occurrence } of eventTargets) {
                const deleted = await (0, voice_mutation_1.deleteCalendarTarget)(conn, userId, event, occurrence ? 'single' : undefined, occurrence, true);
                if (deleted.recurrence_exceptions)
                    await conn.execute('UPDATE personal_events SET recurrence_exceptions=?,updated_at=UTC_TIMESTAMP() WHERE id=? AND user_id=?', [JSON.stringify(deleted.recurrence_exceptions), event.id, userId]);
                else
                    await conn.execute("UPDATE personal_events SET status='cancelled',updated_at=UTC_TIMESTAMP() WHERE id=? AND user_id=?", [event.id, userId]);
            }
            for (const task of tasks) {
                await this.repo.markTaskCancelled(conn, String(task.id), null);
                await (0, reminder_storage_1.cancelEventReminders)(conn, userId, null, undefined, true, String(task.id));
            }
            if (scope === 'remaining')
                await this.repo.markSavedPlanCancelled(conn, userId, id);
            const verified = await this.repo.savedPlanSchedule(conn, userId, id);
            const verifiedTasks = await this.repo.planCancellationTasks(conn, userId, id, tasks.map(row => String(row.id)));
            if (tasks.some(task => !verifiedTasks.some(row => String(row.id) === String(task.id) && row.status === 'cancelled')) ||
                eventTargets.some(({ event, occurrence }) => !verified.events.some(row => String(row.id) === String(event.id) &&
                    (occurrence ? (0, recurrence_1.occurrenceExceptions)(row.recurrence_exceptions).overrides[occurrence]?.cancelled : row.status === 'cancelled'))))
                throw new common_1.ConflictException('Cancellation readback mismatch');
            for (const reminderId of reminderIds) {
                const [claimable] = await conn.execute("SELECT id FROM reminder_deliveries WHERE reminder_id=? AND status IN ('pending','failed') LIMIT 1", [reminderId]);
                if (claimable.length)
                    throw new common_1.ConflictException('Cancellation left a claimable delivery');
            }
            return { ...preview, committed: true };
        });
        if (!('committed' in result))
            return result;
        const readback = await this.getPlan(userId, id);
        if (readback.completed_sessions !== result.completed_sessions || (scope === 'remaining' && readback.status !== 'cancelled'))
            throw new common_1.ConflictException('Cancellation readback mismatch after commit');
        return { ...readback, queued_deliveries: result.queued_deliveries };
    }
    async listEvents(userId, query) {
        const page = Math.max(1, Number(query.page ?? 1));
        const limit = Math.min(100, Math.max(1, Number(query.limit ?? 20)));
        if (query.plan_id)
            assertBigintId(query.plan_id, 'plan_id');
        const fromDate = query.from ? parseOptionalDueAt(query.from) : null;
        const toDate = query.to ? parseOptionalDueAt(query.to) : null;
        const result = await this.repo.listEvents(userId, {
            page,
            limit,
            search: query.search,
            status: query.status,
            plan_id: query.plan_id,
            from: fromDate,
            to: toDate,
        });
        return {
            ...result,
            page,
            limit,
            total_pages: Math.ceil(result.total / limit),
        };
    }
    async getEvent(userId, eventId) {
        const id = assertBigintId(eventId, 'event id');
        const row = await this.repo.findEventByIdRaw(id);
        if (!row) {
            throw new common_1.NotFoundException('Personal event was not found');
        }
        if (row.user_id !== userId) {
            throw new common_1.ForbiddenException('Personal event does not belong to the authenticated user');
        }
        return row;
    }
    async createEvent(userId, dto) {
        const title = (dto.title ?? '').trim();
        if (!title) {
            throw new common_1.BadRequestException('Event title must not be empty');
        }
        const startAt = parseOptionalDueAt(dto.start_at);
        if (!startAt) {
            throw new common_1.BadRequestException('start_at is required and must be a valid datetime');
        }
        const endAt = parseOptionalDueAt(dto.end_at);
        if (endAt && endAt.getTime() < startAt.getTime()) {
            throw new common_1.BadRequestException('end_at must be after start_at');
        }
        const description = dto.description?.trim() ? dto.description.trim() : null;
        const location = dto.location?.trim() ? dto.location.trim() : null;
        const planId = dto.plan_id ? assertBigintId(dto.plan_id, 'plan_id') : null;
        const timezone = (0, recurrence_3.normalizeTimezone)(dto.timezone ?? dto.recurrence_rule?.timezone);
        const recurrenceRule = dto.recurrence_rule
            ? (0, recurrence_3.parseRecurrenceRule)({ ...dto.recurrence_rule, timezone })
            : null;
        return this.repo.withTransaction(async (conn) => {
            if (planId) {
                const plan = await this.repo.findPlanByIdRaw(planId, conn, true);
                if (!plan || plan.deleted_at) {
                    throw new common_1.NotFoundException('Associated personal plan was not found');
                }
                if (String(plan.user_id) !== userId) {
                    throw new common_1.ForbiddenException('Personal plan does not belong to the authenticated user');
                }
            }
            return this.repo.insertEvent(conn, {
                user_id: userId,
                plan_id: planId,
                title,
                description,
                location,
                start_at: startAt,
                end_at: endAt,
                timezone,
                recurrence_rule: recurrenceRule,
            });
        });
    }
    async updateEvent(userId, eventId, dto) {
        const id = assertBigintId(eventId, 'event id');
        if (dto.title === undefined &&
            dto.description === undefined &&
            dto.location === undefined &&
            dto.start_at === undefined &&
            dto.end_at === undefined &&
            dto.status === undefined &&
            dto.plan_id === undefined &&
            dto.timezone === undefined &&
            dto.recurrence_rule === undefined) {
            throw new common_1.BadRequestException('At least one event field must be provided for update');
        }
        return this.repo.withTransaction(async (conn) => {
            const current = await this.repo.findEventByIdRaw(id, conn, true);
            if (!current) {
                throw new common_1.NotFoundException('Personal event was not found');
            }
            if (current.user_id !== userId) {
                throw new common_1.ForbiddenException('Personal event does not belong to the authenticated user');
            }
            const nextTitle = dto.title !== undefined ? dto.title.trim() : current.title;
            if (!nextTitle) {
                throw new common_1.BadRequestException('Event title must not be empty');
            }
            if (current.recurrence_rule && !current.series_id)
                throw new common_1.ConflictException('Runtime recurring updates require the scope-bound confirmed calendar workflow');
            const nextDescription = dto.description !== undefined
                ? dto.description?.trim()
                    ? dto.description.trim()
                    : null
                : current.description;
            const nextLocation = dto.location !== undefined
                ? dto.location?.trim()
                    ? dto.location.trim()
                    : null
                : current.location;
            const nextStartAt = dto.start_at !== undefined
                ? parseOptionalDueAt(dto.start_at)
                : parseOptionalDueAt(current.start_at);
            if (!nextStartAt) {
                throw new common_1.BadRequestException('start_at must be a valid datetime');
            }
            const nextEndAt = dto.end_at !== undefined
                ? parseOptionalDueAt(dto.end_at)
                : parseOptionalDueAt(current.end_at);
            if (nextEndAt && nextEndAt.getTime() < nextStartAt.getTime()) {
                throw new common_1.BadRequestException('end_at must be after start_at');
            }
            const nextStatus = dto.status ?? current.status;
            if (!personal_assistant_dto_1.ALLOWED_EVENT_STATUSES.includes(nextStatus)) {
                throw new common_1.BadRequestException(`Invalid event status; allowed values are ${personal_assistant_dto_1.ALLOWED_EVENT_STATUSES.join(', ')}`);
            }
            const nextPlanId = dto.plan_id !== undefined
                ? dto.plan_id
                    ? assertBigintId(dto.plan_id, 'plan_id')
                    : null
                : current.plan_id;
            if (nextPlanId) {
                const plan = await this.repo.findPlanByIdRaw(nextPlanId, conn, true);
                if (!plan || plan.deleted_at) {
                    throw new common_1.NotFoundException('Associated personal plan was not found');
                }
                if (String(plan.user_id) !== userId) {
                    throw new common_1.ForbiddenException('Personal plan does not belong to the authenticated user');
                }
            }
            const nextTimezone = (0, recurrence_3.normalizeTimezone)(dto.timezone ?? current.timezone);
            const nextRecurrenceRule = dto.recurrence_rule !== undefined
                ? dto.recurrence_rule
                    ? (0, recurrence_3.parseRecurrenceRule)({ ...dto.recurrence_rule, timezone: nextTimezone })
                    : null
                : current.recurrence_rule;
            const scope = dto.edit_scope ?? 'single';
            const occIndex = dto.occurrence_index ?? current.recurrence_index ?? 0;
            if (current.recurrence_rule && current.series_id && !current.recurrence_exception && scope === 'single') {
                const existingException = await this.repo.findSeriesException(conn, current.series_id, occIndex);
                if (existingException) {
                    return this.repo.updateEventFields(conn, String(existingException.id), {
                        title: nextTitle,
                        description: nextDescription,
                        location: nextLocation,
                        start_at: nextStartAt,
                        end_at: nextEndAt,
                        status: nextStatus,
                        plan_id: nextPlanId,
                        timezone: nextTimezone,
                        recurrence_rule: null,
                    });
                }
                return this.repo.insertEvent(conn, {
                    user_id: userId,
                    plan_id: nextPlanId,
                    title: nextTitle,
                    description: nextDescription,
                    location: nextLocation,
                    start_at: nextStartAt,
                    end_at: nextEndAt,
                    timezone: nextTimezone,
                    series_id: current.series_id,
                    recurrence_rule: null,
                    recurrence_index: occIndex,
                    recurrence_exception: true,
                    status: nextStatus,
                });
            }
            if (current.recurrence_rule &&
                current.series_id &&
                !current.recurrence_exception &&
                scope === 'future' &&
                occIndex > 0) {
                const masterStartMs = new Date(current.start_at).getTime();
                const occs = (0, recurrence_3.generateOccurrenceStartMs)(masterStartMs, current.recurrence_rule, masterStartMs + 366 * 86_400_000 * 5, current.timezone);
                const targetOcc = occs.find((o) => o.index === occIndex);
                const cutoffMs = targetOcc ? targetOcc.startMs - 1000 : nextStartAt.getTime() - 1000;
                await this.repo.updateEventFields(conn, id, {
                    title: current.title,
                    description: current.description,
                    location: current.location,
                    start_at: new Date(current.start_at),
                    end_at: current.end_at ? new Date(current.end_at) : null,
                    status: current.status,
                    plan_id: current.plan_id,
                    timezone: current.timezone,
                    recurrence_rule: {
                        ...current.recurrence_rule,
                        count: null,
                        until: new Date(cutoffMs).toISOString(),
                    },
                });
                await this.repo.softDeleteFutureExceptions(conn, userId, current.series_id, occIndex);
                return this.repo.insertEvent(conn, {
                    user_id: userId,
                    plan_id: nextPlanId,
                    title: nextTitle,
                    description: nextDescription,
                    location: nextLocation,
                    start_at: nextStartAt,
                    end_at: nextEndAt,
                    timezone: nextTimezone,
                    series_id: (0, node_crypto_1.randomUUID)(),
                    recurrence_rule: nextRecurrenceRule,
                    recurrence_index: 0,
                    recurrence_exception: false,
                    status: nextStatus,
                });
            }
            return this.repo.updateEventFields(conn, id, {
                title: nextTitle,
                description: nextDescription,
                location: nextLocation,
                start_at: nextStartAt,
                end_at: nextEndAt,
                status: nextStatus,
                plan_id: nextPlanId,
                timezone: nextTimezone,
                recurrence_rule: nextRecurrenceRule,
            });
        });
    }
    async deleteEvent(userId, eventId, scope, original, version) {
        const id = assertBigintId(eventId, 'event id');
        if (scope === 'future')
            throw new common_1.BadRequestException('Choose one occurrence or the whole series');
        return this.repo.deleteEventScope(userId, id, scope, original, version);
    }
    async listReminders(userId, query) {
        const page = Math.max(1, Number(query.page ?? 1));
        const limit = Math.min(100, Math.max(1, Number(query.limit ?? 20)));
        if (query.task_id)
            assertBigintId(query.task_id, 'task_id');
        if (query.event_id)
            assertBigintId(query.event_id, 'event_id');
        const result = await this.repo.listReminders(userId, {
            page,
            limit,
            status: query.status,
            channel: query.channel,
            task_id: query.task_id,
            event_id: query.event_id,
            overdue: query.overdue,
        });
        return {
            ...result,
            page,
            limit,
            total_pages: Math.ceil(result.total / limit),
        };
    }
    async claimWebReminderDeliveries(userId) {
        return { items: await this.repo.claimWebReminderDeliveries(userId) };
    }
    async voiceReminderDelivery(userId, deviceId, attempt) {
        return this.repo.voiceReminderDelivery(userId, deviceId, attempt);
    }
    async completeVoiceReminderDelivery(userId, deviceId, delivery, reminder) {
        return { changed: await this.repo.completeVoiceReminderDelivery(userId, deviceId, delivery, reminder) };
    }
    async readReminderEvents(userId, eventId, from, to, original) {
        return { items: await this.repo.reminderEvents(userId, {
                event_id: eventId, from: parseOptionalDueAt(from) ?? undefined, to: parseOptionalDueAt(to) ?? undefined,
                occurrence_start: original,
            }) };
    }
    async markWebReminderDisplayed(userId, deliveryId) {
        const id = assertBigintId(deliveryId, 'delivery id');
        if (!await this.repo.markWebReminderDisplayed(userId, id)) {
            throw new common_1.ConflictException('Web reminder delivery is no longer queued');
        }
        return { status: 'delivered' };
    }
    deadlineReceiptTargets(userId, deviceId) {
        return this.repo.deadlineReceiptTargets(userId, deviceId);
    }
    acknowledgeDeadlineWarning(userId, deviceId, reminderId, deliveryId) {
        return this.repo.acknowledgeDeadlineWarning(userId, deviceId, assertBigintId(reminderId, 'reminder id'), assertBigintId(deliveryId, 'delivery id'));
    }
    async acknowledgeWebReminderDelivery(userId, deliveryId) {
        if (!await this.repo.acknowledgeWebReminderDelivery(userId, assertBigintId(deliveryId, 'delivery id'))) {
            throw new common_1.ConflictException('Web reminder delivery has not been displayed');
        }
        return { status: 'acknowledged' };
    }
    async getReminder(userId, reminderId) {
        const id = assertBigintId(reminderId, 'reminder id');
        const row = await this.repo.findReminderByIdRaw(id);
        if (!row) {
            throw new common_1.NotFoundException('Personal reminder was not found');
        }
        if (row.user_id !== userId) {
            throw new common_1.ForbiddenException('Personal reminder does not belong to the authenticated user');
        }
        return row;
    }
    async createReminder(userId, dto, voice) {
        let message = (dto.message ?? '').trim().normalize('NFC');
        if (/^\[pa-22:/i.test(message))
            throw new common_1.BadRequestException('Reserved deadline warning namespace');
        if (!message) {
            throw new common_1.BadRequestException('Reminder message must not be empty');
        }
        const channel = dto.channel ?? 'VOICE';
        if (!personal_assistant_dto_1.ALLOWED_REMINDER_CHANNELS.includes(channel)) {
            throw new common_1.BadRequestException(`Invalid reminder channel; allowed values are ${personal_assistant_dto_1.ALLOWED_REMINDER_CHANNELS.join(', ')}`);
        }
        const taskId = dto.task_id ? assertBigintId(dto.task_id, 'task_id') : null;
        const eventId = dto.event_id ? assertBigintId(dto.event_id, 'event_id') : null;
        const deviceId = dto.device_id ? assertBigintId(dto.device_id, 'device_id') : null;
        let timezone = (0, recurrence_3.normalizeTimezone)(dto.timezone);
        if (dto.offset_minutes !== undefined && !eventId) {
            throw new common_1.BadRequestException('event_id is required when offset_minutes is specified');
        }
        let remindAt = dto.remind_at ? parseOptionalDueAt(dto.remind_at) : null;
        if (!remindAt && dto.offset_minutes === undefined) {
            throw new common_1.BadRequestException('remind_at is required and must be a valid datetime');
        }
        return this.repo.withTransaction(async (conn) => {
            await conn.execute("SELECT id FROM users WHERE id=? FOR UPDATE", [userId]);
            if (taskId) {
                const task = await this.repo.findTaskByIdRaw(taskId, conn, true);
                if (!task || task.deleted_at) {
                    throw new common_1.NotFoundException('Associated personal task was not found');
                }
                if (task.user_id !== userId) {
                    throw new common_1.ForbiddenException('Personal task does not belong to the authenticated user');
                }
            }
            if (eventId) {
                const [event] = await this.repo.reminderEvents(userId, { event_id: eventId, occurrence_start: dto.occurrence_start }, conn);
                if (!event) {
                    throw new common_1.NotFoundException('Associated personal event was not found');
                }
                if (event.user_id !== userId) {
                    throw new common_1.ForbiddenException('Personal event does not belong to the authenticated user');
                }
                timezone = (0, recurrence_3.normalizeTimezone)(event.timezone ?? dto.timezone);
                if (event.recurrence_rule && !dto.occurrence_start)
                    throw new common_1.ConflictException('Choose an exact occurrence for this reminder');
                if (voice) {
                    const start = new Date(event.starts_at).getTime();
                    const now = Date.now();
                    if (event.version !== voice.expectedVersion || event.status !== 'scheduled'
                        || !Number.isFinite(start) || start <= now || (event.recurrence_rule && !event.original_start_at)) {
                        throw new common_1.ConflictException('Event changed, started, or requires recurrence support');
                    }
                    const due = start - (dto.offset_minutes ?? 0) * 60_000;
                    if (voice.immediate !== (due <= now)) {
                        throw new common_1.ConflictException('Reminder time changed; confirmation required again');
                    }
                    remindAt = new Date(voice.immediate ? now : due);
                    message = event.title;
                    const [equivalent] = await conn.execute(`SELECT r.id FROM personal_reminders r JOIN reminder_deliveries d ON d.reminder_id=r.id
               LEFT JOIN personal_events e ON e.id=r.event_id AND e.user_id=r.user_id
               WHERE r.user_id=? AND r.event_id=?
               AND (? IS NULL OR JSON_UNQUOTE(JSON_EXTRACT(e.recurrence_exceptions,CONCAT('$.bindings."',CAST(r.id AS CHAR),'".original_start_at')))=?)
               AND r.status IN ('scheduled','pending','delivered','acknowledged')
               AND d.delivery_channel='WEB' AND d.status <> 'cancelled'
               AND (r.remind_at=? OR ?=1) LIMIT 1`, [userId, eventId, dto.occurrence_start ?? null, dto.occurrence_start ?? null, remindAt, voice.immediate ? 1 : 0]);
                    if (equivalent.length)
                        throw new common_1.ConflictException('An equivalent reminder already exists');
                }
                if (!remindAt && dto.offset_minutes !== undefined) {
                    remindAt = new Date(new Date(event.starts_at).getTime() - dto.offset_minutes * 60_000);
                }
            }
            if (!remindAt) {
                throw new common_1.BadRequestException('remind_at is required and must be a valid datetime');
            }
            if (dto.occurrence_start && remindAt.getTime() <= Date.now() && !voice?.immediate)
                throw new common_1.ConflictException('Immediate occurrence reminder requires explicit confirmation');
            if (deviceId) {
                const owned = await this.repo.verifyUserDeviceOwnership(userId, deviceId, conn);
                if (!owned) {
                    throw new common_1.ForbiddenException('Device does not belong to the authenticated user');
                }
            }
            const duplicate = await this.repo.findDuplicateActiveReminder(conn, userId, {
                task_id: taskId, event_id: eventId, remind_at: remindAt, message, channel,
                occurrence_start: dto.occurrence_start,
            });
            if (duplicate) {
                throw new common_1.ConflictException({
                    code: 'REMINDER_DUPLICATE',
                    message: 'An equivalent active reminder already exists',
                });
            }
            return this.repo.insertReminder(conn, {
                user_id: userId,
                task_id: taskId,
                event_id: eventId,
                remind_at: remindAt,
                timezone,
                message,
                channel,
                device_id: deviceId,
                advance_minutes: dto.offset_minutes,
                occurrence_start: dto.occurrence_start,
            });
        });
    }
    async updateReminder(userId, reminderId, dto, voice) {
        const id = assertBigintId(reminderId, 'reminder id');
        if (!voice && !Object.keys(dto).some(k => ['message', 'remind_at', 'timezone', 'channel', 'status', 'task_id', 'event_id', 'offset_minutes'].includes(k)))
            throw new common_1.BadRequestException('No reminder change provided');
        return this.repo.withTransaction(async (conn) => {
            const current = await this.repo.findReminderByIdRaw(id, conn, true, userId);
            if (!current)
                throw new common_1.NotFoundException('Personal reminder was not found');
            if (current.user_id !== userId)
                throw new common_1.ForbiddenException('Reminder owner mismatch');
            if (/^\[pa-22:/i.test(current.message) || /^\[pa-22:/i.test(dto.message ?? ''))
                throw new common_1.BadRequestException('Use deadline warning configuration for PA-22');
            const revision = voice?.expectedRevision ?? dto.expected_revision;
            if (revision && revision !== current.revision)
                throw new common_1.ConflictException('Reminder snapshot changed');
            if (voice && current.deliveries.some(d => d.channel === 'VOICE' && d.device_id !== voice.deviceId))
                throw new common_1.ForbiddenException('Reminder is bound to a different device');
            if ((dto.channel && dto.channel !== current.channel) ||
                (dto.event_id !== undefined && dto.event_id !== current.event_id) ||
                (dto.task_id !== undefined && dto.task_id !== current.task_id))
                throw new common_1.BadRequestException('Changing reminder links or channels requires a separate reminder');
            const status = voice ?
                (voice.action === 'disable' ? 'disabled' : voice.action === 'delete' ? 'cancelled' :
                    voice.action === 'update' && current.status === 'disabled' ? 'disabled' : 'pending') :
                (dto.status ?? current.status);
            if (!personal_assistant_dto_1.ALLOWED_REMINDER_STATUSES.includes(status))
                throw new common_1.BadRequestException('Invalid reminder status');
            if (dto.offset_minutes !== undefined && (!Number.isInteger(dto.offset_minutes) || dto.offset_minutes < 0 || dto.offset_minutes > 10080))
                throw new common_1.BadRequestException('Invalid reminder offset');
            if (['delivered', 'acknowledged'].includes(status) && status !== current.status)
                throw new common_1.BadRequestException('Delivery status requires delivery evidence');
            if (current.status === 'cancelled' && status !== 'cancelled')
                throw new common_1.ConflictException('A deleted reminder cannot be re-enabled');
            const active = status === 'pending';
            const reschedule = voice?.action === 'update' || dto.remind_at !== undefined || dto.offset_minutes !== undefined ||
                (active && (voice?.action === 'enable' || dto.status === 'pending'));
            if (reschedule && (['delivered', 'acknowledged'].includes(current.status) || !current.deliveries.length ||
                current.deliveries.some(d => d.attempt_count > 0 || ['queued', 'delivered', 'acknowledged'].includes(d.status))))
                throw new common_1.ConflictException('Delivery attempted or outcome unknown; it cannot be replayed');
            if (dto.remind_at && !/(?:Z|[+-]\d{2}:\d{2})$/.test(dto.remind_at))
                throw new common_1.BadRequestException('Reminder time requires an explicit timezone');
            let when = parseOptionalDueAt(dto.remind_at ?? current.remind_at);
            if (!when)
                throw new common_1.BadRequestException('Invalid reminder time');
            let advance = dto.offset_minutes ?? current.advance_minutes ?? null;
            let eventVersion;
            let immediate = false;
            if (current.event_id) {
                const [event] = await this.repo.reminderEvents(userId, { event_id: current.event_id, occurrence_start: current.original_start_at }, conn);
                eventVersion = event?.version;
                if (voice?.expectedEventVersion && voice.expectedEventVersion !== eventVersion)
                    throw new common_1.ConflictException('Event snapshot changed');
                if (reschedule) {
                    if (event?.recurrence_rule && !current.original_start_at)
                        throw new common_1.ConflictException('Reminder occurrence binding is required');
                    const start = event && new Date(event.starts_at);
                    if (!start || event.status !== 'scheduled' || start.getTime() <= Date.now())
                        throw new common_1.ConflictException('Event started, cancelled or unavailable');
                    if (dto.offset_minutes !== undefined)
                        when = new Date(start.getTime() - dto.offset_minutes * 60000);
                    else if ((voice?.action === 'enable' || (current.status === 'disabled' && active)) && advance !== null)
                        when = new Date(start.getTime() - advance * 60000);
                    const minutes = (start.getTime() - when.getTime()) / 60000;
                    if (minutes < 0 || !Number.isInteger(minutes))
                        throw new common_1.BadRequestException('Invalid reminder offset');
                    advance = minutes;
                    immediate = active && when.getTime() <= Date.now();
                    if (immediate) {
                        if (!dto.immediate)
                            throw new common_1.ConflictException('Immediate reminder requires confirmation');
                        when = new Date(Math.ceil(Date.now() / 1000) * 1000);
                    }
                }
            }
            else if (reschedule) {
                if (dto.offset_minutes !== undefined)
                    throw new common_1.BadRequestException('Relative reminder requires an event');
                if (when.getTime() <= Date.now())
                    throw new common_1.ConflictException('Reminder time has passed');
            }
            const message = (dto.message ?? current.message).trim().normalize('NFC');
            const timezone = (0, recurrence_3.normalizeTimezone)(dto.timezone ?? current.timezone);
            if (!message || [...message].length > 200)
                throw new common_1.BadRequestException('Invalid reminder title');
            if (active && reschedule && await this.repo.findDuplicateActiveReminder(conn, userId, {
                task_id: current.task_id, event_id: current.event_id, remind_at: when, message, channel: current.channel, exclude_id: id, occurrence_start: current.original_start_at
            }))
                throw new common_1.ConflictException('An equivalent active reminder already exists');
            const reset = active && reschedule && (current.status === 'disabled' ||
                when.getTime() !== Date.parse(current.remind_at));
            if (voice?.preview)
                return { ...current, message, timezone, status, remind_at: when.toISOString(),
                    advance_minutes: advance, event_version: eventVersion, immediate };
            return this.repo.updateReminderFields(conn, id, { user_id: userId, message, timezone,
                status, remind_at: when, advance_minutes: advance, reset_delivery: reset });
        });
    }
    async acknowledgeReminder(userId, reminderId, dto) {
        const id = assertBigintId(reminderId, 'reminder id');
        const deviceId = dto?.device_id ? assertBigintId(dto.device_id, 'device_id') : null;
        return this.repo.withTransaction(async (conn) => {
            const current = await this.repo.findReminderByIdRaw(id, conn, true);
            if (!current) {
                throw new common_1.NotFoundException('Personal reminder was not found');
            }
            if (current.user_id !== userId) {
                throw new common_1.ForbiddenException('Personal reminder does not belong to the authenticated user');
            }
            if (current.status === 'cancelled') {
                throw new common_1.ConflictException('Cannot acknowledge a cancelled reminder');
            }
            if (deviceId) {
                const owned = await this.repo.verifyUserDeviceOwnership(userId, deviceId, conn);
                if (!owned) {
                    throw new common_1.ForbiddenException('Device does not belong to the authenticated user');
                }
            }
            return this.repo.acknowledgeReminder(conn, id, dto?.channel && dto.channel !== 'BOTH' ? dto.channel : current.channel === 'VOICE' ? 'VOICE' : 'WEB', deviceId);
        });
    }
    async deleteReminder(userId, reminderId) {
        const id = assertBigintId(reminderId, 'reminder id');
        await this.updateReminder(userId, id, { status: 'cancelled' });
        return { success: true, id };
    }
    async listMemories(userId, query) {
        const page = Math.max(1, Number(query.page ?? 1));
        const limit = Math.min(100, Math.max(1, Number(query.limit ?? 20)));
        const result = await this.repo.listMemories(userId, {
            page,
            limit,
            search: query.search,
            category: query.category,
        });
        return {
            ...result,
            page,
            limit,
            total_pages: Math.ceil(result.total / limit),
        };
    }
    async getMemory(userId, memoryId) {
        const id = assertBigintId(memoryId, 'memory id');
        const row = await this.repo.findMemoryByIdRaw(id);
        if (!row) {
            throw new common_1.NotFoundException('Personal memory was not found');
        }
        if (row.user_id !== userId) {
            throw new common_1.ForbiddenException('Personal memory does not belong to the authenticated user');
        }
        return row;
    }
    async createMemory(userId, dto) {
        if (dto.consent !== true)
            throw new common_1.BadRequestException('Cần đồng ý trước khi lưu ghi nhớ cá nhân.');
        const memoryKey = (dto.memory_key ?? '').trim();
        const memoryValue = (dto.memory_value ?? '').trim();
        if (!memoryKey || !memoryValue) {
            throw new common_1.BadRequestException('memory_key and memory_value must not be empty');
        }
        const category = dto.category?.trim() ? dto.category.trim() : null;
        const confidence = dto.confidence !== undefined && dto.confidence !== null ? Number(dto.confidence) : null;
        if (confidence !== null && (Number.isNaN(confidence) || confidence < 0 || confidence > 1)) {
            throw new common_1.BadRequestException('confidence must be between 0 and 1');
        }
        const sourceConversationId = dto.source_conversation_id
            ? assertBigintId(dto.source_conversation_id, 'source_conversation_id')
            : null;
        return this.repo.withTransaction(async (conn) => {
            if (sourceConversationId) {
                const owned = await this.repo.verifyUserConversationOwnership(userId, sourceConversationId, conn);
                if (!owned) {
                    throw new common_1.ForbiddenException('Conversation does not belong to the authenticated user');
                }
            }
            return this.repo.upsertMemory(conn, {
                user_id: userId,
                memory_key: memoryKey,
                memory_value: memoryValue,
                category,
                confidence,
                source_conversation_id: sourceConversationId,
            });
        });
    }
    async updateMemory(userId, memoryId, dto) {
        if (dto.consent !== true)
            throw new common_1.BadRequestException('Cần đồng ý trước khi cập nhật ghi nhớ cá nhân.');
        const id = assertBigintId(memoryId, 'memory id');
        if (dto.memory_key === undefined &&
            dto.memory_value === undefined &&
            dto.category === undefined &&
            dto.confidence === undefined) {
            throw new common_1.BadRequestException('At least one memory field must be provided for update');
        }
        return this.repo.withTransaction(async (conn) => {
            const current = await this.repo.findMemoryByIdRaw(id, conn, true);
            if (!current) {
                throw new common_1.NotFoundException('Personal memory was not found');
            }
            if (current.user_id !== userId) {
                throw new common_1.ForbiddenException('Personal memory does not belong to the authenticated user');
            }
            if (dto.expected_revision !== undefined && dto.expected_revision !== current.revision) {
                throw new common_1.ConflictException('Ghi nhớ đã thay đổi ở phiên khác. Tải lại bản mới trước khi lưu.');
            }
            const nextKey = dto.memory_key !== undefined ? dto.memory_key.trim() : current.memory_key;
            const nextValue = dto.memory_value !== undefined ? dto.memory_value.trim() : current.memory_value;
            if (!nextKey || !nextValue) {
                throw new common_1.BadRequestException('memory_key and memory_value must not be empty');
            }
            if (nextKey !== current.memory_key) {
                const duplicate = await this.repo.findMemoryByKey(userId, nextKey, conn, true);
                if (duplicate && duplicate.id !== id) {
                    throw new common_1.ConflictException(`Memory key "${nextKey}" already exists`);
                }
            }
            const nextCategory = dto.category !== undefined
                ? dto.category?.trim()
                    ? dto.category.trim()
                    : null
                : current.category;
            const nextConfidence = dto.confidence !== undefined ? dto.confidence : current.confidence;
            if (nextConfidence !== null &&
                nextConfidence !== undefined &&
                (Number.isNaN(Number(nextConfidence)) || Number(nextConfidence) < 0 || Number(nextConfidence) > 1)) {
                throw new common_1.BadRequestException('confidence must be between 0 and 1');
            }
            return this.repo.updateMemoryFields(conn, id, {
                memory_key: nextKey,
                memory_value: nextValue,
                category: nextCategory,
                confidence: nextConfidence === null || nextConfidence === undefined ? null : Number(nextConfidence),
            });
        });
    }
    async deleteMemory(userId, memoryId) {
        const id = assertBigintId(memoryId, 'memory id');
        return this.repo.withTransaction(async (conn) => {
            const current = await this.repo.findMemoryByIdRaw(id, conn, true);
            if (!current) {
                throw new common_1.NotFoundException('Personal memory was not found');
            }
            if (current.user_id !== userId) {
                throw new common_1.ForbiddenException('Personal memory does not belong to the authenticated user');
            }
            await this.repo.deleteMemoryById(conn, id);
            return { success: true, id };
        });
    }
};
exports.PersonalAssistantService = PersonalAssistantService;
exports.PersonalAssistantService = PersonalAssistantService = PersonalAssistantService_1 = __decorate([
    (0, common_1.Injectable)(),
    __metadata("design:paramtypes", [personal_assistant_repository_1.PersonalAssistantRepository])
], PersonalAssistantService);
//# sourceMappingURL=personal-assistant.service.js.map