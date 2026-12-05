const mysql=require('../../../BE/node_modules/mysql2/promise');
const fs=require('fs');
(async()=>{const db=await mysql.createConnection({host:'127.0.0.1',port:43316,user:'p31i2',password:'Isolated-31i2-Only!',database:'aiva_iot_test_31i2'});
try{await db.query('START TRANSACTION READ ONLY');
 const result={};
 for(const [key,sql] of Object.entries({users:'SELECT u.id,u.email,r.code role FROM users u JOIN user_roles ur ON ur.user_id=u.id JOIN roles r ON r.id=ur.role_id',providers:'SELECT * FROM ai_providers',models:'SELECT id,provider_id,model_code,capability,is_enabled FROM ai_models'})){
  try{result[key]=(await db.query(sql))[0];}catch(e){result[key]={error:e.code};}
 }
 fs.writeFileSync(__dirname+'/metadata.json',JSON.stringify(result,null,2));console.log(JSON.stringify(result));
}finally{await db.end();}})().catch(e=>{console.error(e.code);process.exitCode=1;});
