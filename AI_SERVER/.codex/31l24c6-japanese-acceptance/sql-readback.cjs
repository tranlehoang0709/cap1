const fs=require('fs'),path=require('path');const root=path.resolve(__dirname,'../../..');
require(path.join(root,'BE/node_modules/dotenv')).config({path:path.join(root,'BE/.env'),quiet:true});
const mysql=require(path.join(root,'BE/node_modules/mysql2/promise'));
(async()=>{if(process.env.DB_NAME!=='aiva_iot'||Number(process.env.DB_PORT)!==3306)throw Error('Official DB required');
const db=await mysql.createConnection({host:process.env.DB_HOST,port:3306,user:process.env.DB_USER,password:process.env.DB_PASSWORD,database:'aiva_iot',timezone:'Z'});
try{await db.query("SET time_zone='+00:00'");await db.query('SET SESSION TRANSACTION READ ONLY');await db.beginTransaction();
const names=['học TOEIC','học Python','học tiếng Nhật'];const params=['2',...names];
const queries=[
['plans','SELECT id,user_id,title,goal,status,start_at,target_end_at FROM personal_plans WHERE user_id=? AND title IN (?,?,?) ORDER BY id'],
['tasks','SELECT t.id,t.plan_id,t.title,t.status,t.due_at,t.progress_percent FROM personal_tasks t JOIN personal_plans p ON p.id=t.plan_id AND p.user_id=t.user_id WHERE p.user_id=? AND p.title IN (?,?,?) ORDER BY t.id'],
['events',"SELECT e.id,e.user_id,e.title,e.start_at,e.end_at,e.status FROM personal_events e JOIN personal_tasks t ON CAST(JSON_UNQUOTE(JSON_EXTRACT(t.result,'$.pa06_event_id')) AS UNSIGNED)=e.id AND t.user_id=e.user_id JOIN personal_plans p ON p.id=t.plan_id AND p.user_id=t.user_id WHERE p.user_id=? AND p.title IN (?,?,?) ORDER BY e.id"],
['receipts',"SELECT a.id,a.entity_id,a.action,a.occurred_at,JSON_UNQUOTE(JSON_EXTRACT(a.metadata,'$.operation_id')) AS operation_id,JSON_EXTRACT(a.metadata,'$.event_ids') AS event_ids,JSON_EXTRACT(a.metadata,'$.binding.deviceId') AS device_id,JSON_EXTRACT(a.metadata,'$.binding.sessionId') AS session_id FROM audit_logs a JOIN personal_plans p ON p.id=a.entity_id AND p.user_id=a.actor_user_id WHERE a.actor_user_id=? AND p.title IN (?,?,?) AND a.action='pa06.plan.commit' ORDER BY a.id"]];
const result={database:'aiva_iot:3306',timezone:'UTC connection',owner:'2',fixture_titles:names,mutated:false,queries:[]};
const [[count]]=await db.query('SELECT COUNT(*) AS count FROM information_schema.tables WHERE TABLE_SCHEMA=DATABASE()');result.tables=count.count;
for(const [name,sql] of queries){const [rows]=await db.execute(sql,params);result[name]=rows;result.queries.push({name,sql,params});}
await db.rollback();fs.writeFileSync(path.join(__dirname,'sql-readback.json'),JSON.stringify(result,null,2));
fs.writeFileSync(path.join(__dirname,'readback.sql'),queries.map(([name,sql])=>'-- '+name+'\n'+params.reduce((text,value)=>text.replace('?',"'"+value.replaceAll("'","''")+"'"),sql)+';').join('\n\n')+'\n');
console.log(JSON.stringify({tables:result.tables,plan_ids:result.plans.map(r=>r.id),task_ids:result.tasks.map(r=>r.id),event_ids:result.events.map(r=>r.id),mutation:false}));
}finally{await db.end();}})().catch(e=>{console.error(e.code||e.name);process.exitCode=1});
