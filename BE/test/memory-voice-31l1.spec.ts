import { ConfigService } from '@nestjs/config';
import { createHmac } from 'node:crypto';
import { MemoryConfirmationService } from '../src/modules/devices/memory-confirmation.service';
import { MemoryUpdateConfirmationBinding } from '../src/modules/devices/memory-update-confirmation';
import { OwnershipTransaction } from '../src/modules/devices/ownership.repository';
import { habitDetails } from '../src/modules/personal-assistant/habit-details';

it('normalizes explicit habit details without guessing missing times', () => {
  expect(habitDetails('Thiền lúc 6 giờ sáng hằng ngày')).toMatchObject({
    activity:'Thiền', time:'06:00', period:'MORNING', frequency:'DAILY'
  });
  expect(habitDetails('Đi bộ buổi chiều')).toMatchObject({period:'AFTERNOON',time:null});
  expect(habitDetails('Đọc sách lúc 8 giờ').time).toBeNull();
  expect(habitDetails('Tập lúc 07:00 và 18:00').time).toBeNull();
  expect(habitDetails('Học lúc 8 giờ 15 tối mỗi tuần').time).toBe('20:15');
});

const secret = 'isolated-memory-unit-secret';
const binding: MemoryUpdateConfirmationBinding = {operation:'memory.update', ownerId:'9', deviceId:'4',
  memoryId:'10', expectedType:'profile.residence', expectedContent:'Đà Nẵng',newType:'profile.residence',newContent:'Huế',
  expectedUpdatedAt:'2026-12-01T00:00:00.000Z'};
function proof(value:MemoryUpdateConfirmationBinding) {
  return createHmac('sha256',secret).update(JSON.stringify(value,Object.keys(value).sort())).digest('base64url');
}
describe('device Memory confirmation snapshot and expiry',()=>{
  it.each([-1000,301000])('rejects expired or excessive expiry (%s)',async offset=>{
    const service=new MemoryConfirmationService({get:()=>secret} as unknown as ConfigService);
    const value={...binding,expiresAt:new Date(Date.now()+offset).toISOString()};
    expect(await service.verifyAndConsume(proof(value),value)).toBe(false);
  });
  it('binds owner/device/snapshot and consumes an accepted proof once',async()=>{
    const service=new MemoryConfirmationService({get:()=>secret} as unknown as ConfigService);
    const value={...binding,expiresAt:new Date(Date.now()+120000).toISOString()};
    expect(await service.verifyAndConsume(proof(value),{...value,ownerId:'10'})).toBe(false);
    expect(await service.verifyAndConsume(proof(value),{...value,deviceId:'5'})).toBe(false);
    expect(await service.verifyAndConsume(proof(value),value)).toBe(true);
    expect(await service.verifyAndConsume(proof(value),value)).toBe(false);
  });
  it('checks updated_at under the same mutation transaction before writing',async()=>{
    const execute=jest.fn().mockResolvedValue([[{memory_type:binding.expectedType,content:binding.expectedContent,
      updated_at:new Date('2026-12-02T00:00:00.000Z')}]]);
    const tx=Object.create(OwnershipTransaction.prototype) as OwnershipTransaction;
    Object.assign(tx,{connection:{execute}});
    await expect(tx.updateSelectiveMemory(binding)).rejects.toMatchObject({status:409});
    expect(execute).toHaveBeenCalledTimes(1);
  });
  it('replaces stale habit clock metadata in the existing update',async()=>{
    const kind='habit.item.0123456789abcdef';
    const execute=jest.fn().mockResolvedValueOnce([[{memory_type:kind,content:'thức dậy lúc 06:00'}]])
      .mockResolvedValueOnce([[]]).mockResolvedValueOnce([{affectedRows:1}])
      .mockResolvedValueOnce([[{id:'10',memory_type:kind,content:'thức dậy lúc 07:00'}]]);
    const tx=Object.create(OwnershipTransaction.prototype) as OwnershipTransaction;
    Object.assign(tx,{connection:{execute}});
    await tx.updateSelectiveMemory({...binding,expectedUpdatedAt:undefined,expectedType:kind,newType:kind,
      expectedContent:'thức dậy lúc 06:00',newContent:'thức dậy lúc 07:00'});
    expect(execute.mock.calls[2][0]).toContain('habit_time = ?, habit_period = NULL');
    expect(execute.mock.calls[2][1]).toContain('07:00');
  });
});
