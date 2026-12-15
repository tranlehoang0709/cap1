import { PersonalAssistantService } from '../src/modules/personal-assistant/personal-assistant.service';
import { PersonalAssistantRepository } from '../src/modules/personal-assistant/personal-assistant.repository';
import { UpdateTaskDto, ReopenTaskDto } from '../src/modules/personal-assistant/dto/personal-assistant.dto';
import { plainToInstance } from 'class-transformer';
import { validate } from 'class-validator';
import * as deadline from '../src/modules/calendar/deadline-warning';

function fixture(owner='2') {
  let row:any={id:'1',user_id:owner,plan_id:'8',title:'Session',status:'pending',progress_percent:0,
    updated_at:'2026-12-10T10:00:00Z',daily_outcome:null};
  const repo:any={withTransaction:async(fn:any)=>fn({}),findTaskByIdRaw:async()=>row,
    markTaskNotCompleted:jest.fn(async()=>row={...row,daily_outcome:'not_completed'}),
    syncPlanCompletionStatus:jest.fn()};
  return {repo,service:new PersonalAssistantService(repo),row:()=>row};
}

it('records explicit non-completion through the shared task service and is idempotent',async()=>{
  const f=fixture();
  const first=await (f.service as any).confirmTaskResult('2','1',false);
  expect(first.daily_outcome).toBe('not_completed');
  await (f.service as any).confirmTaskResult('2','1',false);
  expect(f.repo.markTaskNotCompleted).toHaveBeenCalledTimes(1);
  expect(f.repo.syncPlanCompletionStatus).toHaveBeenCalledWith(expect.anything(),'8');
});
it('rejects another owner and stale versions before a result write',async()=>{
  const f=fixture('99');
  await expect((f.service as any).confirmTaskResult('2','1',false)).rejects.toThrow();
  expect(f.repo.markTaskNotCompleted).not.toHaveBeenCalled();
  const own=fixture();
  await expect((own.service as any).confirmTaskResult('2','1',false,undefined,'stale')).rejects.toThrow();
  expect(own.repo.markTaskNotCompleted).not.toHaveBeenCalled();
});
it('stores negative result without overwriting task/event identity in JSON',async()=>{
  const calls:any[]=[];
  const repo=new PersonalAssistantRepository({} as any);
  (repo as any).findTaskByIdRaw=async()=>({id:'1',user_id:'2',daily_outcome:'not_completed'});
  const conn:any={execute:async(sql:string,args:any[])=>{calls.push([sql,args]);return [[]];}};
  await (repo as any).markTaskNotCompleted(conn,'1');
  expect(calls[0][0]).toContain('JSON_SET');
  expect(calls[0][0]).toContain('COALESCE(result');
  expect(calls[0][0]).toContain('not_completed');
});
it.each([UpdateTaskDto,ReopenTaskDto])('rejects partial result writes in %p',async(dto)=>{
  expect(await validate(plainToInstance(dto,{status:'partial',progress_percent:50}))).not.toHaveLength(0);
});
it('filters the owned task lookup by linked event start before ambiguity resolution',async()=>{
  const calls:any[]=[];
  const repo=new PersonalAssistantRepository({execute:async(sql:string,args:any[])=>{calls.push([sql,args]);return [[]];}} as any);
  (repo as any).taskPlanSchema=async()=>({taskHasEventId:false,planHasDeletedAt:false});
  await (repo as any).findTasksByTitleReference('2','Session',{
    start_at:'2026-12-10T17:00:00Z',end_at:'2026-12-11T17:00:00Z',start_time:'07:00'});
  expect(calls[0][0]).toContain('ev.start_at');
  expect(calls[0][0]).toContain('CONVERT_TZ');
  expect(calls[0][1]).toContain('07:00');
  expect(calls[0][1][0]).toBe('2');
  expect(calls[0][0]).toContain('OR ? LIKE CONCAT');
});
it('does not count unanswered sessions as missed; counts confirmed negative results',async()=>{
  let rows:any[]=Array.from({length:3},(_,i)=>({id:String(i+1),plan_id:'8',session_number:i+1,status:'pending',daily_outcome:null}));
  const repo=new PersonalAssistantRepository({execute:async()=>[rows]} as any);
  (repo as any).taskPlanSchema=async()=>({taskHasEventId:false,planHasDeletedAt:false,taskOrderCol:'step_order'});
  expect(await repo.getMissedPlanSessions('2',new Date())).toEqual([]);
  rows=rows.map(r=>({...r,daily_outcome:'not_completed'}));
  expect(await repo.getMissedPlanSessions('2',new Date())).toMatchObject([{consecutive_missed_sessions:3}]);
});
it('asks at the configured Vietnam review time, before23:00, only for unconfirmed tasks of that day',()=>{
  const task:any={id:'1',user_id:'2',title:'Session',status:'pending',due_at:new Date('2026-12-10T13:00:00Z')};
  const due=(deadline as any).dailyReviewDue;
  expect(typeof due).toBe('function');
  expect(due(task,new Date('2026-12-10T15:29:00Z'),'22:30')).toBe(false);
  expect(due(task,new Date('2026-12-10T15:30:00Z'),'22:30')).toBe(true);
  expect(due(task,new Date('2026-12-10T16:00:00Z'),'22:30')).toBe(false);
  expect(due({...task,result:{daily_completion:{outcome:'not_completed'}}},new Date('2026-12-10T15:30:00Z'),'22:30')).toBe(false);
  expect(due({...task,status:'completed'},new Date('2026-12-10T15:30:00Z'),'22:30')).toBe(false);
  expect(due(task,new Date('2026-12-11T15:30:00Z'),'22:30')).toBe(false);
});
it('reuses the owner-locked reminder sweep and emits one BOTH review per task/day without changing task results',async()=>{
  const task:any={id:'1234567890123456789',user_id:'2',title:'T'.repeat(100),status:'pending',due_at:new Date('2026-12-10T13:00:00Z')};
  const reminders:any[]=[];const writes:any[]=[];
  const execute=async(sql:string,p:any[]=[])=>{
    const text=sql.trim();
    if (text.startsWith('SELECT DISTINCT user_id')) return [[{user_id:'2'}]];
    if (text.startsWith('SELECT id FROM users')) return [[{id:'2'}]];
    if (text.startsWith('SELECT t.*,ev.start_at')) return [[task]];
    if (text.startsWith('SELECT id FROM personal_reminders'))return [reminders.filter(r=>r.user_id===p[0]&&r.task_id===p[1]&&r.message.endsWith(p[2].slice(1)))];
    if (text.startsWith('SELECT'))return [[]];
    writes.push(text);return [{affectedRows:0}];
  };
  const repo=new PersonalAssistantRepository({execute} as any);
  (repo as any).taskPlanSchema=async()=>({taskHasEventId:false,taskOrderCol:'step_order'});
  (repo as any).withTransaction=async(fn:any)=>fn({execute});
  (repo as any).getMissedPlanSessions=async()=>[];
  (repo as any).insertReminder=async(_:any,input:any)=>{reminders.push({...input,id:'1'});return input;};
  const now=new Date('2026-12-10T15:30:00Z');
  await repo.sweepTaskAlerts(now,{enabled:false,reviewTime:'22:30'});
  expect(reminders).toHaveLength(0);
  const review={enabled:true,reviewTime:'22:30'};
  await repo.sweepTaskAlerts(now,review);await repo.sweepTaskAlerts(now,review);
  expect(reminders).toHaveLength(1);
  expect(reminders[0].channel).toBe('BOTH');
  expect([...reminders[0].message].length).toBeLessThanOrEqual(200);
  expect(reminders[0].message).toContain('1 việc chưa hoàn thành');
  expect(reminders[0].message).toContain('Website hoặc giọng nói trước 23:00');
  expect(reminders[0].message).not.toContain('?');
  expect(writes.every(sql=>!sql.includes('pending_confirmations'))).toBe(true);
  expect(writes.every(sql=>!sql.includes('UPDATE personal_tasks'))).toBe(true);
  task.result={daily_completion:{outcome:'not_completed'}};
  await repo.sweepTaskAlerts(now,review);expect(reminders).toHaveLength(1);
});
it('preserves accent-insensitive owned title lookup when validating reverse references',async()=>{
  const row:any={id:'1',user_id:'2',title:'Luyện đàn',status:'pending'};
  const service=new PersonalAssistantService({findTasksByTitleReference:async()=>[row]} as any);
  expect((await service.resolveTaskReference('2','luyen dan',true)).id).toBe('1');
});
