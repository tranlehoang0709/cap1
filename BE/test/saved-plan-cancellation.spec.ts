import { PersonalAssistantService } from '../src/modules/personal-assistant/personal-assistant.service';

function fixture() {
  const plan={id:'7',user_id:'1',title:'Course',status:'active'};
  const tasks=[
    {id:'10',step_order:1,status:'completed',progress_percent:100,event_id:'20'},
    {id:'11',step_order:2,status:'partial',progress_percent:40,event_id:'21'},
    {id:'12',step_order:3,status:'pending',progress_percent:0,event_id:null},
  ];
  const events=[
    {id:'20',user_id:'1',plan_id:'7',title:'Done',status:'scheduled',start_at:new Date('2099-01-02T10:00Z'),end_at:new Date('2099-01-02T11:00Z')},
    {id:'21',user_id:'1',plan_id:'7',title:'Next',status:'scheduled',start_at:new Date('2099-01-03T10:00Z'),end_at:new Date('2099-01-03T11:00Z')},
  ];
  // The third task is linked explicitly, even though the event has already been cancelled elsewhere.
  tasks[2].event_id='22';
  events.push({...events[1],id:'22',status:'cancelled'});
  const reminders:any[]=[
    {id:'30',event_id:'20',task_id:null,status:'scheduled'},
    {id:'31',event_id:'21',task_id:null,status:'scheduled'},
    {id:'32',event_id:null,task_id:'11',status:'scheduled'},
  ];
  const deliveries=[
    {id:'40',reminder_id:'30',status:'pending'},
    {id:'41',reminder_id:'31',status:'queued'},
    {id:'42',reminder_id:'31',status:'pending'},
    {id:'43',reminder_id:'32',status:'pending'},
  ];
  const execute=jest.fn(async(sql:string,args:unknown[])=>{
    if (sql.startsWith('SELECT id FROM users')) return [[{id:'1'}]];
    if (sql.startsWith('SELECT * FROM personal_reminders'))
      return [reminders.filter(r=>sql.includes('title LIKE') ? r.title?.startsWith(String(args[1]).slice(0,-1))
        : sql.includes('task_id=?')?r.task_id===args[1]:r.event_id===args[1])];
    if (sql.startsWith('SELECT * FROM reminder_deliveries'))
      return [deliveries.filter(d=>d.reminder_id===args[0])];
    if (sql.startsWith('SELECT id FROM reminder_deliveries'))
      return [deliveries.filter(d=>d.reminder_id===args[0]&&['pending','failed'].includes(d.status))];
    if (sql.startsWith('UPDATE personal_reminders')) reminders.find(r=>r.id===args[0])!.status='cancelled';
    else if (sql.startsWith('UPDATE reminder_deliveries')) {
      deliveries.filter(d=>d.reminder_id===args[0]&&d.status==='pending').forEach(d=>d.status='cancelled');
    } else if (sql.startsWith('UPDATE personal_events SET recurrence_exceptions')) {
      Object.assign(events.find(e=>e.id===args[1])!,{recurrence_exceptions:JSON.parse(String(args[0]))});
    } else if (sql.startsWith('UPDATE personal_events')) events.find(e=>e.id===args[0])!.status='cancelled';
    else throw new Error(sql);
    return [{affectedRows:1}];
  });
  const repo={
    withTransaction:async(fn:any)=>fn({execute}),
    findPlanByIdRaw:async()=>plan,
    savedPlanSchedule:async()=>({tasks,events,eventIds:[]}),
    planCancellationTasks:async(_c:any,_u:string,_p:string,ids:string[])=>tasks.filter(t=>ids.includes(t.id)),
    buildPlanRecord:async()=>({...plan,total_sessions:3,completed_sessions:1,
      cancelled_sessions:tasks.filter(t=>t.status==='cancelled').length,progress_percent:33}),
    markSavedPlanCancelled:async()=>{plan.status='cancelled';},
    markTaskCancelled:async(_c:any,id:string)=>{tasks.find(t=>t.id===id)!.status='cancelled';},
  };
  return {plan,tasks,events,reminders,deliveries,execute,service:new PersonalAssistantService(repo as any)};
}
it('cancels only outstanding work and pending deliveries, with a post-commit progress readback',async()=>{
  const f=fixture();
  const preview=await f.service.cancelSavedPlan('1','7','remaining');
  expect(preview).toMatchObject({completed_sessions:1,cancelling_sessions:2,queued_deliveries:1});
  expect(f.execute.mock.calls.some(([sql])=>sql.startsWith('UPDATE'))).toBe(false);
  const result=await f.service.cancelSavedPlan('1','7','remaining',undefined,(preview as any).version);
  expect(result).toMatchObject({status:'cancelled',total_sessions:3,completed_sessions:1,cancelled_sessions:2,progress_percent:33});
  expect(f.deliveries.map(d=>d.status)).toEqual(['pending','queued','cancelled','cancelled']);
  expect(f.events[0].status).toBe('scheduled');
  expect(f.tasks[0].status).toBe('completed');
  expect(await f.service.cancelSavedPlan('1','7','remaining')).toMatchObject({unchanged:true,status:'cancelled'});
});
it('scopes cancellation to a single session and fails closed on snapshot change and foreign owner',async()=>{
  const f=fixture();
  await expect(f.service.cancelSavedPlan('2','7','session',2)).rejects.toThrow('unavailable');
  const preview=await f.service.cancelSavedPlan('1','7','session',2);
  f.deliveries[2].status='queued';
  await expect(f.service.cancelSavedPlan('1','7','session',2,(preview as any).version)).rejects.toThrow('snapshot');
  const updated=await f.service.cancelSavedPlan('1','7','session',2);
  await f.service.cancelSavedPlan('1','7','session',2,(updated as any).version);
  expect(f.tasks.map(t=>t.status)).toEqual(['completed','cancelled','pending']);
  expect(f.plan.status).toBe('active');
});

