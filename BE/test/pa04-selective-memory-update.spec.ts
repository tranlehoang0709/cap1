import 'reflect-metadata';
import { ConfigService } from '@nestjs/config';
import { Pool, PoolConnection } from 'mysql2/promise';
import { createHash } from 'node:crypto';
import { memoryUpdateInput } from '../src/modules/devices/dto/memory-update.dto';
import { canonicalMemoryContent, memoryTypeForUpdate } from '../src/modules/devices/memory-update-content';
import { MemoryUpdateConfirmationBinding } from '../src/modules/devices/memory-update-confirmation';
import { OwnershipRepository, OwnershipTransaction } from '../src/modules/devices/ownership.repository';
import { OwnershipService } from '../src/modules/devices/ownership.service';

const input = {
  deviceUid: 'fixture-device', credential: 'a'.repeat(43), expectedOwner: '12',
  memory_id: '42', expected_memory_type: 'profile.name', expected_content: 'Tên cũ',
  new_content: 'Tên mới', confirmation_proof: 'p'.repeat(43),
};
const binding: MemoryUpdateConfirmationBinding = {
  operation: 'memory.update', ownerId: '12', deviceId: '26', memoryId: '42',
  expectedType: input.expected_memory_type, expectedContent: input.expected_content,
  newType: 'profile.name', newContent: input.new_content,
};

describe('PA04 selective memory update input', () => {
  it.each([
    { user_id: '12' }, { confirmed: true }, { memory_id: '0' }, { memory_id: '9223372036854775808' },
    { expectedOwner: 12 }, { expected_memory_type: 'preference.general' }, { expected_content: '' },
    { new_content: '' }, { new_content: '   ' }, { new_content: 'x'.repeat(121) },
    { new_content: 'new\nvalue' }, { new_content: 'new\u2066value' }, { confirmation_proof: undefined },
    { confirmation_proof: true },
  ])('rejects invalid fields without normalizing protected values (%j)', (overrides) => {
    expect(() => memoryUpdateInput({ ...input, ...overrides })).toThrow();
  });

  it('preserves validated exact old/new input and accepts 120 Unicode code points', () => {
    const new_content = '🙂'.repeat(120);
    expect(memoryUpdateInput({ ...input, expected_content: '  old ', new_content })).toMatchObject({
      expected_content: '  old ', new_content,
    });
  });

  it('hashes NFC, casefold, and whitespace canonical content while preserving category', () => {
    expect(canonicalMemoryContent('  HO\u0323C　TRÁI  Straße ς ')).toBe('học trái strasse σ');
    const hash = createHash('sha256').update('học trái strasse σ').digest('hex').slice(0, 16);
    expect(memoryTypeForUpdate('preference.item.0000000000000000', ' HO\u0323C TRÁI Straße ς '))
      .toBe(`preference.item.${hash}`);
    expect(memoryTypeForUpdate('habit.item.0000000000000000', 'HỌC TRÁI Straße ς'))
      .toBe(`habit.item.${hash}`);
    expect(memoryTypeForUpdate('profile.residence', 'New city')).toBe('profile.residence');
  });
});

