import { recordReminderReceipt } from '../src/modules/calendar/reminder-receipt';
import * as deadline from '../src/modules/calendar/deadline-warning';
import { ConflictException } from '@nestjs/common';
import { CalendarConfirmationService } from '../src/modules/calendar/confirmation.service';
import { PersonalAssistantRepository } from '../src/modules/personal-assistant/personal-assistant.repository';
import { deadlineSchedule,deadlineConfig,deadlineRevision,saveDeadlineConfig,syncDeadlineWarnings,
  DEADLINE_CONFIG,deadlineMinutes,deadlineMessage,deadlineDeliverySql } from '../src/modules/calendar/deadline-warning';

const now=new Date('2030-12-01T02:00:00Z'),due=new Date('2030-12-06T02:00:00Z');
function fixture() {
  const task:any={id:'21',user_id:'7',title:'Report',status:'pending',due_at:due,updated_at:now};
  const reminders:any[]=[],deliveries:any[]=[];
  const conn:any={beginTransaction:jest.fn(),commit:jest.fn(),rollback:jest.fn(),release:jest.fn(),
    execute:jest.fn(async(sql:string,p:any[]=[])=>{
      sql=sql.trim();
      if(sql.includes('information_schema.COLUMNS')) return [[{TABLE_NAME:'personal_tasks',COLUMN_NAME:'session_number'},{TABLE_NAME:'personal_tasks',COLUMN_NAME:'event_id'}]];
      if(sql.startsWith('SELECT DISTINCT user_id')) return [[{user_id:'7'}]];
      if(sql.startsWith('SELECT t.id, t.plan_id')||sql.startsWith('SELECT r.id, r.task_id'))return [[]];
      if(sql.startsWith('SELECT id FROM users')) return [[{id:p[0]}]];
      if(sql.startsWith('SELECT * FROM personal_tasks')||sql.startsWith('SELECT t.*,ev.start_at')) return [[task]];
      if(sql.startsWith('SELECT * FROM personal_plans')) return [[]];
      if(sql.startsWith('SELECT * FROM personal_reminders')) {
        if(sql.includes('task_id IS NULL'))return [reminders.filter(r=>r.user_id===p[0]&&r.task_id===null&&r.title.startsWith(p[1].slice(0,-1)))];
        const rows=reminders.filter(r=>r.user_id===p[0]&&r.task_id===p[1]);
        return [p[2]===DEADLINE_CONFIG+'%'?rows.filter(r=>r.title.startsWith(DEADLINE_CONFIG)):
          rows.filter(r=>r.title.startsWith('[PA-22:')&&!r.title.startsWith(DEADLINE_CONFIG))];
      }
      if(sql.startsWith('SELECT * FROM reminder_deliveries')) return [deliveries.filter(d=>d.reminder_id===p[0])];
      if(sql.startsWith('INSERT INTO personal_reminders')) {
        const id=String(reminders.length+31);
        if(sql.includes("'disabled'")) reminders.push({id,user_id:p[0],task_id:p[1],event_id:null,title:p[2],timezone:p[3],status:'disabled'});
        else reminders.push({id,user_id:p[0],task_id:p[1],event_id:p[2],remind_at:p[3],title:p[4],timezone:p[5],advance_minutes:p[6],status:'scheduled'});
        return [{insertId:id}];
      }
      if(sql.startsWith('INSERT INTO reminder_deliveries')) {
        const id=String(deliveries.length+41);deliveries.push({id,reminder_id:p[0],device_id:p[1],delivery_channel:p[2],idempotency_key:p[3],status:'pending',attempt_count:0});return [{insertId:id}];
      }
      if(sql.startsWith('UPDATE personal_reminders SET title=')) {
        const r=reminders.find(r=>r.id===p[2]&&r.user_id===p[3]);r.title=p[0];r.timezone=p[1];return [{affectedRows:1}];
      }
      if(sql.startsWith('UPDATE personal_reminders SET status=')) {
        const r=reminders.find(r=>r.id===p[0]&&r.user_id===p[1]);
        if(sql.includes("status='scheduled'"))r.status='scheduled';
        else if(['scheduled','pending','disabled'].includes(r.status))r.status='cancelled';
        return [{affectedRows:1}];
      }
      if(sql.startsWith('UPDATE reminder_deliveries SET status=')) {
        for(const d of deliveries.filter(d=>d.reminder_id===p[0])) {
          if(sql.includes("status='cancelled'")&&['pending','failed'].includes(d.status))d.status='cancelled';
          else if(sql.includes("status='pending'")&&d.status==='cancelled'&&d.attempt_count===0)d.status='pending';
        }return [{affectedRows:1}];
      }
      throw new Error('Unmocked SQL '+sql);
    })};
  const pool:any={getConnection:async()=>conn,execute:conn.execute};
  return {task,reminders,deliveries,conn,pool};
}
const settings={enabled:true,minutes:[4320,1440],revision:0,timezone:'Asia/Ho_Chi_Minh'};

