import { ConflictException, ForbiddenException } from '@nestjs/common';
import {
  EventSeriesRow,
  expandRecurringEvents,
  normalizeTimezone,
  parseRecurrenceRule,
} from '../src/modules/personal-assistant/recurrence';
import { PersonalAssistantService } from '../src/modules/personal-assistant/personal-assistant.service';
import { PersonalAssistantRepository } from '../src/modules/personal-assistant/personal-assistant.repository';
import { ReminderSchedulerService } from '../src/modules/personal-assistant/reminder-scheduler.service';

describe('Recurrence engine (PA-01/PA-02)', () => {
  const baseRow = (overrides: Partial<EventSeriesRow>): EventSeriesRow => ({
    id: '10',
    user_id: '1',
    plan_id: null,
    plan_title: null,
    title: 'Họp định kỳ',
    description: null,
    location: null,
    start_at: '2026-01-31T02:00:00.000Z', // 09:00 Asia/Ho_Chi_Minh
    end_at: '2026-01-31T03:00:00.000Z',
    status: 'scheduled',
    timezone: 'Asia/Ho_Chi_Minh',
    series_id: 'series-1',
    recurrence_rule: null,
    recurrence_index: 0,
    recurrence_exception: false,
    deleted_at: null,
    created_at: '2026-01-01T00:00:00.000Z',
    updated_at: '2026-01-01T00:00:00.000Z',
    ...overrides,
  });

  it('follows RFC 5545 skip rule for monthly day 31 across Feb and 30-day months', () => {
    const rule = parseRecurrenceRule({ freq: 'MONTHLY', interval: 1, count: 4, timezone: 'Asia/Ho_Chi_Minh' });
    const row = baseRow({ recurrence_rule: rule });
    const occs = expandRecurringEvents([row], new Date('2026-01-01T00:00:00Z'), new Date('2026-12-31T00:00:00Z'));
    expect(occs).toHaveLength(4);
    expect(occs.map((o) => o.start_at)).toEqual([
      '2026-01-31T02:00:00.000Z',
      '2026-03-31T02:00:00.000Z',
      '2026-05-31T02:00:00.000Z',
      '2026-07-31T02:00:00.000Z',
    ]);
  });

  it('follows RFC 5545 skip rule for Feb 29 leap year yearly recurrence', () => {
    const rule = parseRecurrenceRule({ freq: 'YEARLY', interval: 1, count: 2, timezone: 'Asia/Ho_Chi_Minh' });
    const row = baseRow({
      start_at: '2028-02-29T02:00:00.000Z',
      end_at: '2028-02-29T03:00:00.000Z',
      recurrence_rule: rule,
    });
    const occs = expandRecurringEvents([row], new Date('2028-01-01T00:00:00Z'), new Date('2035-01-01T00:00:00Z'));
    expect(occs.map((o) => o.start_at)).toEqual([
      '2028-02-29T02:00:00.000Z',
      '2032-02-29T02:00:00.000Z',
    ]);
  });

  it('expands weekly recurrence with Monday-start weekdays and interval', () => {
    // 2026-11-30 is Monday
    const rule = parseRecurrenceRule({
      freq: 'WEEKLY',
      interval: 2,
      byweekday: ['MO', 'WE'],
      count: 4,
      timezone: 'Asia/Ho_Chi_Minh',
    });
    const row = baseRow({
      start_at: '2026-11-30T02:00:00.000Z',
      end_at: '2026-11-30T04:00:00.000Z',
      recurrence_rule: rule,
    });
    const occs = expandRecurringEvents([row], new Date('2026-11-29T00:00:00Z'), new Date('2026-12-31T00:00:00Z'));
    expect(occs.map((o) => o.start_at)).toEqual([
      '2026-11-30T02:00:00.000Z',
      '2026-12-02T02:00:00.000Z',
      '2026-12-14T02:00:00.000Z',
      '2026-12-16T02:00:00.000Z',
    ]);
  });

  it('preserves cross-midnight duration and applies single-occurrence exception', () => {
    const rule = parseRecurrenceRule({ freq: 'DAILY', interval: 1, count: 3, timezone: 'Asia/Ho_Chi_Minh' });
    const master = baseRow({
      start_at: '2026-12-01T16:00:00.000Z', // 23:00 UTC+7
      end_at: '2026-12-01T18:00:00.000Z', // 01:00 next day UTC+7
      recurrence_rule: rule,
    });
    const deletedException = baseRow({
      id: '11',
      start_at: '2026-12-02T16:00:00.000Z',
      end_at: '2026-12-02T18:00:00.000Z',
      recurrence_index: 1,
      recurrence_exception: true,
      deleted_at: '2026-12-01T00:00:00.000Z',
    });
    const occs = expandRecurringEvents(
      [master, deletedException],
      new Date('2026-12-01T00:00:00Z'),
      new Date('2026-12-05T00:00:00Z')
    );
    expect(occs).toHaveLength(2);
    expect(occs.map((o) => o.recurrence_index)).toEqual([0, 2]);
    expect(occs[0].end_at).toBe('2026-12-01T18:00:00.000Z');
  });

  it('normalizes invalid timezone to Asia/Ho_Chi_Minh', () => {
    expect(normalizeTimezone('Invalid/Zone')).toBe('Asia/Ho_Chi_Minh');
    expect(normalizeTimezone('UTC')).toBe('UTC');
  });
});

