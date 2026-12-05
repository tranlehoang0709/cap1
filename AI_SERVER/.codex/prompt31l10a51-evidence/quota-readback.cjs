const fs=require('fs'),path=require('path'),mysql=require('../../../BE/node_modules/mysql2/promise');
(async()=>{const c=await mysql.createConnection({host:'127.0.0.1',port:43316,user:'p31i2',password:'Isolated-31i2-Only!',database:'aiva_iot_test_31i2'});
 const [tables]=await c.query('SHOW TABLES');
 const [used]=await c.execute(`SELECT COUNT(*) used FROM personal_events WHERE user_id=? AND created_at>=UTC_TIMESTAMP()-INTERVAL 60 MINUTE AND voice_create_key IS NOT NULL AND JSON_SEARCH(voice_mutation_receipts,'one',?,NULL,'$.*.device_id') IS NOT NULL`,['9','6']);
 const [events]=await c.execute(`SELECT COUNT(*) count FROM personal_events WHERE user_id=? AND JSON_SEARCH(voice_mutation_receipts,'one',?,NULL,'$.*.device_id') IS NOT NULL`,['9','6']);
 const result={tables:tables.length,owner:'9',device:'6',quota_used:Number(used[0].used),max_creates:10,events_with_device_receipt:Number(events[0].count),checked_at:new Date().toISOString()};
 fs.writeFileSync(path.join(__dirname,'quota-readback.json'),JSON.stringify(result,null,2));console.log(JSON.stringify(result));await c.end();})();
