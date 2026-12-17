import { PersonalAssistantService } from '../src/modules/personal-assistant/personal-assistant.service';

it.each(['updateTask','reschedulingSnapshot','updatePlan','completePlanSession'] as const)(
  '%s locks the authenticated owner before Plan or Task rows',async method=>{
    const order:string[]=[];
    const conn={execute:jest.fn(async(sql:string,params:unknown[])=>{
      expect(sql).toBe('SELECT id FROM users WHERE id=? FOR UPDATE');
      expect(params).toEqual(['1']);order.push('owner');return [[{id:'1'}]];
    })};
    const row=async()=>{order.push('row');throw new Error('stop before business action');};
    const service=new PersonalAssistantService({withTransaction:(fn:any)=>fn(conn),
      findTaskByIdRaw:row,findPlanByIdRaw:row} as any);
    const call=method==='updateTask'?()=>service.updateTask('1','7',{description:'fixture'}):
      method==='updatePlan'?()=>service.updatePlan('1','7',{title:'fixture'},true):
      method==='completePlanSession'?()=>service.completePlanSession('1','7','8'):
      ()=>service.reschedulingSnapshot('1','7');
    await expect(call()).rejects.toThrow('stop before business action');
    expect(order).toEqual(['owner','row']);
  });

function fixture() {
  const plan = {id:'7',user_id:'1',title:'Course',description:null,goal:null,status:'active',
    start_date:'2099-01-01',end_date:'2099-01-09',total_sessions:2};
  const tasks = [
    {id:'10',step_order:1,status:'completed',progress_percent:100,event_id:'20',due_at:'2099-01-02T11:00:00Z'},
    {id:'11',step_order:2,status:'partial',progress_percent:40,event_id:'21',due_at:'2099-01-03T11:00:00Z'},
  ];
  const events = [
    {id:'20',title:'First',status:'scheduled',plan_id:'7',start_at:'2099-01-02T10:00:00Z',end_at:'2099-01-02T11:00:00Z'},
    {id:'21',title:'Second',status:'scheduled',plan_id:'7',start_at:'2099-01-03T10:00:00Z',end_at:'2099-01-03T11:00:00Z'},
  ];
  const conn = {execute:jest.fn().mockResolvedValue([[]])};
  const repo = {
    withTransaction:(fn:any)=>fn(conn),findPlanByIdRaw:async()=>plan,
    savedPlanSchedule:async()=>({tasks,events,eventIds:[]}),
    buildPlanRecord:async()=>({...plan,completed_sessions:1,progress_percent:50}),
    updatePlanFields:jest.fn(async (_c,_id,_owner,fields)=>Object.assign(plan,fields)),
    applySavedPlanSlot:jest.fn(async (_c,_owner,task,event,start,end,due)=>{
      Object.assign(event,{start_at:start.toISOString(),end_at:end.toISOString()});
      task.due_at=due?.toISOString() ?? null;
    }),
    updateSavedPlanTask:jest.fn(),
  };
  return {plan,tasks,events,repo,service:new PersonalAssistantService(repo as any)};
}
it('changes title and extends end without touching sessions, requires confirmation and rejects replay',async()=>{
  const {service,repo}=fixture();
  const dto={title:'Revised',end_date:'2099-01-15'};
  const preview=await service.updatePlan('1','7',dto,true);
  expect(preview).toMatchObject({moved_sessions:0});
  expect(repo.updatePlanFields).not.toHaveBeenCalled();
  await expect(service.updatePlan('1','7',dto)).rejects.toThrow('Confirm');
  const confirmed={...dto,confirmed:true,expected_version:(preview as any).version};
  expect(await service.updatePlan('1','7',confirmed)).toMatchObject({title:'Revised',progress_percent:50});
  await expect(service.updatePlan('1','7',confirmed)).rejects.toThrow('Confirm');
  expect(repo.applySavedPlanSlot).not.toHaveBeenCalled();
});
it('shifts only open sessions and preserves partial and completed progress',async()=>{
  const {service,tasks,events}=fixture();
  const before=structuredClone([tasks[0],events[0]]);
  const dto={start_date:'2099-01-02'};
  const preview=await service.updatePlan('1','7',dto,true);
  expect(preview).toMatchObject({moved_sessions:1});
  await service.updatePlan('1','7',{...dto,confirmed:true,expected_version:(preview as any).version});
  expect([tasks[0],events[0]]).toEqual(before);
  expect(tasks[1]).toMatchObject({progress_percent:40,due_at:'2099-01-04T11:00:00.000Z'});
  expect(events[1].start_at).toBe('2099-01-04T10:00:00.000Z');
});
it('blocks shortening beyond existing sessions and detects explicit slot conflict',async()=>{
  const {service,events,repo}=fixture();
  await expect(service.updatePlan('1','7',{end_date:'2099-01-02'},true)).rejects.toThrow('exceed');
  events.push({id:'22',title:'External',status:'scheduled',plan_id:'8',
    start_at:'2099-01-05T10:00:00Z',end_at:'2099-01-05T11:00:00Z'});
  const dto={slots:[{task_id:'11',starts_at:'2099-01-05T10:00:00Z',ends_at:'2099-01-05T12:00:00Z'}]};
  const preview=await service.updatePlan('1','7',dto,true);
  expect(preview).toMatchObject({conflict_ratio:1,suggest_alternative:true});
  const confirmed={...dto,confirmed:true,expected_version:(preview as any).version};
  await expect(service.updatePlan('1','7',confirmed)).rejects.toThrow('conflicts');
  await service.updatePlan('1','7',{...confirmed,allow_conflict:true});
  expect(events[1].end_at).toBe('2099-01-05T12:00:00.000Z');
  expect(repo.applySavedPlanSlot).toHaveBeenCalledTimes(1);
});
it('rejects foreign plans and refuses replacement of the existing task set',async()=>{
  const {service,repo}=fixture();
  await expect(service.updatePlan('2','7',{title:'Other'},true)).rejects.toThrow();
  await expect(service.updatePlan('1','7',{sessions:[{title:'Replace'}]},true)).rejects.toThrow('preserve');
  expect(repo.updatePlanFields).not.toHaveBeenCalled();
});