describe('PA04 selective memory update authorization', () => {
  const authorization = { allowed: true as const, ownerUserId: '12', deviceId: '26' };

  function setup(verifyAndConsume?: jest.Mock, approved = true) {
    const updateSelectiveMemory = jest.fn().mockResolvedValue({ updated: true });
    const tx = { updateSelectiveMemory } as unknown as OwnershipTransaction;
    const withTransaction = jest.fn(async (work: (value: OwnershipTransaction) => Promise<unknown>) => work(tx));
    const config = { get: () => String(approved) } as unknown as ConfigService;
    const service = new OwnershipService({ withTransaction } as unknown as OwnershipRepository, config,
      verifyAndConsume ? { verifyAndConsume } : undefined);
    const authorize = jest.spyOn(service, 'validateAuthorizedDevice').mockResolvedValue(authorization);
    return { service, withTransaction, updateSelectiveMemory, authorize };
  }

  it('fails closed without a verifier or database call', async () => {
    const scenario = setup();
    await expect(scenario.service.selectiveMemoryUpdate(input)).rejects.toMatchObject({ status: 503 });
    expect(scenario.withTransaction).not.toHaveBeenCalled();
  });

  it('blocks when the internal device contract is off', async () => {
    const scenario = setup(jest.fn(), false);
    await expect(scenario.service.selectiveMemoryUpdate(input)).rejects.toMatchObject({ status: 403 });
    expect(scenario.withTransaction).not.toHaveBeenCalled();
  });

  it('uses the authenticated owner and rejects a mismatching request owner', async () => {
    const verify = jest.fn();
    const scenario = setup(verify);
    await expect(scenario.service.selectiveMemoryUpdate({ ...input, expectedOwner: '13' }))
      .rejects.toMatchObject({ status: 403 });
    expect(verify).not.toHaveBeenCalled();
    expect(scenario.updateSelectiveMemory).not.toHaveBeenCalled();
  });

  it('blocks proof rejection and binds both value snapshots to the authorized request', async () => {
    const verify = jest.fn().mockResolvedValue(false);
    const scenario = setup(verify);
    await expect(scenario.service.selectiveMemoryUpdate(input)).rejects.toMatchObject({ status: 403 });
    expect(verify).toHaveBeenCalledWith(input.confirmation_proof, binding);
    expect(scenario.updateSelectiveMemory).not.toHaveBeenCalled();
  });

  it('only hands verified bindings to the transaction', async () => {
    const verify = jest.fn().mockResolvedValue(true);
    const scenario = setup(verify);
    await expect(scenario.service.selectiveMemoryUpdate(input)).resolves.toEqual({ updated: true });
    expect(scenario.authorize).toHaveBeenCalledWith(expect.anything(), input.deviceUid, input.credential);
    expect(scenario.updateSelectiveMemory).toHaveBeenCalledWith(binding);
  });
});

describe('PA04 selective memory update transaction SQL', () => {
  const current = { memory_type: binding.expectedType, content: binding.expectedContent };
  const saved = { id: '42', memory_type: binding.newType, content: binding.newContent };

  function setup(...results: unknown[]) {
    const execute = jest.fn();
    for (const result of results) execute.mockResolvedValueOnce([result]);
    const transaction = new OwnershipTransaction({} as Pool, { execute } as unknown as PoolConnection);
    return { transaction, execute };
  }

  it('uses active owner predicates, row locks, exact CAS and scoped readback', async () => {
    const { transaction, execute } = setup([current], [], { affectedRows: 1 }, [saved]);
    await expect(transaction.updateSelectiveMemory(binding)).resolves.toEqual({
      updated: true, memory_id: '42', memory_type: 'profile.name', content: 'Tên mới',
    });
    expect(execute.mock.calls[0][0]).toMatch(/id = \? AND user_id = \?.*deleted_at IS NULL.*consented_at IS NOT NULL.*FOR UPDATE/s);
    expect(execute.mock.calls[0][1]).toEqual(['42', '12']);
    expect(execute.mock.calls[1][1]).toEqual(['12', 'profile.name', '42']);
    expect(execute.mock.calls[2][0]).toMatch(/SET memory_type = \?, content = \?, updated_at = UTC_TIMESTAMP\(\)/);
    expect(execute.mock.calls[2][1]).toEqual(['profile.name', 'Tên mới', '42', '12']);
    expect(execute.mock.calls[3][1]).toEqual(['42', '12']);
  });

  it.each([
    [[], 404],
    [[{ ...current, content: 'other' }], 409],
    [[{ ...current, memory_type: 'profile.residence' }], 409],
  ])('blocks absent/inactive or stale rows without an update', async (rows, status) => {
    const { transaction, execute } = setup(rows);
    await expect(transaction.updateSelectiveMemory(binding)).rejects.toMatchObject({ status });
    expect(execute).toHaveBeenCalledTimes(1);
  });

  it.each([
    [' TÊN   MỚI ', 'MEMORY_UPDATE_DUPLICATE'], ['different', 'MEMORY_UPDATE_HASH_COLLISION'],
  ])('blocks hash reuse on another active row before update', async (content, message) => {
    const { transaction, execute } = setup([current], [{ content }]);
    await expect(transaction.updateSelectiveMemory({ ...binding, newType: 'habit.item.0123456789abcdef' }))
      .rejects.toMatchObject({ message, status: 409 });
    expect(execute).toHaveBeenCalledTimes(2);
  });

  it('does not report success when write affected no row or readback mismatched', async () => {
    const lost = setup([current], [], { affectedRows: 0 });
    await expect(lost.transaction.updateSelectiveMemory(binding)).rejects.toMatchObject({ status: 409 });
    const mismatch = setup([current], [], { affectedRows: 1 }, [{ ...saved, content: 'mismatch' }]);
    await expect(mismatch.transaction.updateSelectiveMemory(binding)).rejects.toMatchObject({ status: 500 });
  });
});
