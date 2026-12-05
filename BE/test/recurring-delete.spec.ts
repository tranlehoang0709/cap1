import { ConflictException } from '@nestjs/common';
import { fixture,at,original,other } from './fixtures/recurring-store';
import { executeVoiceMutation,executeCalendarDelete,verifyConfirmationProof } from '../src/modules/calendar/voice-mutation';
import { eventSeriesRow,expandRecurringEvents,originalOccurrence } from '../src/modules/personal-assistant/recurrence';
import { CalendarRepository } from '../src/modules/calendar/calendar.repository';
import { PersonalAssistantRepository } from '../src/modules/personal-assistant/personal-assistant.repository';
import { planningOccurrences } from '../src/modules/calendar/planning-occurrences';
import { CalendarConfirmationService } from '../src/modules/calendar/confirmation.service';
import { recordReminderReceipt } from '../src/modules/calendar/reminder-receipt';

beforeEach(()=>{jest.useFakeTimers();jest.setSystemTime(at(10,0));});
afterEach(()=>jest.useRealTimers());
async function remove(f:ReturnType<typeof fixture>,scope:'single'|'series',key='delete-key') {
  const mutation={userId:'7',deviceId:'9',sessionId:'s',operation:'delete' as const,operationId:key,eventId:'21',
    expectedVersion:f.version(),editScope:scope,occurrenceStart:scope==='single'?original:undefined};
  return {mutation,result:await executeVoiceMutation(f.pool,mutation)};
}