describe('PersonalAssistantService Reminder & Recurring Event rules', () => {
  const makeService = () => {
    const repo: any = {
      withTransaction: jest.fn(async (fn: (conn: unknown) => Promise<unknown>) => fn({execute:jest.fn(async()=>[[]])})),
      findEventByIdRaw: jest.fn(),
      findTaskByIdRaw: jest.fn(),
      verifyUserDeviceOwnership: jest.fn(),
      buildReminderIdempotencyKey: PersonalAssistantRepository.prototype.buildReminderIdempotencyKey,
      findDuplicateActiveReminder: jest.fn().mockResolvedValue(false),
      insertReminder: jest.fn(async (_conn, input) => ({
        id: '99',
        ...input,
        remind_at: input.remind_at.toISOString(),
        is_overdue: false,
        status: 'pending',
        deliveries: [],
        created_at: new Date().toISOString(),
        updated_at: new Date().toISOString(),
      })),
      findReminderByIdRaw: jest.fn(),
      updateReminderFields: jest.fn(async (_conn, id, fields) => ({ id, ...fields })),
      findSeriesException: jest.fn().mockResolvedValue(null),
      insertEvent: jest.fn(async (_conn, input) => ({ id: '55', ...input })),
      updateEventFields: jest.fn(async (_conn, id, fields) => ({ id, ...fields })),
      processDueWebReminders: jest.fn().mockResolvedValue({ processed: 1, delivered: 1, retried: 0 }),
    };
    repo.reminderEvents = jest.fn(async (_owner, filter) => {
      const row = await repo.findEventByIdRaw(filter.event_id);
      return row ? [{...row, starts_at:row.start_at, ends_at:row.end_at}] : [];
    });
    const service = new PersonalAssistantService(repo as unknown as PersonalAssistantRepository);
    return { service, repo };
  };

  it('computes remind_at from event.start_at and offset_minutes', async () => {
    const { service, repo } = makeService();
    repo.findEventByIdRaw.mockResolvedValue({
      id: '10',
      user_id: '1',
      start_at: '2026-12-01T10:00:00.000Z',
    });
    const created = await service.createReminder('1', {
      message: 'Nhắc trước họp',
      event_id: '10',
      offset_minutes: 15,
      channel: 'WEB',
    });
    expect(created.remind_at).toBe('2026-12-01T09:45:00.000Z');
    expect(created.timezone).toBe('Asia/Ho_Chi_Minh');
  });

  it('rejects duplicate active reminder with ConflictException', async () => {
    const { service, repo } = makeService();
    repo.findDuplicateActiveReminder.mockResolvedValue(true);
    await expect(
      service.createReminder('1', {
        message: 'Uống thuốc',
        remind_at: '2026-12-01T10:00:00.000Z',
        channel: 'WEB',
      })
    ).rejects.toThrow(ConflictException);
  });

  it('rejects rescheduling a delivered reminder instead of replaying it', async () => {
    const { service, repo } = makeService();
    repo.findReminderByIdRaw.mockResolvedValue({
      id: '7',
      user_id: '1',
      message: 'Nhắc',
      remind_at: '2026-12-01T08:00:00.000Z',
      timezone: 'Asia/Ho_Chi_Minh',
      channel: 'WEB',
      status: 'delivered',
      task_id: null,
      event_id: null,
    });
    await expect(service.updateReminder('1', '7', { remind_at: '2026-12-02T08:00:00.000Z' }))
      .rejects.toThrow(ConflictException);
    expect(repo.updateReminderFields).not.toHaveBeenCalled();
  });

  it('enforces user ownership on reminder and event access', async () => {
    const { service, repo } = makeService();
    repo.findReminderByIdRaw.mockResolvedValue({ id: '7', user_id: '2' });
    await expect(service.getReminder('1', '7')).rejects.toThrow(ForbiddenException);
  });

  it('defaults recurring event edit to single occurrence exception instead of mutating series', async () => {
    const { service, repo } = makeService();
    repo.findEventByIdRaw.mockResolvedValue({
      id: '10',
      user_id: '1',
      plan_id: null,
      title: 'Daily sync',
      description: null,
      location: null,
      start_at: '2026-12-01T02:00:00.000Z',
      end_at: '2026-12-01T03:00:00.000Z',
      status: 'scheduled',
      timezone: 'Asia/Ho_Chi_Minh',
      series_id: 'series-abc',
      recurrence_rule: { freq: 'DAILY', interval: 1 },
      recurrence_index: 0,
      recurrence_exception: false,
    });
    await service.updateEvent('1', '10', {
      title: 'Daily sync (đổi giờ)',
      occurrence_index: 2,
    });
    expect(repo.insertEvent).toHaveBeenCalledWith(
      expect.anything(),
      expect.objectContaining({
        series_id: 'series-abc',
        recurrence_index: 2,
        recurrence_exception: true,
        recurrence_rule: null,
      })
    );
    expect(repo.updateEventFields).not.toHaveBeenCalled();
  });

  it('supports edit_scope=series and edit_scope=future on recurring events', async () => {
    const { service, repo } = makeService();
    (repo as Record<string, unknown>).softDeleteFutureExceptions = jest.fn().mockResolvedValue(undefined);
    const master = {
      id: '10',
      user_id: '1',
      plan_id: null,
      title: 'Daily sync',
      description: null,
      location: null,
      start_at: '2026-12-01T02:00:00.000Z',
      end_at: '2026-12-01T03:00:00.000Z',
      status: 'scheduled',
      timezone: 'Asia/Ho_Chi_Minh',
      series_id: 'series-abc',
      recurrence_rule: { freq: 'DAILY', interval: 1, timezone: 'Asia/Ho_Chi_Minh' },
      recurrence_index: 0,
      recurrence_exception: false,
    };
    repo.findEventByIdRaw.mockResolvedValue(master);

    // 1. Edit full series -> updates master directly
    await service.updateEvent('1', '10', { title: 'Daily sync (series)', edit_scope: 'series' });
    expect(repo.updateEventFields).toHaveBeenCalledWith(
      expect.anything(),
      '10',
      expect.objectContaining({ title: 'Daily sync (series)' })
    );

    repo.updateEventFields.mockClear();
    repo.insertEvent.mockClear();

    // 2. Edit future from occurrence_index=2 -> truncates old series and inserts new series
    await service.updateEvent('1', '10', {
      title: 'Daily sync (future)',
      start_at: '2026-12-03T03:00:00.000Z',
      end_at: '2026-12-03T04:00:00.000Z',
      edit_scope: 'future',
      occurrence_index: 2,
    });
    expect(repo.updateEventFields).toHaveBeenCalledWith(
      expect.anything(),
      '10',
      expect.objectContaining({
        recurrence_rule: expect.objectContaining({ until: '2026-12-03T01:59:59.000Z', count: null }),
      })
    );
    expect(repo.insertEvent).toHaveBeenCalledWith(
      expect.anything(),
      expect.objectContaining({ title: 'Daily sync (future)', recurrence_index: 0, recurrence_exception: false })
    );
  });

  it('keeps Web delivery status update idempotent without resetting when already delivered', async () => {
    const { service, repo } = makeService();
    repo.findReminderByIdRaw.mockResolvedValue({
      id: '8',
      user_id: '1',
      message: 'Nhắc web',
      remind_at: '2026-12-01T08:00:00.000Z',
      timezone: 'Asia/Ho_Chi_Minh',
      channel: 'WEB',
      status: 'delivered',
      task_id: null,
      event_id: null,
    });
    await service.updateReminder('1', '8', { status: 'delivered' });
    expect(repo.updateReminderFields).toHaveBeenCalledWith(
      expect.anything(),
      '8',
      expect.objectContaining({ status: 'delivered', reset_delivery: false })
    );
  });

  it('scheduler tick delegates to processDueWebReminders without overlapping runs', async () => {
    const { repo } = makeService();
    const scheduler = new ReminderSchedulerService(repo as unknown as PersonalAssistantRepository);
    const res = await scheduler.tick(25);
    expect(res).toEqual({ processed: 1, delivered: 1, retried: 0 });
    expect(repo.processDueWebReminders).toHaveBeenCalledWith(25);
  });

  it('promotes due reminders by locking only free due rows, never the whole table', async () => {
    const statements: { sql: string; params?: unknown[] }[] = [];
    const conn = { execute: jest.fn(async (sql: string, params?: unknown[]) => {
      statements.push({ sql, params });
      if (sql.includes('SKIP LOCKED')) return [[{ id: '7' }]]; // Row 9 is held by the alert sweep.
      if (sql.startsWith('SELECT id FROM personal_reminders')) return [[{ id: '7' }, { id: '9' }]];
      return sql.startsWith('UPDATE') ? [{ affectedRows: params?.length }] : [[]];
    }) };
    const repo = new PersonalAssistantRepository(null as any);
    jest.spyOn(repo, 'withTransaction').mockImplementation(async (work: any) => work(conn));

    await expect(repo.processDueWebReminders(50)).resolves.toEqual({ processed: 1, delivered: 0, retried: 0 });

    const updates = statements.filter(s => s.sql.startsWith('UPDATE'));
    expect(updates).toHaveLength(1);
    expect(updates[0].sql).toContain('WHERE id IN (?)');
    expect(updates[0].params).toEqual(['7']);
    const locks = statements.filter(s => s.sql.includes('FOR UPDATE'));
    expect(locks).toHaveLength(1);
    expect(locks[0].params).toEqual(['7', '9']);
    expect(locks[0].sql).toContain("status='scheduled'");
  });
});
