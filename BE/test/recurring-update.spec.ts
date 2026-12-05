import { ConflictException, ForbiddenException } from '@nestjs/common';
import { createConflictSnapshot, executeVoiceMutation, updateConflictSnapshot, verifyConfirmationProof, payloadHash } from '../src/modules/calendar/voice-mutation';
import { createHash } from 'node:crypto';
import { eventReminderChanges } from '../src/modules/calendar/reminder-storage';
import { CalendarConfirmationService } from '../src/modules/calendar/confirmation.service';
import { CalendarService } from '../src/modules/calendar/calendar.service';

const at=(day:number,hour=9)=>new Date(Date.UTC(2030,11,day,hour));
function fixture(count=10) {
  const event:any={id:'21',title:'Lesson',description:'old',location:'A',start_at:at(10),end_at:at(10,10),
    timezone:'UTC',status:'scheduled',recurrence_rule:`FREQ=DAILY;COUNT=${count}`,version:'a'.repeat(64)};
  const rows:any[]=[event], reminders:any[]=[], deliveries:any[]=[];
  const connection:any={beginTransaction:jest.fn(),commit:jest.fn(),rollback:jest.fn(),release:jest.fn(),
    execute:jest.fn(async(sql:string,args:any[])=>{
      if(sql.startsWith('SELECT id FROM users'))return [[{id:'7'}]];
      if(sql.includes('voice_mutation_receipts') && sql.includes('WHERE id=?'))return [[{...event,voice_mutation_receipts:{}}]];
      if(sql.startsWith('SELECT start_at'))return [[event]];
      if(sql.includes('FROM personal_events'))return [rows];
      if(sql.includes('FROM personal_reminders'))return [reminders];
      if(sql.includes('FROM reminder_deliveries'))return [deliveries.filter(d=>d.reminder_id===args[0])];
      return [{affectedRows:1}];
    }),query:jest.fn(async()=>[{affectedRows:1}])};
  return {event,rows,reminders,deliveries,connection,pool:{getConnection:async()=>connection} as any};
}
beforeEach(()=>{jest.useFakeTimers();jest.setSystemTime(new Date('2026-12-03T00:00:00Z'));});
afterEach(()=>jest.useRealTimers());

