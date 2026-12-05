import { ConflictException } from '@nestjs/common';
import { CalendarRepository } from '../src/modules/calendar/calendar.repository';
import { recordReminderReceipt } from '../src/modules/calendar/reminder-receipt';

describe('CalendarRepository transactions', () => {
  function setupCreate(duplicateRows: unknown[] = []) {
    const connection = {
      beginTransaction: jest.fn().mockResolvedValue(undefined),
      execute: jest.fn()
        .mockResolvedValueOnce([[{ id: '7' }]])
        .mockResolvedValueOnce([duplicateRows])
        .mockResolvedValueOnce([{ insertId: 42 }])
        .mockResolvedValueOnce([{ insertId: 99 }]),
      commit: jest.fn().mockResolvedValue(undefined),
      rollback: jest.fn().mockResolvedValue(undefined),
      release: jest.fn(),
    };
    const pool = { getConnection: jest.fn().mockResolvedValue(connection) };
    return { repository: new CalendarRepository(pool as never), connection };
  }

  it('creates a scheduled reminder and its delivery atomically inside a transaction', async () => {
    const { repository, connection } = setupCreate([]);

    await expect(repository.createReminder('7', {
      message: 'Nhắc họp nhóm',
      remind_at: new Date('2090-01-01T10:00:00Z'),
      timezone: 'Asia/Ho_Chi_Minh',
    })).resolves.toBe('42');

    expect(connection.beginTransaction).toHaveBeenCalledTimes(1);
    expect(connection.execute).toHaveBeenCalledTimes(4);
    expect(connection.execute.mock.calls[2][0]).toContain('INSERT INTO personal_reminders');
    expect(connection.execute.mock.calls[3][0]).toContain('INSERT INTO reminder_deliveries');
    expect(connection.commit).toHaveBeenCalledTimes(1);
    expect(connection.release).toHaveBeenCalledTimes(1);
  });

  it('rejects duplicate reminders and rolls back the transaction cleanly', async () => {
    const { repository, connection } = setupCreate([{ id: '11' }]);

    await expect(repository.createReminder('7', {
      message: 'Nhắc họp nhóm',
      remind_at: new Date('2090-01-01T10:00:00Z'),
      timezone: 'Asia/Ho_Chi_Minh',
    })).rejects.toMatchObject({ code: 'REMINDER_DUPLICATE' });

    expect(connection.rollback).toHaveBeenCalledTimes(1);
    expect(connection.commit).not.toHaveBeenCalled();
    expect(connection.release).toHaveBeenCalledTimes(1);
  });

  it('rolls back and releases the connection when confirmReceipt fails with a deadlock', async () => {
    const connection = {
      beginTransaction: jest.fn().mockResolvedValue(undefined),
      execute: jest.fn().mockRejectedValue(new Error('deadlock')),
      commit: jest.fn(),
      rollback: jest.fn().mockResolvedValue(undefined),
      release: jest.fn(),
    };
    const pool = { getConnection: jest.fn().mockResolvedValue(connection) };
    const repository = new CalendarRepository(pool as never);

    await expect(repository.confirmReceipt('7', '42', '99')).rejects.toThrow('deadlock');
    expect(connection.rollback).toHaveBeenCalledTimes(1);
    expect(connection.release).toHaveBeenCalledTimes(1);
  });
});

describe('recordReminderReceipt is_deadline normalization (0, "0", 1, "1")', () => {
  it.each([0, '0'] as const)('treats is_deadline=%p as non-deadline (allows sent and skips cross-channel update)', async (flag) => {
    const ackAt = new Date('2026-12-05T10:00:00Z');
    const execute = jest.fn()
      .mockResolvedValueOnce([[{ status: 'sent', acknowledged_at: null, reminder_id: '42', is_deadline: flag }]])
      .mockResolvedValueOnce([[{ acknowledged_at: ackAt }]])
      .mockResolvedValueOnce([{ affectedRows: 1 }]);
    const result = await recordReminderReceipt({ execute } as never, '7', '42', '99');
    expect(result).toEqual({ reminderId: '42', deliveryId: '99', status: 'acknowledged', acknowledgedAt: ackAt });
    expect(execute).toHaveBeenCalledTimes(3);
  });

  it.each([1, '1'] as const)('treats is_deadline=%p as deadline (rejects sent with 409, propagates delivered receipt across channels)', async (flag) => {
    const rejectExec = jest.fn()
      .mockResolvedValueOnce([[{ status: 'sent', acknowledged_at: null, reminder_id: '42', is_deadline: flag }]]);
    await expect(recordReminderReceipt({ execute: rejectExec } as never, '7', '42', '99'))
      .rejects.toBeInstanceOf(ConflictException);

    const ackAt = new Date('2026-12-05T10:00:00Z');
    const okExec = jest.fn()
      .mockResolvedValueOnce([[{ status: 'delivered', acknowledged_at: null, reminder_id: '42', is_deadline: flag }]])
      .mockResolvedValueOnce([[{ acknowledged_at: ackAt }]])
      .mockResolvedValueOnce([{ affectedRows: 1 }])
      .mockResolvedValueOnce([{ affectedRows: 2 }]);
    const result = await recordReminderReceipt({ execute: okExec } as never, '7', '42', '99');
    expect(result).toEqual({ reminderId: '42', deliveryId: '99', status: 'acknowledged', acknowledgedAt: ackAt });
    expect(okExec).toHaveBeenCalledTimes(4);
    expect(okExec.mock.calls[3][0]).toContain('SET acknowledged_at=COALESCE(acknowledged_at,?)');
  });
});
