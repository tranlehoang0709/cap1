const fs=require('fs'),path=require('path');
const root=path.resolve(__dirname,'../../..');
require(path.join(root,'BE/node_modules/dotenv')).config({path:path.join(root,'BE/.env'),quiet:true});
const mysql=require(path.join(root,'BE/node_modules/mysql2/promise'));
(async()=>{
 if(process.env.DB_NAME!=='aiva_iot'||Number(process.env.DB_PORT||3306)!==3306)throw Error('Wrong official DB');
 const c=await mysql.createConnection({host:process.env.DB_HOST,port:3306,user:process.env.DB_USER,password:process.env.DB_PASSWORD,database:process.env.DB_NAME});
 try{
  await c.query('START TRANSACTION READ ONLY');
  const [rows]=await c.query("SELECT DATABASE() db, @@port port, (SELECT COUNT(*) FROM information_schema.tables WHERE table_schema=DATABASE() AND table_type='BASE TABLE') tables_count");
  const [audit]=await c.query('SELECT MAX(id) latest_audit_id FROM audit_logs');
  const result={time_utc:new Date().toISOString(),mode:'READ_ONLY',database:rows[0],audit_cursor:audit[0],no_business_mutation:true};
  fs.writeFileSync(path.join(__dirname,'mysql-preflight.json'),JSON.stringify(result,null,2));
  console.log(JSON.stringify(result));
 }finally{await c.query('ROLLBACK');await c.end();}
})().catch(e=>{console.error(e.code||e.name);process.exitCode=1;});
