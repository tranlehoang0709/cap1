// Isolated MySQL evidence and optional existing-service completion of synthetic fixture only.
require('../../../BE/node_modules/ts-node/register/transpile-only');
const mysql=require('../../../BE/node_modules/mysql2/promise'),crypto=require('crypto');
const {PersonalAssistantRepository}=require('../../../BE/src/modules/personal-assistant/personal-assistant.repository');
const {PersonalAssistantService}=require('../../../BE/src/modules/personal-assistant/personal-assistant.service');
const hash=x=>crypto.createHash('sha256').update(JSON.stringify(x)).digest('hex');
async function main(){
 const pool=mysql.createPool({host:'127.0.0.1',port:43316,user:'p31i2',password:'Isolated-31i2-Only!',
  database:'aiva_iot_test_31i2',timezone:'Z',supportBigNumbers:true,bigNumberStrings:true});
 try{
  const [columns]=await pool.query('SELECT TABLE_NAME,COLUMN_NAME,COLUMN_TYPE,IS_NULLABLE FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() ORDER BY TABLE_NAME,ORDINAL_POSITION');
  const [protectedEvents]=await pool.query('SELECT * FROM personal_events WHERE id IN (89,90,91,92) ORDER BY id');
  const out={tables:new Set(columns.map(c=>c.TABLE_NAME)).size,schema_hash:hash(columns),protected_event_hash:hash(protectedEvents)};
  if(out.tables!==37)throw Error('Expected exactly 37 tables');
  const [protectedPlan]=await pool.query('SELECT * FROM personal_plans WHERE id=10'); out.protected_plan10_hash=hash(protectedPlan);
  const id=process.argv[2];
  if(id){
   if(!/^[1-9]\d*$/.test(id))throw Error('Invalid fixture id');
   const repo=new PersonalAssistantRepository(pool),service=new PersonalAssistantService(repo);
   const before=await service.getPlan('9',id);
   if(!before.title.startsWith('FixturePlanning'))throw Error('Synthetic fixture required');
   if(process.argv.includes('--cancel-remaining')){
    // Fresh service preview after MySQL readback, never replay an UNKNOWN device execution.
    out.before_cleanup={status:before.status,completed:before.completed_sessions};
    const preview=await service.cancelSavedPlan('9',id,'remaining');
    if(preview.version)await service.cancelSavedPlan('9',id,'remaining',undefined,preview.version);
   }
   if(process.argv.includes('--complete-one')){
    const first=before.sessions.find(s=>s.status!=='cancelled');
    if(!first)throw Error('No fixture session');
    const done=await service.completePlanSession('9',id,first.task_id,{});
    const replay=await service.completePlanSession('9',id,first.task_id,{});
    if(done.completed_sessions!==replay.completed_sessions || replay.already_completed!==true)throw Error('Duplicate completion changed progress');
    out.progress={completed:done.completed_sessions,total:done.total_sessions,percent:done.progress_percent,replay:replay.already_completed};
   }
   out.receipts=(await pool.execute("SELECT action,entity_id,metadata,occurred_at FROM audit_logs WHERE actor_user_id=? AND entity_type='personal_plan' AND entity_id=? ORDER BY id",['9',id]))[0];
   out.plan=await service.getPlan('9',id);
   const [tasks]=await pool.execute('SELECT id,user_id,plan_id,step_order,status,progress_percent,due_at,completed_at,deleted_at,result FROM personal_tasks WHERE plan_id=? ORDER BY step_order,id',[id]);
   out.tasks=tasks;
   const ids=tasks.map(t=>t.result?.pa06_event_id).filter(Boolean);
   out.events=ids.length?(await pool.query('SELECT id,user_id,title,start_at,end_at,status,timezone FROM personal_events WHERE id IN (?) ORDER BY id',[ids]))[0]:[];
   out.reminders=(await pool.execute('SELECT id,user_id,task_id,title,remind_at,advance_minutes,status FROM personal_reminders WHERE user_id=? AND title LIKE ? ORDER BY id',['9','[PA-06:deadline:'+id+':%']))[0];
   if(out.reminders.length)out.deliveries=(await pool.query('SELECT reminder_id,delivery_channel,status,attempt_count FROM reminder_deliveries WHERE reminder_id IN (?) ORDER BY id',[out.reminders.map(r=>r.id)]))[0];
   const taskIds=tasks.map(t=>t.id);
   out.linked_reminders=taskIds.length?(await pool.query('SELECT id,user_id,task_id,event_id,title,remind_at,status FROM personal_reminders WHERE user_id=? AND (task_id IN (?) OR event_id IN (?)) ORDER BY id',['9',taskIds,ids.length?ids:[null]]))[0]:[];
   const reminderIds=[...new Set([...out.reminders,...out.linked_reminders].map(r=>r.id))];
   out.all_deliveries=reminderIds.length?(await pool.query('SELECT reminder_id,delivery_channel,status,attempt_count FROM reminder_deliveries WHERE reminder_id IN (?) ORDER BY id',[reminderIds]))[0]:[];
   if(tasks.some(t=>String(t.user_id)!=='9')||out.events.some(e=>String(e.user_id)!=='9'))throw Error('Fixture owner mismatch');
  }
  console.log(JSON.stringify(out));
 }finally{await pool.end();}
}
main().catch(error=>{console.error(error.name+': '+error.message);process.exitCode=1;});
