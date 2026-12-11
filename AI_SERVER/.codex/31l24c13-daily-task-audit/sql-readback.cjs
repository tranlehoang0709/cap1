const fs=require('fs'),path=require('path');const root=path.resolve(__dirname,'../../..');
require(path.join(root,'BE/node_modules/dotenv')).config({path:path.join(root,'BE/.env'),quiet:true});
const mysql=require(path.join(root,'BE/node_modules/mysql2/promise'));
(async()=>{if(process.env.DB_NAME!=='aiva_iot'||Number(process.env.DB_PORT)!==3306)throw Error('Official DB required');
const db=await mysql.createConnection({host:process.env.DB_HOST,port:3306,user:process.env.DB_USER,password:process.env.DB_PASSWORD,database:'aiva_iot',timezone:'Z'});
try{await db.query("SET time_zone='+00:00'");await db.query('SET SESSION TRANSACTION READ ONLY');await db.beginTransaction();
const names=['học TOEIC','học Python','học tiếng Nhật','luyện nghe tiếng Hàn','luyện nói tiếng Đức'];const params=['2',...names];
const queries=[
['plans','SELECT id,user_id,title,goal,status,start_at,target_end_at FROM personal_plans WHERE user_id=? AND goal IN (?,?,?,?,?) ORDER BY id'],
['tasks','SELECT t.id,t.plan_id,t.title,t.status,t.due_at,t.progress_percent,t.completed_at,t.updated_at,t.result FROM personal_tasks t JOIN personal_plans p ON p.id=t.plan_id AND p.user_id=t.user_id WHERE p.user_id=? AND p.goal IN (?,?,?,?,?) ORDER BY t.id'],
['events',"SELECT e.id,e.user_id,e.title,e.start_at,e.end_at,e.status FROM personal_events e JOIN personal_tasks t ON CAST(JSON_UNQUOTE(JSON_EXTRACT(t.result,'$.pa06_event_id')) AS UNSIGNED)=e.id AND t.user_id=e.user_id JOIN personal_plans p ON p.id=t.plan_id AND p.user_id=t.user_id WHERE p.user_id=? AND p.goal IN (?,?,?,?,?) ORDER BY e.id"],
['receipts',"SELECT a.id,a.entity_id,a.action,a.occurred_at,JSON_UNQUOTE(JSON_EXTRACT(a.metadata,'$.operation_id')) AS operation_id,JSON_EXTRACT(a.metadata,'$.event_ids') AS event_ids,JSON_EXTRACT(a.metadata,'$.binding.deviceId') AS device_id,JSON_EXTRACT(a.metadata,'$.binding.sessionId') AS session_id FROM audit_logs a JOIN personal_plans p ON p.id=a.entity_id AND p.user_id=a.actor_user_id WHERE a.actor_user_id=? AND p.goal IN (?,?,?,?,?) AND a.action='pa06.plan.commit' ORDER BY a.id"]];
const result={database:'aiva_iot:3306',timezone:'UTC connection',owner:'2',fixture_titles:names,mutated:false,queries:[]};
const [[count]]=await db.query('SELECT COUNT(*) AS count FROM information_schema.tables WHERE TABLE_SCHEMA=DATABASE()');result.tables=count.count;
for(const [name,sql] of queries){const [rows]=await db.execute(sql,params);result[name]=rows;result.queries.push({name,sql,params});}
const fixtureWhere="r.user_id=? AND EXISTS (SELECT 1 FROM personal_plans p LEFT JOIN personal_tasks t ON t.plan_id=p.id AND t.user_id=p.user_id WHERE p.user_id=r.user_id AND p.goal=? AND (r.task_id=t.id OR r.event_id=CAST(JSON_UNQUOTE(JSON_EXTRACT(t.result,'$.pa06_event_id')) AS UNSIGNED) OR r.title LIKE CONCAT('[PA-06:deadline:',p.id,':%')))";
const extra=[['reminders',`SELECT r.id,r.user_id,r.task_id,r.event_id,r.title,r.remind_at,r.advance_minutes,r.status FROM personal_reminders r WHERE ${fixtureWhere} ORDER BY r.id`],['deliveries',`SELECT d.id,d.reminder_id,d.device_id,d.delivery_channel,d.status,d.attempt_count FROM reminder_deliveries d JOIN personal_reminders r ON r.id=d.reminder_id WHERE ${fixtureWhere} ORDER BY d.id`]];
for(const [name,sql] of extra){const values=['2','luyện nói tiếng Đức'];const [rows]=await db.execute(sql,values);result[name]=rows;result.queries.push({name,sql,params:values});}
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
const auditQueries=[
['schema_status', "SELECT TABLE_NAME,COLUMN_NAME,COLUMN_TYPE FROM information_schema.columns WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME IN ('personal_plans','personal_tasks','personal_events','personal_reminders','reminder_deliveries') AND COLUMN_NAME IN ('status','plan_id','event_id','task_id','result','completed_at') ORDER BY TABLE_NAME,ORDINAL_POSITION"],
['completed_task_reminders', "SELECT t.id AS task_id,t.plan_id,t.status AS task_status,e.id AS event_id,e.status AS event_status,r.id AS reminder_id,r.title,r.status AS reminder_status,r.remind_at,r.advance_minutes,d.id AS delivery_id,d.delivery_channel,d.status AS delivery_status,d.attempt_count FROM personal_tasks t LEFT JOIN personal_events e ON e.user_id=t.user_id AND e.id=CAST(JSON_UNQUOTE(JSON_EXTRACT(t.result,'$.pa06_event_id')) AS UNSIGNED) LEFT JOIN personal_reminders r ON r.user_id=t.user_id AND (r.task_id=t.id OR r.event_id=e.id) LEFT JOIN reminder_deliveries d ON d.reminder_id=r.id WHERE t.user_id=2 AND t.plan_id IN (84,85,86,87,88) AND t.status='completed' ORDER BY t.id,r.id,d.id"],
['elapsed_sessions', "SELECT t.id,t.plan_id,t.title,t.status,t.due_at,t.step_order AS session_number FROM personal_tasks t JOIN personal_plans p ON p.id=t.plan_id AND p.user_id=t.user_id WHERE t.user_id=2 AND t.deleted_at IS NULL AND p.status<>'cancelled' AND t.due_at<UTC_TIMESTAMP() ORDER BY t.plan_id,t.step_order,t.id"],
['warning_rows', "SELECT r.id,r.title,r.task_id,r.event_id,r.status,r.remind_at,r.advance_minutes,d.delivery_channel,d.status AS delivery_status,d.attempt_count FROM personal_reminders r LEFT JOIN reminder_deliveries d ON d.reminder_id=r.id WHERE r.user_id=2 AND (r.title LIKE '[PA-06:deadline:%' OR r.title LIKE '[PA-22:%') ORDER BY r.id,d.id"]];
for(const [name,sql] of auditQueries){const [rows]=await db.execute(sql);result[name]=rows;result.queries.push({name,sql,params:[]});}
const dailyQueries=[
['clock', "SELECT UTC_TIMESTAMP() AS utc_now,CONVERT_TZ(UTC_TIMESTAMP(),'+00:00','+07:00') AS vietnam_now,CONVERT_TZ(TIMESTAMP(DATE(CONVERT_TZ(UTC_TIMESTAMP(),'+00:00','+07:00')),'23:00:00'),'+07:00','+00:00') AS daily_cutoff_utc"],
['task_statuses', "SELECT status,COUNT(*) AS count,MIN(progress_percent) AS min_progress,MAX(progress_percent) AS max_progress FROM personal_tasks WHERE user_id=2 AND deleted_at IS NULL GROUP BY status"],
['before_after_event_completion', "SELECT t.id AS task_id,t.plan_id,t.status,t.completed_at,e.id AS event_id,e.start_at,e.end_at,e.status AS event_status,IF(t.completed_at<e.start_at,'before_start',IF(t.completed_at>e.end_at,'after_end','during_event')) AS completion_timing FROM personal_tasks t JOIN personal_events e ON e.user_id=t.user_id AND e.id=CAST(JSON_UNQUOTE(JSON_EXTRACT(t.result,'$.pa06_event_id')) AS UNSIGNED) WHERE t.user_id=2 AND t.plan_id IN (84,85,86,87,88) AND t.status='completed' ORDER BY t.id"],
['pa15_alerts', "SELECT r.id,r.task_id,r.title,r.status,r.remind_at,d.delivery_channel,d.status AS delivery_status FROM personal_reminders r LEFT JOIN reminder_deliveries d ON d.reminder_id=r.id WHERE r.user_id=2 AND r.title LIKE '%[PA-15:%' ORDER BY r.id,d.id"],
['result_columns', "SELECT TABLE_NAME,COLUMN_NAME,COLUMN_TYPE FROM information_schema.columns WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME IN ('personal_tasks','personal_plans','personal_events') AND (COLUMN_NAME LIKE '%confirm%' OR COLUMN_NAME LIKE '%result%' OR COLUMN_NAME LIKE '%status%' OR COLUMN_NAME LIKE '%complete%') ORDER BY TABLE_NAME,ORDINAL_POSITION"]];
for(const [name,sql] of dailyQueries){const [rows]=await db.execute(sql);result[name]=rows;result.queries.push({name,sql,params:[]});}
await db.rollback();fs.writeFileSync(path.join(__dirname,'sql-readback.json'),JSON.stringify(result,null,2));
fs.writeFileSync(path.join(__dirname,'readback.sql'),result.queries.map(q=>'-- '+q.name+'\n'+q.params.reduce((text,value)=>text.replace('?',"'"+value.replaceAll("'","''")+"'"),q.sql)+';').join('\n\n')+'\n');
console.log(JSON.stringify({tables:result.tables,plan_ids:result.plans.map(r=>r.id),task_ids:result.tasks.map(r=>r.id),event_ids:result.events.map(r=>r.id),mutation:false}));
}finally{await db.end();}})().catch(e=>{console.error(e.code||e.name);process.exitCode=1});
