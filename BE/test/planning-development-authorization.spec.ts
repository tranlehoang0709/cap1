import {ConfigService} from '@nestjs/config';
import {isolatedDeviceGrant,DevicesService} from '../src/modules/devices/devices.service';
import {ToolExecutionController} from '../src/modules/calendar/tool-execution.controller';
describe('Planning development authorization',()=>{
 const expiry=new Date(Date.now()+3600000).toISOString();
 function setup(scopes=['planning.commit'],port=43316){
  const config=new ConfigService({database:{host:'127.0.0.1',port,name:'aiva_iot_test_31i2'},toolExecution:{
   isolatedCalendarCreateGrants:JSON.stringify([{userId:'9',deviceId:'6',mode:'development',allowReconnect:true,scopes,expiresAt:expiry}])}});
  const devices=new DevicesService(null as any,null as any);devices.activateToolSession('9','6','live',expiry);
  const ctrl:any=new ToolExecutionController(null as any,config,null as any,null as any,devices);
  return {config,ctrl};
 }
 it('recognizes only a finite isolated Planning grant',()=>{
  expect(isolatedDeviceGrant(setup().config,'9','6')).toBeDefined();
  expect(isolatedDeviceGrant(setup().config,'10','6')).toBeUndefined();
  expect(isolatedDeviceGrant(setup(undefined,3306).config,'9','6')).toBeUndefined();
 });
 it('checks scope and current owner/device/session before mutation',()=>{
  const {ctrl}=setup();expect(()=>ctrl.assertPlanningWriteAllowed('9','6','live')).not.toThrow();
  for(const binding of [['9','6','old'],['10','6','live'],['9','7','live']])
   expect(()=>ctrl.assertPlanningWriteAllowed(...binding)).toThrow();
  expect(()=>setup(['event.create']).ctrl.assertPlanningWriteAllowed('9','6','live')).toThrow();
 });
 it('does not restore an expired grant or extend its lifetime',()=>{
  const {config,ctrl}=setup();
  config.set('toolExecution.isolatedCalendarCreateGrants',JSON.stringify([{
   userId:'9',deviceId:'6',mode:'development',allowReconnect:true,scopes:['planning.commit'],
   expiresAt:new Date(Date.now()-1000).toISOString()}]));
  expect(isolatedDeviceGrant(config,'9','6')).toBeUndefined();
  expect(()=>ctrl.assertPlanningWriteAllowed('9','6','live')).toThrow();
 });
});
