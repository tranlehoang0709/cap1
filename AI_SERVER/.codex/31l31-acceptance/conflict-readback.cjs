const fs=require('fs'),path=require('path');
const root=path.resolve(__dirname,'../../..');
require(path.join(root,'BE/node_modules/dotenv')).config({path:path.join(root,'BE/.env'),quiet:true});
const mysql=require(path.join(root,'BE/node_modules/mysql2/promise'));
(async()=>{
 if(process.env.DB_NAME!=='aiva_iot'||Number(process.env.DB_PORT||3306)!==3306)throw Error('Wrong DB');
 const c=await mysql.createConnection({host:process.env.DB_HOST,port:3306,user:process.env.DB_USER,password:process.env.DB_PASSWORD,database:process.env.DB_NAME,dateStrings:true});
 try{
  await c.query('START TRANSACTION READ ONLY');
  const sql="SELECT id,user_id,title,start_at,end_at,timezone,status,created_at,updated_at FROM personal_events WHERE user_id=? AND deleted_at IS NULL AND status='scheduled' AND recurrence_rule IS NULL AND start_at < ? AND end_at > ? ORDER BY start_at,id";
  const params=[2,'2026-12-12 03:00:00','2026-12-12 01:00:00'];
  const [events]=await c.execute(sql,params);
  const result={time_utc:new Date().toISOString(),mode:'READ_ONLY_CURRENT_SQL_NOT_HISTORICAL_RESPONSE',sql,params,direct_nonrecurring_overlaps:events,recurring_occurrences_not_expanded:true};
  fs.writeFileSync(path.join(__dirname,'FAIL-01-sql.json'),JSON.stringify(result,null,2));console.log(JSON.stringify(result));
 }finally{await c.query('ROLLBACK');await c.end();}
})().catch(e=>{console.error(e.code||e.name);process.exitCode=1;});