it('schedules plan deadline warnings through shared storage, invalidates old deadlines and cancels on plan cancellation',async()=>{
  expect(typeof (deadline as any).syncPlanDeadlineWarnings).toBe('function');
  const f=fixture(),plan:any={id:'4',user_id:'7',title:'Course',status:'active',target_end_at:due};
  const sync=(deadline as any).syncPlanDeadlineWarnings;
  await sync(f.conn,'7',plan,now);await sync(f.conn,'7',plan,now);
  expect(f.reminders).toHaveLength(2);expect(f.deliveries).toHaveLength(4);
  expect(f.reminders.map(r=>r.remind_at.toISOString())).toEqual(['2030-12-03T02:00:00.000Z','2030-12-05T02:00:00.000Z']);
  await sync(f.conn,'7',plan,new Date('2030-12-03T02:00:01Z'));
  expect(f.reminders.every(r=>r.status==='scheduled')).toBe(true);
  f.deliveries[0].status='delivered';f.deliveries[0].attempt_count=1;
  plan.target_end_at=new Date(+due+86400000);
  await sync(f.conn,'7',plan,now);
  expect(f.reminders).toHaveLength(4);
  expect(f.deliveries[0].status).toBe('delivered');
  expect(f.deliveries.slice(1,4).every(d=>d.status==='cancelled')).toBe(true);
  plan.status='cancelled';await sync(f.conn,'7',plan,now);
  expect(f.deliveries.slice(4).every(d=>d.status==='cancelled')).toBe(true);
  await expect(sync(f.conn,'other',plan,now)).rejects.toThrow();
});
beforeEach(()=>{jest.useFakeTimers();jest.setSystemTime(now);});
afterEach(()=>jest.useRealTimers());
it('schedules both exact future offsets, not retrospective near/overdue alerts',()=>{
  expect(deadlineSchedule(fixture().task,settings,now).map(i=>i.at.toISOString())).toEqual(['2030-12-03T02:00:00.000Z','2030-12-05T02:00:00.000Z']);
  const near={...fixture().task,due_at:new Date(now.getTime()+2*86400000)};
  expect(deadlineSchedule(near,settings,now).map(i=>i.minutes)).toEqual([1440]);
  expect(deadlineSchedule({...near,due_at:new Date(now.getTime()+3600000)},settings,now)).toEqual([]);
  expect(deadlineSchedule({...near,due_at:now},settings,now)).toEqual([]);
  expect(deadlineSchedule({...near,due_at:null},settings,now)).toEqual([]);
});
it.each(['completed','cancelled'])('does not schedule %s tasks',status=>{
  expect(deadlineSchedule({...fixture().task,status},settings,now)).toEqual([]);
});
it('reuses BOTH delivery storage and remains idempotent across repository restart',async()=>{
  const f=fixture();await syncDeadlineWarnings(f.conn,'7',f.task,now);await syncDeadlineWarnings(f.conn,'7',f.task,now);
  expect(f.reminders).toHaveLength(2);expect(f.deliveries).toHaveLength(4);
  expect(f.deliveries.map(d=>d.delivery_channel)).toEqual(['WEB','VOICE','WEB','VOICE']);
  expect(new Set(f.deliveries.map(d=>d.idempotency_key)).size).toBe(4);
  await new PersonalAssistantRepository(f.pool).sweepTaskAlerts(now);
  expect(f.reminders).toHaveLength(2);
});
it('deadline change cancels old pending deliveries but preserves completed and queued evidence',async()=>{
  const f=fixture();await syncDeadlineWarnings(f.conn,'7',f.task,now);
  f.deliveries[0].status='delivered';f.deliveries[0].attempt_count=1;
  f.deliveries[1].status='queued';f.deliveries[1].attempt_count=1;
  const evidence=structuredClone(f.deliveries.slice(0,2));f.task.due_at=new Date(due.getTime()+86400000);
  await syncDeadlineWarnings(f.conn,'7',f.task,now);
  expect(f.deliveries.slice(0,2)).toEqual(evidence);expect(f.deliveries.slice(2,4).every(d=>d.status==='cancelled')).toBe(true);
  expect(f.reminders).toHaveLength(4);expect(f.task.title).toBe('Report');
});
it('completion cancels only pending output and keeps history',async()=>{
  const f=fixture();await syncDeadlineWarnings(f.conn,'7',f.task,now);
  f.deliveries[0].status='acknowledged';f.deliveries[0].attempt_count=1;
  f.task.status='completed';await syncDeadlineWarnings(f.conn,'7',f.task,now);
  expect(f.deliveries[0].status).toBe('acknowledged');expect(f.deliveries.slice(1).every(d=>d.status==='cancelled')).toBe(true);
});
it('configuration is confirmed, durable, delivery-free, revision checked, and never changes task deadline',async()=>{
  const f=fixture(),before=structuredClone(f.task);
  const revision=deadlineRevision(f.task,settings);
  const result=await saveDeadlineConfig(f.conn,'7',f.task,revision,{minutes:[2880,120],enabled:true,timezone:'Asia/Ho_Chi_Minh'},now);
  expect(result.minutes).toEqual([2880,120]);expect(result.revision).toMatch(/^[a-f0-9]{64}$/);
  expect(f.task).toEqual(before);const config=f.reminders.find(r=>r.title.startsWith(DEADLINE_CONFIG));
  expect(config.status).toBe('disabled');expect(f.deliveries.some(d=>d.reminder_id===config.id)).toBe(false);
  expect((await deadlineConfig(f.conn,'7','21')).config.minutes).toEqual([2880,120]);
  const count=f.reminders.length;
  await expect(saveDeadlineConfig(f.conn,'7',f.task,revision,{enabled:false,timezone:'UTC'},now)).rejects.toThrow(ConflictException);
  expect(f.reminders).toHaveLength(count);
});
it('disable and re-enable only never attempted future deliveries',async()=>{
  const f=fixture();await syncDeadlineWarnings(f.conn,'7',f.task,now);
  f.deliveries[1].status='queued';f.deliveries[1].attempt_count=1;
  let config=(await deadlineConfig(f.conn,'7','21')).config;
  await saveDeadlineConfig(f.conn,'7',f.task,deadlineRevision(f.task,config),{enabled:false,timezone:settings.timezone},now);
  expect(f.deliveries[1].status).toBe('queued');expect(f.deliveries[2].status).toBe('cancelled');
  config=(await deadlineConfig(f.conn,'7','21')).config;
  await saveDeadlineConfig(f.conn,'7',f.task,deadlineRevision(f.task,config),{enabled:true,timezone:settings.timezone},now);
  expect(f.deliveries[1].status).toBe('queued');expect(f.reminders[0].status).toBe('cancelled');
  expect(f.deliveries[2].status).toBe('pending');expect(f.reminders).toHaveLength(3);
});
it('rejects invalid offsets and does not re-enable a completed or overdue task',async()=>{
  for(const value of [[],[0],[1,1],[525601],['3'],[1.5]])expect(()=>deadlineMinutes(value)).toThrow();
  const f=fixture();f.task.status='completed';
  await expect(saveDeadlineConfig(f.conn,'7',f.task,deadlineRevision(f.task,settings),{enabled:true,timezone:'UTC'},now)).rejects.toThrow();
  expect(f.conn.execute.mock.calls.some((c:any)=>c[0].includes('INSERT'))).toBe(false);
});
it('owner checks reject a foreign task before configuration read/write',async()=>{
  const f=fixture();const repo=new PersonalAssistantRepository(f.pool);jest.spyOn(repo,'findTaskByIdRaw').mockResolvedValue(f.task);
  await expect(repo.taskWarningConfiguration('8','21')).rejects.toThrow();
  expect(f.conn.rollback).toHaveBeenCalled();expect(f.reminders).toEqual([]);
});
it('uses existing confirmation ownership, session, device, TTL and one-use consumption',()=>{
  const service=new CalendarConfirmationService({} as any);
  const p=service.prepare({userId:'7',deviceId:'9',sessionId:'s',operation:'deadline.configure',payload:{task_id:'21',minutes:[1440]}});
  for(const args of [['8','9','s'],['7','8','s'],['7','9','other']])
    expect(()=>service.consumeTask(p.pending_id,...args as [string,string,string],'deadline.configure')).toThrow();
  expect(service.consumeTask(p.pending_id,'7','9','s','deadline.configure').task_id).toBe('21');
  expect(()=>service.consumeTask(p.pending_id,'7','9','s','deadline.configure')).toThrow();
});
it('notification includes title, local deadline and remaining time without internal metadata',()=>{
  const text=deadlineMessage('Report',due,'Asia/Ho_Chi_Minh',now);
  expect(text).toContain('Report');expect(text).toContain('09:00');expect(text).toContain('5 ngày');expect(text).not.toContain('PA-22');
  expect(deadlineDeliverySql).toContain('t.status');expect(deadlineDeliverySql).toContain('t.due_at');
});

