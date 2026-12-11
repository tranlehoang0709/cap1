const fs=require('fs'),path=require('path');
const root=path.resolve(__dirname,'../../..');
require(path.join(root,'BE/node_modules/dotenv')).config({path:path.join(root,'BE/.env'),quiet:true});
const mysql=require(path.join(root,'BE/node_modules/mysql2/promise'));
(async()=>{
 if(process.env.DB_NAME!=='aiva_iot'||Number(process.env.DB_PORT||3306)!==3306)throw Error('Wrong official DB');
 const c=await mysql.createConnection({host:process.env.DB_HOST,port:3306,user:process.env.DB_USER,
   password:process.env.DB_PASSWORD,database:process.env.DB_NAME,dateStrings:true});
 try{
  await c.query('START TRANSACTION READ ONLY');
  const capture=JSON.parse(fs.readFileSync(path.join(__dirname,'device-capture.json'),'utf8'));
  const title=capture.find(r=>r.stage==='CREATE.draft_after'&&r.turn_ref==='dd438fad43b4cbe9').fields.title;
  const sql='SELECT id,user_id,title,start_at,end_at,timezone,voice_mutation_receipts,created_at,updated_at,deleted_at FROM personal_events WHERE user_id=? AND title=? ORDER BY id DESC LIMIT 5';
  const [events]=await c.execute(sql,['2',title]);
  const ids=events.map(r=>r.id);
  let audit=[];
  if(ids.length){[audit]=await c.query("SELECT id,action,entity_type,entity_id,JSON_UNQUOTE(JSON_EXTRACT(metadata,'$.operation_id')) operation_id,JSON_UNQUOTE(JSON_EXTRACT(metadata,'$.status')) status FROM audit_logs WHERE actor_user_id=? AND entity_id IN (?) ORDER BY id DESC LIMIT 20",['2',ids]);}
  const report={mode:'READ_ONLY',database:'aiva_iot:3306',sql,params:['2',title],events,audit};
  fs.writeFileSync(path.join(__dirname,'sql-readback.json'),JSON.stringify(report,null,2));
  console.log(JSON.stringify(report));
 }finally{await c.query('ROLLBACK');await c.end();}
})().catch(e=>{console.error(e.code||e.name,(e.sqlMessage||'').match(/Unknown column '([^']+)'/)?.[1]||'');process.exitCode=1;});
