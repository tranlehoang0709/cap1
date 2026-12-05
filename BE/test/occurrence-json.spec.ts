import { createHash } from 'node:crypto';
import { ConflictException,BadRequestException } from '@nestjs/common';
import { eventSeriesRow, expandRecurringEvents, occurrenceExceptions } from '../src/modules/personal-assistant/recurrence';
import { executeVoiceMutation, updateConflictSnapshot } from '../src/modules/calendar/voice-mutation';
import { CalendarRepository } from '../src/modules/calendar/calendar.repository';
import { PersonalAssistantRepository } from '../src/modules/personal-assistant/personal-assistant.repository';
import { planningOccurrences } from '../src/modules/calendar/planning-occurrences';
import { CalendarConfirmationService } from '../src/modules/calendar/confirmation.service';
import { verifyConfirmationProof } from '../src/modules/calendar/voice-mutation';

const day=(n:number,h=9)=>new Date(Date.UTC(2030,11,n,h));
const original=day(11).toISOString();
function fixture() {
  const master:any={id:'21',user_id:'7',title:'Course',location:'A',description:'Base',status:'scheduled',
    start_at:day(10),end_at:day(10,10),timezone:'UTC',recurrence_rule:'FREQ=DAILY;COUNT=3',
    recurrence_exceptions:null,voice_mutation_receipts:{},created_at:day(1),updated_at:day(1)};
  const reminders:any[]=[];
  const version=()=>createHash('sha256').update(JSON.stringify(master)).digest('hex');
  const connection:any={beginTransaction:jest.fn(),commit:jest.fn(),rollback:jest.fn(),release:jest.fn(),
    execute:jest.fn(async(sql:string,args:any[])=>{
      if(sql.includes('information_schema.COLUMNS')) return [[...Object.keys(master).map(name=>({name}))]];
      if(sql.startsWith('SELECT id FROM users'))return [[{id:args[0]}]];
      if(sql.includes('FROM personal_reminders'))return [args[0]==='7'?reminders:[]];
      if(sql.includes('FROM reminder_deliveries'))return [[]];
      if(sql.includes('WHERE id=? AND user_id=?'))return [args[0]==='21' && args[1]==='7'?[{...master,version:version()}]:[]];
      if(sql.includes('FROM personal_events'))return [args[0]==='7'?[{...master,starts_at:master.start_at,ends_at:master.end_at,version:version()}]:[]];
      throw new Error('Unexpected SQL '+sql);
    }),query:jest.fn(async(sql:string,args:any[])=>{
      if(!sql.startsWith('UPDATE personal_events SET recurrence_exceptions='))throw new Error('Unexpected mutation');
      expect(args.slice(-2)).toEqual(['21','7']);
      master.recurrence_exceptions=JSON.parse(args[0]);
      const key=args[1].match(/"([a-f0-9]+)"/)[1];
      master.voice_mutation_receipts[key]={payload_hash:args[6]};
      return [{affectedRows:1}];
    })};
  const pool:any={getConnection:async()=>connection,execute:connection.execute};
  const snapshot=async(start=day(11,11),end=day(11,12))=>updateConflictSnapshot(connection,'7','21',start,end,'single',false,original);
  const move=async(h:number,operationId:string)=>{
    const check=await snapshot(day(11,h),day(11,h+1));
    const mutation={userId:'7',deviceId:'9',sessionId:'s',operation:'update' as const,operationId,eventId:'21',
      expectedVersion:version(),conflictVersion:check.conflict_version,allowConflict:check.has_conflict,
      editScope:'single' as const,occurrenceStart:original,startsAt:day(11,h).toISOString(),endsAt:day(11,h+1).toISOString(),
      timezone:'UTC',title:'Edited',description:'New description',location:'B'};
    return {result:await executeVoiceMutation(pool,mutation),mutation};
  };
  return {master,connection,pool,version,reminders,snapshot,move};
}

