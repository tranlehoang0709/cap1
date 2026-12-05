import { createHash } from 'node:crypto';
import { ConflictException } from '@nestjs/common';
import { eventSeriesRow,expandRecurringEvents,originalOccurrence,occurrenceExceptions,projectSeries } from '../src/modules/personal-assistant/recurrence';
import { executeVoiceMutation,updateConflictSnapshot,verifyConfirmationProof } from '../src/modules/calendar/voice-mutation';
import { insertScheduledReminder,boundReminderEvent,reminderStartSql,reminderBindingSql } from '../src/modules/calendar/reminder-storage';
import { PersonalAssistantRepository } from '../src/modules/personal-assistant/personal-assistant.repository';
import { CalendarConfirmationService } from '../src/modules/calendar/confirmation.service';
import { recordReminderReceipt } from '../src/modules/calendar/reminder-receipt';

import {at,original,other,fixture} from './fixtures/recurring-store';
beforeEach(()=>{jest.useFakeTimers();jest.setSystemTime(at(10,0));});
afterEach(()=>jest.useRealTimers());

it('moves a bound occurrence twice and updates only its reminder; WEB/VOICE IDs and other configuration remain stable',async()=>{
  const f=fixture(),before=structuredClone(f.reminders[1]),ids=f.deliveries.map(d=>d.id);
  await f.change('single',11);expect(f.reminders[0].remind_at).toEqual(at(11,10,50));
  const mutation=await f.change('single',13);expect(f.reminders[0].remind_at).toEqual(at(11,12,50));
  expect(f.reminders[1]).toEqual(before);expect(f.deliveries.map(d=>d.id)).toEqual(ids);
  expect(Object.keys(f.event.recurrence_exceptions.overrides)).toEqual([original]);
  expect(await executeVoiceMutation(f.pool,mutation)).toEqual({id:'21',replay:true});
  expect(f.conn.query).toHaveBeenCalledTimes(2);
});
it.each(['keep','apply'] as const)('updates whole series using %s while keeping original occurrence and delivery identities',async policy=>{
  const f=fixture();await f.change('single',11);
  await expect(f.change('series',13)).rejects.toMatchObject({response:expect.objectContaining({code:'RECURRENCE_POLICY_REQUIRED'})});
  await f.change('series',13,policy);
  const expanded=expandRecurringEvents([eventSeriesRow(f.event)],at(9,0),at(14,0));
  expect(expanded).toHaveLength(3);expect(expanded[1].original_start_at).toBe(original);
  expect(expanded[1].start_at).toBe(at(11,policy==='keep'?11:13).toISOString());
  expect(expanded[2].start_at).toBe(at(12,13).toISOString());
  expect(f.reminders[0].remind_at).toEqual(at(11,policy==='keep'?10:12,50));
  expect(f.reminders[1]).toMatchObject({status:'disabled',remind_at:at(12,12,40)});
  expect(f.event.start_at).toEqual(at(10));expect(f.event.recurrence_exceptions.bindings['31'].delivery_ids).toEqual(['41','42']);
});
it('keeps the same origin and bindings when an occurrence is moved again after a whole-series edit',async()=>{
  const f=fixture();await f.change('single',11);await f.change('series',13,'keep');
  const otherReminder=structuredClone(f.reminders[1]);
  await f.change('single',15);
  expect(f.event.recurrence_exceptions.series.start_at).toBe(at(10,13).toISOString());
  expect(f.event.recurrence_exceptions.overrides[original].start_at).toBe(at(11,15).toISOString());
  expect(f.event.recurrence_exceptions.bindings['31']).toEqual({original_start_at:original,delivery_ids:['41','42']});
  expect(f.reminders[0].remind_at).toEqual(at(11,14,50));expect(f.reminders[1]).toEqual(otherReminder);
  expect(expandRecurringEvents([eventSeriesRow(f.event)],at(9,0),at(14,0))).toHaveLength(3);
});
it('creates bindings only for a newly and explicitly selected occurrence reminder',async()=>{
  const f=fixture();delete f.event.recurrence_exceptions.bindings['31'];
  await insertScheduledReminder(f.conn,{user_id:'7',task_id:null,event_id:'21',occurrence_start:original,
    remind_at:at(11,8,50),timezone:'UTC',message:'Course',channel:'BOTH',device_id:'9',advance_minutes:10});
  expect(f.event.recurrence_exceptions.bindings['33']).toEqual({original_start_at:original,delivery_ids:['45','46']});
  expect(f.event.recurrence_exceptions.bindings['31']).toBeUndefined();
  await expect(f.change('single',11)).rejects.toMatchObject({response:expect.objectContaining({code:'REMINDER_OCCURRENCE_UNBOUND'})});
});
it('never resets attempted or queued deliveries when moving a bound occurrence',async()=>{
  const f=fixture();f.deliveries[1].status='queued';f.deliveries[1].attempt_count=1;
  await expect(f.change('single',11)).rejects.toMatchObject({response:expect.objectContaining({code:'REMINDER_DELIVERY_UNCERTAIN'})});
  expect(f.conn.query).not.toHaveBeenCalled();
});
it('preserves completed delivery history without replay when the event is moved',async()=>{
  const f=fixture(),due=f.reminders[0].remind_at;
  for(const d of f.deliveries.filter(d=>d.reminder_id==='31')){d.status='delivered';d.attempt_count=1;d.delivered_at=at(11,8,50);}
  const history=structuredClone(f.deliveries);
  await f.change('single',11);
  expect(f.reminders[0].remind_at).toEqual(due);expect(f.deliveries).toEqual(history);
});
it('WEB and VOICE claim the same bound occurrence independently, ready/receipt retain its IDs, no second claim',async()=>{
  const f=fixture();await f.change('single',13);jest.setSystemTime(at(11,12,50));
  const repo=new PersonalAssistantRepository(f.pool);
  const web=await repo.claimWebReminderDeliveries('7'),voice=await repo.voiceReminderDelivery('7','9');
  expect(web[0]).toMatchObject({id:'31',delivery_id:'41',starts_at:at(11,13).toISOString()});
  expect(voice).toMatchObject({reminder_id:'31',delivery_id:'42',starts_at:at(11,13).toISOString()});
  expect(await repo.voiceReminderDelivery('7','9')).toBeNull();
  expect(await repo.voiceReminderDelivery('7','9',{delivery:'42',reminder:'31'})).not.toBeNull();
  expect(await repo.completeVoiceReminderDelivery('7','9','42','31')).toBe(true);
  expect(await repo.completeVoiceReminderDelivery('7','9','42','31')).toBe(false);
  const receipt=await recordReminderReceipt(f.conn,'7','31','42','9');expect(receipt.deliveryId).toBe('42');
  const sql=f.conn.execute.mock.calls.map((c:any)=>c[0]).join('\n');
  expect(sql).toContain(reminderStartSql);expect(sql).toContain(reminderBindingSql);
});
it('confirmation proof binds exception policy; no policy or another policy cannot reuse it',()=>{
  const service=new CalendarConfirmationService({get:()=> 'secret'} as any);
  const payload={event_id:'21',idempotency_key:'op',edit_scope:'series',exceptions_policy:'keep'};
  const pending=service.prepare({userId:'7',deviceId:'9',sessionId:'s',operation:'update',payload});
  const proof=service.confirm(pending.pending_id,'7','9','s',payload,'event.update').confirmation_proof;
  const mutation={userId:'7',deviceId:'9',sessionId:'s',operation:'update' as const,operationId:'op',eventId:'21',editScope:'series' as const,exceptionsPolicy:'keep' as const};
  expect(()=>verifyConfirmationProof(proof,mutation,'secret')).not.toThrow();
  expect(()=>verifyConfirmationProof(proof,{...mutation,exceptionsPolicy:'apply'},'secret')).toThrow();
});
it('rejects malformed and duplicate server binding identities',()=>{
  expect(()=>occurrenceExceptions({version:1,overrides:{},bindings:{'31':{original_start_at:original,delivery_ids:['41','41']}}})).toThrow();
});
