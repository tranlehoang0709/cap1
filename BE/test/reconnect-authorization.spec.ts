import { ConfigService } from '@nestjs/config';
import { DevicesService, isolatedDeviceGrant } from '../src/modules/devices/devices.service';
import { ToolExecutionController } from '../src/modules/calendar/tool-execution.controller';
import { AuthService } from '../src/modules/auth/auth.service';
import { CalendarConfirmationService } from '../src/modules/calendar/confirmation.service';

const expiresAt = new Date(Date.now()+1800000).toISOString();
const grant = {mode:'natural',userId:'9',deviceId:'6',sessionId:'old',allowReconnect:true,maxCreates:10,expiresAt};
function setup(g:any=grant) {
 const config=new ConfigService({database:{host:'127.0.0.1',port:43316,name:'aiva_iot_test_31i2'},toolExecution:{isolatedCalendarCreateGrants:JSON.stringify([g]),calendarWritesEnabled:false}});
 const devices=new DevicesService(null as any,null as any);
 const controller=new ToolExecutionController(null as any,config,null as any,null as any,devices) as any;
 return {config,devices,controller};
}
it('rebinds without reviving retired sessions or extending expiry',async()=>{
 const {devices,controller}=setup();
 devices.activateToolSession('9','6','old',expiresAt);
 expect(await controller.assertCalendarWriteAllowed('create','9','6',{},undefined,'old')).toMatchObject({expiresAt,maxCreates:10});
 devices.activateToolSession('9','6','new',expiresAt);
 expect(await controller.assertCalendarWriteAllowed('create','9','6',{},undefined,'new')).toMatchObject({expiresAt,maxCreates:10});
 await expect(controller.assertCalendarWriteAllowed('create','9','6',{},undefined,'old')).rejects.toMatchObject({status:403});
 expect(()=>devices.activateToolSession('9','6','old',expiresAt)).toThrow();
 expect(()=>devices.activateToolSession('9','6','new',new Date(Date.parse(expiresAt)+1000).toISOString())).toThrow();
 for(const [op,u,d] of [['create','10','6'],['create','9','4'],['update','9','6'],['delete','9','6']])
  await expect(controller.assertCalendarWriteAllowed(op,u,d,{},undefined,'new')).rejects.toMatchObject({status:403});
});
it('expired grants and missing authentication fail closed',async()=>{
 const {config,controller,devices}=setup({...grant,expiresAt:new Date(0).toISOString()});
 expect(isolatedDeviceGrant(config,'9','6')).toBeUndefined();
 expect(()=>devices.activateToolSession('9','6','new',new Date(0).toISOString())).toThrow();
 await expect(controller.assertCalendarWriteAllowed('create','9','6',{},undefined,'new')).rejects.toMatchObject({status:403});
 await expect(setup().controller.assertCalendarWriteAllowed('create','9','6',{},undefined,'new')).rejects.toMatchObject({status:403});
});
it('credential-authenticated reconnect issues new delegation and rejects old binding',async()=>{
 const {config,devices}=setup();
 config.set('DEVICE_AUTH_CONTRACT_APPROVED','true');config.set('auth.accessTokenSecret','test');
 jest.spyOn(devices,'verifyCredential').mockResolvedValue({deviceId:'6',deviceUid:'fixture'} as any);
 jest.spyOn(devices,'ownerForDevice').mockResolvedValue('9');
 jest.spyOn(devices,'getOwned').mockResolvedValue({} as any);
 const auth=new AuthService(null as any,{canLogin:async()=>({allowed:true})} as any,
   {signAsync:async(p:any)=>JSON.stringify(p)} as any,config,undefined,devices);
 let nonce=0;
 const issue=(sessionId:string,scope:any,expectedOwner='9')=>auth.issueDeviceToolDelegation({deviceUid:'fixture',credential:'private',sessionId,scope,expectedOwner,proofNonce:String(++nonce)});
 await issue('old','schedule.query');await issue('old','event.create');
 await expect(issue('evil','schedule.query','10')).rejects.toMatchObject({status:401});
 devices.assertToolSession('9','6','old',expiresAt);
 await issue('new','schedule.query');
 expect(await issue('new','event.create')).toMatchObject({session_id:'new',device_id:'6'});
 await expect(issue('old','event.create')).rejects.toMatchObject({status:403});
 await expect(issue('old','schedule.query')).rejects.toMatchObject({status:403});
});
it('pending and confirmation proof do not migrate to a different session',()=>{
 const confirmations=new CalendarConfirmationService(new ConfigService({toolExecution:{voiceMutationSecret:'test-only-secret'}}));
 const payload={title:'fixture',starts_at:'2027-01-01T00:00:00Z',ends_at:'2027-01-01T01:00:00Z',timezone:'UTC',idempotency_key:'new',allow_conflict:false,conflict_version:'a'.repeat(64)};
 const p=confirmations.prepare({userId:'9',deviceId:'6',sessionId:'old',operation:'create',payload});
 expect(()=>confirmations.confirm(p.pending_id,'9','6','new',payload,'event.create')).toThrow();
});
it('explicit development policy removes test quota only in the isolated database',async()=>{
 const dev={...grant,mode:'development',maxCreates:undefined,scopes:['event.create'],expiresAt:new Date(Date.now()+86400000-1000).toISOString()};
 const {devices,controller,config}=setup(dev);
 devices.activateToolSession('9','6','live',dev.expiresAt);
 expect(await controller.assertCalendarWriteAllowed('create','9','6',{},undefined,'live')).toBeUndefined();
 expect(isolatedDeviceGrant(setup({...dev,expiresAt:'9999-12-31T00:00:00Z'}).config,'9','6')).toBeUndefined();
 expect(isolatedDeviceGrant(setup({...dev,scopes:['event.create','memory.delete']}).config,'9','6')?.scopes).toEqual(['event.create','memory.delete']);
 await expect(controller.assertCalendarWriteAllowed('delete','9','6',{},undefined,'live')).rejects.toMatchObject({status:403});
 config.set('database.port',3306);
 expect(isolatedDeviceGrant(config,'9','6')).toBeUndefined();
 await expect(controller.assertCalendarWriteAllowed('create','9','6',{},undefined,'live')).rejects.toMatchObject({status:403});
});
