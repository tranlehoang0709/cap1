import {ToolExecutionController} from '../src/modules/calendar/tool-execution.controller';

it('returns verified linked session times for a bounded all-plan read projection',async()=>{
 const controller:any=Object.create(ToolExecutionController.prototype);
 controller.authorize=async()=>({user:{id:'9'}});
 controller.personalAssistant={
  listPlans:async()=>({items:[{id:'1',title:'Fixture',sessions:[]}],total:1}),
  getPlan:async(owner:string,id:string)=>({id,user_id:owner,title:'Fixture',sessions:[{task_id:'11',session_number:1}]}),
  reschedulingSnapshot:async()=>({sessions:[{task_id:'11',due_at:'2027-01-01T12:00:00Z',
   event:{id:'21',start_at:'2027-01-01T11:00:00Z',end_at:'2027-01-01T12:00:00Z'}}]}),
 };
 const result=await controller.assistantPlanProgress(undefined,'fixture',{session_id:'fixture',include_sessions:true});
 expect(result.plans[0].sessions[0]).toMatchObject({task_id:'11',event_id:'21',starts_at:'2027-01-01T11:00:00Z',ends_at:'2027-01-01T12:00:00Z'});
});
