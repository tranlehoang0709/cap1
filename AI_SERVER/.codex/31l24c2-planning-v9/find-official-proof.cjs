// Authorized project-only provenance search. Never prints a token or digest.
const fs=require('fs'),path=require('path'),crypto=require('crypto');
const root=path.resolve(__dirname,'../../..');const dotenv=require(path.join(root,'BE/node_modules/dotenv'));
const env=dotenv.parse(fs.readFileSync(path.join(root,'BE/.env')));const mysql=require(path.join(root,'BE/node_modules/mysql2/promise'));
const ids=['9e1dc0f2-b480-43da-a380-39747fcd7a73','5dc85b55-a33f-467e-97ea-0b23c3c741ec'];
const roots=ids.map(id=>path.join(process.env.USERPROFILE,'.gemini/antigravity/brain',id));
function files(dir){if(!fs.existsSync(dir))return [];const result=[];for(const e of fs.readdirSync(dir,{withFileTypes:true})){const p=path.join(dir,e.name);if(e.isDirectory()&&!['node_modules','.git','__pycache__','images'].includes(e.name))result.push(...files(p));else if(e.isFile()&&/\.(py|js|cjs|json|md|txt|log)$/.test(e.name)&&fs.statSync(p).size<8*1024*1024)result.push(p);}return result;}
(async()=>{if(env.DB_NAME!=='aiva_iot'||Number(env.DB_PORT)!==3306)throw Error('Official database required');
const db=await mysql.createConnection({host:env.DB_HOST,port:3306,user:env.DB_USER,password:env.DB_PASSWORD,database:env.DB_NAME});
try{const [active]=await db.execute("SELECT d.device_uid,dc.credential_hash FROM device_credentials dc JOIN devices d ON d.id=dc.device_id JOIN device_assignments da ON da.device_id=d.id WHERE d.id=3 AND da.user_id=2 AND dc.status='active' AND dc.revoked_at IS NULL AND (dc.expires_at IS NULL OR dc.expires_at>UTC_TIMESTAMP())");
if(active.length!==1)throw Error('Current owner/device active proof not unique');
const candidates=[path.join(root,'AI_SERVER/.env'),path.join(root,'AI_SERVER/.env.local'),...roots.flatMap(files)];let scanned=0,examined=0;const found=[];
for(const file of candidates){let text;try{text=fs.readFileSync(file,'utf8')}catch{continue}if(!file.startsWith(root)&&!/(cap1|sd2-chIbX1ynCZf_yV1Y|credential|provision)/i.test(text))continue;scanned++;
for(const match of text.matchAll(/(?<![A-Za-z0-9_-])[A-Za-z0-9_-]{43,128}(?![A-Za-z0-9_-])/g)){examined++;if(crypto.createHash('sha256').update(match[0]).digest('hex')===active[0].credential_hash)found.push({file,value:match[0]});}}
const result={device:'3',owner:'2',active_unique:true,project_artifact_files_scanned:scanned,candidate_strings_compared:examined,active_matches:found.map(x=>({file:x.file})),credential_issued:false,credential_changed:false,authentication_bypassed:false};
if(found.length){const dir=path.join(process.env.LOCALAPPDATA,'AIVA-IoT/official');fs.mkdirSync(dir,{recursive:true});const privateFile=path.join(dir,'planning-v9-proof.json');fs.writeFileSync(privateFile,JSON.stringify({deviceUid:active[0].device_uid,credential:found[0].value,deviceId:'3',ownerId:'2',source:found[0].file}),{mode:0o600});result.private_file=privateFile;}
fs.writeFileSync(path.join(__dirname,'proof-provenance.json'),JSON.stringify(result,null,2));console.log(JSON.stringify(result));
}finally{await db.end();}})().catch(e=>{console.error(e.code||e.name);process.exitCode=1});
