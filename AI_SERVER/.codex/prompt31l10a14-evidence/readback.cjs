const fs = require('fs');
const path = require('path');
const mysql = require('../../../BE/node_modules/mysql2/promise');
(async () => {
  const c = await mysql.createConnection({host:'127.0.0.1', port:43316, user:'p31i2',
    password:'Isolated-31i2-Only!', database:'aiva_iot_test_31i2', dateStrings:true});
  try {
    const [tables] = await c.query('SELECT COUNT(*) AS count FROM information_schema.tables WHERE table_schema=DATABASE() AND table_type="BASE TABLE"');
    const [events] = await c.execute('SELECT id,title,start_at,end_at,timezone,recurrence_rule,created_at,updated_at,voice_mutation_receipts FROM personal_events WHERE user_id=? AND JSON_SEARCH(voice_mutation_receipts,"one",?,NULL,"$.*.device_id") IS NOT NULL ORDER BY id DESC', ['9','6']);
    const session = JSON.parse(fs.readFileSync(path.join(__dirname,'../prompt31l9b2-evidence/calendar-create-session.json'),'utf8'));
    const deviceEvents = events;
    const report = {time:new Date().toISOString(), session:session.session, owner:session.owner, device:session.device,
      tableCount:tables[0].count, deviceEvents};
    fs.writeFileSync(path.join(__dirname,'mysql-readback.json'),JSON.stringify(report,null,2));
    console.log(JSON.stringify({tableCount:report.tableCount, deviceEventIds:deviceEvents.map(e=>e.id)}));
  } finally { await c.end(); }
})().catch(e=>{console.error(e.code || e.message);process.exitCode=1});
