const fs=require('fs'),path=require('path');
const root=path.resolve(__dirname,'../../..');
require(path.join(root,'BE/node_modules/dotenv')).config({path:path.join(root,'BE/.env'),quiet:true});
const mysql=require(path.join(root,'BE/node_modules/mysql2/promise'));
(async()=>{
 if(process.env.DB_NAME!=='aiva_iot'||Number(process.env.DB_PORT||3306)!==3306)throw Error('Wrong DB');
 const c=await mysql.createConnection({host:process.env.DB_HOST,port:3306,user:process.env.DB_USER,password:process.env.DB_PASSWORD,database:process.env.DB_NAME,dateStrings:true});
 try{
  await c.query('START TRANSACTION READ ONLY');
  const sql='SELECT id,title,start_at,end_at,status,created_at,updated_at FROM personal_events WHERE user_id=? AND created_at>=? AND created_at<=? ORDER BY id';
  const params=[2,'2026-12-11 14:59:00','2026-12-11 15:01:05'];
  const [events]=await c.execute(sql,params);
  const result={checked_utc:new Date().toISOString(),mode:'READ_ONLY',sql,params,events,
                scope:'Exact four voice turns, UTC creation window; not a claim about later user actions'};
  fs.writeFileSync(path.join(__dirname,'latest-session-readback.json'),JSON.stringify(result,null,2));
  console.log(JSON.stringify(result));
 }finally{await c.query('ROLLBACK');await c.end();}
})().catch(e=>{console.error(e.code||e.name);process.exitCode=1;});