it('task deletion uses soft delete and retains alert history',async()=>{
  const f=fixture();await syncDeadlineWarnings(f.conn,'7',f.task,now);
  f.deliveries[0].status='delivered';f.deliveries[0].attempt_count=1;
  const repo=new PersonalAssistantRepository(f.pool);
  jest.spyOn(repo,'findTaskByIdRaw').mockResolvedValue(f.task);
  const execute=f.conn.execute.getMockImplementation();
  f.conn.execute.mockImplementation(async(sql:string,p:any[])=>{
    if(sql.startsWith('UPDATE personal_tasks SET deleted_at=')){f.task.deleted_at=now;return [{affectedRows:1}];}
    return execute(sql,p);
  });
  await repo.softDeleteTask(f.conn,'7','21');
  expect(f.task.deleted_at).toBe(now);expect(f.deliveries[0].status).toBe('delivered');
  expect(f.deliveries.slice(1).every(d=>d.status==='cancelled')).toBe(true);
  expect(f.conn.execute.mock.calls.some((c:any)=>c[0].startsWith('DELETE'))).toBe(false);
});
it('invalid deleted task never gets warning configuration',async()=>{
  const f=fixture(),repo=new PersonalAssistantRepository(f.pool);f.task.deleted_at=now;
  jest.spyOn(repo,'findTaskByIdRaw').mockResolvedValue(f.task);
  await expect(repo.taskWarningConfiguration('7','21')).rejects.toThrow();expect(f.reminders).toEqual([]);
});