describe('versioned JSON occurrence exceptions',()=>{
  it('edits one occurrence twice under the same original key and preserves other occurrences',async()=>{
    const {master,move,connection,pool}=fixture();
    const before=expandRecurringEvents([eventSeriesRow(master)],day(10,0),day(14,0));
    await move(11,'first');const second=await move(13,'second');
    expect(Object.keys(master.recurrence_exceptions.overrides)).toEqual([original]);
    expect(master.start_at).toEqual(day(10));expect(master.end_at).toEqual(day(10,10));
    const after=expandRecurringEvents([eventSeriesRow(master)],day(10,0),day(14,0));
    expect(after).toHaveLength(3);
    expect([after[0].start_at,after[2].start_at]).toEqual([before[0].start_at,before[2].start_at]);
    expect(after[1]).toMatchObject({start_at:day(11,13).toISOString(),original_start_at:original,
      occurrence_id:'21@'+original,title:'Edited',location:'B'});
    expect(connection.query).toHaveBeenCalledTimes(2);
    expect(await executeVoiceMutation(pool,second.mutation)).toEqual({id:'21',replay:true});
    expect(connection.query).toHaveBeenCalledTimes(2);
    expect(connection.query.mock.calls.map((c:any)=>c[0]).join()).not.toMatch(/INSERT|DELETE/);
  });
  it('reads the moved occurrence through Calendar, Website repository and Planning using one engine',async()=>{
    const {master,move,pool}=fixture();await move(13,'first');
    const calendar=await new CalendarRepository(pool).listEvents('7',day(11,0),day(12,0),true);
    expect(calendar).toHaveLength(1);expect(calendar[0].starts_at).toEqual(day(11,13));
    expect(calendar[0].original_start_at).toBe(original);
    const site=await new PersonalAssistantRepository(pool).listEvents('7',{
      page:1,limit:20,from:day(10,0),to:day(14,0),search:'Edited'});
    expect(site.total).toBe(1);expect(site.items[0]).toMatchObject({title:'Edited',location:'B',start_at:day(11,13).toISOString(),occurrence_id:'21@'+original});
    const planning=planningOccurrences([{...master,starts_at:master.start_at,ends_at:master.end_at}],day(11,0),day(12,0));
    expect(planning.blockers).toEqual([]);
    expect(planning.occurrences).toEqual([{key:'21@'+original,starts_at:day(11,13).toISOString(),ends_at:day(11,14).toISOString()}]);
  });
  it('preserves an override belonging to another occurrence',async()=>{
    const {master,move}=fixture();const other=day(12).toISOString();
    const patch={start_at:day(12,16).toISOString(),end_at:day(12,17).toISOString(),title:'Other override'};
    master.recurrence_exceptions={version:1,overrides:{[other]:patch}};
    await move(11,'first');
    expect(Object.keys(master.recurrence_exceptions.overrides)).toHaveLength(2);
    expect(master.recurrence_exceptions.overrides[other]).toEqual(patch);
  });
  it('includes an exception moved into the window from a later original day',()=>{
    const {master}=fixture();master.recurrence_exceptions={version:1,overrides:{[day(12).toISOString()]:{
      start_at:day(9,11).toISOString(),end_at:day(9,12).toISOString()}}};
    const result=expandRecurringEvents([eventSeriesRow(master)],day(9,0),day(10,0));
    expect(result).toHaveLength(1);expect(result[0].original_start_at).toBe(day(12).toISOString());
  });
  it('ordinary CREATE conflict checks see the replacement slot and release the old slot',async()=>{
    const {pool,move}=fixture();await move(13,'first');
    const repository=new CalendarRepository(pool);
    expect((await repository.voiceCreateConflict('7',day(11),day(11,10))).has_conflict).toBe(false);
    expect((await repository.voiceCreateConflict('7',day(11,13),day(11,14))).has_conflict).toBe(true);
    expect(await repository.overlaps('7',day(11,13),day(11,14))).toBe(true);
  });
  it('excludes only the selected occurrence, detects collisions with another occurrence in its own series',async()=>{
    const {move,snapshot}=fixture();await move(11,'first');
    expect((await snapshot(day(11,11),day(11,12))).has_conflict).toBe(false);
    expect(await snapshot(day(12),day(12,10))).toMatchObject({has_conflict:true,conflicting_occurrences:1,total_occurrences:1});
  });
  it('does not modify reminders or event when occurrence delivery identity is unavailable',async()=>{
    const {reminders,snapshot,connection,master}=fixture();
    reminders.push({id:'31',user_id:'7',event_id:'21',status:'scheduled',advance_minutes:10});
    await expect(snapshot()).rejects.toMatchObject({response:expect.objectContaining({code:'REMINDER_OCCURRENCE_UNBOUND'})});
    expect(connection.query).not.toHaveBeenCalled();expect(master.recurrence_exceptions).toBeNull();
    expect(reminders).toHaveLength(1);
  });
  it('rejects foreign owner, stale snapshot, or an invented original occurrence',async()=>{
    const {connection,move,pool,version}=fixture();
    await expect(updateConflictSnapshot(connection,'other','21',day(11,11),day(11,12),'single',false,original)).rejects.toThrow(ConflictException);
    await expect(updateConflictSnapshot(connection,'7','21',day(11,11),day(11,12),'single',false,day(11,8).toISOString())).rejects.toThrow(ConflictException);
    const saved=await move(11,'first');
    await expect(executeVoiceMutation(pool,{...saved.mutation,operationId:'second',expectedVersion:'stale'})).rejects.toThrow(ConflictException);
    expect(version()).not.toBe('stale');expect(connection.query).toHaveBeenCalledTimes(1);
  });
  it('does not save a conflicting single update without explicit conflict consent',async()=>{
    const {snapshot,pool,version,connection}=fixture();const checked=await snapshot(day(12),day(12,10));
    await expect(executeVoiceMutation(pool,{userId:'7',deviceId:'9',sessionId:'s',operation:'update',operationId:'key',eventId:'21',
      expectedVersion:version(),conflictVersion:checked.conflict_version,allowConflict:false,editScope:'single',occurrenceStart:original,
      startsAt:day(12).toISOString(),endsAt:day(12,10).toISOString()})).rejects.toThrow(ConflictException);
    expect(connection.query).not.toHaveBeenCalled();
  });
  it('does not turn an occurrence selection into a whole-series delete',async()=>{
    const {pool,version,connection,master}=fixture();
    await expect(executeVoiceMutation(pool,{userId:'7',deviceId:'9',sessionId:'s',operation:'delete',operationId:'key',eventId:'21',expectedVersion:version()}))
      .rejects.toThrow(BadRequestException);
    expect(connection.query).not.toHaveBeenCalled();expect(master.deleted_at).toBeUndefined();
  });
  it('rejects unknown JSON encodings and unimplemented deletion fields instead of overwriting them',()=>{
    expect(()=>occurrenceExceptions({legacy:true})).toThrow();
    expect(()=>occurrenceExceptions({version:1,overrides:{[original]:{deleted:true}}})).toThrow();
  });
  it('binds the immutable original key in the existing confirmation proof',()=>{
    const service=new CalendarConfirmationService({get:()=> 'secret'} as any);
    const payload={event_id:'21',idempotency_key:'key',edit_scope:'single',occurrence_start:original,
      title:'Edited',starts_at:day(11,11).toISOString(),ends_at:day(11,12).toISOString()};
    const pending=service.prepare({userId:'7',deviceId:'9',sessionId:'s',operation:'update',payload});
    const proof=service.confirm(pending.pending_id,'7','9','s',payload,'event.update').confirmation_proof;
    const mutation={userId:'7',deviceId:'9',sessionId:'s',operation:'update' as const,operationId:'key',eventId:'21',
      title:'Edited',startsAt:payload.starts_at,endsAt:payload.ends_at,editScope:'single' as const,occurrenceStart:original};
    expect(()=>verifyConfirmationProof(proof,mutation,'secret')).not.toThrow();
    expect(()=>verifyConfirmationProof(proof,{...mutation,occurrenceStart:day(12).toISOString()},'secret')).toThrow();
  });
});
