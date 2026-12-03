// Real MySQL persistence test. Copies DDL ONLY; authorization is a labelled fixture.
require('reflect-metadata');
require('ts-node/register/transpile-only');
const fs=require('fs'), assert=require('node:assert/strict');
const mysql=require('mysql2/promise'),{parse}=require('dotenv');
const {AiProvidersRepository}=require('../src/modules/ai-providers/ai-providers.repository');
const {AiProvidersService}=require('../src/modules/ai-providers/ai-providers.service');
const {PersonalAIService}=require('../src/modules/ai-providers/personal-ai.service');
const {ConfigService}=require('@nestjs/config');

async function main(){
  if(process.env.PERSONAL_AI_DB_TEST!=='1')throw Error('EXPLICIT_TEST_OPT_IN_REQUIRED');
  const e=parse(fs.readFileSync('.env'));
  if(!['localhost','127.0.0.1','::1'].includes(e.DB_HOST)||e.DB_NAME!=='aiva_iot')throw Error('LOCAL_SOURCE_REQUIRED');
  const options={host:e.DB_HOST,port:Number(e.DB_PORT||3306),user:e.DB_USER,password:e.DB_PASSWORD,
    supportBigNumbers:true,bigNumberStrings:true,timezone:'Z',multipleStatements:false};
  const admin=await mysql.createConnection(options);
  const database='aiva_iot_test_personal_'+Date.now();
  if(!/^aiva_iot_test_personal_\d+$/.test(database))throw Error('INVALID_TEST_DATABASE');
  let pool;const results=[];
  async function check(name,fn){await fn();results.push({name,status:'PASS'});console.log('PASS '+name);}
  try{
    const [tables]=await admin.execute('SELECT TABLE_NAME FROM information_schema.tables WHERE TABLE_SCHEMA=? AND TABLE_TYPE=?',[e.DB_NAME,'BASE TABLE']);
    const ddl=[];
    for(const t of tables){if(!/^[a-zA-Z0-9_]+$/.test(t.TABLE_NAME))throw Error('INVALID_TABLE');
      const [rows]=await admin.query('SHOW CREATE TABLE `aiva_iot`.`'+t.TABLE_NAME+'`');ddl.push(rows[0]['Create Table']);}
    await admin.query('CREATE DATABASE `'+database+'` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci');
    await admin.changeUser({database});
    await admin.query('SET FOREIGN_KEY_CHECKS=0');
    for(const sql of ddl)await admin.query(sql);
    await admin.query('SET FOREIGN_KEY_CHECKS=1');
    const migration=fs.readFileSync('src/database/migrations/20261129_personal_ai.sql','utf8').replace(/^--.*$/mg,'');
    for(const sql of migration.split(';').map(x=>x.trim()).filter(Boolean))await admin.query(sql);
    await admin.execute("INSERT INTO users(email,password_hash,display_name,status,email_verified_at,created_at,updated_at) VALUES('fixture1@example.invalid','NOT_A_LOGIN','DB TEST OWNER','active',UTC_TIMESTAMP(),UTC_TIMESTAMP(),UTC_TIMESTAMP())");
    const [[u]]=await admin.query('SELECT LAST_INSERT_ID() id');
    await admin.execute("INSERT INTO devices(device_uid,lifecycle_status,created_at,updated_at) VALUES('isolated-fixture-device','assigned',UTC_TIMESTAMP(),UTC_TIMESTAMP())");
    const [[d]]=await admin.query('SELECT LAST_INSERT_ID() id');
    const ownerUserId=String(u.id),deviceId=String(d.id);
    // NOT production authentication: this fixture isolates SQL behaviour.
    const ownership={authorizeDeviceConnection:async()=>({allowed:true}),validateAuthorizedDevice:async(tx)=>{
      await tx.devices.findDeviceById(deviceId);return {allowed:true,ownerUserId,deviceId};}};
    const make=()=>{pool=mysql.createPool({...options,database,connectionLimit:3});
      const ai=new AiProvidersService(new AiProvidersRepository(pool),{},new ConfigService());
      return new PersonalAIService(ai,ownership,{});};
    let service=make();
    const proof={deviceUid:'isolated-fixture-device',credential:'fixture-proof-not-used-for-real-authentication-0000',expectedOwnerUserId:ownerUserId};
    const turn=i=>({...proof,requestId:'db_test_turn_'+String(i).padStart(16,'0'),content:'Câu hỏi thử nghiệm',response:'Câu trả lời thử nghiệm'});
    const count=async()=>{const [[r]]=await admin.query('SELECT COUNT(*) n FROM messages');return Number(r.n);};
    await check('12 turns committed as 24 messages',async()=>{for(let i=0;i<12;i++)await service.execute('turn',turn(i));assert.equal(await count(),24);});
    await check('replay does not duplicate',async()=>{await service.execute('turn',turn(0));assert.equal(await count(),24);});
    await check('conflicting replay is rejected',async()=>{await assert.rejects(service.execute('turn',{...turn(0),content:'changed'}));assert.equal(await count(),24);});
    await check('new service/pool preserves committed history and idempotency',async()=>{await pool.end();service=make();await service.execute('turn',turn(1));assert.equal(await count(),24);});
    await check('history off does not write messages',async()=>{await admin.execute('INSERT INTO privacy_preferences(user_id,save_history,updated_at) VALUES(?,0,UTC_TIMESTAMP())',[ownerUserId]);await service.execute('turn',turn(30));assert.equal(await count(),24);});
    await check('re-enable does not backfill off-period turn',async()=>{await admin.execute('UPDATE privacy_preferences SET save_history=1 WHERE user_id=?',[ownerUserId]);await service.execute('turn',{...turn(31),historyEligible:false});assert.equal(await count(),24);await service.execute('turn',turn(32));assert.equal(await count(),26);});
    let memoryId;
    await check('memory consent required and confirmed memory committed',async()=>{const m={...proof,requestId:'db_test_memory_000000000001',content:'Thích cà phê không đường'};await assert.rejects(service.execute('remember',{...m,consent:false}));const r=await service.execute('remember',{...m,consent:true});assert.equal(r.saved,true);memoryId=r.memoryId;});
    await check('memory read uses actual schema',async()=>{const r=await service.execute('query',{...proof,kind:'memory',page:1});assert.equal(r.items.length,1);assert.equal(r.items[0].content,'Thích cà phê không đường');});
    await check('expired and revoked memory excluded',async()=>{await admin.execute('UPDATE personal_memories SET expires_at=DATE_SUB(UTC_TIMESTAMP(),INTERVAL 1 SECOND) WHERE id=?',[memoryId]);assert.equal((await service.execute('query',{...proof,kind:'memory'})).items.length,0);await admin.execute('UPDATE personal_memories SET expires_at=NULL,consent_revoked_at=UTC_TIMESTAMP() WHERE id=?',[memoryId]);assert.equal((await service.execute('query',{...proof,kind:'memory'})).items.length,0);});
    await check('history query and invalid expected owner',async()=>{const r=await service.execute('query',{...proof,kind:'history',page:1});assert.equal(r.items.length,10);await assert.rejects(service.execute('query',{...proof,expectedOwnerUserId:'999999',kind:'history'}));});
    fs.mkdirSync('../artifacts',{recursive:true});
    fs.writeFileSync('../artifacts/personal-ai-mysql-test.json',JSON.stringify({database,authorization:'fixture; NOT device-auth E2E',results},null,2));
    console.log('TEST_DATABASE='+database);console.log('RESULT='+results.length+' PASS; production aiva_iot not written');
  }finally{if(pool)await pool.end();await admin.end();}
}
main().catch(e=>{console.error('ISOLATED_TEST_FAILED '+(e.code||e.message));process.exitCode=1;});
