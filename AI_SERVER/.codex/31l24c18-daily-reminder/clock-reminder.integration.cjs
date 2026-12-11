/* Clock-injected Scheduler/repository integration. All notification writes roll back. */
const fs=require('fs'),path=require('path'),assert=require('node:assert/strict');
const root=path.resolve(__dirname,'../../..');
require(path.join(root,'BE/node_modules/dotenv')).config({path:path.join(root,'BE/.env'),quiet:true});
process.env.TS_NODE_PROJECT=path.join(root,'BE/tsconfig.json');
require(path.join(root,'BE/node_modules/ts-node/register/transpile-only'));
const mysql=require(path.join(root,'BE/node_modules/mysql2/promise'));
const {PersonalAssistantRepository}=require(path.join(root,'BE/src/modules/personal-assistant/personal-assistant.repository.ts'));
const {ReminderSchedulerService}=require(path.join(root,'BE/src/modules/personal-assistant/reminder-scheduler.service.ts'));
const {deadlineDeliverySql}=require(path.join(root,'BE/src/modules/calendar/deadline-warning.ts'));
const {localDate}=require(path.join(root,'BE/src/modules/personal-assistant/recurrence.ts'));
const out={level:'CLOCK_INJECTED_SCHEDULER_AND_BACKEND_CLAIMS; synthetic transport completion, NOT device playback or user acknowledgement',
  policy:'Approved22:30 review and23:00 automatic negative outcome; rollback integration only.',
  production_daily_enabled:process.env.TASK_DAILY_COMPLETION_ENABLED==='true',
  windows_clock_changed:false,old_data_times_changed:false,real_delivery_exercised:false,cases:[],queries:[]};
