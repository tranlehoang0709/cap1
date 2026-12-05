import { createHash } from 'node:crypto';
import { ConflictException } from '@nestjs/common';
import { eventSeriesRow,expandRecurringEvents,originalOccurrence,occurrenceExceptions,projectSeries } from '../src/modules/personal-assistant/recurrence';
import { executeVoiceMutation,updateConflictSnapshot,verifyConfirmationProof } from '../src/modules/calendar/voice-mutation';
import { insertScheduledReminder,boundReminderEvent,reminderStartSql,reminderBindingSql } from '../src/modules/calendar/reminder-storage';
import { PersonalAssistantRepository } from '../src/modules/personal-assistant/personal-assistant.repository';
import { CalendarConfirmationService } from '../src/modules/calendar/confirmation.service';
import { recordReminderReceipt } from '../src/modules/calendar/reminder-receipt';

const at=(day:number,h=9,m=0)=>new Date(Date.UTC(2030,11,day,h,m));
const original=at(11).toISOString(),other=at(12).toISOString();
function fixture() {
  const event:any={id:'21',user_id:'7',title:'Course',start_at:at(10),end_at:at(10,10),timezone:'UTC',status:'scheduled',
    recurrence_rule:'FREQ=DAILY;COUNT=3',recurrence_exceptions:{version:1,overrides:{},bindings:{
      '31':{original_start_at:original,delivery_ids:['41','42']},'32':{original_start_at:other,delivery_ids:['43','44']}}},voice_mutation_receipts:{}};
  const reminders:any[]=[{id:'31',user_id:'7',event_id:'21',remind_at:at(11,8,50),advance_minutes:10,status:'scheduled'},
    {id:'32',user_id:'7',event_id:'21',remind_at:at(12,8,40),advance_minutes:20,status:'disabled'}];
  const deliveries:any[]=[['41','31','WEB'],['42','31','VOICE'],['43','32','WEB'],['44','32','VOICE']].map(([id,reminder_id,delivery_channel])=>
    ({id,reminder_id,delivery_channel,device_id:delivery_channel==='VOICE'?'9':null,status:reminder_id==='32'?'cancelled':'pending',attempt_count:0}));
  const version=()=>createHash('sha256').update(JSON.stringify(event)).digest('hex');
  const conn:any={beginTransaction:jest.fn(),commit:jest.fn(),rollback:jest.fn(),release:jest.fn(),
    execute:jest.fn(async(sql:string,p:any[])=>{
      sql=sql.trim();
      if(sql.startsWith('SELECT id FROM users'))return [[{id:'7'}]];
      if(sql.startsWith('INSERT INTO personal_reminders') || sql.includes('INSERT INTO personal_reminders'))return [{insertId:'33'}];
      if(sql.includes('INSERT INTO reminder_deliveries'))return [{insertId:String(45+conn.execute.mock.calls.filter((c:any)=>c[0].includes('INSERT INTO reminder_deliveries')).length-1)}];
      if(sql.startsWith('UPDATE personal_events SET recurrence_exceptions=')){event.recurrence_exceptions=JSON.parse(p[0]);return [{affectedRows:1}];}
      if(sql.startsWith('UPDATE personal_reminders SET remind_at=')){reminders.find(r=>r.id===p[1]).remind_at=p[0];return [{affectedRows:1}];}
      if(sql.startsWith('UPDATE reminder_deliveries SET status')) {
        if(sql.includes("status='queued'")){const d=deliveries.find(d=>d.id===p[0]);d.status='queued';d.attempt_count++;}
        if(sql.includes("status = 'acknowledged'")){const d=deliveries.find(d=>d.id===p[1]);d.status='acknowledged';d.acknowledged_at=p[0];}
        return [{affectedRows:1}];
      }
      if(sql.includes('FROM personal_events'))return [[{...event,version:version()}]];
      if(sql.includes('FROM personal_reminders'))return [reminders];
      if(sql.includes('FROM reminder_deliveries') && !sql.includes('JOIN personal_reminders'))return [deliveries.filter(d=>d.reminder_id===p[0])];
      if(sql.includes('JOIN personal_reminders')) {
        if(sql.includes('SELECT d.status')) {
          const d=deliveries.find(d=>d.id===p[2] && d.reminder_id===p[1]);return [d?[d]:[]];
        }
        if(sql.includes('UPDATE reminder_deliveries d')) {
          const d=deliveries.find(d=>d.id===p[0] && d.reminder_id===p[1] && d.status==='queued');
          if(d)d.status='delivered';return [{affectedRows:d?1:0}];
        }
        const voice=p.length>1,queued=voice && p[2]==='queued';
        const d=deliveries.find(d=>d.delivery_channel===(voice?'VOICE':'WEB') && d.status===(queued?'queued':'pending') &&
          reminders.find(r=>r.id===d.reminder_id)?.status==='scheduled');
        if(!d)return [[]];
        const r=reminders.find(r=>r.id===d.reminder_id),bound=boundReminderEvent(event,r.id,d.id);
        return [[{...event,id:r.id,reminder_id:r.id,delivery_id:d.id,message:bound.title,
          anchor_start_at:event.start_at,start_at:new Date(bound.start_at),checked_at:new Date()}]];
      }
      if(sql.includes('SELECT UTC_TIMESTAMP()'))return [[{acknowledged_at:new Date()}]];
      throw new Error('Unhandled mock SQL '+sql);
    }),query:jest.fn(async(sql:string,p:any[])=>{
      const single=sql.startsWith('UPDATE personal_events SET recurrence_exceptions=');
      event.recurrence_exceptions=JSON.parse(p[single?0:3]);
      if(!single){event.title=p[0];if(p[1]!=null)event.description=p[1];if(p[2]!=null)event.location=p[2];}
      const key=p[single?1:4].match(/"([a-f0-9]+)"/)[1];event.voice_mutation_receipts[key]={payload_hash:p[single?6:9]};
      return [{affectedRows:1}];
    })};
  const pool:any={getConnection:async()=>conn,execute:conn.execute};
  const change=async(scope:'single'|'series',hour:number,policy?:'keep'|'apply')=>{
    const start=scope==='single'?at(11,hour):at(10,hour),end=new Date(start.getTime()+3600000);
    const changes={exceptionsPolicy:policy};
    const snapshot=await updateConflictSnapshot(conn,'7','21',start,end,scope,false,scope==='single'?original:undefined,changes);
    const mutation={userId:'7',deviceId:'9',sessionId:'s',operation:'update' as const,operationId:'op'+conn.query.mock.calls.length,eventId:'21',
      title:event.title,timezone:'UTC',expectedVersion:version(),conflictVersion:snapshot.conflict_version,allowConflict:snapshot.has_conflict,
      editScope:scope,occurrenceStart:scope==='single'?original:undefined,exceptionsPolicy:policy,startsAt:start.toISOString(),endsAt:end.toISOString()};
    await executeVoiceMutation(pool,mutation);return mutation;
  };
  return {event,reminders,deliveries,conn,pool,change,version};
}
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