it('cancels exactly one original occurrence and its pending WEB/VOICE deliveries',async()=>{
  const f=fixture(),otherReminder=structuredClone(f.reminders[1]),otherDeliveries=structuredClone(f.deliveries.slice(2));
  await remove(f,'single');
  expect(f.event.deleted_at).toBeUndefined();expect(f.event.recurrence_exceptions.overrides[original].cancelled).toBe(true);
  const expanded=expandRecurringEvents([eventSeriesRow(f.event)],at(9,0),at(14,0));
  expect(expanded.map(o=>o.original_start_at)).toEqual([at(10).toISOString(),other]);
  expect(f.reminders[0].status).toBe('cancelled');expect(f.deliveries.slice(0,2).map(d=>d.status)).toEqual(['cancelled','cancelled']);
  expect(f.reminders[1]).toEqual(otherReminder);expect(f.deliveries.slice(2)).toEqual(otherDeliveries);
});
it('cancels a moved occurrence using the original key, not its replacement time',async()=>{
  const f=fixture();await f.change('single',13);await remove(f,'single');
  expect(Object.keys(f.event.recurrence_exceptions.overrides)).toEqual([original]);
  expect(f.event.recurrence_exceptions.overrides[original]).toMatchObject({start_at:at(11,13).toISOString(),cancelled:true});
  expect(f.event.recurrence_exceptions.bindings['31'].original_start_at).toBe(original);
});
it('cancels an occurrence without fabricating a missing end time',async()=>{
  const f=fixture();f.event.end_at=null;
  await remove(f,'single');
  const patch=f.event.recurrence_exceptions.overrides[original];
  expect(patch.cancelled).toBe(true);expect(patch.end_at).toBeUndefined();
  expect(originalOccurrence(eventSeriesRow(f.event),original).end_at).toBeNull();
  expect(expandRecurringEvents([eventSeriesRow(f.event)],at(9,0),at(14,0))).toHaveLength(2);
});
it('Calendar, Planning, Website and conflict checks all suppress a cancelled occurrence',async()=>{
  const f=fixture();await f.change('single',13);await remove(f,'single');
  const calendar=new CalendarRepository(f.pool);
  expect(await calendar.listEvents('7',at(11,0),at(12,0),true)).toEqual([]);
  expect((await calendar.voiceCreateConflict('7',at(11,13),at(11,14))).has_conflict).toBe(false);
  expect(planningOccurrences([{...f.event,starts_at:f.event.start_at,ends_at:f.event.end_at}],at(11,0),at(12,0)).occurrences).toEqual([]);
  const website=await new PersonalAssistantRepository(f.pool).listEvents('7',{page:1,limit:20,from:at(9,0),to:at(14,0)});
  expect(website.items).toHaveLength(2);expect(website.items.every(o=>o.original_start_at!==original)).toBe(true);
  expect(originalOccurrence(eventSeriesRow(f.event),original).status).toBe('cancelled');
});
it('soft deletes a whole series with overrides, cancels its unissued reminders, preserves task/plan links and history',async()=>{
  const f=fixture();await f.change('single',13);f.event.plan_id='99';
  f.deliveries[0].status='delivered';f.deliveries[0].attempt_count=1;f.deliveries[0].delivered_at=at(11,8,50);
  const history=structuredClone(f.deliveries[0]);await remove(f,'series');
  expect(f.event.deleted_at).toBeTruthy();expect(f.event.status).toBe('cancelled');expect(f.event.plan_id).toBe('99');
  expect(expandRecurringEvents([eventSeriesRow(f.event)],at(9,0),at(14,0))).toEqual([]);
  expect(f.deliveries[0]).toEqual(history);expect(f.deliveries[1].status).toBe('cancelled');
  expect(f.reminders.map(r=>r.status)).toEqual(['cancelled','cancelled']);
  expect(f.event.recurrence_exceptions.overrides[original].start_at).toBe(at(11,13).toISOString());
  const writes=[...f.conn.execute.mock.calls,...f.conn.query.mock.calls].map((c:any)=>c[0]).filter((s:string)=>s.startsWith('UPDATE')||s.startsWith('DELETE'));
  expect(writes.join()).not.toMatch(/personal_tasks|personal_plans|DELETE FROM/);
});
it('preserves queued delivery evidence, blocks ready/new claim, and still accepts a real late playback completion',async()=>{
  const f=fixture();f.deliveries[1].status='queued';f.deliveries[1].attempt_count=1;
  const outcome=await remove(f,'single');expect(outcome.result.queued_deliveries).toBe(1);
  expect(f.deliveries[1]).toMatchObject({status:'queued',attempt_count:1});
  const repo=new PersonalAssistantRepository(f.pool);
  expect(await repo.voiceReminderDelivery('7','9',{delivery:'42',reminder:'31'})).toBeNull();
  expect(await repo.claimWebReminderDeliveries('7')).toEqual([]);
  expect(await repo.completeVoiceReminderDelivery('7','9','42','31')).toBe(true);
  expect(await repo.completeVoiceReminderDelivery('7','9','42','31')).toBe(false);
  expect((await recordReminderReceipt(f.conn,'7','31','42','9')).status).toBe('acknowledged');
});
it('same mutation key replays without another cancellation or write',async()=>{
  const f=fixture(),first=await remove(f,'single');const writes=f.conn.query.mock.calls.length;
  const statuses=structuredClone(f.deliveries);
  expect(await executeVoiceMutation(f.pool,first.mutation)).toMatchObject({id:'21',replay:true});
  expect(f.conn.query).toHaveBeenCalledTimes(writes);expect(f.deliveries).toEqual(statuses);
});
it('does not guess or cancel an active unbound legacy reminder for a single occurrence',async()=>{
  const f=fixture();delete f.event.recurrence_exceptions.bindings['32'];const before=structuredClone(f.reminders);
  f.reminders[1].status='scheduled';f.deliveries[2].status='pending';before[1].status='scheduled';
  await expect(remove(f,'single')).rejects.toMatchObject({response:expect.objectContaining({code:'REMINDER_OCCURRENCE_UNBOUND'})});
  expect(f.reminders).toEqual(before);expect(f.event.recurrence_exceptions.overrides).toEqual({});
  expect(f.conn.query).not.toHaveBeenCalled();expect(f.conn.rollback).toHaveBeenCalled();
  await expect(remove(f,'series')).resolves.toBeDefined();
});
it('rejects foreign owner, missing scope, moved-time-as-original and stale version before mutation',async()=>{
  const f=fixture();await f.change('single',13);const count=f.conn.query.mock.calls.length;
  const mutation={userId:'7',deviceId:'9',sessionId:'s',operation:'delete' as const,operationId:'k',eventId:'21',expectedVersion:f.version()};
  await expect(executeVoiceMutation(f.pool,{...mutation,userId:'other',editScope:'series'})).rejects.toThrow(ConflictException);
  await expect(executeVoiceMutation(f.pool,mutation)).rejects.toThrow();
  await expect(executeVoiceMutation(f.pool,{...mutation,editScope:'single',occurrenceStart:at(11,13).toISOString()})).rejects.toThrow(ConflictException);
  await expect(executeVoiceMutation(f.pool,{...mutation,editScope:'single',occurrenceStart:original,expectedVersion:'stale'})).rejects.toThrow(ConflictException);
  expect(f.conn.query).toHaveBeenCalledTimes(count);
});
it('existing confirmation proof binds scope, original key, owner, session and device',()=>{
  const service=new CalendarConfirmationService({get:()=> 'secret'} as any);
  const payload={event_id:'21',idempotency_key:'key',edit_scope:'single',occurrence_start:original};
  const p=service.prepare({userId:'7',deviceId:'9',sessionId:'s',operation:'delete',payload});
  expect(()=>service.confirm(p.pending_id,'7','other','s',payload,'event.delete')).toThrow();
  const proof=service.confirm(p.pending_id,'7','9','s',payload,'event.delete').confirmation_proof;
  const mutation={userId:'7',deviceId:'9',sessionId:'s',operation:'delete' as const,operationId:'key',eventId:'21',editScope:'single' as const,occurrenceStart:original};
  expect(()=>verifyConfirmationProof(proof,mutation,'secret')).not.toThrow();
  expect(()=>verifyConfirmationProof(proof,{...mutation,editScope:'series',occurrenceStart:undefined},'secret')).toThrow();
  expect(()=>verifyConfirmationProof(proof,{...mutation,sessionId:'other'},'secret')).toThrow();
});
it('whole-series UPDATE does not revive a cancelled occurrence',async()=>{
  const f=fixture();await remove(f,'single');await f.change('series',13);
  expect(f.event.recurrence_exceptions.overrides[original].cancelled).toBe(true);
  expect(expandRecurringEvents([eventSeriesRow(f.event)],at(9,0),at(14,0))).toHaveLength(2);
});
it('website preview is read only; its existing delete path shares scope storage and verifies readback',async()=>{
  const f=fixture();
  const preview=await executeCalendarDelete(f.pool,'7','21','single',original,f.version(),true);
  expect(preview.success).toBe(true);expect(f.reminders[0].status).toBe('scheduled');
  const result=await new PersonalAssistantRepository(f.pool).deleteEventScope('7','21','single',original,f.version());
  expect(result).toMatchObject({success:true,id:'21',scope:'single',occurrence_start:original});
  expect(f.event.recurrence_exceptions.overrides[original].cancelled).toBe(true);
});
