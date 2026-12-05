const fs = require('node:fs');
const path = require('node:path');
const {spawn} = require('node:child_process');
const be = path.resolve(__dirname, '../../..', 'BE');
const dotenv = require(path.join(be, 'node_modules/dotenv'));
const configured = dotenv.parse(fs.readFileSync(path.join(be, '.env')));
const env = {};
for (const key of ['PATH','Path','SystemRoot','WINDIR','TEMP','TMP','USERPROFILE','APPDATA','LOCALAPPDATA','COMSPEC'])
  if(process.env[key]) env[key] = process.env[key];
for (const key of ['APP_ENCRYPTION_KEY']) {
  if(!configured[key]) throw Error('Missing existing signing/encryption configuration');
  env[key] = configured[key];
}
Object.assign(env, {NODE_ENV:'test', MYSQL_INTEGRATION_TESTS:'true', HOST:'127.0.0.1', PORT:'43000',
  DB_HOST:'127.0.0.1',DB_PORT:'43316',DB_USER:'p31i2',DB_PASSWORD:'Isolated-31i2-Only!',DB_NAME:'aiva_iot_test_31i2',
  JWT_ACCESS_SECRET:'isolated-access-31i2-only-0123456789',JWT_REFRESH_SECRET:'isolated-refresh-31i2-only-0123456789',
  AI_TOOL_SERVICE_TOKEN:'b'.repeat(43), AI_DEVICE_SERVICE_TOKEN:'c'.repeat(43), DEVICE_AUTH_CONTRACT_APPROVED:'true',
  CALENDAR_WRITES_ENABLED:'true'});
env.VOICE_MUTATION_SECRET='isolated-31l8a-confirmation-only-0123456789';
const log = fs.openSync(path.join(__dirname, 'backend.out.log'),'a');
const err = fs.openSync(path.join(__dirname, 'backend.err.log'),'a');
const child=spawn(process.execPath,['-r','ts-node/register/transpile-only','-r',path.join(__dirname,'test-errors.cjs'),'src/main.ts'],
  {cwd:be,env,windowsHide:true,stdio:['ignore',log,err]});
console.log('TEST_BACKEND_PID='+child.pid);
child.on('exit', code => { process.exitCode = code || 0; });