it('previews additional linked sessions without replacing progressed work',async()=>{
 const {service,repo}=fixture();
 const preview=await service.updatePlan('1','7',{total_sessions:3,
  additional_sessions:[{title:'Extra',starts_at:'2099-01-05T10:00:00Z',ends_at:'2099-01-05T11:00:00Z'}]},true);
 expect(preview).toMatchObject({added_sessions:1,removed_sessions:0,total_sessions:3});
 expect(repo.updatePlanFields).not.toHaveBeenCalled();
 await expect(service.updatePlan('1','7',{total_sessions:1,remove_session_ids:['10']},true)).rejects.toThrow();
});

it('binds intelligent rescheduling to the read snapshot before preparing or applying slots',async()=>{
  const {service,tasks,repo}=fixture();
  const snapshot=await service.reschedulingSnapshot('1','7');
  expect(snapshot.sessions.map(s=>[s.task_id,s.status,s.event?.id])).toEqual([
    ['10','completed','20'],['11','partial','21'],
  ]);
  const dto={source_version:snapshot.version,slots:[
    {task_id:'11',starts_at:'2099-01-05T10:00:00Z',ends_at:'2099-01-05T11:00:00Z'},
  ]};
  const preview=await service.updatePlan('1','7',dto,true);
  expect(preview).toMatchObject({moved_sessions:1});
  tasks[1].progress_percent=50;
  await expect(service.updatePlan('1','7',{...dto,confirmed:true,expected_version:(preview as any).version}))
    .rejects.toThrow('source changed');
  expect(repo.applySavedPlanSlot).not.toHaveBeenCalled();
});

it('shifts timestamp plans by local days and writes an exclusive local deadline boundary',async()=>{
  const {service,plan,tasks,events,repo}=fixture();
  Object.assign(plan,{start_at:new Date('2098-12-31T17:00:00Z'),target_end_at:new Date('2099-01-09T17:00:00Z')});
  repo.updatePlanFields.mockImplementation(async (_c,_id,_owner,fields)=>{
    Object.assign(plan,fields,{start_at:fields.start_date,target_end_at:fields.end_date});
  });
  const dto={start_date:'2099-01-02',end_date:'2099-01-15'};
  const preview:any=await service.updatePlan('1','7',dto,true);
  expect(preview).toMatchObject({start_date:'2099-01-02',end_date:'2099-01-15'});
  await service.updatePlan('1','7',{...dto,confirmed:true,expected_version:preview.version});
  expect(events[1].start_at).toBe('2099-01-04T10:00:00.000Z');
  expect(tasks[1].progress_percent).toBe(40);
  expect((plan as any).start_at.toISOString()).toBe('2099-01-01T17:00:00.000Z');
  expect((plan as any).target_end_at.toISOString()).toBe('2099-01-15T17:00:00.000Z');
});

it('rejects a session just after local deadline midnight even though the UTC day is unchanged',async()=>{
  const {service}=fixture();
  await expect(service.updatePlan('1','7',{end_date:'2099-01-05',slots:[{
    task_id:'11',starts_at:'2099-01-05T16:30:00Z',ends_at:'2099-01-05T17:30:00Z',
  }]},true)).rejects.toThrow('exceed');
});

it('refuses SUCCESS if a moved session loses its persisted progress during readback',async()=>{
  const {service,repo,tasks}=fixture();
  const dto={start_date:'2099-01-02'};
  const preview:any=await service.updatePlan('1','7',dto,true);
  const original=repo.applySavedPlanSlot.getMockImplementation()!;
  repo.applySavedPlanSlot.mockImplementation(async(...args)=>{
    await original(...args);tasks[1].progress_percent=0;
  });
  await expect(service.updatePlan('1','7',{...dto,confirmed:true,expected_version:preview.version}))
    .rejects.toThrow('readback');
});

it('refuses resize SUCCESS when a supposedly removed task/event remains active',async()=>{
 const {service,repo,tasks}=fixture();
 tasks[1].status='pending';tasks[1].progress_percent=0;
 (repo as any).softDeleteTask=jest.fn();
 repo.buildPlanRecord=async()=>({total_sessions:1}) as any;
 const dto={total_sessions:1,remove_session_ids:['11']};
 const preview:any=await service.updatePlan('1','7',dto,true);
 await expect(service.updatePlan('1','7',{...dto,confirmed:true,expected_version:preview.version})).rejects.toThrow('readback');
});