describe('PA01/PA14 runtime recurring update',()=>{
  it.each([0,3,4])('counts %i conflicting occurrences once out of ten',async count=>{
    const {connection,rows}=fixture();
    for(let i=0;i<count;i++)for(let duplicate=0;duplicate<2;duplicate++)rows.push({
      id:String(100+i*2+duplicate),start_at:at(10+i,11),end_at:at(10+i,12),status:'scheduled',version:'v'});
    const result=await updateConflictSnapshot(connection,'7','21',at(10,11),at(10,12),'series');
    expect(result).toMatchObject({total_occurrences:10,conflicting_occurrences:count,
      conflict_ratio:count/10,suggest_alternative:count>3,has_conflict:count>0});
    expect(connection.execute.mock.calls[0][0]).toContain('user_id=?');
    expect(connection.execute.mock.calls[0][1]).toEqual(['7']);
  });
  it('excludes the same occurrence but detects other proposed occurrences that overlap it',async()=>{
    const {connection}=fixture(3);
    expect((await updateConflictSnapshot(connection,'7','21',at(10),at(10,10),'series')).has_conflict).toBe(false);
    expect((await updateConflictSnapshot(connection,'7','21',at(10),at(11,10),'series')).conflicting_occurrences).toBe(3);
  });
  it('expands existing neighbouring recurring events using the existing recurrence engine',async()=>{
    const {connection,rows}=fixture(4);
    rows.push({id:'22',start_at:at(11,11),end_at:at(11,12),status:'scheduled',version:'b',
      recurrence_rule:'FREQ=DAILY;COUNT=2',timezone:'UTC'});
    expect((await updateConflictSnapshot(connection,'7','21',at(10,11),at(10,12),'series')).conflicting_occurrences).toBe(2);
  });
  it.each([undefined,'single'])('fails closed for missing/single scope: %s',async scope=>{
    const {connection}=fixture();
    await expect(updateConflictSnapshot(connection,'7','21',at(10),at(10,10),scope)).rejects.toThrow(ConflictException);
    expect(connection.query).not.toHaveBeenCalled();
  });
  it('blocks unbounded or unsupported exception representations without changing the series',async()=>{
    const {connection,event}=fixture();event.recurrence_rule='FREQ=DAILY';
    await expect(updateConflictSnapshot(connection,'7','21',at(10),at(10,10),'series')).rejects.toThrow(ConflictException);
    event.recurrence_rule='FREQ=DAILY;COUNT=3';event.recurrence_exceptions={unknown:true};
    await expect(updateConflictSnapshot(connection,'7','21',at(10),at(10,10),'series')).rejects.toThrow(ConflictException);
  });
  it('supports a standalone event and rejects another owner target',async()=>{
    const {connection,event}=fixture();event.recurrence_rule=null;
    expect((await updateConflictSnapshot(connection,'7','21',at(10),at(10,10))).total_occurrences).toBe(1);
    await expect(updateConflictSnapshot(connection,'7','99',at(10),at(10,10))).rejects.toThrow(ConflictException);
  });
  it('closes the legacy unscoped update route for recurring targets',async()=>{
    const {event}=fixture();const repository:any={findEvent:async()=>event,updateEvent:jest.fn()};
    await expect(new CalendarService(repository).updateEvent({id:'7'} as any,'21',{title:'Other'})).rejects.toThrow(ConflictException);
    expect(repository.updateEvent).not.toHaveBeenCalled();
  });
  it('commits field changes and reminder synchronisation in one transaction, preserving recurrence',async()=>{
    const {connection,pool,event,reminders,deliveries}=fixture();
    event.recurrence_exceptions={version:1,overrides:{},bindings:{'31':{original_start_at:at(10).toISOString(),delivery_ids:['41','42']}}};
    reminders.push({id:'31',remind_at:at(10,8),advance_minutes:60,status:'scheduled'});
    deliveries.push({id:'41',reminder_id:'31',delivery_channel:'WEB',status:'pending',attempt_count:0},
      {id:'42',reminder_id:'31',delivery_channel:'VOICE',status:'pending',attempt_count:0});
    const snapshot=await updateConflictSnapshot(connection,'7','21',at(10,11),at(10,12),'series');
    await executeVoiceMutation(pool,{userId:'7',deviceId:'9',sessionId:'s',operation:'update',operationId:'op',eventId:'21',
      expectedVersion:event.version,conflictVersion:snapshot.conflict_version,allowConflict:false,editScope:'series',
      startsAt:at(10,11).toISOString(),endsAt:at(10,12).toISOString(),title:'New',description:'New description',location:'B'});
    expect(connection.commit).toHaveBeenCalledTimes(1);expect(connection.rollback).not.toHaveBeenCalled();
    const write=connection.query.mock.calls[0];expect(write[0]).toContain('location=COALESCE');
    expect(write[1].slice(0,3)).toEqual(['New','New description','B']);
    expect(write[1].slice(-2)).toEqual(['21','7']);
    expect(write[0]).not.toContain('recurrence_rule=');
    const deliverySql=connection.execute.mock.calls.find((c:any)=>c[0].includes("SET status='pending'"));
    expect(deliverySql[0]).toContain('attempt_count=0');expect(deliverySql[0]).not.toContain('INSERT');
  });
  it('rolls back when conflicts change between confirmation and mutation',async()=>{
    const {connection,pool,event}=fixture();
    await expect(executeVoiceMutation(pool,{userId:'7',deviceId:'9',sessionId:'s',operation:'update',operationId:'op',eventId:'21',
      expectedVersion:event.version,conflictVersion:'wrong',editScope:'series',startsAt:at(10).toISOString(),endsAt:at(10,10).toISOString()}))
      .rejects.toThrow(ConflictException);
    expect(connection.rollback).toHaveBeenCalledTimes(1);expect(connection.query).not.toHaveBeenCalled();
  });
  it('returns a verified idempotent replay without rescheduling reminders or writing again',async()=>{
    const {connection,pool,event}=fixture();
    const mutation={userId:'7',deviceId:'9',sessionId:'s',operation:'update' as const,operationId:'op',eventId:'21',
      expectedVersion:event.version,editScope:'series' as const,startsAt:at(10).toISOString(),endsAt:at(10,10).toISOString()};
    const key=createHash('sha256').update('update:op').digest('hex');
    const execute=connection.execute.getMockImplementation();
    connection.execute.mockImplementation(async(sql:string,args:any[])=>sql.includes('voice_mutation_receipts') && sql.includes('WHERE id=?')
      ? [[{...event,voice_mutation_receipts:{[key]:{payload_hash:payloadHash(mutation)}}}]] : execute(sql,args));
    expect(await executeVoiceMutation(pool,mutation)).toEqual({id:'21',replay:true});
    expect(connection.query).not.toHaveBeenCalled();
    await expect(executeVoiceMutation(pool,{...mutation,deviceId:'different'})).rejects.toThrow(ConflictException);
  });
  it('binds scope, metadata, conflict consent and owner in the existing confirmation proof',()=>{
    const secret='test-secret';const confirmations=new CalendarConfirmationService({get:()=>secret} as any);
    const payload={idempotency_key:'op',event_id:'21',title:'New',starts_at:at(10).toISOString(),ends_at:at(10,10).toISOString(),
      timezone:'UTC',expected_version:'a',conflict_version:'b',allow_conflict:true,edit_scope:'series',description:'d',location:'B'};
    const pending=confirmations.prepare({userId:'7',deviceId:'9',sessionId:'s',operation:'update',payload});
    const proof=confirmations.confirm(pending.pending_id,'7','9','s',payload,'event.update').confirmation_proof;
    const mutation={userId:'7',deviceId:'9',sessionId:'s',operation:'update' as const,operationId:'op',eventId:'21',title:'New',
      startsAt:payload.starts_at,endsAt:payload.ends_at,timezone:'UTC',expectedVersion:'a',conflictVersion:'b',allowConflict:true,
      editScope:'series' as const,description:'d',location:'B'};
    expect(()=>verifyConfirmationProof(proof,mutation,secret)).not.toThrow();
    expect(()=>verifyConfirmationProof(proof,{...mutation,location:'other'},secret)).toThrow(ForbiddenException);
    expect(()=>confirmations.confirm(pending.pending_id,'7','9','s',payload,'event.update')).toThrow(ConflictException);
  });
});