it('includes plan deadline warnings in confirmation and preserves queued delivery history',async()=>{
 const f=fixture();
 f.reminders.push({id:'33',event_id:null,task_id:null,status:'scheduled',title:'[PA-06:deadline:7:1440:2099-01-10T00:00:00.000Z]'});
 f.deliveries.push({id:'44',reminder_id:'33',status:'queued'},{id:'45',reminder_id:'33',status:'pending'});
 const preview:any=await f.service.cancelSavedPlan('1','7','remaining');
 expect(preview.queued_deliveries).toBe(2);
 await f.service.cancelSavedPlan('1','7','remaining',undefined,preview.version);
 expect(f.reminders.find(r=>r.id==='33').status).toBe('cancelled');
 expect(f.deliveries.find(d=>d.id==='44')!.status).toBe('queued');
 expect(f.deliveries.find(d=>d.id==='45')!.status).toBe('cancelled');
});

it('tombstones a moved occurrence by its stored original key and leaves its series active',async()=>{
  const f=fixture();
  const original='2099-01-04T10:00:00.000Z';
  Object.assign(f.tasks[1],{result:{pa06_occurrence_start:original}});
  Object.assign(f.events[1],{recurrence_rule:'FREQ=DAILY;COUNT=3',recurrence_exceptions:{
    version:1, overrides:{[original]:{start_at:'2099-01-05T14:00:00.000Z',end_at:'2099-01-05T15:00:00.000Z'}},
    bindings:{'31':{original_start_at:original,delivery_ids:['41','42']}},
  }});
  const preview=await f.service.cancelSavedPlan('1','7','session',2);
  await f.service.cancelSavedPlan('1','7','session',2,(preview as any).version);
  expect(f.events[1]).toMatchObject({status:'scheduled',recurrence_exceptions:{
    overrides:{[original]:{cancelled:true,start_at:'2099-01-05T14:00:00.000Z'}},
  }});
  expect(f.tasks[2].status).toBe('pending');
});
