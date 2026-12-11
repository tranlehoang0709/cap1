// Read-only verification of the actual session event/receipt, never fixture mutation.
const fs=require('fs'),path=require('path'),root=path.resolve(__dirname,'../../..');
require(path.join(root,'BE/node_modules/dotenv')).config({path:path.join(root,'BE/.env'),quiet:true});
const mysql=require(path.join(root,'BE/node_modules/mysql2/promise'));
(async()=>{if(process.env.DB_NAME!=='aiva_iot'||Number(process.env.DB_PORT)!==3306)throw Error('Official DB required');
const db=await mysql.createConnection({host:process.env.DB_HOST,port:3306,user:process.env.DB_USER,password:process.env.DB_PASSWORD,database:'aiva_iot',timezone:'Z'});
try{await db.query('SET SESSION TRANSACTION READ ONLY');await db.beginTransaction();
const queries=[
['events','SELECT id,user_id,title,start_at,end_at,status,voice_mutation_receipts FROM personal_events WHERE user_id=? AND title IN (?,?) ORDER BY id',[2,'đặc biệt là tập thể yếu','tập thể dục']],
['audit',"SELECT id,actor_user_id,action,entity_id,occurred_at,JSON_UNQUOTE(JSON_EXTRACT(metadata,'$.operation_id')) AS operation_id FROM audit_logs WHERE actor_user_id=? AND occurred_at BETWEEN ? AND ? ORDER BY id",[2,'2026-12-11 16:12:00','2026-12-11 16:17:00']]];
const result={database:'aiva_iot:3306',mutated:false,queries:[]};
const [[n]]=await db.query('SELECT COUNT(*) AS count FROM information_schema.tables WHERE TABLE_SCHEMA=DATABASE()');result.tables=n.count;
for(const[name,sql,params]of queries){const[rows]=await db.execute(sql,params);result[name]=rows;result.queries.push({sql,params});}
await db.rollback();fs.writeFileSync(path.join(__dirname,'sql-readback.json'),JSON.stringify(result,null,2));
console.log(JSON.stringify({tables:result.tables,events:result.events,audit:result.audit,mutated:false}));
}finally{await db.end();}})().catch(e=>{console.error(e.code||e.name);process.exitCode=1});
