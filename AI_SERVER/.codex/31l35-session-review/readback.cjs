const fs=require('fs'),path=require('path'),root=path.resolve(__dirname,'../../..');
require(path.join(root,'BE/node_modules/dotenv')).config({path:path.join(root,'BE/.env'),quiet:true});
const mysql=require(path.join(root,'BE/node_modules/mysql2/promise'));
(async()=>{const db=await mysql.createConnection({host:process.env.DB_HOST,port:Number(process.env.DB_PORT),user:process.env.DB_USER,password:process.env.DB_PASSWORD,database:process.env.DB_NAME,timezone:'Z'});
try{if(process.env.DB_NAME!=='aiva_iot'||Number(process.env.DB_PORT)!==3306)throw Error('Official database required');await db.query('SET SESSION TRANSACTION READ ONLY');await db.beginTransaction();
const result={mutated:false};
const[e]=await db.execute("SELECT id,user_id,title,start_at,end_at,status,recurrence_rule,voice_mutation_receipts FROM personal_events WHERE user_id=2 AND (title IN ('học toán','học tiếng Anh','học, đàn guitar') OR title LIKE 'học%đàn guitar%') ORDER BY id");result.events=e;
const[t]=await db.query("SELECT TABLE_NAME,COLUMN_NAME FROM information_schema.columns WHERE TABLE_SCHEMA=DATABASE() AND (TABLE_NAME LIKE '%occurrence%' OR TABLE_NAME LIKE '%reminder%')");result.schema=t;
const[reminders]=await db.execute('SELECT id,event_id,user_id,remind_at,advance_minutes,status FROM personal_reminders WHERE user_id=2 AND event_id IN (684,685) ORDER BY event_id,remind_at');result.reminders=reminders;
const[plans]=await db.execute('SELECT id,user_id,title,goal,status,start_at,target_end_at,created_at,updated_at FROM personal_plans WHERE user_id=2 ORDER BY id DESC LIMIT 5');result.latest_plans=plans;
const[cols]=await db.query("SELECT COLUMN_NAME FROM information_schema.columns WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='personal_memories'");
const fields=['id','user_id','memory_type','content','memory_key','memory_value','category','source','consented_at','created_at','updated_at','deleted_at'].filter(n=>cols.some(c=>c.COLUMN_NAME===n));
const[memories]=await db.query('SELECT '+fields.map(n=>'`'+n+'`').join(',')+' FROM personal_memories WHERE user_id=2 ORDER BY id DESC LIMIT 8');result.latest_memories=memories;
if(process.argv.includes('--phase36')){
const evidence=JSON.parse(fs.readFileSync(path.resolve(__dirname,'../31l36-reliability/fixture-planning-e2e.json'),'utf8'));
const planId=evidence.cases.find(c=>c.saved_plan_id)?.saved_plan_id;if(!/^\d+$/.test(String(planId)))throw Error('Fixture plan ID required');
const[tasks]=await db.execute("SELECT t.id,t.plan_id,t.title,t.status,t.due_at,JSON_EXTRACT(t.result,'$.pa06_event_id') AS event_id FROM personal_tasks t JOIN personal_plans p ON p.id=t.plan_id AND p.user_id=t.user_id WHERE p.user_id=2 AND p.id=? AND p.title LIKE '%31L36-%' ORDER BY t.id",[planId]);result.fixture_tasks=tasks;
const[events]=await db.execute("SELECT e.id,e.title,e.start_at,e.end_at,e.status FROM personal_events e JOIN personal_tasks t ON CAST(JSON_UNQUOTE(JSON_EXTRACT(t.result,'$.pa06_event_id')) AS UNSIGNED)=e.id AND t.user_id=e.user_id JOIN personal_plans p ON p.id=t.plan_id AND p.user_id=t.user_id WHERE p.user_id=2 AND p.id=? AND p.title LIKE '%31L36-%' ORDER BY e.start_at",[planId]);result.fixture_events=events;
const[receipts]=await db.execute("SELECT id,action,entity_id,occurred_at,JSON_UNQUOTE(JSON_EXTRACT(metadata,'$.operation_id')) AS operation_id,JSON_EXTRACT(metadata,'$.event_ids') AS event_ids FROM audit_logs WHERE actor_user_id=2 AND entity_id=? AND action='pa06.plan.commit' ORDER BY id",[planId]);result.fixture_plan_receipts=receipts;
}
await db.rollback();const dest=process.argv.includes('--phase36')?path.resolve(__dirname,'../31l36-reliability/sql-after-fixtures.json'):path.join(__dirname,'readback.json');fs.writeFileSync(dest,JSON.stringify(result,null,2));console.log(JSON.stringify({latest_plans:plans.slice(0,1),latest_memories:memories.slice(0,1),fixture_tasks:result.fixture_tasks,fixture_events:result.fixture_events,receipts:result.fixture_plan_receipts,mutated:false}));
}finally{await db.end();}})().catch(e=>{console.error(e.code||e.name);process.exitCode=1});
