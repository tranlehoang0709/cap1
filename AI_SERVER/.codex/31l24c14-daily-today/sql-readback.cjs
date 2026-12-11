const fs=require('fs'),path=require('path');const root=path.resolve(__dirname,'../../..');
require(path.join(root,'BE/node_modules/dotenv')).config({path:path.join(root,'BE/.env'),quiet:true});
const mysql=require(path.join(root,'BE/node_modules/mysql2/promise'));
(async()=>{if(process.env.DB_NAME!=='aiva_iot'||Number(process.env.DB_PORT)!==3306)throw Error('Official DB required');
const db=await mysql.createConnection({host:process.env.DB_HOST,port:3306,user:process.env.DB_USER,password:process.env.DB_PASSWORD,database:'aiva_iot',timezone:'Z'});
try{await db.query("SET time_zone='+00:00'");await db.query('SET SESSION TRANSACTION READ ONLY');await db.beginTransaction();
const names=['học TOEIC','học Python','học tiếng Nhật','luyện nghe tiếng Hàn','luyện nói tiếng Đức'];names.push("luy\u1ec7n ph\u00e1t \u00e2m ti\u1ebfng T\u00e2y Ban Nha");names.push("luy\u1ec7n ghi nh\u1edb ti\u1ebfng B\u1ed3 \u0110\u00e0o Nha");const params=['2',...names];
const queries=[
['plans','SELECT id,user_id,title,goal,status,start_at,target_end_at FROM personal_plans WHERE user_id=? AND goal IN (?,?,?,?,?,?,?) ORDER BY id'],
['tasks','SELECT t.id,t.plan_id,t.title,t.status,t.due_at,t.progress_percent,t.completed_at,t.updated_at,t.result FROM personal_tasks t JOIN personal_plans p ON p.id=t.plan_id AND p.user_id=t.user_id WHERE p.user_id=? AND p.goal IN (?,?,?,?,?,?,?) ORDER BY t.id'],
['events',"SELECT e.id,e.user_id,e.title,e.start_at,e.end_at,e.status FROM personal_events e JOIN personal_tasks t ON CAST(JSON_UNQUOTE(JSON_EXTRACT(t.result,'$.pa06_event_id')) AS UNSIGNED)=e.id AND t.user_id=e.user_id JOIN personal_plans p ON p.id=t.plan_id AND p.user_id=t.user_id WHERE p.user_id=? AND p.goal IN (?,?,?,?,?,?,?) ORDER BY e.id"],
['receipts',"SELECT a.id,a.entity_id,a.action,a.occurred_at,JSON_UNQUOTE(JSON_EXTRACT(a.metadata,'$.operation_id')) AS operation_id,JSON_EXTRACT(a.metadata,'$.event_ids') AS event_ids,JSON_EXTRACT(a.metadata,'$.binding.deviceId') AS device_id,JSON_EXTRACT(a.metadata,'$.binding.sessionId') AS session_id FROM audit_logs a JOIN personal_plans p ON p.id=a.entity_id AND p.user_id=a.actor_user_id WHERE a.actor_user_id=? AND p.goal IN (?,?,?,?,?,?,?) AND a.action='pa06.plan.commit' ORDER BY a.id"]];
const result={database:'aiva_iot:3306',timezone:'UTC connection',owner:'2',fixture_titles:names,mutated:false,queries:[]};
const [[count]]=await db.query('SELECT COUNT(*) AS count FROM information_schema.tables WHERE TABLE_SCHEMA=DATABASE()');result.tables=count.count;
for(const [name,sql] of queries){const [rows]=await db.execute(sql,params);result[name]=rows;result.queries.push({name,sql,params});}
const fixtureWhere="r.user_id=? AND EXISTS (SELECT 1 FROM personal_plans p LEFT JOIN personal_tasks t ON t.plan_id=p.id AND t.user_id=p.user_id WHERE p.user_id=r.user_id AND p.goal=? AND (r.task_id=t.id OR r.event_id=CAST(JSON_UNQUOTE(JSON_EXTRACT(t.result,'$.pa06_event_id')) AS UNSIGNED) OR r.title LIKE CONCAT('[PA-06:deadline:',p.id,':%')))";
const extra=[['reminders',`SELECT r.id,r.user_id,r.task_id,r.event_id,r.title,r.remind_at,r.advance_minutes,r.status FROM personal_reminders r WHERE ${fixtureWhere} ORDER BY r.id`],['deliveries',`SELECT d.id,d.reminder_id,d.device_id,d.delivery_channel,d.status,d.attempt_count FROM reminder_deliveries d JOIN personal_reminders r ON r.id=d.reminder_id WHERE ${fixtureWhere} ORDER BY d.id`]];
for(const [name,sql] of extra){const values=['2','luyện ghi nhớ tiếng Bồ Đào Nha'];const [rows]=await db.execute(sql,values);result[name]=rows;result.queries.push({name,sql,params:values});}
const local=new Date(Date.now()+7*3600000);const dow=(local.getUTCDay()+6)%7;
const weekStart=new Date(Date.UTC(local.getUTCFullYear(),local.getUTCMonth(),local.getUTCDate()-dow)-7*3600000);
const weekEnd=new Date(+weekStart+7*86400000);
const reportSql="SELECT id,user_id,plan_id,title,status,due_at,completed_at FROM personal_tasks WHERE user_id=? AND deleted_at IS NULL AND due_at>=? AND due_at<? ORDER BY due_at,id";
const reportParams=['2',weekStart,weekEnd];const [reportRows]=await db.execute(reportSql,reportParams);
result.weekly_report_sql={from:weekStart.toISOString(),to_exclusive:weekEnd.toISOString(),rows:reportRows};
result.queries.push({name:'weekly_report_sql',sql:reportSql,params:['2',weekStart.toISOString().slice(0,19).replace('T',' '),weekEnd.toISOString().slice(0,19).replace('T',' ')]});
const missedSql="SELECT t.id,t.plan_id,t.status,t.due_at FROM personal_tasks t JOIN personal_plans p ON p.id=t.plan_id AND p.user_id=t.user_id WHERE t.user_id=? AND p.goal=? AND t.due_at<UTC_TIMESTAMP() AND t.status IN ('pending','in_progress','partial') ORDER BY t.id";
const [missedRows]=await db.execute(missedSql,['2','luyện nói tiếng Đức']);result.elapsed_unfinished_fixture_sessions=missedRows;
result.queries.push({name:'elapsed_unfinished_fixture_sessions',sql:missedSql,params:['2','luyện nói tiếng Đức']});
const fixture=JSON.parse(fs.readFileSync(path.join(__dirname,'fixture.json'),'utf8'));
const standaloneSql='SELECT id,user_id,title,status,progress_percent,due_at,completed_at,updated_at,result FROM personal_tasks WHERE user_id=? AND title=? AND deleted_at IS NULL ORDER BY id';
const [standalone]=await db.execute(standaloneSql,['2',fixture.standalone_title]);result.standalone_fixture=standalone;
result.queries.push({name:'standalone_fixture',sql:standaloneSql,params:['2',fixture.standalone_title]});
process.env.TS_NODE_PROJECT=path.join(root,'BE/tsconfig.json');
require(path.join(root,'BE/node_modules/ts-node/register/transpile-only'));
const {PersonalAssistantRepository}=require(path.join(root,'BE/src/modules/personal-assistant/personal-assistant.repository.ts'));
const audited=[];
const repo=new PersonalAssistantRepository({execute:async(sql,params)=>{audited.push({sql,params});return db.execute(sql,params);}});
result.missed_plans_live=await repo.getMissedPlanSessions('2',new Date());
result.queries.push(...audited.map((q,i)=>({name:'live_repository_missed_'+i,sql:q.sql,params:(q.params||[]).map(x=>x instanceof Date?x.toISOString().slice(0,19).replace('T',' '):String(x))})));
await db.rollback();fs.writeFileSync(path.join(__dirname,'sql-readback.json'),JSON.stringify(result,null,2));
fs.writeFileSync(path.join(__dirname,'readback.sql'),result.queries.map(q=>'-- '+q.name+'\n'+q.params.reduce((text,value)=>text.replace('?',"'"+value.replaceAll("'","''")+"'"),q.sql)+';').join('\n\n')+'\n');
console.log(JSON.stringify({tables:result.tables,plan_ids:result.plans.map(r=>r.id),task_ids:result.tasks.map(r=>r.id),event_ids:result.events.map(r=>r.id),mutation:false}));
}finally{await db.end();}})().catch(e=>{console.error(e.code||e.name);console.error(String(e.stack).split('\n').slice(1,5).join('\n'));process.exitCode=1});
