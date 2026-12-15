const fs=require('fs'),path=require('path'),{spawn}=require('child_process'),crypto=require('crypto');
const be=path.resolve(__dirname,'../../../BE');
const privateDir=path.join(process.env.LOCALAPPDATA,'AIVA-IoT','native-dev');fs.mkdirSync(privateDir,{recursive:true});
const privateFile=path.join(privateDir,'credentials.json');
let secrets=fs.existsSync(privateFile)?JSON.parse(fs.readFileSync(privateFile)):{};
if(!secrets.adminPassword){secrets.adminPassword=crypto.randomBytes(36).toString('base64url');fs.writeFileSync(privateFile,JSON.stringify(secrets),{mode:0o600});}
const configured=require(path.join(be,'node_modules/dotenv')).parse(fs.readFileSync(path.join(be,'.env')));
const env={};for(const key of ['PATH','Path','SystemRoot','WINDIR','TEMP','TMP','USERPROFILE','APPDATA','LOCALAPPDATA','COMSPEC'])if(process.env[key])env[key]=process.env[key];
Object.assign(env,{APP_ENCRYPTION_KEY:configured.APP_ENCRYPTION_KEY,NODE_ENV:'test',MYSQL_INTEGRATION_TESTS:'true',HOST:'127.0.0.1',PORT:'43000',
 DB_HOST:'127.0.0.1',DB_PORT:'43316',DB_USER:'p31i2',DB_PASSWORD:'Isolated-31i2-Only!',DB_NAME:'aiva_iot_test_31i2',
 JWT_ACCESS_SECRET:'isolated-access-31i2-only-0123456789',JWT_REFRESH_SECRET:'isolated-refresh-31i2-only-0123456789',
 AI_TOOL_SERVICE_TOKEN:'b'.repeat(43),AI_DEVICE_SERVICE_TOKEN:'c'.repeat(43),DEVICE_AUTH_CONTRACT_APPROVED:'true',
 AI_CONFIG_SERVICE_TOKEN:'d'.repeat(43),AI_CONFIG_CONTRACT_APPROVED:'true',AI_QUOTA_SERVICE_TOKEN:'e'.repeat(43),AI_QUOTA_CONTRACT_APPROVED:'true',
 AI_USAGE_REPORT_TIMEOUT_SECONDS:'300',ADMIN_SEED_ENABLED:'true',ADMIN_EMAIL:'smoke-admin@example.invalid',ADMIN_PASSWORD:secrets.adminPassword,ADMIN_DISPLAY_NAME:'Isolated Smoke Admin',
 CALENDAR_WRITES_ENABLED:'false',VOICE_MUTATION_SECRET:'isolated-31l8a-confirmation-only-0123456789'});
const developmentConfig=path.resolve(__dirname,'../../config/native-development.json');
env.ISOLATED_CALENDAR_CREATE_GRANTS=process.env.ISOLATED_CALENDAR_CREATE_GRANTS ||
 (fs.existsSync(developmentConfig)?JSON.stringify([JSON.parse(fs.readFileSync(developmentConfig,'utf8'))]):'');
const out=fs.openSync(path.join(__dirname,'backend.out.log'),'a'),err=fs.openSync(path.join(__dirname,'backend.err.log'),'a');
const child=spawn(process.execPath,['-r','ts-node/register/transpile-only','-r',path.resolve(__dirname,'../prompt31l8a-evidence/test-errors.cjs'),path.join(be,'src/main.ts')],{cwd:be,env,windowsHide:true,stdio:['ignore',out,err]});
console.log('ISOLATED_BACKEND_PID='+child.pid);child.on('exit',code=>process.exitCode=code||0);
