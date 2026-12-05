const root=process.cwd();process.env.NODE_PATH=root+'/BE/node_modules';require('module').Module._initPaths();
require('dotenv').config({path:root+'/BE/.env',quiet:true});const mysql=require('mysql2/promise');
const {deadlineDeliverySql,DEADLINE_CONFIG}=require(root+'/AI_SERVER/.codex/prompt21-build/modules/calendar/deadline-warning.js');
(async()=>{const c=await mysql.createConnection({host:process.env.DB_HOST,port:Number(process.env.DB_PORT||3306),user:process.env.DB_USER,password:process.env.DB_PASSWORD,database:process.env.DB_NAME,timezone:'Z'});
try{await c.query('SET TRANSACTION READ ONLY');await c.beginTransaction();
for(const [label,enabled,minutes,status,shift,exists,expected] of [
 ['enabled',true,[4320,1440],'pending',0,true,1],['disabled',false,[4320,1440],'pending',0,true,0],
 ['offset_removed',true,[120],'pending',0,true,0],['completed',true,[4320,1440],'completed',0,true,0],
 ['deadline_changed',true,[4320,1440],'pending',60,true,0],['task_missing',true,[4320,1440],'pending',0,false,0]]) {
const title=DEADLINE_CONFIG+JSON.stringify({enabled,minutes,revision:1});
const [rows]=await c.execute(`WITH personal_reminders AS (SELECT '7' user_id,'21' task_id,CAST(NULL AS CHAR) event_id,? title),
r AS (SELECT '7' user_id,'21' task_id,CAST(NULL AS CHAR) event_id,'[PA-22:1440:future]' title,1440 advance_minutes,TIMESTAMPADD(DAY,1,UTC_TIMESTAMP()) remind_at),
t AS (SELECT ${exists?"'21'":"NULL"} id,CAST(NULL AS DATETIME) deleted_at,? status,TIMESTAMPADD(MINUTE,?,TIMESTAMPADD(DAY,2,UTC_TIMESTAMP())) due_at)
SELECT ${deadlineDeliverySql} AS eligible FROM r CROSS JOIN t`,[title,status,shift]);
if(Number(rows[0].eligible)!==expected)throw new Error('Eligibility failed: '+label+JSON.stringify(rows));console.log(label+': PASS');
}
}finally{await c.rollback();await c.end();}})().catch(e=>{console.error(e.sqlMessage||e.message);process.exitCode=1;});

