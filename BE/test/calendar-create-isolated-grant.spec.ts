import { ConfigService } from '@nestjs/config';
import { ToolExecutionController } from '../src/modules/calendar/tool-execution.controller';
import { CalendarConfirmationService } from '../src/modules/calendar/confirmation.service';

describe('isolated Calendar CREATE grant',()=>{
 const body={title:'fixture',starts_at:'2026-12-21T11:00:00+07:00',ends_at:'2026-12-21T12:00:00+07:00',timezone:'Asia/Ho_Chi_Minh'};
 const grant={userId:'9',deviceId:'4',sessionId:'fresh',expiresAt:'2099-01-01',
   title:body.title,startsAt:body.starts_at,endsAt:body.ends_at,timezone:body.timezone};
 function controller(patch:any={}) {
  return new ToolExecutionController(null as any,new ConfigService({database:{host:'127.0.0.1',port:43316,name:'aiva_iot_test_31i2',...patch},
    toolExecution:{calendarWritesEnabled:false,isolatedCalendarCreateGrants:JSON.stringify([grant])}}),null as any,null as any,null as any) as any;
 }
 it('allows only the exact approved create',async()=>{
  await expect(controller().assertCalendarWriteAllowed('create','9','4',body,undefined,'fresh')).resolves.toBeUndefined();
 });
 it.each([
  ['create','10','4',body,'fresh'],['create','9','6',body,'fresh'],
  ['create','9','4',body,'old'],['update','9','4',body,'fresh'],['delete','9','4',body,'fresh'],
  ['create','9','4',{...body,title:'other'},'fresh'],
  ['create','9','4',{...body,recurrence_rule:'FREQ=DAILY;COUNT=7'},'fresh'],
 ])('rejects unapproved scope %j',async(op,owner,device,payload,sid)=>{
   await expect(controller().assertCalendarWriteAllowed(op,owner,device,payload,undefined,sid)).rejects.toMatchObject({status:403});
 });
 it.each([{name:'aiva_iot'},{port:3306},{host:'remote'}])('rejects nonisolated database %j',async patch=>{
  await expect(controller(patch).assertCalendarWriteAllowed('create','9','4',body,undefined,'fresh')).rejects.toMatchObject({status:403});
 });
 it('rejects expired confirmation and altered revision before issuing proof',()=>{
  const service=new CalendarConfirmationService(new ConfigService({toolExecution:{voiceMutationSecret:'fixture'}}));
  const input={userId:'9',deviceId:'4',sessionId:'fresh',operation:'create' as const,payload:body};
  const expired=service.prepare({...input,ttlMs:-1});
  expect(()=>service.confirm(expired.pending_id,'9','4','fresh',body,'event.create')).toThrow();
  const pending=service.prepare(input);
  expect(()=>service.confirm(pending.pending_id,'9','4','fresh',{...body,title:'changed'},'event.create')).toThrow();
  expect(()=>service.confirm(pending.pending_id,'10','4','fresh',body,'event.create')).toThrow();
  expect(()=>service.confirm(pending.pending_id,'9','4','old',body,'event.create')).toThrow();
 });
});
