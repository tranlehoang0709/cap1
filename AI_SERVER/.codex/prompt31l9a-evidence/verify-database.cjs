const mysql = require('../../../BE/node_modules/mysql2/promise');
const fs = require('node:fs');
(async () => {
  const db = await mysql.createConnection({host:'127.0.0.1',port:43316,user:'p31i2',
    password:'Isolated-31i2-Only!',database:'aiva_iot_test_31i2'});
  try {
    await db.query('START TRANSACTION READ ONLY');
    const [tables] = await db.query("SELECT COUNT(*) count FROM information_schema.tables WHERE table_schema=DATABASE() AND table_type='BASE TABLE'");
    const result = {host:'127.0.0.1', port:43316, database:'aiva_iot_test_31i2', tables:tables[0].count};
    if (result.tables !== 37) throw Error('Unexpected test schema');
    fs.writeFileSync(__dirname+'/database.json', JSON.stringify(result,null,2));
    console.log(JSON.stringify(result));
    await db.rollback();
  } finally { await db.end(); }
})().catch(error => { console.error(error.code || error.message); process.exitCode=1; });
