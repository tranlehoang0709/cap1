const fs=require('fs'),path=require('path'),root=path.resolve(__dirname,'../../..');
require(path.join(root,'BE/node_modules/dotenv')).config({path:path.join(root,'BE/.env'),quiet:true});
const mysql=require(path.join(root,'BE/node_modules/mysql2/promise'));
(async()=>{const db=await mysql.createConnection({host:process.env.DB_HOST,port:Number(process.env.DB_PORT),user:process.env.DB_USER,password:process.env.DB_PASSWORD,database:process.env.DB_NAME,timezone:'Z'});
try{if(process.env.DB_NAME!=='aiva_iot'||Number(process.env.DB_PORT)!==3306)throw Error('Official database required');await db.query('SET SESSION TRANSACTION READ ONLY');await db.beginTransaction();
const result={mutated:false};
for(const [k,q] of Object.entries({
policy:"SELECT provider_id,requests_per_minute,requests_per_day,tokens_per_month FROM quota_policies WHERE user_id=2 AND is_active=1",
usage:"SELECT provider_id,status,MAX(occurred_at) latest,UTC_TIMESTAMP() utcnow,SUM(IF(finalized_at IS NULL,reserved_tokens,0)) pending,COUNT(*) n,SUM(COALESCE(input_tokens,0)+COALESCE(output_tokens,0)) tokens,SUM(reserved_tokens) reserved, SUM(occurred_at>=UTC_TIMESTAMP()-INTERVAL 1 MINUTE) recent FROM usage_records WHERE user_id=2 AND (finalized_at IS NULL OR occurred_at>=DATE_FORMAT(UTC_TIMESTAMP(),'%Y-%m-01')) GROUP BY provider_id,status",
old:"SELECT id,event_id,advance_minutes,status FROM personal_reminders WHERE user_id=2 AND id BETWEEN 1829 AND 1833",
plan:"SELECT p.id,t.id task,t.status,e.id event,e.start_at,e.end_at,r.id reminder,r.remind_at FROM personal_plans p JOIN personal_tasks t ON p.id=t.plan_id AND p.user_id=t.user_id LEFT JOIN personal_events e ON e.user_id=t.user_id AND e.id=JSON_UNQUOTE(JSON_EXTRACT(t.result,'$.pa06_event_id')) LEFT JOIN personal_reminders r ON r.event_id=e.id AND r.user_id=e.user_id WHERE p.user_id=2 AND p.id=91 ORDER BY e.start_at"
}))result[k]=(await db.execute(q))[0];
await db.rollback();fs.writeFileSync(path.join(__dirname,'sql.json'),JSON.stringify(result,null,2));console.log(JSON.stringify({...result,plan:result.plan.length}));
}finally{await db.end();}})().catch(e=>{console.error(e.code||e.name);process.exitCode=1});


