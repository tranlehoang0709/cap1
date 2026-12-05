// Existing baseline data seed only, no DDL/migration and no business fixtures.
const mysql=require('../../../BE/node_modules/mysql2/promise');
(async()=>{const db=await mysql.createConnection({host:'127.0.0.1',port:43316,user:'p31i2',password:'Isolated-31i2-Only!',database:'aiva_iot_test_31i2'});
try{
 const [count]=await db.query("SELECT COUNT(*) n FROM information_schema.tables WHERE table_schema=DATABASE() AND table_type='BASE TABLE'");if(count[0].n!==37)throw Error('Schema mismatch');
 await db.query("INSERT INTO roles (code,name) VALUES ('ADMIN','Administrator'),('USER','User') ON DUPLICATE KEY UPDATE name=VALUES(name)");
 await db.query("INSERT INTO ai_providers (code,name,is_enabled) VALUES ('LOCAL','Local AI',1) ON DUPLICATE KEY UPDATE name=VALUES(name)");
 console.log('Existing baseline LOCAL/role data seed applied to isolated database; 37 tables.');
}finally{await db.end();}})().catch(e=>{console.error(e.code||e.message);process.exitCode=1;});
