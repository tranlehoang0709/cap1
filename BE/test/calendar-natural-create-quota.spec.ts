import { createHash } from 'node:crypto';
import { ConfigService } from '@nestjs/config';
import { ToolExecutionController } from '../src/modules/calendar/tool-execution.controller';
import { executeVoiceMutation, payloadHash, SavedVoiceMutation } from '../src/modules/calendar/voice-mutation';

const grant={mode:'natural',userId:'9',deviceId:'6',sessionId:'test',maxCreates:10,expiresAt:new Date(Date.now()+3600000-1000).toISOString()};
const v:SavedVoiceMutation={userId:'9',deviceId:'6',sessionId:'test',operation:'create',operationId:'same',title:'Any title',startsAt:'2027-01-01T09:00:00Z',endsAt:'2027-01-01T10:00:00Z',timezone:'UTC',allowConflict:false,conflictVersion:createHash('sha256').update('[]').digest('hex')};
function controller(g:any=grant){return new ToolExecutionController(null as any,new ConfigService({database:{host:'127.0.0.1',port:43316,name:'aiva_iot_test_31i2'},toolExecution:{calendarWritesEnabled:false,isolatedCalendarCreateGrants:JSON.stringify([g])}}),null as any,null as any,null as any) as any;}
it('accepts natural payload only for matching identity/session',async()=>{
 expect(await controller().assertCalendarWriteAllowed('create','9','6',{},undefined,'test')).toMatchObject({maxCreates:10});
 for(const [op,u,d,s] of [['create','10','6','test'],['create','9','4','test'],['create','9','6','old'],['update','9','6','test'],['delete','9','6','test']])
  await expect(controller().assertCalendarWriteAllowed(op,u,d,{},undefined,s)).rejects.toMatchObject({status:403});
 await expect(controller({...grant,expiresAt:new Date(0).toISOString()}).assertCalendarWriteAllowed('create','9','6',{},undefined,'test')).rejects.toMatchObject({status:403});
});
it.each(['test','reconnected'])('keeps quota under user lock in session %s',async(sessionId)=>{
 const sql:string[]=[];const c={beginTransaction:jest.fn(),commit:jest.fn(),rollback:jest.fn(),release:jest.fn(),execute:jest.fn(async(q:string)=>{sql.push(q);return [q.includes('COUNT(*)')?[{used:10}]:[]];})};
 await expect(executeVoiceMutation({getConnection:async()=>c} as any,{...v,sessionId},{...grant,sessionId})).rejects.toMatchObject({status:403});
 expect(sql[0]).toContain('FOR UPDATE');expect(sql.findIndex(x=>x.includes('voice_create_key'))).toBeLessThan(sql.findIndex(x=>x.includes('COUNT(*)')));
 expect(c.rollback).toHaveBeenCalled();expect(c.commit).not.toHaveBeenCalled();
 const countCall=c.execute.mock.calls.find(([q])=>q.includes('COUNT(*)'))!;
 expect(countCall[0]).not.toContain('$.*.session_id');
 expect(countCall[0]).toContain('voice_create_key IS NOT NULL');
});
it('replay returns original id before quota counting or insertion',async()=>{
 const key=createHash('sha256').update('create:same').digest('hex');const c={beginTransaction:jest.fn(),commit:jest.fn(),rollback:jest.fn(),release:jest.fn(),execute:jest.fn(async(q:string)=>[q.includes('voice_create_key')?[{id:'86',voice_mutation_receipts:{[key]:{payload_hash:payloadHash(v)}}}]:[]])};
 expect(await executeVoiceMutation({getConnection:async()=>c} as any,v,grant)).toEqual({id:'86',replay:true});
 expect(c.execute.mock.calls.some(([q])=>q.includes('COUNT(*)'))).toBe(false);expect(c.commit).toHaveBeenCalled();
});
