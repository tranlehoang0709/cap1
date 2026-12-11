const fs=require('fs'),path=require('path');const root=path.resolve(__dirname,'../../..');
require(path.join(root,'BE/node_modules/dotenv')).config({path:path.join(root,'BE/.env'),quiet:true});
const mysql=require(path.join(root,'BE/node_modules/mysql2/promise'));
(async()=>{
if(process.env.DB_NAME!=='aiva_iot'||Number(process.env.DB_PORT)!==3306)throw Error('Official database required');
const ids=JSON.parse(fs.readFileSync(path.join(__dirname,'busy-event-ids.json'),'utf8'));
const db=await mysql.createConnection({host:process.env.DB_HOST,port:3306,user:process.env.DB_USER,password:process.env.DB_PASSWORD,database:'aiva_iot',timezone:'Z'});
try{
await db.query("SET time_zone='+00:00'");await db.query('SET SESSION TRANSACTION READ ONLY');await db.beginTransaction();
const sql=`SELECT id,user_id,title,start_at,end_at,status,recurrence_rule,deleted_at FROM personal_events WHERE user_id=? AND id IN (${ids.map(()=>'?').join(',')}) ORDER BY id`;
const [rows]=await db.execute(sql,['2',...ids]);await db.rollback();
fs.writeFileSync(path.join(__dirname,'busy-sql-readback.json'),JSON.stringify({database:'aiva_iot:3306',read_only:true,sql,params:['2',...ids],rows},null,2));
console.log(JSON.stringify({event_count:rows.length,event_ids:rows.map(e=>e.id),read_only:true}));
}finally{await db.end()}
})().catch(e=>{console.error(e.code||e.name);process.exitCode=1});
