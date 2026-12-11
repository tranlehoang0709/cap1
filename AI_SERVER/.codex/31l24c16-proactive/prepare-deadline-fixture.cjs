/* Explicit acceptance publisher. No global feature flag; only newly created owned fixtures. */
const fs=require('fs'),path=require('path'),assert=require('node:assert/strict');
const root=path.resolve(__dirname,'../../..');
require(path.join(root,'BE/node_modules/dotenv')).config({path:path.join(root,'BE/.env'),quiet:true});
process.env.TS_NODE_PROJECT=path.join(root,'BE/tsconfig.json');
require(path.join(root,'BE/node_modules/ts-node/register/transpile-only'));
const mysql=require(path.join(root,'BE/node_modules/mysql2/promise'));
const {PersonalAssistantRepository}=require(path.join(root,'BE/src/modules/personal-assistant/personal-assistant.repository.ts'));
const {syncDeadlineWarnings}=require(path.join(root,'BE/src/modules/calendar/deadline-warning.ts'));
const manifest=path.join(__dirname,'live-fixture.json');
(async()=>{
  assert(process.argv.includes('--publish'),'Explicit --publish required');
  assert(!fs.existsSync(manifest),'Fixture already published; read existing evidence, never replay');
  assert.equal(process.env.DB_NAME,'aiva_iot');assert.equal(Number(process.env.DB_PORT),3306);
  const db=await mysql.createConnection({host:process.env.DB_HOST,port:3306,user:process.env.DB_USER,password:process.env.DB_PASSWORD,database:'aiva_iot',timezone:'Z'});
  const report={kind:'LIVE_DEADLINE_NOTIFICATION_FIXTURE; NOT user receipt acceptance',owner:'2',device:'3',clock_injected:true,global_daily_enabled:process.env.TASK_DAILY_COMPLETION_ENABLED==='true',tasks:[]};
  try {
    await db.query("SET time_zone='+00:00'");
    const [devices]=await db.execute('SELECT id,user_id,status FROM devices WHERE id=?',['3']);
    assert.equal(String(devices[0]?.user_id),'2');assert.equal(devices[0]?.status,'active');
    await db.beginTransaction();
    try {
      const repo=new PersonalAssistantRepository(db);
      const now=new Date(Math.floor(Date.now()/1000)*1000),alertAt=new Date(+now-60000),injected=new Date(+alertAt-60000);
      report.injected_scheduler_time=injected.toISOString();report.actual_time=now.toISOString();
      for(const days of [3,1]) {
        const due=new Date(+alertAt+days*86400000);
        const task=await repo.insertTask(db,{user_id:'2',plan_id:null,session_number:null,title:`Kiểm thử thông báo C16 hạn ${days} ngày`,description:'Fixture riêng cho nghiệm thu WEB/VOICE; không phải công việc cũ.',status:'pending',priority:'LOW',progress_percent:0,due_at:due});
        await syncDeadlineWarnings(db,'2',task,injected);
        const [first]=await db.execute('SELECT id,title,remind_at FROM personal_reminders WHERE user_id=? AND task_id=? ORDER BY id',['2',task.id]);
        await syncDeadlineWarnings(db,'2',task,injected);
        const [again]=await db.execute('SELECT id,title,remind_at FROM personal_reminders WHERE user_id=? AND task_id=? ORDER BY id',['2',task.id]);
        assert.deepEqual(again,first);
        // Cancel only this new fixture's later warnings; retain the due offset under acceptance.
        const future=first.filter(r=>new Date(r.remind_at)>now).map(r=>r.id);
        for(const id of future) {
          await db.execute("UPDATE personal_reminders SET status='cancelled' WHERE id=? AND task_id=? AND user_id='2'",[id,task.id]);
          await db.execute("UPDATE reminder_deliveries SET status='cancelled' WHERE reminder_id=? AND status='pending'",[id]);
        }
        const [rows]=await db.execute(`SELECT r.id AS reminder_id,r.task_id,r.advance_minutes,r.remind_at,r.status,d.id AS delivery_id,d.delivery_channel,d.device_id,d.status AS delivery_status,d.acknowledged_at FROM personal_reminders r JOIN reminder_deliveries d ON d.reminder_id=r.id WHERE r.user_id='2' AND r.task_id=? ORDER BY r.id,d.id`,[task.id]);
        report.tasks.push({id:task.id,title:task.title,due_at:due.toISOString(),days,duplicate_generation_unchanged:true,deliveries:rows});
      }
      fs.writeFileSync(path.join(__dirname,'live-fixture.precommit.json'),JSON.stringify(report,null,2));
      await db.commit();report.committed=true;
      fs.writeFileSync(manifest,JSON.stringify(report,null,2));
      console.log(JSON.stringify(report));
    }catch(e){await db.rollback();throw e;}
  }finally{await db.end();}
})().catch(e=>{console.error(e.code||e.name,String(e.message).slice(0,180));process.exitCode=1});
