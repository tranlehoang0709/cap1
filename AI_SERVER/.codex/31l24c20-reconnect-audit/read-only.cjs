const fs=require('fs'),path=require('path');
const root=path.resolve(__dirname,'../../..');
require(path.join(root,'BE/node_modules/dotenv')).config({path:path.join(root,'BE/.env'),quiet:true});
const mysql=require(path.join(root,'BE/node_modules/mysql2/promise'));
(async()=>{
 const db=await mysql.createConnection({host:process.env.DB_HOST,port:Number(process.env.DB_PORT),user:process.env.DB_USER,password:process.env.DB_PASSWORD,database:process.env.DB_NAME,timezone:'Z'});
 const out={database:process.env.DB_NAME,read_only:true};
 try{
  await db.query("SET time_zone='+00:00'");await db.query('SET SESSION TRANSACTION READ ONLY');await db.beginTransaction();
  for(const [key,sql,params] of [
   ['telemetry',"SELECT device_id,event_type,wifi_rssi,free_heap_bytes,battery_percent,recorded_at FROM device_telemetry WHERE device_id=? AND recorded_at BETWEEN ? AND ? ORDER BY recorded_at",['3','2026-12-10 16:35:00','2026-12-10 16:45:00']],
   ['audits',"SELECT id,actor_user_id,action,entity_id,occurred_at,JSON_UNQUOTE(JSON_EXTRACT(metadata,'$.reason')) AS reason FROM audit_logs WHERE occurred_at BETWEEN ? AND ? ORDER BY id",['2026-12-10 16:39:00','2026-12-10 16:42:00']],
   ['device',"SELECT id,user_id,status,connection_status,last_seen_at FROM devices WHERE id=?",['3']],
  ]){try{const [rows]=await db.execute(sql,params);out[key]=rows;}catch(e){out[key]={error:e.code};}}
  await db.rollback();fs.writeFileSync(path.join(__dirname,'sql-evidence.json'),JSON.stringify(out,null,2));
  console.log(JSON.stringify(out));
 }finally{await db.end();}
})().catch(e=>{console.error(e.code||e.name);process.exitCode=1});
