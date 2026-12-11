const fs=require('fs'),path=require('path');
const root=path.resolve(__dirname,'../../..');
require(path.join(root,'BE/node_modules/dotenv')).config({path:path.join(root,'BE/.env'),quiet:true});
const mysql=require(path.join(root,'BE/node_modules/mysql2/promise'));
(async()=>{
 if(process.env.DB_NAME!=='aiva_iot'||Number(process.env.DB_PORT||3306)!==3306)throw Error('Wrong DB');
 const c=await mysql.createConnection({host:process.env.DB_HOST,port:3306,user:process.env.DB_USER,password:process.env.DB_PASSWORD,database:process.env.DB_NAME,dateStrings:true});
 try{
  await c.query('START TRANSACTION READ ONLY');
  const [binding]=await c.execute(`SELECT a.user_id,d.id AS device_id,d.connection_status,d.last_seen_at,
   TIMESTAMPDIFF(SECOND,d.last_seen_at,UTC_TIMESTAMP()) AS last_seen_age_seconds,p.status AS pairing_status
   FROM device_assignments a JOIN devices d ON d.id=a.device_id
   JOIN device_pairing_requests p ON p.id=a.pairing_request_id AND p.device_id=a.device_id AND p.user_id=a.user_id
   WHERE d.id=?`,[3]);
  const [heartbeats]=await c.execute(`SELECT event_type,wifi_rssi,free_heap_bytes,recorded_at FROM device_telemetry
   WHERE device_id=? AND event_type='heartbeat' ORDER BY recorded_at DESC LIMIT 5`,[3]);
  const result={time_utc:new Date().toISOString(),mode:'READ_ONLY',binding,heartbeats};
  fs.writeFileSync(path.join(__dirname,'device-readback.json'),JSON.stringify(result,null,2));
  console.log(JSON.stringify(result));
 }finally{await c.query('ROLLBACK');await c.end();}
})().catch(e=>{console.error(e.code||e.name);process.exitCode=1;});
