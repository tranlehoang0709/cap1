const fs=require('fs'),path=require('path');
const be=path.resolve(__dirname,'../../../BE');
const mysql=require(path.join(be,'node_modules/mysql2/promise'));
(async()=>{
 const binding=JSON.parse(fs.readFileSync(path.resolve(__dirname,'../prompt31l9b2-evidence/calendar-create-session.json'),'utf8'));
 const c=await mysql.createConnection({host:'127.0.0.1',port:43316,user:'p31i2',password:'Isolated-31i2-Only!',database:'aiva_iot_test_31i2',dateStrings:true});
 const [tables]=await c.query('SHOW TABLES');
 const [used]=await c.execute(`SELECT COUNT(*) AS used FROM personal_events WHERE user_id=?
 AND created_at>=UTC_TIMESTAMP()-INTERVAL 60 MINUTE
 AND JSON_SEARCH(voice_mutation_receipts,'one',?,NULL,'$.*.session_id') IS NOT NULL
 AND JSON_SEARCH(voice_mutation_receipts,'one',?,NULL,'$.*.device_id') IS NOT NULL`,[binding.owner,binding.session,binding.device]);
 const result={tables:tables.length,quota_used:used[0].used,session:binding.session};
 fs.writeFileSync(path.join(__dirname,'quota-read.json'),JSON.stringify(result,null,2));console.log(JSON.stringify(result));await c.end();
})();