it('shares only the selected deadline receipt across channels and preserves pending transport', async () => {
  const rows = [
    {id:'41', reminder_id:'31', channel:'WEB', status:'delivered', acknowledged_at:null as Date|null},
    {id:'42', reminder_id:'31', channel:'VOICE', status:'pending', acknowledged_at:null as Date|null},
    {id:'43', reminder_id:'32', channel:'WEB', status:'delivered', acknowledged_at:null as Date|null},
  ];
  const execute = jest.fn(async (sql:string, args:any[]) => {
    if(sql.includes('SELECT d.status')) {
      const device = sql.includes("d.device_id=?") ? args.at(-1) : undefined;
      const id = args.at(device ? -2 : -1);
      const row=rows.find(row=>row.id===id && args[0]==='7'
        && (row.channel==='WEB' || !device || device==='9'));
      return [row?[{...row,is_deadline:1}]:[]];
    }
    if(sql.includes('SELECT UTC_TIMESTAMP')) return [[{acknowledged_at:now}]];
    if(sql.includes("SET status = 'acknowledged'")) {
      const row=rows.find(row=>row.id===args[1])!;
      row.status='acknowledged';row.acknowledged_at=args[0];
    } else for(const row of rows.filter(row=>row.reminder_id===args[1])) {
      row.acknowledged_at ??= args[0];
    }
    return [{affectedRows:1}];
  });
  const conn={execute} as any;
  await expect(recordReminderReceipt(conn,'8',null,'41',undefined,'web')).rejects.toThrow();
  await expect(recordReminderReceipt(conn,'7','31','42')).rejects.toThrow();
  expect(rows[0].acknowledged_at).toBeNull();
  for(let i=0;i<2;i++) expect(await recordReminderReceipt(conn,'7',null,'41',undefined,'web'))
    .toMatchObject({reminderId:'31',status:'acknowledged',acknowledgedAt:now});
  expect(rows[1]).toMatchObject({status:'pending',acknowledged_at:now});
  expect(rows[2]).toMatchObject({status:'delivered',acknowledged_at:null});
  rows[1].status='delivered';
  await expect(recordReminderReceipt(conn,'7','31','42','8','deadline')).rejects.toThrow();
  expect(await recordReminderReceipt(conn,'7','31','42','9','deadline'))
    .toMatchObject({reminderId:'31',deliveryId:'42',acknowledgedAt:now});
  expect(execute.mock.calls.filter(([sql])=>sql.includes("SET status = 'acknowledged'"))).toHaveLength(2);
});