describe('event/reminder synchronisation',()=>{
  it.each(['scheduled','disabled'])('keeps relative configuration and %s state without new delivery IDs',async status=>{
    const {connection,reminders,deliveries}=fixture();
    reminders.push({id:'31',remind_at:at(10,8),advance_minutes:60,status});
    deliveries.push({reminder_id:'31',status:status==='disabled'?'cancelled':'pending',attempt_count:0});
    await eventReminderChanges(connection,'7','21',at(10,11),true,true,true);
    const writes=connection.execute.mock.calls.filter((c:any)=>c[0].startsWith('UPDATE'));
    expect(writes[0][1]).toEqual([at(10,10),'31','7']);
    expect(writes.some((c:any)=>c[0].includes("SET status='pending'"))).toBe(status!=='disabled');
    expect(writes.map((c:any)=>c[0]).join()).not.toMatch(/INSERT|DELETE/);
  });
  it.each(['queued','delivered','acknowledged'])('blocks rescheduling a %s delivery',async status=>{
    const {connection,reminders,deliveries}=fixture();reminders.push({id:'31',remind_at:at(10,8),advance_minutes:60,status:'scheduled'});
    deliveries.push({reminder_id:'31',status,attempt_count:1});
    await expect(eventReminderChanges(connection,'7','21',at(10,11),true,true,true)).rejects.toThrow(ConflictException);
  });
  it('leaves a valid absolute reminder unchanged and rejects an invalid one',async()=>{
    const {connection,reminders}=fixture();reminders.push({id:'31',remind_at:at(10,8),advance_minutes:null,status:'scheduled'});
    await eventReminderChanges(connection,'7','21',at(10,11),true,true,true);
    expect(connection.execute.mock.calls.some((c:any)=>c[0].startsWith('UPDATE'))).toBe(false);
    reminders[0].remind_at=at(10,12);
    await expect(eventReminderChanges(connection,'7','21',at(10,11),true)).rejects.toThrow(ConflictException);
  });
});

describe('recurring CREATE conflict proof', () => {
  it.each([0, 2, 3, 4])('counts %i of 10 once and binds the conflict snapshot', count => {
    const rows = Array.from({length:count * 2}, (_, index) => ({
      id:String(index + 1), title:'busy', status:'scheduled', version:'before',
      start_at:at(10 + Math.floor(index / 2)), end_at:at(10 + Math.floor(index / 2),10),
      timezone:'UTC',
    }));
    const check = () => createConflictSnapshot(rows as any,at(10),at(10,10),'FREQ=DAILY;COUNT=10');
    const result = check();
    expect(result).toMatchObject({
      total_occurrences:10, conflicting_occurrences:count, conflict_ratio:count / 10,
      has_conflict:count > 0, suggest_alternative:count > 3,
    });
    if (rows.length) {
      rows[0].version='changed';
      expect(check().conflict_version).not.toEqual(result.conflict_version);
    }
  });
});
