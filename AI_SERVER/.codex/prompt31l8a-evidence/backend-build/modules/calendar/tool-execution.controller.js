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
exports.ToolExecutionController = void 0;
const tool_execution_dto_1 = require("./tool-execution.dto");
const common_1 = require("@nestjs/common");
const config_1 = require("@nestjs/config");
const jwt_1 = require("@nestjs/jwt");
const public_decorator_1 = require("../../common/decorators/public.decorator");
const users_service_1 = require("../users/users.service");
const calendar_service_1 = require("./calendar.service");
const calendar_repository_1 = require("./calendar.repository");
const voice_mutation_1 = require("./voice-mutation");
const tool_execution_dto_2 = require("./tool-execution.dto");
const personal_assistant_dto_1 = require("../personal-assistant/dto/personal-assistant.dto");
const personal_assistant_service_1 = require("../personal-assistant/personal-assistant.service");
const tool_execution_dto_3 = require("./tool-execution.dto");
const devices_service_1 = require("../devices/devices.service");
const confirmation_service_1 = require("./confirmation.service");
const tool_execution_dto_4 = require("./tool-execution.dto");
let ToolExecutionController = class ToolExecutionController {
    jwt;
    config;
    users;
    calendar;
    devices;
    repository;
    confirmations;
    personalAssistant;
    constructor(jwt, config, users, calendar, devices, repository, confirmations, personalAssistant) {
        this.jwt = jwt;
        this.config = config;
        this.users = users;
        this.calendar = calendar;
        this.devices = devices;
        this.repository = repository;
        this.confirmations = confirmations;
        this.personalAssistant = personalAssistant;
    }
    async executionReceipt(authorization, serviceToken, query, body) {
        const scope = body.scope === 'deadline.configure' || body.scope === 'task.delete' ? 'task.update' : body.scope === 'plan.update' ? 'planning.commit' : body.scope;
        const { user, payload } = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, scope);
        if (!payload.did)
            throw new common_1.UnauthorizedException('Device-bound receipt required');
        if (body.scope === 'planning.commit' || body.scope.startsWith('event.')) {
            if (!this.repository || !body.arguments)
                return { status: 'UNKNOWN' };
            const result = await this.repository.executionReceipt(user.id, payload.did, query.session_id, body.scope, body.arguments);
            return { ...result, user_id: user.id, device_id: payload.did, session_id: query.session_id, scope: body.scope };
        }
        if (!this.confirmations || !this.personalAssistant || !body.pending_id)
            return { status: 'UNKNOWN' };
        const result = await this.confirmations.executionReceipt(body.pending_id, user.id, payload.did, query.session_id, body.scope, result => body.scope.startsWith('reminder.') ? this.personalAssistant.getReminder(user.id, result.id)
            : body.scope === 'deadline.configure' ? this.personalAssistant.taskWarningConfiguration(user.id, result.id)
                : body.scope === 'plan.update' ? this.personalAssistant.getPlan(user.id, result.id)
                    : body.scope === 'task.delete' ? this.personalAssistant.taskDeletionReceipt(user.id, result.id)
                        : this.personalAssistant.getTask(user.id, result.id));
        return { ...result, user_id: user.id, device_id: payload.did, session_id: query.session_id, scope: body.scope };
    }
    async readReminders(authorization, serviceToken, query) {
        const { user, payload } = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, 'reminder.query');
        if (!payload.did)
            throw new common_1.UnauthorizedException('Device-bound reminder delegation required');
        if (!this.personalAssistant)
            throw new common_1.ServiceUnavailableException('Reminder reads unavailable');
        const filters = new personal_assistant_dto_1.ListRemindersQueryDto();
        filters.event_id = query.event_id;
        filters.limit = 50;
        const result = await this.personalAssistant.listReminders(user.id, filters);
        return result;
    }
    async readReminderEvents(authorization, serviceToken, query) {
        const { user, payload } = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, 'reminder.query');
        if (!payload.did)
            throw new common_1.UnauthorizedException('Device-bound reminder delegation required');
        if (!this.personalAssistant)
            throw new common_1.ServiceUnavailableException('Reminder reads unavailable');
        return this.personalAssistant.readReminderEvents(user.id, query.event_id, query.from, query.to, query.occurrence_start);
    }
    async prepareReminder(authorization, serviceToken, query, body) {
        const { user, payload } = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, 'reminder.create');
        if (!payload.did)
            throw new common_1.UnauthorizedException('Device-bound reminder delegation required');
        if (!this.personalAssistant || !this.confirmations)
            throw new common_1.ServiceUnavailableException('Reminder creation unavailable');
        const { items } = await this.personalAssistant.readReminderEvents(user.id, body.event_id, undefined, undefined, body.occurrence_start);
        if (items[0]?.version !== body.expected_version)
            throw new common_1.ConflictException('Event snapshot changed');
        return this.confirmations.prepare({
            userId: user.id, deviceId: payload.did, sessionId: query.session_id,
            operation: 'reminder.create', payload: {
                event_id: body.event_id, expected_version: body.expected_version,
                offset_minutes: body.offset_minutes, immediate: body.immediate, both: body.both === true,
                occurrence_start: body.occurrence_start,
            },
        });
    }
    async confirmReminder(authorization, serviceToken, query, body) {
        const { user, payload } = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, 'reminder.create');
        if (!payload.did)
            throw new common_1.UnauthorizedException('Device-bound reminder delegation required');
        if (!this.personalAssistant || !this.confirmations)
            throw new common_1.ServiceUnavailableException('Reminder creation unavailable');
        return this.confirmations.executeTask(body.pending_id, user.id, payload.did, query.session_id, 'reminder.create', draft => this.personalAssistant.createReminder(user.id, {
            event_id: draft.event_id, offset_minutes: draft.offset_minutes,
            occurrence_start: draft.occurrence_start,
            channel: draft.both ? 'BOTH' : 'WEB', device_id: draft.both ? payload.did : undefined,
            message: 'Nhắc lịch',
        }, { expectedVersion: draft.expected_version, immediate: draft.immediate }));
    }
    async prepareSeriesReminder(authorization, serviceToken, query, body) {
        const { user, payload } = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, 'reminder.create');
        if (!payload.did || !this.confirmations || !this.personalAssistant)
            throw new common_1.ServiceUnavailableException('Device-bound series reminders unavailable');
        if (Date.parse(body.from) >= Date.parse(body.to))
            throw new common_1.BadRequestException('Invalid reminder scope');
        const { items } = await this.personalAssistant.readReminderEvents(user.id, body.event_id, body.from, body.to);
        const approved = new Set(body.occurrence_starts);
        const slots = items.map(row => ({
            original_start_at: row.original_start_at, starts_at: row.starts_at, ends_at: row.ends_at,
            title: row.title, timezone: row.timezone, recurrence_rule: row.recurrence_rule,
            remind_at: new Date(Date.parse(row.starts_at) - body.offset_minutes * 60000).toISOString(),
        }));
        if (slots.length !== approved.size || slots.some(slot => !slot.recurrence_rule ||
            !approved.delete(slot.original_start_at) || Date.parse(slot.remind_at) <= Date.now()))
            throw new common_1.ConflictException('Series reminder scope changed or contains a past reminder time');
        const pending = this.confirmations.prepare({ userId: user.id, deviceId: payload.did, sessionId: query.session_id,
            operation: 'reminder.create.series', payload: { event_id: body.event_id, offset_minutes: body.offset_minutes, both: body.both, slots } });
        return { ...pending, slots };
    }
    async rejectSeriesReminder(authorization, serviceToken, query, body) {
        const { user, payload } = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, 'reminder.create');
        if (!payload.did || !this.confirmations)
            throw new common_1.ForbiddenException('Device confirmation required');
        this.confirmations.consumeTask(body.pending_id, user.id, payload.did, query.session_id, 'reminder.create.series');
        return { rejected: true };
    }
    async confirmSeriesReminder(authorization, serviceToken, query, body) {
        const { user, payload } = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, 'reminder.create');
        const service = this.personalAssistant, deviceId = payload.did;
        if (!deviceId || !service || !this.confirmations)
            throw new common_1.ServiceUnavailableException('Device-bound series reminders unavailable');
        return this.confirmations.executeTask(body.pending_id, user.id, deviceId, query.session_id, 'reminder.create.series', async (draft) => {
            const results = [];
            for (const slot of draft.slots) {
                const key = slot.original_start_at;
                try {
                    const { items } = await service.readReminderEvents(user.id, draft.event_id, undefined, undefined, key);
                    const row = items[0];
                    if (!row || row.status !== 'scheduled' || row.original_start_at !== key ||
                        ['starts_at', 'ends_at', 'title', 'timezone', 'recurrence_rule'].some(k => row[k] !== slot[k]) ||
                        Date.parse(slot.remind_at) <= Date.now()) {
                        results.push({ original_start_at: key, status: 'FAILED' });
                        continue;
                    }
                    const written = await service.createReminder(user.id, {
                        event_id: draft.event_id, occurrence_start: key, offset_minutes: draft.offset_minutes,
                        channel: draft.both ? 'BOTH' : 'WEB', device_id: draft.both ? deviceId : undefined, message: slot.title,
                    }, { expectedVersion: row.version, immediate: false });
                    const read = await service.getReminder(user.id, written.id);
                    const verified = read.event_id === draft.event_id && read.original_start_at === key &&
                        read.advance_minutes === draft.offset_minutes && Date.parse(read.remind_at) === Date.parse(slot.remind_at) &&
                        read.deliveries.some(d => d.channel === 'WEB') &&
                        (!draft.both || read.deliveries.some(d => d.channel === 'VOICE' && d.device_id === deviceId));
                    results.push({ original_start_at: key, status: verified ? 'SUCCESS' : 'UNKNOWN', ...(verified ? { data: read } : {}) });
                }
                catch (error) {
                    results.push({ original_start_at: key, status: error && typeof error === 'object' && 'transactionRolledBack' in error ? 'FAILED' : 'UNKNOWN' });
                }
            }
            return { results };
        });
    }
    async prepareReminderChange(authorization, serviceToken, query, body) {
        const scope = body.action === 'delete' ? 'reminder.delete' : 'reminder.update';
        const { user, payload } = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, scope);
        if (!payload.did || !this.personalAssistant || !this.confirmations)
            throw new common_1.ServiceUnavailableException('Device-bound reminder changes unavailable');
        const preview = await this.personalAssistant.updateReminder(user.id, body.reminder_id, body, { action: body.action, expectedRevision: body.expected_revision, deviceId: payload.did, preview: true });
        const pending = this.confirmations.prepare({ userId: user.id, deviceId: payload.did,
            sessionId: query.session_id, operation: scope, payload: { ...body, event_version: preview.event_version } });
        return { ...pending, preview };
    }
    async confirmReminderChange(authorization, serviceToken, query, body) {
        const scope = body.action === 'delete' ? 'reminder.delete' : 'reminder.update';
        const { user, payload } = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, scope);
        if (!payload.did || !this.personalAssistant || !this.confirmations)
            throw new common_1.ServiceUnavailableException('Device-bound reminder changes unavailable');
        return this.confirmations.executeTask(body.pending_id, user.id, payload.did, query.session_id, scope, async (draft) => {
            if (draft.action !== body.action)
                throw new common_1.ConflictException('Reminder confirmation action changed');
            return this.personalAssistant.updateReminder(user.id, draft.reminder_id, draft, { action: draft.action, expectedRevision: draft.expected_revision,
                expectedEventVersion: draft.event_version, deviceId: payload.did });
        }, body.action);
    }
    async rejectReminderChange(authorization, serviceToken, query, body) {
        const scope = body.action === 'delete' ? 'reminder.delete' : 'reminder.update';
        const { user, payload } = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, scope);
        if (!payload.did || !this.confirmations)
            throw new common_1.ForbiddenException('Device confirmation required');
        this.confirmations.consumeTask(body.pending_id, user.id, payload.did, query.session_id, scope);
        return { rejected: true };
    }
    async claimVoiceReminder(authorization, serviceToken, query) {
        const { user, payload } = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, 'reminder.delivery');
        if (!payload.did || !this.personalAssistant)
            throw new common_1.UnauthorizedException('Device-bound delivery required');
        const item = await this.personalAssistant.voiceReminderDelivery(user.id, payload.did);
        if (!item)
            return { item: null };
        const grant = await this.jwt.signAsync({
            typ: 'reminder_playback', sub: user.id, did: payload.did, sid: query.session_id,
            delivery: item.delivery_id, reminder: item.reminder_id,
        }, { secret: this.config.getOrThrow('auth.accessTokenSecret'),
            issuer: 'aiva-iot', audience: 'reminder-playback', expiresIn: 120 });
        return { item, grant };
    }
    async readyVoiceReminder(authorization, serviceToken, query, body) {
        const grant = await this.voiceGrant(authorization, serviceToken, query, body);
        return { item: await this.personalAssistant.voiceReminderDelivery(grant.sub, grant.did, grant) };
    }
    async completeVoiceReminder(authorization, serviceToken, query, body) {
        const grant = await this.voiceGrant(authorization, serviceToken, query, body);
        return this.personalAssistant.completeVoiceReminderDelivery(grant.sub, grant.did, grant.delivery, grant.reminder);
    }
    async voiceGrant(authorization, serviceToken, query, body) {
        const { user, payload } = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, 'reminder.delivery');
        if (!payload.did || !this.personalAssistant)
            throw new common_1.UnauthorizedException('Device-bound delivery required');
        try {
            const grant = await this.jwt.verifyAsync(body.grant, { secret: this.config.getOrThrow('auth.accessTokenSecret'),
                issuer: 'aiva-iot', audience: 'reminder-playback' });
            if (grant.typ !== 'reminder_playback' || grant.sub !== user.id || grant.did !== payload.did ||
                grant.sid !== query.session_id || !/^[1-9]\d{0,18}$/.test(grant.delivery) ||
                !/^[1-9]\d{0,18}$/.test(grant.reminder))
                throw new Error();
            return grant;
        }
        catch {
            throw new common_1.UnauthorizedException('Invalid playback grant');
        }
    }
    async deadlineReceipts(authorization, serviceToken, query) {
        const { user, payload } = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, 'reminder.query');
        if (!payload.did || !this.personalAssistant)
            throw new common_1.UnauthorizedException('Device-bound receipt required');
        return this.personalAssistant.deadlineReceiptTargets(user.id, payload.did);
    }
    async acknowledgeDeadline(authorization, serviceToken, query, body) {
        const { user, payload } = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, 'reminder.update');
        if (!payload.did || !this.personalAssistant)
            throw new common_1.UnauthorizedException('Device-bound receipt required');
        return this.personalAssistant.acknowledgeDeadlineWarning(user.id, payload.did, body.reminder_id, body.delivery_id);
    }
    async readDeadlineConfig(authorization, serviceToken, query, body) {
        const { user, payload } = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, 'task.query');
        if (!payload.did || !this.personalAssistant)
            throw new common_1.UnauthorizedException('Device-bound task access required');
        return this.personalAssistant.taskWarningConfiguration(user.id, body.task_id);
    }
    async prepareDeadlineConfig(authorization, serviceToken, query, body) {
        const { user, payload } = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, 'task.update');
        if (!payload.did || !this.personalAssistant || !this.confirmations)
            throw new common_1.UnauthorizedException('Device-bound configuration required');
        if (body.enabled === undefined && body.minutes === undefined)
            throw new common_1.BadRequestException('Configuration change required');
        const current = await this.personalAssistant.taskWarningConfiguration(user.id, body.task_id);
        if (current.revision !== body.expected_revision)
            throw new common_1.ConflictException('Deadline snapshot changed');
        return this.confirmations.prepare({ userId: user.id, deviceId: payload.did, sessionId: query.session_id,
            operation: 'deadline.configure', payload: { ...body } });
    }
    async rejectDeadlineConfig(authorization, serviceToken, query, body) {
        const { user, payload } = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, 'task.update');
        if (!payload.did || !this.confirmations)
            throw new common_1.UnauthorizedException('Device-bound configuration required');
        this.confirmations.consumeTask(body.pending_id, user.id, payload.did, query.session_id, 'deadline.configure');
        return { rejected: true };
    }
    async confirmDeadlineConfig(authorization, serviceToken, query, body) {
        const { user, payload } = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, 'task.update');
        if (!payload.did || !this.personalAssistant || !this.confirmations)
            throw new common_1.UnauthorizedException('Device-bound configuration required');
        return this.confirmations.executeTask(body.pending_id, user.id, payload.did, query.session_id, 'deadline.configure', draft => this.personalAssistant.taskWarningConfiguration(user.id, draft.task_id, draft));
    }
    async prepareTaskCreate(authorization, serviceToken, query, body) {
        const { user, payload } = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, 'task.create');
        if (!payload.did)
            throw new common_1.UnauthorizedException('Device-bound task delegation required');
        if (!this.personalAssistant || !this.confirmations)
            throw new common_1.ServiceUnavailableException('Task creation unavailable');
        if (!body.title.trim())
            throw new common_1.BadRequestException('Task title is required');
        if (!body.due_at || !Number.isFinite(Date.parse(body.due_at))) {
            throw new common_1.BadRequestException('Task deadline is required');
        }
        if (body.parent_task_id)
            await this.personalAssistant.getTask(user.id, body.parent_task_id);
        return this.confirmations.prepare({
            userId: user.id, deviceId: payload.did, sessionId: query.session_id, operation: 'task.create',
            payload: { title: body.title.trim(), due_at: body.due_at,
                description: body.description, parent_task_id: body.parent_task_id, priority: body.priority },
        });
    }
    async confirmTaskCreate(authorization, serviceToken, query, body) {
        const { user, payload } = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, 'task.create');
        if (!payload.did)
            throw new common_1.UnauthorizedException('Device-bound task delegation required');
        if (!this.personalAssistant || !this.confirmations)
            throw new common_1.ServiceUnavailableException('Task creation unavailable');
        return this.confirmations.executeTask(body.pending_id, user.id, payload.did, query.session_id, 'task.create', draft => this.personalAssistant.createTask(user.id, draft));
    }
    async readTasks(authorization, serviceToken, query) {
        const { user, payload } = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, 'task.query');
        if (!payload.did)
            throw new common_1.UnauthorizedException('Device-bound task delegation required');
        if (!this.personalAssistant)
            throw new common_1.ServiceUnavailableException('Task reads unavailable');
        if (!query.task_id) {
            const page = new personal_assistant_dto_1.ListTasksQueryDto();
            page.limit = 10;
            page.priority = query.priority;
            return this.personalAssistant.listTasks(user.id, page);
        }
        try {
            const task = await this.personalAssistant.getTask(user.id, query.task_id);
            return { items: [{ ...task, version: this.personalAssistant.taskVersion(task) }], total: 1 };
        }
        catch (error) {
            if (error instanceof common_1.ForbiddenException)
                throw new common_1.NotFoundException('Task was not found');
            throw error;
        }
    }
    async prepareTaskUpdate(authorization, serviceToken, query, body) {
        const { user, payload } = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, 'task.update');
        if (!payload.did)
            throw new common_1.UnauthorizedException('Device-bound task delegation required');
        if (!this.personalAssistant || !this.confirmations)
            throw new common_1.ServiceUnavailableException('Task updates unavailable');
        const current = await this.personalAssistant.getTask(user.id, body.task_id);
        if (this.personalAssistant.taskVersion(current) !== body.expected_version) {
            throw new common_1.ConflictException('Task was modified before preparation');
        }
        if (body.action === 'delete') {
            if (body.title !== undefined || body.description !== undefined || body.due_at !== undefined ||
                body.priority !== undefined || body.transition !== undefined) {
                throw new common_1.BadRequestException('Delete action cannot be mixed with other task changes');
            }
            return this.confirmations.prepare({ userId: user.id, deviceId: payload.did, sessionId: query.session_id,
                operation: 'task.delete', payload: { task_id: current.id, expected_version: body.expected_version, action: 'delete' } });
        }
        const changes = {
            ...(typeof body.title === 'string' ? { title: body.title.trim() } : {}),
            ...(typeof body.description === 'string' ? { description: body.description.trim() } : {}),
            ...(typeof body.due_at === 'string' ? { due_at: body.due_at } : {}),
        };
        if ((body.transition || body.priority) && (Object.keys(changes).length || (body.transition && body.priority))) {
            throw new common_1.BadRequestException('Task transition or priority requires separate confirmation');
        }
        if ((!Object.keys(changes).length && !body.priority && !body.transition) || changes.title === '')
            throw new common_1.BadRequestException('Valid task changes required');
        return this.confirmations.prepare({ userId: user.id, deviceId: payload.did, sessionId: query.session_id,
            operation: 'task.update', payload: { task_id: current.id, expected_version: body.expected_version, changes: { ...changes,
                    ...(body.priority ? { priority: body.priority } : {}),
                    ...(body.transition ? { transition: body.transition } : {}),
                } } });
    }
    async confirmTaskUpdate(authorization, serviceToken, query, body) {
        const { user, payload } = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, 'task.update');
        if (!payload.did)
            throw new common_1.UnauthorizedException('Device-bound task delegation required');
        if (!this.personalAssistant || !this.confirmations)
            throw new common_1.ServiceUnavailableException('Task updates unavailable');
        if (body.action === 'delete') {
            return this.confirmations.executeTask(body.pending_id, user.id, payload.did, query.session_id, 'task.delete', async (draft) => ({ ...(await this.personalAssistant.deleteTask(user.id, draft.task_id, draft.expected_version)), deleted: true }), 'delete');
        }
        return this.confirmations.executeTask(body.pending_id, user.id, payload.did, query.session_id, 'task.update', draft => {
            const service = this.personalAssistant;
            const { task_id: id, expected_version: version, changes } = draft;
            if (changes.priority)
                return service.updateTaskPriority(user.id, id, { priority: changes.priority }, version);
            switch (changes.transition) {
                case 'complete': return service.completeTask(user.id, id, undefined, version);
                case 'reopen': return service.reopenTask(user.id, id, undefined, version);
                case 'cancel': return service.cancelTask(user.id, id, undefined, version);
                default: return service.updateTask(user.id, id, changes, version);
            }
        });
    }
    async resolveTask(authorization, serviceToken, query, body) {
        const { user, payload } = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, 'task.query');
        if (!payload.did)
            throw new common_1.UnauthorizedException('Device-bound task delegation required');
        if (!this.personalAssistant)
            throw new common_1.ServiceUnavailableException('Task reads unavailable');
        try {
            const match = await this.personalAssistant.resolveTaskReference(user.id, body.reference, true);
            const task = await this.personalAssistant.getTask(user.id, match.id);
            return { items: [task], total: 1 };
        }
        catch (error) {
            if (error instanceof common_1.ConflictException) {
                const detail = error.getResponse();
                if (typeof detail === 'object' && 'error' in detail && detail.error === 'AMBIGUOUS_TASK_REFERENCE'
                    && 'candidates' in detail && Array.isArray(detail.candidates)) {
                    return { error: detail.error, candidates: detail.candidates };
                }
            }
            throw error;
        }
    }
    async eventPrepare(authorization, serviceToken, query, body) {
        const owner = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, query.scope);
        if (!this.confirmations || !query.device_id || !body.operation)
            throw new common_1.BadRequestException('Confirmation prepare data required');
        if (body.operation !== query.scope.slice('event.'.length) || !['event.create', 'event.update', 'event.delete'].includes(query.scope))
            throw new common_1.BadRequestException('Calendar confirmation scope mismatch');
        if (body.operation === 'create' && (!body.payload
            || typeof body.payload.allow_conflict !== 'boolean'
            || !/^[a-f0-9]{64}$/.test(body.payload.conflict_version ?? '')))
            throw new common_1.BadRequestException('Calendar conflict consent and snapshot are required');
        let preview;
        if (body.operation === 'delete') {
            if (!this.repository || !body.payload?.event_id)
                throw new common_1.BadRequestException('Calendar delete target required');
            preview = await this.repository.deleteScoped(owner.payload.sub, body.payload.event_id, body.payload.edit_scope, body.payload.occurrence_start, body.payload.expected_version, true);
        }
        return { ...this.confirmations.prepare({ userId: owner.payload.sub, deviceId: query.device_id, sessionId: query.session_id, operation: body.operation, payload: body.payload }),
            ...(preview ? { delete_preview: preview } : {}) };
    }
    async eventConfirm(authorization, serviceToken, query, body) {
        const owner = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, query.scope);
        if (!this.confirmations || !query.device_id || !body.pending_id || !body.payload)
            throw new common_1.BadRequestException('Confirmation data required');
        return this.confirmations.confirm(body.pending_id, owner.payload.sub, query.device_id, query.session_id, body.payload, query.scope);
    }
    async schedule(authorization, serviceToken, query) {
        const expected = this.config.get('toolExecution.serviceToken') ?? '';
        if (!expected || !serviceToken || serviceToken !== expected) {
            throw new common_1.UnauthorizedException('Tool service authentication required');
        }
        const [scheme, token] = (authorization ?? '').split(' ');
        if (scheme?.toLowerCase() !== 'bearer' || !token)
            throw new common_1.UnauthorizedException('Delegation required');
        try {
            const payload = await this.jwt.verifyAsync(token, {
                secret: this.config.getOrThrow('auth.accessTokenSecret'),
                issuer: 'aiva-iot', audience: 'aiva-backend-tool-execution',
            });
            if (payload.typ !== 'tool_delegation' || payload.scope !== 'schedule.query' || !payload.sub || !payload.sid)
                throw new Error();
            if (payload.sid !== query.session_id)
                throw new Error();
            if (payload.did !== undefined) {
                if (!query.device_id || query.device_id !== payload.did)
                    throw new Error();
                await this.devices.getOwned(payload.sub, payload.did);
            }
            const user = await this.users.getUserById(payload.sub);
            const role = await this.users.getUserRole(payload.sub);
            if (user.status !== 'active' || !user.email_verified_at)
                throw new Error();
            return this.calendar.listEvents({ id: user.id, email: user.email, display_name: user.display_name, role }, query.from, query.to);
        }
        catch {
            throw new common_1.UnauthorizedException('Invalid or expired delegation');
        }
    }
    async eventQuery(authorization, serviceToken, query) {
        const { user } = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, 'event.query');
        if (query.event_id) {
            if (!this.repository)
                throw new common_1.ServiceUnavailableException('Calendar repository unavailable');
            const target = await this.repository.voiceEventState(user.id, query.event_id);
            return { items: target && target.deleted_at == null ? [target] : [], target };
        }
        return this.calendar.listEvents(user, query.from, query.to, true);
    }
    async assistantSummary(authorization, serviceToken, query) {
        const { user } = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, 'schedule.query');
        if (!this.repository)
            throw new common_1.ServiceUnavailableException('Calendar repository unavailable');
        const from = query.from ? new Date(query.from) : undefined;
        const to = query.to ? new Date(query.to) : undefined;
        const events = query.include_events === false ? [] : (await this.calendar.listEvents(user, query.from, query.to)).items;
        const tasks = query.include_tasks === false ? [] : await this.repository.listAssistantTasks(user.id, query.mode ?? 'date', from, to);
        const missed_plans = query.mode === 'incomplete' && query.include_tasks !== false && this.personalAssistant
            ? await this.personalAssistant.missedPlanSessions(user.id) : undefined;
        return { events, tasks, ...(missed_plans !== undefined ? { missed_plans } : {}) };
    }
    async assistantReport(authorization, serviceToken, query) {
        const { user } = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, 'schedule.query');
        if (!this.repository || !query.from || !query.to)
            throw new common_1.BadRequestException('Report range required');
        const from = new Date(query.from);
        const to = new Date(query.to);
        if (Number.isNaN(from.getTime()) || Number.isNaN(to.getTime()) || from >= to) {
            throw new common_1.BadRequestException('Invalid report range');
        }
        return this.repository.getAssistantTaskReport(user.id, from, to);
    }
    async planningContext(authorization, serviceToken, query) {
        const { user } = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, 'schedule.query');
        const from = query.from ? Date.parse(query.from) : NaN;
        const to = query.to ? Date.parse(query.to) : NaN;
        if (!Number.isFinite(from) || !Number.isFinite(to) || from >= to) {
            throw new common_1.BadRequestException('A valid planning range is required');
        }
        if (!this.repository)
            throw new common_1.ServiceUnavailableException('Calendar repository unavailable');
        return this.repository.listPlanningContext(user.id, new Date(from), new Date(to));
    }
    async prepareSavedPlan(authorization, serviceToken, query, body) {
        const { user, payload } = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, 'planning.commit');
        if (!payload.did || !this.personalAssistant || !this.confirmations)
            throw new common_1.UnauthorizedException('Device-bound plan update required');
        const matches = await this.personalAssistant.resolveSavedPlan(user.id, body.reference);
        const selected = body.plan_id ? matches.find(match => match.id === body.plan_id) : matches.length === 1 ? matches[0] : undefined;
        if (!selected)
            return { matches };
        const id = String(selected.id);
        if (body.cancel_scope) {
            if (body.snapshot_only || body.slots || body.title || body.description || body.start_date ||
                body.end_date || body.starts_at || body.ends_at)
                throw new common_1.BadRequestException('Cancellation requires a separate request');
            const preview = await this.personalAssistant.cancelSavedPlan(user.id, id, body.cancel_scope, body.session_number);
            if (!('version' in preview))
                return { unchanged: preview };
            return { ...this.confirmations.prepare({ userId: user.id, deviceId: payload.did, sessionId: query.session_id,
                    operation: 'plan.update', payload: { id, cancelScope: body.cancel_scope, sessionNumber: body.session_number,
                        version: preview.version } }), preview };
        }
        if (body.snapshot_only)
            return this.personalAssistant.reschedulingSnapshot(user.id, id);
        if (body.slots && !body.source_version)
            throw new common_1.ConflictException('Source version required for rescheduling');
        const changes = { title: body.title, description: body.description, start_date: body.start_date, end_date: body.end_date,
            slots: body.slots, source_version: body.source_version };
        if (body.session_number !== undefined || body.starts_at || body.ends_at) {
            if (!body.session_number || !body.starts_at || !body.ends_at)
                throw new common_1.BadRequestException('Session and both timestamps are required');
            const plan = await this.personalAssistant.getPlan(user.id, id);
            const sessions = plan.sessions.filter(slot => slot.session_number === body.session_number);
            if (sessions.length !== 1)
                throw new common_1.ConflictException('Plan session is ambiguous or unavailable');
            changes.slots = [{ task_id: sessions[0].task_id, starts_at: body.starts_at, ends_at: body.ends_at }];
        }
        const preview = await this.personalAssistant.updatePlan(user.id, id, changes, true);
        if (!('version' in preview))
            throw new common_1.ConflictException('Plan preview unavailable');
        return { ...this.confirmations.prepare({ userId: user.id, deviceId: payload.did, sessionId: query.session_id,
                operation: 'plan.update', payload: { id, changes, version: preview.version } }), preview };
    }
    async confirmSavedPlan(authorization, serviceToken, query, body) {
        const { user, payload } = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, 'planning.commit');
        if (!payload.did || !this.personalAssistant || !this.confirmations)
            throw new common_1.UnauthorizedException('Device-bound plan update required');
        if (body.rejected) {
            this.confirmations.consumeTask(body.pending_id, user.id, payload.did, query.session_id, 'plan.update');
            return { rejected: true };
        }
        return this.confirmations.executeTask(body.pending_id, user.id, payload.did, query.session_id, 'plan.update', draft => draft.cancelScope ? this.personalAssistant.cancelSavedPlan(user.id, draft.id, draft.cancelScope, draft.sessionNumber, draft.version)
            : this.personalAssistant.updatePlan(user.id, draft.id, { ...draft.changes, confirmed: true,
                expected_version: draft.version, allow_conflict: body.allow_conflict }));
    }
    async preparePlanningConflict(authorization, serviceToken, query, body) {
        const { user, payload } = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, 'planning.commit');
        if (!payload.did || !this.repository || !this.confirmations)
            throw new common_1.ForbiddenException('Device-bound planning confirmation required');
        const snapshot = await this.repository.commitPlanningDraft(user.id, body, { preview: true });
        if (!('conflicting_sessions' in snapshot))
            throw new common_1.ConflictException('Planning preview unavailable');
        if (!snapshot.conflicting_sessions)
            return snapshot;
        return { ...snapshot, ...this.confirmations.prepare({ userId: user.id, deviceId: payload.did,
                sessionId: query.session_id, operation: 'plan.create.conflict', payload: snapshot }) };
    }
    async planningCommit(authorization, serviceToken, query, body) {
        const { user, payload } = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, 'planning.commit');
        if (!payload.did || payload.did !== query.device_id) {
            throw new common_1.ForbiddenException('A device-bound planning delegation is required');
        }
        if (!this.repository)
            throw new common_1.ServiceUnavailableException('Calendar repository unavailable');
        return this.repository.commitPlanningDraft(user.id, body, {
            binding: { deviceId: payload.did, sessionId: query.session_id },
            authorizeConflict: (pendingId, snapshot) => {
                const pending = this.confirmations?.consumeTask(pendingId, user.id, payload.did, query.session_id, 'plan.create.conflict');
                if (!pending || pending.fingerprint !== snapshot.fingerprint || pending.conflict_version !== snapshot.conflict_version)
                    throw new common_1.ConflictException('Planning conflict confirmation changed');
            },
        });
    }
    async assistantPlanProgress(authorization, serviceToken, query) {
        const { user } = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, 'schedule.query');
        if (!this.repository)
            throw new common_1.ServiceUnavailableException('Calendar repository unavailable');
        return { plans: await this.repository.listAssistantPlanProgress(user.id) };
    }
    async eventConflict(authorization, serviceToken, query, body) {
        const { user } = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, 'event.check_conflict');
        const checked = await this.calendar.checkConflict(user, body);
        if (typeof body.event_id === 'string')
            return checked;
        if (!('starts_at' in checked) || !('ends_at' in checked))
            throw new common_1.BadRequestException('Calendar conflict range is required');
        if (!this.repository)
            throw new common_1.ServiceUnavailableException('Calendar repository unavailable');
        if (body.recurrence_rule !== undefined && (typeof body.recurrence_rule !== 'string' ||
            !body.recurrence_rule.trim() || body.recurrence_rule.length > 500))
            throw new common_1.BadRequestException('Invalid recurrence rule');
        return { ...checked, ...await this.repository.voiceCreateConflict(user.id, new Date(checked.starts_at), new Date(checked.ends_at), body.recurrence_rule, typeof body.timezone === 'string' ? body.timezone : undefined) };
    }
    async eventCreate(authorization, serviceToken, query, body) {
        const owner = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, 'event.create');
        if (body.confirmed !== true)
            throw new common_1.BadRequestException('Calendar confirmation required');
        if (!body.confirmation_proof)
            throw new common_1.BadRequestException('Calendar confirmation proof required');
        if (typeof body.allow_conflict !== 'boolean' || !/^[a-f0-9]{64}$/.test(body.conflict_version ?? ''))
            throw new common_1.BadRequestException('Calendar conflict consent and snapshot are required');
        await this.assertCalendarWriteAllowed('create', owner.payload.sub, query.device_id, body);
        const secret = this.config.get('toolExecution.voiceMutationSecret');
        if (!secret || !query.device_id)
            throw new common_1.ForbiddenException('Calendar voice write proof is not configured');
        const operation = (0, voice_mutation_1.voiceMutationInput)(owner.payload.sub, query.device_id, query.session_id, 'event.create', body);
        (0, voice_mutation_1.verifyConfirmationProof)(body.confirmation_proof, operation, secret);
        if (!this.repository)
            throw new common_1.ServiceUnavailableException('Calendar repository unavailable');
        return this.repository.executeVoiceMutation(operation);
    }
    async eventUpdate(authorization, serviceToken, query, body) {
        const owner = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, 'event.update');
        if (body.confirmed !== true)
            throw new common_1.BadRequestException('Calendar confirmation required');
        const secret = this.config.get('toolExecution.voiceMutationSecret');
        if (!query.event_id)
            throw new common_1.BadRequestException('Event ID required');
        await this.assertCalendarWriteAllowed('update', owner.payload.sub, query.device_id, body, query.event_id);
        if (!secret || !query.device_id)
            throw new common_1.ForbiddenException('Calendar writes are disabled');
        const operation = (0, voice_mutation_1.voiceMutationInput)(owner.payload.sub, query.device_id, query.session_id, 'event.update', { ...body, event_id: query.event_id });
        (0, voice_mutation_1.verifyConfirmationProof)(body.confirmation_proof, operation, secret);
        if (!this.repository)
            throw new common_1.ServiceUnavailableException('Calendar repository unavailable');
        return this.repository.executeVoiceMutation(operation);
    }
    async eventDelete(authorization, serviceToken, query, body) {
        const owner = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, 'event.delete');
        if (body.confirmed !== true)
            throw new common_1.BadRequestException('Calendar confirmation required');
        const secret = this.config.get('toolExecution.voiceMutationSecret');
        await this.assertCalendarWriteAllowed('delete', owner.payload.sub, query.device_id, body, body.event_id);
        if (!secret || !query.device_id)
            throw new common_1.ForbiddenException('Calendar writes are disabled');
        const operation = (0, voice_mutation_1.voiceMutationInput)(owner.payload.sub, query.device_id, query.session_id, 'event.delete', body);
        (0, voice_mutation_1.verifyConfirmationProof)(body.confirmation_proof, operation, secret);
        if (!this.repository)
            throw new common_1.ServiceUnavailableException('Calendar repository unavailable');
        return this.repository.executeVoiceMutation(operation);
    }
    async authorize(authorization, serviceToken, sessionId, deviceId, scope) {
        const expected = this.config.get('toolExecution.serviceToken') ?? '';
        if (!expected || serviceToken !== expected)
            throw new common_1.UnauthorizedException('Tool service authentication required');
        const [scheme, token] = (authorization ?? '').split(' ');
        if (scheme?.toLowerCase() !== 'bearer' || !token)
            throw new common_1.UnauthorizedException('Delegation required');
        try {
            const payload = await this.jwt.verifyAsync(token, { secret: this.config.getOrThrow('auth.accessTokenSecret'), issuer: 'aiva-iot', audience: 'aiva-backend-tool-execution' });
            if (payload.typ !== 'tool_delegation' || payload.scope !== scope || payload.sid !== sessionId || !payload.sub)
                throw new Error();
            if (payload.did !== undefined && (!deviceId || payload.did !== deviceId))
                throw new Error();
            if (payload.did !== undefined)
                await this.devices.getOwned(payload.sub, payload.did);
            const user = await this.users.getUserById(payload.sub);
            const role = await this.users.getUserRole(payload.sub);
            if (user.status !== 'active' || !user.email_verified_at)
                throw new Error();
            return { user: { id: user.id, email: user.email, display_name: user.display_name, role }, payload };
        }
        catch {
            throw new common_1.UnauthorizedException('Invalid or expired delegation');
        }
    }
    async assertCalendarWriteAllowed(operation, userId, deviceId, body, eventId) {
        if (this.config.get('toolExecution.calendarWritesEnabled') === true)
            return;
        const test = this.config.get('toolExecution.productionCalendarTest');
        const expiresAt = Date.parse(test?.expiresAt ?? '');
        if (!test?.enabled || this.config.get('database.name') !== 'aiva_iot'
            || !Number.isFinite(expiresAt) || Date.now() >= expiresAt
            || userId !== test.userId || !deviceId || deviceId !== test.deviceId) {
            throw new common_1.ForbiddenException('Calendar writes are disabled');
        }
        if (operation === 'update')
            throw new common_1.ForbiddenException('Calendar test updates are disabled');
        if (operation === 'create') {
            if (body.title !== test.title || Date.parse(body.starts_at ?? '') !== Date.parse(test.startsAt)
                || Date.parse(body.ends_at ?? '') !== Date.parse(test.endsAt)
                || body.timezone !== test.timezone) {
                throw new common_1.ForbiddenException('Calendar test payload is outside the approved scope');
            }
            return;
        }
        if (!eventId || !this.repository)
            throw new common_1.ForbiddenException('Calendar test cleanup target is unavailable');
        const existing = await this.repository.findEvent(userId, eventId);
        if (!existing || existing.title !== test.title || existing.timezone !== test.timezone
            || existing.starts_at.getTime() !== Date.parse(test.startsAt)
            || existing.ends_at?.getTime() !== Date.parse(test.endsAt)) {
            throw new common_1.ForbiddenException('Calendar test cleanup target is outside the approved scope');
        }
    }
};
exports.ToolExecutionController = ToolExecutionController;
__decorate([
    (0, public_decorator_1.Public)(),
    (0, common_1.Post)('execution-receipt'),
    (0, common_1.HttpCode)(200),
    __param(0, (0, common_1.Headers)('authorization')),
    __param(1, (0, common_1.Headers)('x-ai-tool-service')),
    __param(2, (0, common_1.Query)()),
    __param(3, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, Object, tool_execution_dto_2.ToolTaskReadQueryDto,
        tool_execution_dto_4.ToolExecutionReceiptDto]),
    __metadata("design:returntype", Promise)
], ToolExecutionController.prototype, "executionReceipt", null);
__decorate([
    (0, public_decorator_1.Public)(),
    (0, common_1.Get)('reminders'),
    __param(0, (0, common_1.Headers)('authorization')),
    __param(1, (0, common_1.Headers)('x-ai-tool-service')),
    __param(2, (0, common_1.Query)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, Object, tool_execution_dto_3.ToolReminderQueryDto]),
    __metadata("design:returntype", Promise)
], ToolExecutionController.prototype, "readReminders", null);
__decorate([
    (0, public_decorator_1.Public)(),
    (0, common_1.Get)('reminders/events'),
    __param(0, (0, common_1.Headers)('authorization')),
    __param(1, (0, common_1.Headers)('x-ai-tool-service')),
    __param(2, (0, common_1.Query)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, Object, tool_execution_dto_3.ToolReminderEventQueryDto]),
    __metadata("design:returntype", Promise)
], ToolExecutionController.prototype, "readReminderEvents", null);
__decorate([
    (0, public_decorator_1.Public)(),
    (0, common_1.Post)('reminders/create-prepare'),
    (0, common_1.HttpCode)(200),
    __param(0, (0, common_1.Headers)('authorization')),
    __param(1, (0, common_1.Headers)('x-ai-tool-service')),
    __param(2, (0, common_1.Query)()),
    __param(3, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, Object, tool_execution_dto_2.ToolTaskReadQueryDto,
        tool_execution_dto_3.ToolReminderPrepareDto]),
    __metadata("design:returntype", Promise)
], ToolExecutionController.prototype, "prepareReminder", null);
__decorate([
    (0, public_decorator_1.Public)(),
    (0, common_1.Post)('reminders/create-confirm'),
    (0, common_1.HttpCode)(200),
    __param(0, (0, common_1.Headers)('authorization')),
    __param(1, (0, common_1.Headers)('x-ai-tool-service')),
    __param(2, (0, common_1.Query)()),
    __param(3, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, Object, tool_execution_dto_2.ToolTaskReadQueryDto,
        tool_execution_dto_2.ToolTaskCommitDto]),
    __metadata("design:returntype", Promise)
], ToolExecutionController.prototype, "confirmReminder", null);
__decorate([
    (0, public_decorator_1.Public)(),
    (0, common_1.Post)('reminders/series-prepare'),
    (0, common_1.HttpCode)(200),
    __param(0, (0, common_1.Headers)('authorization')),
    __param(1, (0, common_1.Headers)('x-ai-tool-service')),
    __param(2, (0, common_1.Query)()),
    __param(3, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, Object, tool_execution_dto_2.ToolTaskReadQueryDto,
        tool_execution_dto_3.ToolSeriesReminderPrepareDto]),
    __metadata("design:returntype", Promise)
], ToolExecutionController.prototype, "prepareSeriesReminder", null);
__decorate([
    (0, public_decorator_1.Public)(),
    (0, common_1.Post)('reminders/series-reject'),
    (0, common_1.HttpCode)(200),
    __param(0, (0, common_1.Headers)('authorization')),
    __param(1, (0, common_1.Headers)('x-ai-tool-service')),
    __param(2, (0, common_1.Query)()),
    __param(3, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, Object, tool_execution_dto_2.ToolTaskReadQueryDto,
        tool_execution_dto_2.ToolTaskCommitDto]),
    __metadata("design:returntype", Promise)
], ToolExecutionController.prototype, "rejectSeriesReminder", null);
__decorate([
    (0, public_decorator_1.Public)(),
    (0, common_1.Post)('reminders/series-confirm'),
    (0, common_1.HttpCode)(200),
    __param(0, (0, common_1.Headers)('authorization')),
    __param(1, (0, common_1.Headers)('x-ai-tool-service')),
    __param(2, (0, common_1.Query)()),
    __param(3, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, Object, tool_execution_dto_2.ToolTaskReadQueryDto,
        tool_execution_dto_2.ToolTaskCommitDto]),
    __metadata("design:returntype", Promise)
], ToolExecutionController.prototype, "confirmSeriesReminder", null);
__decorate([
    (0, public_decorator_1.Public)(),
    (0, common_1.Post)('reminders/change-prepare'),
    (0, common_1.HttpCode)(200),
    __param(0, (0, common_1.Headers)('authorization')),
    __param(1, (0, common_1.Headers)('x-ai-tool-service')),
    __param(2, (0, common_1.Query)()),
    __param(3, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, Object, tool_execution_dto_2.ToolTaskReadQueryDto,
        tool_execution_dto_3.ToolReminderChangeDto]),
    __metadata("design:returntype", Promise)
], ToolExecutionController.prototype, "prepareReminderChange", null);
__decorate([
    (0, public_decorator_1.Public)(),
    (0, common_1.Post)('reminders/change-confirm'),
    (0, common_1.HttpCode)(200),
    __param(0, (0, common_1.Headers)('authorization')),
    __param(1, (0, common_1.Headers)('x-ai-tool-service')),
    __param(2, (0, common_1.Query)()),
    __param(3, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, Object, tool_execution_dto_2.ToolTaskReadQueryDto,
        tool_execution_dto_3.ToolReminderChangeCommitDto]),
    __metadata("design:returntype", Promise)
], ToolExecutionController.prototype, "confirmReminderChange", null);
__decorate([
    (0, public_decorator_1.Public)(),
    (0, common_1.Post)('reminders/change-reject'),
    (0, common_1.HttpCode)(200),
    __param(0, (0, common_1.Headers)('authorization')),
    __param(1, (0, common_1.Headers)('x-ai-tool-service')),
    __param(2, (0, common_1.Query)()),
    __param(3, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, Object, tool_execution_dto_2.ToolTaskReadQueryDto,
        tool_execution_dto_3.ToolReminderChangeCommitDto]),
    __metadata("design:returntype", Promise)
], ToolExecutionController.prototype, "rejectReminderChange", null);
__decorate([
    (0, public_decorator_1.Public)(),
    (0, common_1.Post)('reminders/voice-claim'),
    (0, common_1.HttpCode)(200),
    __param(0, (0, common_1.Headers)('authorization')),
    __param(1, (0, common_1.Headers)('x-ai-tool-service')),
    __param(2, (0, common_1.Query)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, Object, tool_execution_dto_2.ToolTaskReadQueryDto]),
    __metadata("design:returntype", Promise)
], ToolExecutionController.prototype, "claimVoiceReminder", null);
__decorate([
    (0, public_decorator_1.Public)(),
    (0, common_1.Post)('reminders/voice-ready'),
    (0, common_1.HttpCode)(200),
    __param(0, (0, common_1.Headers)('authorization')),
    __param(1, (0, common_1.Headers)('x-ai-tool-service')),
    __param(2, (0, common_1.Query)()),
    __param(3, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, Object, tool_execution_dto_2.ToolTaskReadQueryDto,
        tool_execution_dto_3.ToolReminderAttemptDto]),
    __metadata("design:returntype", Promise)
], ToolExecutionController.prototype, "readyVoiceReminder", null);
__decorate([
    (0, public_decorator_1.Public)(),
    (0, common_1.Post)('reminders/voice-complete'),
    (0, common_1.HttpCode)(200),
    __param(0, (0, common_1.Headers)('authorization')),
    __param(1, (0, common_1.Headers)('x-ai-tool-service')),
    __param(2, (0, common_1.Query)()),
    __param(3, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, Object, tool_execution_dto_2.ToolTaskReadQueryDto,
        tool_execution_dto_3.ToolReminderAttemptDto]),
    __metadata("design:returntype", Promise)
], ToolExecutionController.prototype, "completeVoiceReminder", null);
__decorate([
    (0, public_decorator_1.Public)(),
    (0, common_1.Post)('tasks/deadline-receipts'),
    (0, common_1.HttpCode)(200),
    __param(0, (0, common_1.Headers)('authorization')),
    __param(1, (0, common_1.Headers)('x-ai-tool-service')),
    __param(2, (0, common_1.Query)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, Object, tool_execution_dto_2.ToolTaskReadQueryDto]),
    __metadata("design:returntype", Promise)
], ToolExecutionController.prototype, "deadlineReceipts", null);
__decorate([
    (0, public_decorator_1.Public)(),
    (0, common_1.Post)('tasks/deadline-acknowledge'),
    (0, common_1.HttpCode)(200),
    __param(0, (0, common_1.Headers)('authorization')),
    __param(1, (0, common_1.Headers)('x-ai-tool-service')),
    __param(2, (0, common_1.Query)()),
    __param(3, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, Object, tool_execution_dto_2.ToolTaskReadQueryDto,
        tool_execution_dto_1.ToolDeadlineReceiptDto]),
    __metadata("design:returntype", Promise)
], ToolExecutionController.prototype, "acknowledgeDeadline", null);
__decorate([
    (0, public_decorator_1.Public)(),
    (0, common_1.Post)('tasks/deadline-query'),
    (0, common_1.HttpCode)(200),
    __param(0, (0, common_1.Headers)('authorization')),
    __param(1, (0, common_1.Headers)('x-ai-tool-service')),
    __param(2, (0, common_1.Query)()),
    __param(3, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, Object, tool_execution_dto_2.ToolTaskReadQueryDto,
        tool_execution_dto_1.ToolDeadlineQueryDto]),
    __metadata("design:returntype", Promise)
], ToolExecutionController.prototype, "readDeadlineConfig", null);
__decorate([
    (0, public_decorator_1.Public)(),
    (0, common_1.Post)('tasks/deadline-prepare'),
    (0, common_1.HttpCode)(200),
    __param(0, (0, common_1.Headers)('authorization')),
    __param(1, (0, common_1.Headers)('x-ai-tool-service')),
    __param(2, (0, common_1.Query)()),
    __param(3, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, Object, tool_execution_dto_2.ToolTaskReadQueryDto,
        tool_execution_dto_1.ToolDeadlineConfigureDto]),
    __metadata("design:returntype", Promise)
], ToolExecutionController.prototype, "prepareDeadlineConfig", null);
__decorate([
    (0, public_decorator_1.Public)(),
    (0, common_1.Post)('tasks/deadline-reject'),
    (0, common_1.HttpCode)(200),
    __param(0, (0, common_1.Headers)('authorization')),
    __param(1, (0, common_1.Headers)('x-ai-tool-service')),
    __param(2, (0, common_1.Query)()),
    __param(3, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, Object, tool_execution_dto_2.ToolTaskReadQueryDto,
        tool_execution_dto_2.ToolTaskCommitDto]),
    __metadata("design:returntype", Promise)
], ToolExecutionController.prototype, "rejectDeadlineConfig", null);
__decorate([
    (0, public_decorator_1.Public)(),
    (0, common_1.Post)('tasks/deadline-confirm'),
    (0, common_1.HttpCode)(200),
    __param(0, (0, common_1.Headers)('authorization')),
    __param(1, (0, common_1.Headers)('x-ai-tool-service')),
    __param(2, (0, common_1.Query)()),
    __param(3, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, Object, tool_execution_dto_2.ToolTaskReadQueryDto,
        tool_execution_dto_2.ToolTaskCommitDto]),
    __metadata("design:returntype", Promise)
], ToolExecutionController.prototype, "confirmDeadlineConfig", null);
__decorate([
    (0, public_decorator_1.Public)(),
    (0, common_1.Post)('tasks/create-prepare'),
    (0, common_1.HttpCode)(200),
    __param(0, (0, common_1.Headers)('authorization')),
    __param(1, (0, common_1.Headers)('x-ai-tool-service')),
    __param(2, (0, common_1.Query)()),
    __param(3, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, Object, tool_execution_dto_2.ToolTaskReadQueryDto,
        tool_execution_dto_2.ToolTaskCreateDto]),
    __metadata("design:returntype", Promise)
], ToolExecutionController.prototype, "prepareTaskCreate", null);
__decorate([
    (0, public_decorator_1.Public)(),
    (0, common_1.Post)('tasks/create-confirm'),
    (0, common_1.HttpCode)(200),
    __param(0, (0, common_1.Headers)('authorization')),
    __param(1, (0, common_1.Headers)('x-ai-tool-service')),
    __param(2, (0, common_1.Query)()),
    __param(3, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, Object, tool_execution_dto_2.ToolTaskReadQueryDto,
        tool_execution_dto_2.ToolTaskCommitDto]),
    __metadata("design:returntype", Promise)
], ToolExecutionController.prototype, "confirmTaskCreate", null);
__decorate([
    (0, public_decorator_1.Public)(),
    (0, common_1.Get)('tasks'),
    __param(0, (0, common_1.Headers)('authorization')),
    __param(1, (0, common_1.Headers)('x-ai-tool-service')),
    __param(2, (0, common_1.Query)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, Object, tool_execution_dto_2.ToolTaskLookupQueryDto]),
    __metadata("design:returntype", Promise)
], ToolExecutionController.prototype, "readTasks", null);
__decorate([
    (0, public_decorator_1.Public)(),
    (0, common_1.Post)('tasks/update-prepare'),
    (0, common_1.HttpCode)(200),
    __param(0, (0, common_1.Headers)('authorization')),
    __param(1, (0, common_1.Headers)('x-ai-tool-service')),
    __param(2, (0, common_1.Query)()),
    __param(3, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, Object, tool_execution_dto_2.ToolTaskReadQueryDto,
        tool_execution_dto_3.ToolTaskUpdateDto]),
    __metadata("design:returntype", Promise)
], ToolExecutionController.prototype, "prepareTaskUpdate", null);
__decorate([
    (0, public_decorator_1.Public)(),
    (0, common_1.Post)('tasks/update-confirm'),
    (0, common_1.HttpCode)(200),
    __param(0, (0, common_1.Headers)('authorization')),
    __param(1, (0, common_1.Headers)('x-ai-tool-service')),
    __param(2, (0, common_1.Query)()),
    __param(3, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, Object, tool_execution_dto_2.ToolTaskReadQueryDto,
        tool_execution_dto_2.ToolTaskCommitDto]),
    __metadata("design:returntype", Promise)
], ToolExecutionController.prototype, "confirmTaskUpdate", null);
__decorate([
    (0, public_decorator_1.Public)(),
    (0, common_1.Post)('tasks/resolve'),
    (0, common_1.HttpCode)(200),
    __param(0, (0, common_1.Headers)('authorization')),
    __param(1, (0, common_1.Headers)('x-ai-tool-service')),
    __param(2, (0, common_1.Query)()),
    __param(3, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, Object, tool_execution_dto_2.ToolTaskReadQueryDto,
        personal_assistant_dto_1.ResolveTaskReferenceDto]),
    __metadata("design:returntype", Promise)
], ToolExecutionController.prototype, "resolveTask", null);
__decorate([
    (0, public_decorator_1.Public)(),
    (0, common_1.Post)('event-prepare'),
    __param(0, (0, common_1.Headers)('authorization')),
    __param(1, (0, common_1.Headers)('x-ai-tool-service')),
    __param(2, (0, common_1.Query)()),
    __param(3, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, Object, tool_execution_dto_2.ToolDelegatedEventQueryDto, Object]),
    __metadata("design:returntype", Promise)
], ToolExecutionController.prototype, "eventPrepare", null);
__decorate([
    (0, public_decorator_1.Public)(),
    (0, common_1.Post)('event-confirm'),
    __param(0, (0, common_1.Headers)('authorization')),
    __param(1, (0, common_1.Headers)('x-ai-tool-service')),
    __param(2, (0, common_1.Query)()),
    __param(3, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, Object, tool_execution_dto_2.ToolDelegatedEventQueryDto, Object]),
    __metadata("design:returntype", Promise)
], ToolExecutionController.prototype, "eventConfirm", null);
__decorate([
    (0, public_decorator_1.Public)(),
    (0, common_1.Get)('schedule'),
    __param(0, (0, common_1.Headers)('authorization')),
    __param(1, (0, common_1.Headers)('x-ai-tool-service')),
    __param(2, (0, common_1.Query)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, Object, tool_execution_dto_2.ToolDelegationQueryDto]),
    __metadata("design:returntype", Promise)
], ToolExecutionController.prototype, "schedule", null);
__decorate([
    (0, public_decorator_1.Public)(),
    (0, common_1.Get)('event-query'),
    __param(0, (0, common_1.Headers)('authorization')),
    __param(1, (0, common_1.Headers)('x-ai-tool-service')),
    __param(2, (0, common_1.Query)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, Object, tool_execution_dto_2.ToolDelegatedEventQueryDto]),
    __metadata("design:returntype", Promise)
], ToolExecutionController.prototype, "eventQuery", null);
__decorate([
    (0, public_decorator_1.Public)(),
    (0, common_1.Get)('assistant-summary'),
    __param(0, (0, common_1.Headers)('authorization')),
    __param(1, (0, common_1.Headers)('x-ai-tool-service')),
    __param(2, (0, common_1.Query)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, Object, tool_execution_dto_2.ToolAssistantQueryDto]),
    __metadata("design:returntype", Promise)
], ToolExecutionController.prototype, "assistantSummary", null);
__decorate([
    (0, public_decorator_1.Public)(),
    (0, common_1.Get)('assistant-report'),
    __param(0, (0, common_1.Headers)('authorization')),
    __param(1, (0, common_1.Headers)('x-ai-tool-service')),
    __param(2, (0, common_1.Query)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, Object, tool_execution_dto_2.ToolDelegationQueryDto]),
    __metadata("design:returntype", Promise)
], ToolExecutionController.prototype, "assistantReport", null);
__decorate([
    (0, public_decorator_1.Public)(),
    (0, common_1.Get)('planning-context'),
    __param(0, (0, common_1.Headers)('authorization')),
    __param(1, (0, common_1.Headers)('x-ai-tool-service')),
    __param(2, (0, common_1.Query)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, Object, tool_execution_dto_2.ToolDelegationQueryDto]),
    __metadata("design:returntype", Promise)
], ToolExecutionController.prototype, "planningContext", null);
__decorate([
    (0, public_decorator_1.Public)(),
    (0, common_1.Post)('tasks/plan-update-prepare'),
    (0, common_1.HttpCode)(200),
    __param(0, (0, common_1.Headers)('authorization')),
    __param(1, (0, common_1.Headers)('x-ai-tool-service')),
    __param(2, (0, common_1.Query)()),
    __param(3, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, Object, tool_execution_dto_2.ToolTaskReadQueryDto,
        tool_execution_dto_1.ToolSavedPlanPrepareDto]),
    __metadata("design:returntype", Promise)
], ToolExecutionController.prototype, "prepareSavedPlan", null);
__decorate([
    (0, public_decorator_1.Public)(),
    (0, common_1.Post)('tasks/plan-update-confirm'),
    (0, common_1.HttpCode)(200),
    __param(0, (0, common_1.Headers)('authorization')),
    __param(1, (0, common_1.Headers)('x-ai-tool-service')),
    __param(2, (0, common_1.Query)()),
    __param(3, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, Object, tool_execution_dto_2.ToolTaskReadQueryDto,
        tool_execution_dto_1.ToolSavedPlanCommitDto]),
    __metadata("design:returntype", Promise)
], ToolExecutionController.prototype, "confirmSavedPlan", null);
__decorate([
    (0, public_decorator_1.Public)(),
    (0, common_1.Post)('tasks/plan-conflict-prepare'),
    (0, common_1.HttpCode)(200),
    __param(0, (0, common_1.Headers)('authorization')),
    __param(1, (0, common_1.Headers)('x-ai-tool-service')),
    __param(2, (0, common_1.Query)()),
    __param(3, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, Object, tool_execution_dto_2.ToolTaskReadQueryDto, Object]),
    __metadata("design:returntype", Promise)
], ToolExecutionController.prototype, "preparePlanningConflict", null);
__decorate([
    (0, public_decorator_1.Public)(),
    (0, common_1.Post)('planning-commit'),
    __param(0, (0, common_1.Headers)('authorization')),
    __param(1, (0, common_1.Headers)('x-ai-tool-service')),
    __param(2, (0, common_1.Query)()),
    __param(3, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, Object, tool_execution_dto_2.ToolDelegationQueryDto, Object]),
    __metadata("design:returntype", Promise)
], ToolExecutionController.prototype, "planningCommit", null);
__decorate([
    (0, public_decorator_1.Public)(),
    (0, common_1.Get)('assistant-plan-progress'),
    __param(0, (0, common_1.Headers)('authorization')),
    __param(1, (0, common_1.Headers)('x-ai-tool-service')),
    __param(2, (0, common_1.Query)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, Object, tool_execution_dto_2.ToolDelegationQueryDto]),
    __metadata("design:returntype", Promise)
], ToolExecutionController.prototype, "assistantPlanProgress", null);
__decorate([
    (0, public_decorator_1.Public)(),
    (0, common_1.Post)('event-check-conflict'),
    __param(0, (0, common_1.Headers)('authorization')),
    __param(1, (0, common_1.Headers)('x-ai-tool-service')),
    __param(2, (0, common_1.Query)()),
    __param(3, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, Object, tool_execution_dto_2.ToolDelegatedEventQueryDto, Object]),
    __metadata("design:returntype", Promise)
], ToolExecutionController.prototype, "eventConflict", null);
__decorate([
    (0, public_decorator_1.Public)(),
    (0, common_1.Post)('event-create'),
    __param(0, (0, common_1.Headers)('authorization')),
    __param(1, (0, common_1.Headers)('x-ai-tool-service')),
    __param(2, (0, common_1.Query)()),
    __param(3, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, Object, tool_execution_dto_2.ToolDelegatedEventQueryDto, tool_execution_dto_2.ToolDelegatedEventDto]),
    __metadata("design:returntype", Promise)
], ToolExecutionController.prototype, "eventCreate", null);
__decorate([
    (0, public_decorator_1.Public)(),
    (0, common_1.Post)('event-update'),
    __param(0, (0, common_1.Headers)('authorization')),
    __param(1, (0, common_1.Headers)('x-ai-tool-service')),
    __param(2, (0, common_1.Query)()),
    __param(3, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, Object, tool_execution_dto_2.ToolDelegatedEventQueryDto, tool_execution_dto_2.ToolDelegatedEventDto]),
    __metadata("design:returntype", Promise)
], ToolExecutionController.prototype, "eventUpdate", null);
__decorate([
    (0, public_decorator_1.Public)(),
    (0, common_1.Post)('event-delete'),
    __param(0, (0, common_1.Headers)('authorization')),
    __param(1, (0, common_1.Headers)('x-ai-tool-service')),
    __param(2, (0, common_1.Query)()),
    __param(3, (0, common_1.Body)()),
    __metadata("design:type", Function),
    __metadata("design:paramtypes", [Object, Object, tool_execution_dto_2.ToolDelegatedEventQueryDto, tool_execution_dto_2.ToolDelegatedDeleteDto]),
    __metadata("design:returntype", Promise)
], ToolExecutionController.prototype, "eventDelete", null);
exports.ToolExecutionController = ToolExecutionController = __decorate([
    (0, common_1.Controller)('internal/tool-execution'),
    __metadata("design:paramtypes", [jwt_1.JwtService, config_1.ConfigService,
        users_service_1.UsersService, calendar_service_1.CalendarService,
        devices_service_1.DevicesService, calendar_repository_1.CalendarRepository,
        confirmation_service_1.CalendarConfirmationService,
        personal_assistant_service_1.PersonalAssistantService])
], ToolExecutionController);
//# sourceMappingURL=tool-execution.controller.js.map