const save=()=>fs.writeFileSync(path.join(__dirname,'scheduler-clock-results.json'),JSON.stringify(out,null,2));
(async()=>{
  assert.equal(process.env.DB_NAME,'aiva_iot');assert.equal(Number(process.env.DB_PORT),3306);
  const db=await mysql.createConnection({host:process.env.DB_HOST,port:3306,user:process.env.DB_USER,password:process.env.DB_PASSWORD,database:'aiva_iot',timezone:'Z'});
  try {
    await db.query("SET time_zone='+00:00'");
    const cfg=JSON.parse(fs.readFileSync(path.join(__dirname,'../31l24c14-daily-today/fixture.json'),'utf8'));
    const [plans]=await db.execute('SELECT * FROM personal_plans WHERE user_id=? AND goal=?',['2',cfg.goal]);
    assert.equal(plans.length,1);const plan=plans[0];
    const [tasks]=await db.execute('SELECT * FROM personal_tasks WHERE user_id=? AND plan_id=? ORDER BY step_order,id',['2',plan.id]);
    assert.equal(tasks.length,3);assert(tasks.every(t=>t.result?.daily_completion?.outcome==='not_completed'));
    const [standalone]=await db.execute('SELECT * FROM personal_tasks WHERE user_id=? AND title=? AND deleted_at IS NULL',['2',cfg.standalone_title]);
    assert.equal(standalone.length,1);assert.equal(standalone[0].status,'pending');
    assert(!standalone[0].result?.daily_completion);
    const ids=[...tasks.map(t=>String(t.id)),String(standalone[0].id)],marks=ids.map(()=>'?').join(',');
    const day=localDate(plan.start_at,'Asia/Ho_Chi_Minh');
    out.fixture={owner:'2',plan_id:String(plan.id),task_ids:ids,day};
    const factsSql=`SELECT * FROM personal_tasks WHERE user_id=? AND id IN (${marks}) ORDER BY id`;
    const [factsBefore]=await db.execute(factsSql,['2',...ids]);
    const noticesSql=`SELECT r.id,r.task_id,r.title,r.status,r.remind_at,d.id AS delivery_id,d.delivery_channel,d.status AS delivery_status
      FROM personal_reminders r JOIN reminder_deliveries d ON d.reminder_id=r.id
      WHERE r.user_id=? AND r.task_id IN (${marks}) AND (r.title LIKE '%[PA-DAILY:%' OR r.title LIKE '%[PA-15:%') ORDER BY r.id,d.id`;
    const [noticesBefore]=await db.execute(noticesSql,['2',...ids]);
    assert.equal(noticesBefore.length,0,'No preexisting test notifications may be replayed');
    let injectedClaimClock=null;
    const trace=async(sql,params)=>{
      if(injectedClaimClock && sql.includes('FROM reminder_deliveries d') && sql.includes('SELECT CAST(d.id')) {
        sql=sql.replace('ORDER BY r.remind_at',`AND r.task_id IN (${ids.map(()=>'?').join(',')}) ORDER BY r.remind_at`);
        params=[...params,...ids];
        sql=sql.replaceAll('UTC_TIMESTAMP()',`TIMESTAMP('${injectedClaimClock.toISOString().slice(0,19).replace('T',' ')}')`);
      }

      out.queries.push({sql,params:(params||[]).map(x=>x instanceof Date?x.toISOString():x)});
      return db.execute(sql,params);
    };
    await db.beginTransaction();
    try {
      // Reset only new test fixture outcomes inside the rollback transaction.
      await db.execute(`UPDATE personal_tasks SET result=JSON_REMOVE(result,'$.daily_completion') WHERE user_id=? AND id IN (${marks})`,['2',...ids]);
      const [clockFactsBefore]=await db.execute(factsSql,['2',...ids]);
      const conn={execute:trace};const repo=new PersonalAssistantRepository(conn);
      // Own one rollback transaction; use the real repository and shared storage.
      repo.withTransaction=async(fn)=>fn(conn);
      const options={enabled:true,reviewTime:'22:30',ownerId:'2',taskIds:ids};
      let dispatcherCalls=0;
      const scheduler=new ReminderSchedulerService({
        sweepTaskAlerts:now=>repo.sweepTaskAlerts(now,options),
        processDueWebReminders:async()=>{dispatcherCalls++;return {processed:0,delivered:0,retried:0};},
      });
      for (const clock of ['22:29','22:30','22:59','23:00','23:01']) {
        const now=new Date(`${day}T${clock}:00+07:00`);
        await scheduler.tick(50,now);
        const [rows]=await db.execute(noticesSql,['2',...ids]);
        const [settledBeforeRepeat]=await db.execute(factsSql,['2',...ids]);
        await scheduler.tick(50,now); // repeated ticks must not create duplicates
        const [settledAfterRepeat]=await db.execute(factsSql,['2',...ids]);assert.deepEqual(settledAfterRepeat,settledBeforeRepeat);
        const [again]=await db.execute(noticesSql,['2',...ids]);
        assert.deepEqual(again,rows);
        assert(!out.queries.some(q=>/INSERT|UPDATE/i.test(q.sql) && /pending_confirmation/i.test(q.sql)),'Notification never creates confirmation pending');
        const review=rows.filter(r=>r.title.includes('[PA-DAILY:'));
        for(const r of review) {assert(!r.title.includes('?'));assert(r.title.includes('Website'));}
        const missed=rows.filter(r=>r.title.includes('[PA-15:'));
        const expectReview=clock>='22:30',expectMissed=clock>='23:00';
        assert.equal(review.length,expectReview?8:0);
        assert.equal(missed.length,expectMissed?2:0);
        if(review.length)for(const id of ids)assert.deepEqual(review.filter(r=>String(r.task_id)===id).map(r=>r.delivery_channel).sort(),['VOICE','WEB']);
        if(missed.length)assert.deepEqual(missed.map(r=>r.delivery_channel).sort(),['VOICE','WEB']);
        const misses=await repo.getMissedPlanSessions('2',now,conn);
        const mine=misses.find(p=>p.plan_id===String(plan.id));
        assert.equal(Boolean(mine),expectMissed);
        if(mine)assert.equal(mine.consecutive_missed_sessions,3);
        const guard=deadlineDeliverySql.replaceAll('UTC_TIMESTAMP()','?');
        const clocks=Array.from(guard.matchAll(/\?/g),()=>now);
        const [eligible]=await db.execute(`SELECT r.id,r.title,d.delivery_channel FROM personal_reminders r
          JOIN reminder_deliveries d ON d.reminder_id=r.id LEFT JOIN personal_tasks t ON t.id=r.task_id AND t.user_id=r.user_id
          WHERE r.user_id=? AND r.task_id IN (${marks}) AND r.remind_at<=? AND ${guard}
          AND (r.title LIKE '%[PA-DAILY:%' OR r.title LIKE '%[PA-15:%')`,['2',...ids,now,...clocks]);
        assert.equal(eligible.filter(r=>r.title.includes('[PA-DAILY:')).length,clock>='22:30'&&clock<'23:00'?8:0);
        assert.equal(eligible.filter(r=>r.title.includes('[PA-15:')).length,expectMissed?2:0);
        const [facts]=await db.execute(factsSql,['2',...ids]);if(clock<'23:00')assert.deepEqual(facts,clockFactsBefore);else { assert(facts.every(t=>t.result.daily_completion.outcome==='not_completed'));  const final=facts.find(t=>String(t.id)===String(standalone[0].id)); assert.equal(final.status,'pending');assert.equal(final.progress_percent,0);assert.equal(final.result.daily_completion.outcome,'not_completed'); }
        out.cases.push({clock,reference_time:now.toISOString(),status:'PASS',review_rows:review.length,missed_rows:missed.length,
          eligible_delivery_rows:eligible.length,duplicate_tick_unchanged:true,task_results_unchanged:clock<'23:00',unconfirmed_finalized:clock>='23:00',missed_plan:mine||null});
        injectedClaimClock=now;
        const web=await repo.claimWebReminderDeliveries('2');
        for(const row of web) assert(await repo.markWebReminderDisplayed('2',row.delivery_id));
        const voice=[];
        for(let n=0;n<10;n++) {
          const row=await repo.voiceReminderDelivery('2','3');if(!row)break;
          assert(await repo.voiceReminderDelivery('2','3',{delivery:row.delivery_id,reminder:row.reminder_id}));
          assert(await repo.completeVoiceReminderDelivery('2','3',row.delivery_id,row.reminder_id));voice.push(row);
        }
        assert.equal((await repo.claimWebReminderDeliveries('2')).length,0);
        assert.equal(await repo.voiceReminderDelivery('2','3'),null);
        assert.equal((await repo.claimWebReminderDeliveries('10')).length,0);
        const [receiptRows]=await db.execute(`SELECT d.acknowledged_at FROM reminder_deliveries d JOIN personal_reminders r ON r.id=d.reminder_id WHERE r.user_id=? AND r.task_id IN (${marks})`,['2',...ids]);
        assert(receiptRows.every(r=>r.acknowledged_at===null),'Transport completion must never acknowledge for the user');
        Object.assign(out.cases.at(-1),{web_backend_claims:web.length,voice_backend_claims:voice.length,duplicate_claim_blocked:true,transport_does_not_acknowledge_user:true,real_playback:false});
        injectedClaimClock=null;
        save();
      }
      // Independent mixed-result scenario in the same rollback transaction.
      await db.execute(`UPDATE personal_tasks SET status='pending',progress_percent=0,completed_at=NULL,result=JSON_REMOVE(result,'$.daily_completion') WHERE user_id=? AND id IN (${marks})`,['2',...ids]);
      const {PersonalAssistantService}=require(path.join(root,'BE/src/modules/personal-assistant/personal-assistant.service.ts'));
      const service=new PersonalAssistantService(repo);
      await service.confirmTaskResult('2',ids[0],true);
      const [completedOnce]=await db.execute(factsSql,['2',...ids]);
      await service.confirmTaskResult('2',ids[0],true);
      const [completedTwice]=await db.execute(factsSql,['2',...ids]);assert.deepEqual(completedOnce,completedTwice);
      await scheduler.tick(50,new Date(`${day}T23:00:00+07:00`));
      const result=await repo.buildPlanRecord(plan,conn);
      assert.equal(result.total_sessions,3);assert.equal(result.completed_sessions,1);assert.equal(result.progress_percent,33);
      const negatives=result.sessions.filter(x=>x.daily_outcome==='not_completed').length;
      assert.equal(negatives,2);
      const missed=await repo.getMissedPlanSessions('2',new Date(`${day}T23:00:00+07:00`),conn);
      assert(!missed.some(x=>x.plan_id===String(plan.id)));
      out.mixed_result={completed_sessions:1,not_completed_sessions:negatives,total_sessions:3,progress_percent:33,missed_ratio:negatives/result.total_sessions,duplicate_completion_unchanged:true,three_miss_alert:false};
      out.dispatcher_calls_observed=dispatcherCalls;
    } finally {await db.rollback();out.notification_writes_rolled_back=true;}
    const [factsAfter]=await db.execute(factsSql,['2',...ids]);assert.deepEqual(factsAfter,factsBefore);
    const [noticesAfter]=await db.execute(noticesSql,['2',...ids]);assert.deepEqual(noticesAfter,noticesBefore);
    out.no_notification_persisted=true;out.task_facts_unchanged=true;out.status='PASS';save();
    console.log(JSON.stringify({status:out.status,cases:out.cases,rollback:true,actual_delivery:false}));
  } finally {await db.end();}
})().catch(e=>{out.status='FAIL';out.error=e.code||e.name;save();console.error(e.code||e.name);console.error(String(e.stack).split('\n').slice(1,4).join('\n'));process.exitCode=1;});
