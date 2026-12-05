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
Object.defineProperty(exports, "__esModule", { value: true });
exports.ReminderService = exports.CalendarService = void 0;
const common_1 = require("@nestjs/common");
const calendar_repository_1 = require("./calendar.repository");
let CalendarService = class CalendarService {
    repository;
    constructor(repository) {
        this.repository = repository;
    }
    date(value) { const d = new Date(value); if (Number.isNaN(d.getTime()))
        throw new common_1.BadRequestException('Invalid date-time'); return d; }
    validateRange(start, end) { if (start >= end)
        throw new common_1.BadRequestException('starts_at must be earlier than ends_at'); }
    async listEvents(user, from, to, voice = false) {
        const start = from ? this.date(from) : undefined;
        const end = to ? this.date(to) : undefined;
        if (start && end && start >= end)
            throw new common_1.BadRequestException('from must be earlier than to');
        return { items: voice ? await this.repository.listEvents(user.id, start, end, true)
                : await this.repository.listEvents(user.id, start, end) };
    }
    async getEvent(user, id) {
        const event = await this.repository.findEvent(user.id, id);
        if (!event)
            throw new common_1.NotFoundException('Calendar event not found');
        return event;
    }
    async createEvent(user, dto, allowConflict = false) {
        const start = this.date(String(dto.starts_at));
        const end = this.date(String(dto.ends_at));
        this.validateRange(start, end);
        let id;
        if (!allowConflict && typeof this.repository.createEventAtomic === 'function') {
            try {
                id = await this.repository.createEventAtomic(user.id, { ...dto, starts_at: start, ends_at: end });
            }
            catch (error) {
                if (error instanceof Error && error.code === 'CALENDAR_CONFLICT')
                    throw new common_1.ConflictException({ code: 'CALENDAR_CONFLICT', message: 'Event overlaps an existing event', requires_confirmation: true });
                throw error;
            }
        }
        else {
            if (!allowConflict && await this.repository.overlaps(user.id, start, end))
                throw new common_1.ConflictException({ code: 'CALENDAR_CONFLICT', message: 'Event overlaps an existing event', requires_confirmation: true });
            id = await this.repository.createEvent(user.id, { ...dto, starts_at: start, ends_at: end });
        }
        return this.repository.findEvent(user.id, id);
    }
    async checkConflict(user, dto) {
        const start = this.date(String(dto.starts_at));
        const end = this.date(String(dto.ends_at));
        this.validateRange(start, end);
        if (typeof dto.event_id === 'string')
            return this.repository.voiceUpdateConflict(user.id, dto.event_id, start, end, typeof dto.edit_scope === 'string' ? dto.edit_scope : undefined, typeof dto.occurrence_start === 'string' ? dto.occurrence_start : undefined, { exceptionsPolicy: dto.exceptions_policy === 'keep' || dto.exceptions_policy === 'apply' ? dto.exceptions_policy : undefined,
                title: typeof dto.title === 'string' ? dto.title : undefined, description: typeof dto.description === 'string' ? dto.description : undefined,
                location: typeof dto.location === 'string' ? dto.location : undefined });
        return { has_conflict: await this.repository.overlaps(user.id, start, end), starts_at: start.toISOString(), ends_at: end.toISOString() };
    }
    async updateEvent(user, id, dto, allowConflict = false) {
        const current = await this.repository.findEvent(user.id, id);
        if (!current)
            throw new common_1.NotFoundException('Calendar event not found');
        if (current.recurrence_rule)
            throw new common_1.ConflictException('Recurring updates require the scope-bound confirmed calendar workflow');
        const start = this.date(String(dto.starts_at ?? current.starts_at.toISOString()));
        const end = dto.ends_at == null ? current.ends_at : this.date(String(dto.ends_at));
        if (end)
            this.validateRange(start, end);
        if (!allowConflict && await this.repository.overlaps(user.id, start, end ?? start, id))
            throw new common_1.ConflictException({ code: 'CALENDAR_CONFLICT', message: 'Event overlaps an existing event', requires_confirmation: true });
        await this.repository.updateEvent(user.id, id, {
            title: dto.title ?? current.title,
            description: dto.description ?? current.description,
            starts_at: start, ends_at: end,
            timezone: dto.timezone ?? current.timezone,
            recurrence_rule: dto.recurrence_rule ?? current.recurrence_rule,
        });
        return this.repository.findEvent(user.id, id);
    }
    async deleteEvent(user, id) { if (!await this.repository.findEvent(user.id, id))
        throw new common_1.NotFoundException('Calendar event not found'); await this.repository.deleteEvent(user.id, id); return { id, deleted: true }; }
};
exports.CalendarService = CalendarService;
exports.CalendarService = CalendarService = __decorate([
    (0, common_1.Injectable)(),
    __metadata("design:paramtypes", [calendar_repository_1.CalendarRepository])
], CalendarService);
let ReminderService = class ReminderService {
    repository;
    constructor(repository) {
        this.repository = repository;
    }
    async create(user, dto) {
        const when = new Date(String(dto.remind_at));
        if (Number.isNaN(when.getTime()))
            throw new common_1.BadRequestException('Invalid remind_at');
        if (when.getTime() <= Date.now())
            throw new common_1.BadRequestException('remind_at must be in the future');
        if (dto.calendar_event_id && !await this.repository.findEvent(user.id, String(dto.calendar_event_id))) {
            throw new common_1.NotFoundException('Calendar event not found');
        }
        if (dto.device_id && !await this.repository.ownsDevice(user.id, String(dto.device_id))) {
            throw new common_1.NotFoundException('Device not found');
        }
        try {
            const id = await this.repository.createReminder(user.id, { ...dto, message: String(dto.message).trim().normalize('NFC'), remind_at: when });
            return this.repository.findReminder(id);
        }
        catch (error) {
            if (error instanceof Error && ['ER_DUP_ENTRY', 'REMINDER_DUPLICATE'].includes(error.code ?? '')) {
                throw new common_1.ConflictException({ code: 'REMINDER_DUPLICATE', message: 'An equivalent reminder already exists' });
            }
            throw error;
        }
    }
    async list(user, status) { return { items: await this.repository.listReminders(user.id, status) }; }
    async due(_limit = 20) {
        throw new common_1.ServiceUnavailableException('Legacy global claim lacks device playback binding');
    }
    async ack(_id, _result, _failureCode) {
        throw new common_1.ServiceUnavailableException('Legacy reminder ACK lacks delivery and playback binding');
    }
    async confirmReceipt(user, reminderId, deliveryId) {
        for (const id of [reminderId, deliveryId]) {
            if (!/^[1-9]\d{0,18}$/.test(id) || BigInt(id) > 9223372036854775807n) {
                throw new common_1.BadRequestException('Invalid reminder or delivery ID');
            }
        }
        return this.repository.confirmReceipt(user.id, reminderId, deliveryId);
    }
};
exports.ReminderService = ReminderService;
exports.ReminderService = ReminderService = __decorate([
    (0, common_1.Injectable)(),
    __metadata("design:paramtypes", [calendar_repository_1.CalendarRepository])
], ReminderService);
//# sourceMappingURL=calendar.service.js.map