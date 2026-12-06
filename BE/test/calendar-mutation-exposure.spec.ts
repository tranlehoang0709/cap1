import {ConfigService} from '@nestjs/config';
import {isolatedDeviceGrant} from '../src/modules/devices/devices.service';
import {ToolExecutionController} from '../src/modules/calendar/tool-execution.controller';

describe('isolated Calendar UPDATE/DELETE grant',()=>{
 const expiresAt=new Date(Date.now()+3600000).toISOString();
 function setup(scopes=['event.create','event.update','event.delete'],patch:any={}) {
  const config=new ConfigService({database:{host:'127.0.0.1',port:43316,name:'aiva_iot_test_31i2',...patch},
   toolExecution:{calendarWritesEnabled:false,isolatedCalendarCreateGrants:JSON.stringify([
    {userId:'9',deviceId:'6',mode:'development',scopes,allowReconnect:true,expiresAt}])}});
  const ctrl:any=new ToolExecutionController(null as any,config,null as any,null as any,null as any);
  ctrl.devices={assertToolSession:(owner:string,device:string,session:string)=>{
   if(owner!=='9'||device!=='6'||session!=='fresh') throw new Error('Inactive session');}};
  return {config,ctrl};
 }
 it.each(['update','delete'])('permits scoped %s on the isolated database only',async op=>{
  const {config,ctrl}=setup();expect(isolatedDeviceGrant(config,'9','6')).toBeDefined();
  await expect(ctrl.assertCalendarWriteAllowed(op,'9','6',{},'fixture','fresh')).resolves.toBeUndefined();
 });
 it.each(['update','delete'])('does not widen an existing create-only grant: %s',async op=>{
  await expect(setup(['event.create']).ctrl.assertCalendarWriteAllowed(op,'9','6',{},'fixture','fresh')).rejects.toBeDefined();
 });
 it.each([{port:3306},{name:'aiva_iot'},{host:'remote'}])('rejects production or foreign database %j',async patch=>{
  await expect(setup(undefined,patch).ctrl.assertCalendarWriteAllowed('update','9','6',{},'fixture','fresh')).rejects.toBeDefined();
 });
 it.each([['10','6','fresh'],['9','7','fresh'],['9','6','old']])('rejects wrong binding %j',async(owner,device,sid)=>{
  await expect(setup().ctrl.assertCalendarWriteAllowed('delete',owner,device,{},'fixture',sid)).rejects.toBeDefined();
 });
 it('accepts the separate bounded Memory scope without widening Calendar operations',async()=>{
  const {config,ctrl}=setup(['event.create','memory.delete']);
  expect(isolatedDeviceGrant(config,'9','6')?.scopes).toEqual(['event.create','memory.delete']);
  await expect(ctrl.assertCalendarWriteAllowed('update','9','6',{},'fixture','fresh')).rejects.toBeDefined();
  await expect(ctrl.assertCalendarWriteAllowed('delete','9','6',{},'fixture','fresh')).rejects.toBeDefined();
 });
 it.each(['update','delete'])('passes authenticated session to the %s write gate',async op=>{
  const {ctrl}=setup();ctrl.authorize=async()=>({payload:{sub:'9'}});
  const gate=jest.spyOn(ctrl,'assertCalendarWriteAllowed').mockResolvedValue(undefined);
  await expect(ctrl[op==='update'?'eventUpdate':'eventDelete']('auth','service',
   {session_id:'fresh',device_id:'6',event_id:'fixture'},
   {event_id:'fixture',confirmed:true,confirmation_proof:'invalid'})).rejects.toBeDefined();
  expect(gate.mock.calls[0][5]).toBe('fresh');
 });
});
