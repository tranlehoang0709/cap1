import {ConfigService} from '@nestjs/config';
import {CalendarConfirmationService} from '../src/modules/calendar/confirmation.service';

it('does not reconcile a Planning update as SUCCESS when local dates or session data changed',async()=>{
 const confirmations=new CalendarConfirmationService(new ConfigService());
 const pending=confirmations.prepare({userId:'9',deviceId:'6',sessionId:'fixture',operation:'plan.update',
  payload:{id:'1',changes:{end_date:'2099-01-15'},version:'a'.repeat(64)}});
 const stored={id:'1',user_id:'9',title:'Fixture',goal:'Read',status:'active',total_sessions:1,
  start_date:'2099-01-01',end_date:'2099-01-15',completed_sessions:0,progress_percent:0,
  sessions:[{id:'11',status:'pending',progress_percent:0}]};
 await confirmations.executeTask(pending.pending_id,'9','6','fixture','plan.update',async()=>stored);
 expect(await confirmations.executionReceipt(pending.pending_id,'9','6','fixture','plan.update',async()=>stored))
  .toMatchObject({status:'SUCCESS'});
 for(const changed of [{...stored,end_date:'2099-01-16'},{...stored,sessions:[]}])
  expect(await confirmations.executionReceipt(pending.pending_id,'9','6','fixture','plan.update',async()=>changed))
   .toMatchObject({status:'UNKNOWN'});
});

it('requires a live owner/device/session-bound pending and invalidates an older revision',async()=>{
 const confirmations=new CalendarConfirmationService(new ConfigService()),work=jest.fn();
 const input={userId:'9',deviceId:'6',sessionId:'fixture',operation:'plan.update' as const,payload:{id:'1',version:'a'}};
 const old=confirmations.prepare(input);
 const fresh=confirmations.prepare({...input,payload:{id:'1',version:'b'}});
 await expect(confirmations.executeTask(old.pending_id,'9','6','fixture','plan.update',work)).rejects.toThrow();
 for(const [owner,device,session] of [['10','6','fixture'],['9','7','fixture'],['9','6','other']])
  await expect(confirmations.executeTask(fresh.pending_id,owner,device,session,'plan.update',work)).rejects.toThrow();
 const expired=confirmations.prepare({...input,ttlMs:-1});
 await expect(confirmations.executeTask(expired.pending_id,'9','6','fixture','plan.update',work)).rejects.toThrow('expired');
 expect(work).not.toHaveBeenCalled();
});