// ---- PA-12: remind once a plan is 30% of its sessions behind schedule ----
const sessions=(completed:number,dueOpen:number,future:number)=>[
  ...Array.from({length:completed},()=>({status:'completed',due:true})),
  ...Array.from({length:dueOpen},()=>({status:'pending',due:true})),
  ...Array.from({length:future},()=>({status:'pending',due:false}))];

it('a plan is behind only when the due-but-unfinished sessions reach 30% of the plan',()=>{
  expect(deadline.planBehind(sessions(1,3,6))).toMatchObject({behind:true,total:10,completed:1,expected:4});
  expect(deadline.planBehind(sessions(2,2,6)).behind).toBe(false);                 // 20% behind
  expect(deadline.planBehind(sessions(0,3,7)).behind).toBe(true);                  // exactly 30%
  expect(deadline.planBehind(sessions(5,0,5)).behind).toBe(false);                 // on schedule
  expect(deadline.planBehind([...sessions(0,2,1),{status:'cancelled',due:true}]).total).toBe(3);
  expect(deadline.planBehind([]).behind).toBe(false);
});

it('the plan reminder is Vietnamese, counts sessions and hides its tag when shown or spoken',()=>{
  const message=deadline.planBehindMessage('Học bơi',deadline.planBehind(sessions(1,3,6)),'9');
  expect(message).toContain('Kế hoạch Học bơi đang chậm so với lịch: mới hoàn thành 1 trên 10 buổi');
  expect(message).toContain('lẽ ra đã xong 4 buổi');
  expect(message.endsWith('[PA-12:9:1]')).toBe(true);
  expect(deadline.warningDisplayMessage(message)).not.toContain('[PA-12');
  expect(deadline.taskReviewNoticeSql).toContain('[PA-12:');
  expect(deadline.deadlineDeliverySql).toContain("behind_plan.status='active'");
});

it('the sweep reminds once per behind plan, then cancels the undelivered reminder after the user catches up',async()=>{
  const rows:any[]=[...sessions(1,3,6)].map((s,i)=>({id:String(100+i),plan_id:'9',plan_title:'Học bơi',status:s.status,due:s.due?1:0}));
  const reminders:any[]=[],cancelled:string[]=[];
  const conn:any={execute:jest.fn(async(sql:string,p:any[]=[])=>{
    sql=sql.trim();
    if(sql.includes('information_schema.COLUMNS')) return [[{TABLE_NAME:'personal_tasks',COLUMN_NAME:'session_number'},{TABLE_NAME:'personal_tasks',COLUMN_NAME:'event_id'}]];
    if(sql.startsWith('SELECT t.id, t.plan_id')) return [rows];
    if(sql.startsWith('SELECT r.id, r.task_id')) return [reminders.filter(r=>r.status==='pending')];
    if(sql.startsWith('SELECT id FROM personal_reminders')) return [reminders.filter(r=>r.message.endsWith(p[1].slice(1)))];
    if(sql.startsWith('UPDATE personal_reminders SET status')){cancelled.push(p[0]);reminders.find(r=>r.id===p[0]).status='cancelled';return [{}];}
    if(sql.startsWith('UPDATE reminder_deliveries')) return [{}];
    return [[]];
  })};
  const repo:any=new PersonalAssistantRepository({execute:conn.execute} as any);
  repo.insertReminder=jest.fn(async(_c:any,r:any)=>{reminders.push({...r,id:String(reminders.length+1),status:'pending'});});
  await repo.syncBehindPlanAlerts(conn,'7',now);
  await repo.syncBehindPlanAlerts(conn,'7',now);
  expect(reminders).toHaveLength(1);
  expect(reminders[0]).toMatchObject({task_id:'101',channel:'BOTH',user_id:'7'});
  expect(reminders[0].message).toContain('[PA-12:9:1]');
  rows[1].status='completed';rows[2].status='completed';                          // 3/4 due sessions done
  await repo.syncBehindPlanAlerts(conn,'7',now);
  expect(cancelled).toEqual(['1']);
  expect(reminders).toHaveLength(1);
});
