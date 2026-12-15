import { BadRequestException, ConflictException } from '@nestjs/common';
import { createHash } from 'node:crypto';
import { PoolConnection, RowDataPacket, ResultSetHeader } from 'mysql2/promise';
import { insertScheduledReminder } from './reminder-storage';
import { localDate, localDateStart, normalizeTimezone } from '../personal-assistant/recurrence';

// A disabled, delivery-free reminder stores configuration only. Never expose it as a notification.
export const DEADLINE_CONFIG = '[PA-22:config:v1]';
export const DEADLINE_ALERT = '[PA-22:';
export const PLAN_DEADLINE = '[PA-06:deadline:';
export const taskReviewNoticeSql = "(r.event_id IS NULL AND (r.title LIKE '%[PA-DAILY:%' OR r.title LIKE '%[PA-15:%' OR r.title LIKE '%[PA-12:%'))";
// PA-12: a plan is behind when the sessions due by now minus the sessions completed reach 30% of the plan.
export const PLAN_BEHIND_PERCENT = 30;
export type PlanSession = {status:string; due:boolean};
export function planBehind(sessions:PlanSession[]) {
  const counted=sessions.filter(s=>s.status!=='cancelled');
  const total=counted.length,completed=counted.filter(s=>s.status==='completed').length;
  const expected=counted.filter(s=>s.due).length;
  // Integer arithmetic: (expected-completed)/total >= 30%.
  const behind=total>0 && (expected-completed)*100>=PLAN_BEHIND_PERCENT*total;
  return {behind,total,completed,expected,
    progress:total?Math.floor(completed*100/total):0,planned:total?Math.floor(expected*100/total):0};
}
export function planBehindTag(planId:string,completed:number) {return `[PA-12:${planId}:${completed}]`;}
export function planBehindMessage(title:string,state:ReturnType<typeof planBehind>,planId:string) {
  return `Kế hoạch ${String(title).slice(0,70)} đang chậm so với lịch: mới hoàn thành ${state.completed} trên ${state.total} buổi, `+
    `theo kế hoạch lẽ ra đã xong ${state.expected} buổi. Bạn cố gắng bắt kịp nhé. ${planBehindTag(planId,state.completed)}`;
}
export const taskReviewExpiresSql = "IF(r.event_id IS NULL AND r.title LIKE '%[PA-DAILY:%',CONVERT_TZ(TIMESTAMP(DATE(CONVERT_TZ(r.remind_at,'+00:00','+07:00')),'23:00:00'),'+07:00','+00:00'),NULL)";
const DEFAULT_WARNING_MINUTES=[4320,1440];
export function dailyReviewDue(task:Record<string,any>,now:Date,
  reviewClock=process.env.TASK_DAILY_REVIEW_TIME ?? '22:30'):boolean {
  if (!reviewClock) return false;
  const [hour,minute]=reviewClock.split(':').map(Number);
  if (!Number.isInteger(hour)||!Number.isInteger(minute)||hour<0||hour>22||minute<0||minute>59)
    throw new BadRequestException('Daily review must be before23:00 Vietnam time');
  if (task.deleted_at || ['completed','cancelled'].includes(task.status) || task.daily_outcome ||
      task.result?.daily_completion?.outcome || !(task.event_session_start ?? task.due_at)) return false;
  const zone='Asia/Ho_Chi_Minh',day=localDate(now,zone);
  if (localDate(task.event_session_start ?? task.due_at,zone)!==day) return false;
  const midnight=localDateStart(day,zone).getTime();
  return now.getTime()>=midnight+(hour*60+minute)*60000 && now.getTime()<midnight+23*3600000;
}
export function dailyCompletionDue(task:Record<string,any>,now:Date):boolean {
  if (task.deleted_at || ['completed','cancelled'].includes(task.status) || task.daily_outcome ||
      task.result?.daily_completion?.outcome || !(task.event_session_start ?? task.due_at)) return false;
  const zone='Asia/Ho_Chi_Minh',day=localDate(now,zone);
  return localDate(task.event_session_start ?? task.due_at,zone)===day &&
    now.getTime()>=localDateStart(day,zone).getTime()+23*3600000;
}
export type DeadlineConfig = {enabled:boolean; minutes:number[]; revision:number; timezone:string};
export function deadlineMinutes(value:unknown):number[] {
  if (!Array.isArray(value) || !value.length || value.length>8 ||
      value.some(n=>!Number.isInteger(n)||n<1||n>525600) || new Set(value).size!==value.length)
    throw new BadRequestException('One to eight distinct positive warning offsets required');
  return [...value].sort((a,b)=>b-a);
}
export async function deadlineConfig(conn:Pick<PoolConnection,'execute'>,user:string,task:string,_lock=false) {
  const [rows]=await conn.execute<RowDataPacket[]>(`SELECT * FROM personal_reminders
    WHERE user_id=? AND task_id=? AND event_id IS NULL AND title LIKE ? ORDER BY id FOR UPDATE`,
    [user,task,DEADLINE_CONFIG+'%']);
  if (rows.length>1) throw new ConflictException('Duplicate deadline configuration');
  let config:DeadlineConfig={enabled:true,minutes:[...DEFAULT_WARNING_MINUTES],revision:0,timezone:normalizeTimezone()};
  if(rows[0]) {
    try {const v=JSON.parse(String(rows[0].title).slice(DEADLINE_CONFIG.length));
      if(typeof v.enabled!=='boolean'||!Number.isSafeInteger(v.revision)||v.revision<1) throw Error();
      config={enabled:v.enabled,minutes:deadlineMinutes(v.minutes),revision:v.revision,timezone:String(rows[0].timezone)};
      new Intl.DateTimeFormat('vi-VN',{timeZone:config.timezone});
    } catch {throw new ConflictException('Invalid deadline configuration');}
  }
  return {row:rows[0],config};
}
export function deadlineRevision(task:Record<string,any>,config:DeadlineConfig) {
  return createHash('sha256').update(JSON.stringify([task.id,task.user_id,task.title,task.due_at,
    task.status,task.deleted_at,task.updated_at,config])).digest('hex');
}
export function deadlineSchedule(task:Record<string,any>,config:DeadlineConfig,now:Date) {
  const due=new Date(task.due_at).getTime();
  if(!task.due_at || !Number.isFinite(due) || due<=now.getTime() || task.deleted_at ||
    !['pending','in_progress','partial'].includes(task.status)||!config.enabled ||
    task.daily_outcome==='not_completed' || task.result?.daily_completion?.outcome==='not_completed') return [];
  return config.minutes.map(minutes=>({minutes,at:new Date(due-minutes*60000)}))
    .filter(item=>item.at.getTime()>now.getTime());
}
export function deadlineTag(due:Date,minutes:number) {return `[PA-22:${minutes}:${due.toISOString()}]`;}
async function cancelWarning(conn:PoolConnection,user:string,id:string) {
  await conn.execute(`UPDATE personal_reminders SET status='cancelled',updated_at=UTC_TIMESTAMP() WHERE id=? AND user_id=? AND status IN ('scheduled','pending','disabled')`,[id,user]);
  await conn.execute(`UPDATE reminder_deliveries SET status='cancelled',next_retry_at=NULL
    WHERE reminder_id=? AND status IN ('pending','failed')`,[id]);
}

/** Same warning offsets/storage/deliveries, bound to the plan rather than a session's due_at. */
export async function syncPlanDeadlineWarnings(conn:PoolConnection,user:string,plan:Record<string,any>,now:Date) {
  if(String(plan.user_id)!==user)throw new ConflictException('Plan warning owner mismatch');
  const timezone=normalizeTimezone();
  const due=plan.target_end_at!=null ? new Date(plan.target_end_at)
    : plan.end_date ? localDateStart(plan.end_date instanceof Date ? plan.end_date.toISOString().slice(0,10) : String(plan.end_date),timezone,1) : null;
  const prefix=PLAN_DEADLINE+String(plan.id)+':';
  const [rows]=await conn.execute<RowDataPacket[]>(`SELECT * FROM personal_reminders
    WHERE user_id=? AND task_id IS NULL AND event_id IS NULL AND title LIKE ? FOR UPDATE`,[user,prefix+'%']);
  const settings={enabled:true,minutes:DEFAULT_WARNING_MINUTES,revision:0,timezone};
  const schedule=deadlineSchedule({due_at:due,status:plan.status==='active'?'pending':plan.status,deleted_at:plan.deleted_at},settings,now);
  const tag=(minutes:number)=>prefix+minutes+':'+due!.toISOString()+']';
  const valid=due && Number.isFinite(+due) && due>now && plan.status==='active' && !plan.deleted_at;
  for(const row of rows)if(!valid || !DEFAULT_WARNING_MINUTES.some(minutes=>String(row.title).startsWith(tag(minutes))))
    await cancelWarning(conn,user,String(row.id));
  for(const warning of schedule) {
    // Retain all previous outcomes; never replay a delivered, cancelled or unknown attempt.
    if(rows.some(r=>String(r.title).startsWith(tag(warning.minutes))))continue;
    const when=new Intl.DateTimeFormat('vi-VN',{timeZone:timezone,day:'2-digit',month:'2-digit',year:'numeric'}).format(new Date(+due!-1));
    await insertScheduledReminder(conn,{user_id:user,task_id:null,event_id:null,remind_at:warning.at,
      timezone,advance_minutes:warning.minutes,channel:'BOTH',
      message:tag(warning.minutes)+` Kế hoạch ${String(plan.title).slice(0,70)}, hạn ${when}, còn ${warning.minutes/1440} ngày.`});
  }
}
export function warningDisplayMessage(message:string) {
  const dailyTag=message.lastIndexOf(' [PA-DAILY:');
  if (dailyTag>=0 && message.endsWith(']')) return message.slice(0,dailyTag);
  const missedTag=message.lastIndexOf(' [PA-15:');
  if (missedTag>=0 && message.endsWith(']')) return message.slice(0,missedTag);
  const behindTag=message.lastIndexOf(' [PA-12:');
  if (behindTag>=0 && message.endsWith(']')) return message.slice(0,behindTag);
  return message.startsWith(PLAN_DEADLINE) ? message.slice(message.indexOf(']')+1).trim() : message;
}
export async function syncDeadlineWarnings(conn:PoolConnection,user:string,task:Record<string,any>,now:Date) {
  const {config}=await deadlineConfig(conn,user,String(task.id),true);
  const valid=!!task.due_at && new Date(task.due_at).getTime()>now.getTime() && !task.deleted_at &&
    ['pending','in_progress','partial'].includes(task.status) && config.enabled &&
    task.daily_outcome!=='not_completed' && task.result?.daily_completion?.outcome!=='not_completed';
  const [rows]=await conn.execute<RowDataPacket[]>(`SELECT * FROM personal_reminders
    WHERE user_id=? AND task_id=? AND event_id IS NULL AND title LIKE ? AND title NOT LIKE ? FOR UPDATE`,
    [user,String(task.id),DEADLINE_ALERT+'%',DEADLINE_CONFIG+'%']);
  for(const row of rows) {
    const keep=valid && config.minutes.some(m=>String(row.title).startsWith(deadlineTag(new Date(task.due_at),m)));
    if(!keep) {
      await cancelWarning(conn,user,String(row.id));
    }
  }
  for(const item of deadlineSchedule(task,config,now)) {
    const tag=deadlineTag(new Date(task.due_at),item.minutes);
    // Every old outcome blocks replay, including cancelled, queued and unknown outcomes.
    const existing=rows.find(r=>String(r.title).startsWith(tag));
    if(existing) {
      if(existing.status==='cancelled') {
        const [deliveries]=await conn.execute<RowDataPacket[]>('SELECT * FROM reminder_deliveries WHERE reminder_id=? FOR UPDATE',[existing.id]);
        if(deliveries.length && deliveries.every(d=>Number(d.attempt_count)===0 && ['pending','cancelled'].includes(d.status))) {
          await conn.execute("UPDATE personal_reminders SET status='scheduled',updated_at=UTC_TIMESTAMP() WHERE id=? AND user_id=?",[existing.id,user]);
          await conn.execute("UPDATE reminder_deliveries SET status='pending',next_retry_at=NULL WHERE reminder_id=? AND attempt_count=0 AND status='cancelled'",[existing.id]);
        }
      }
      continue;
    }
    await insertScheduledReminder(conn,{user_id:user,task_id:String(task.id),event_id:null,
      remind_at:item.at,timezone:config.timezone,advance_minutes:item.minutes,
      message:tag+' '+String(task.title).slice(0,100),channel:'BOTH'});
  }
}
export async function saveDeadlineConfig(conn:PoolConnection,user:string,task:Record<string,any>,
  expected:string,change:{enabled?:boolean;minutes?:number[];timezone:string},now:Date) {
  const current=await deadlineConfig(conn,user,String(task.id),true);
  if(deadlineRevision(task,current.config)!==expected) throw new ConflictException('Deadline snapshot changed');
  const minutes=change.minutes===undefined?current.config.minutes:deadlineMinutes(change.minutes);
  const enabled=change.enabled??current.config.enabled;
  const config={enabled,minutes,revision:current.config.revision+1,timezone:change.timezone};
  new Intl.DateTimeFormat('vi-VN',{timeZone:config.timezone});
  if(enabled && (!task.due_at||new Date(task.due_at)<=now||task.deleted_at||!['pending','in_progress','partial'].includes(task.status)))
    throw new ConflictException('Task has no active future deadline');
  const title=DEADLINE_CONFIG+JSON.stringify({enabled,minutes,revision:config.revision});
  if(title.length>200) throw new BadRequestException('Configuration too large');
  if(current.row) await conn.execute(`UPDATE personal_reminders SET title=?,timezone=?,updated_at=UTC_TIMESTAMP()
    WHERE id=? AND user_id=?`,[title,config.timezone,current.row.id,user]);
  else await conn.execute<ResultSetHeader>(`INSERT INTO personal_reminders
    (user_id,task_id,event_id,title,remind_at,timezone,status) VALUES (?,?,NULL,?,UTC_TIMESTAMP(),?,'disabled')`,
    [user,String(task.id),title,config.timezone]);
  await syncDeadlineWarnings(conn,user,task,now);
  const read=await deadlineConfig(conn,user,String(task.id));
  if(JSON.stringify(read.config)!==JSON.stringify(config)) throw new ConflictException('Configuration readback failed');
  return {id:String(task.id),user_id:user,title:task.title,due_at:task.due_at?new Date(task.due_at).toISOString():null,
    ...config,revision:deadlineRevision(task,config)};
}
// Eligibility is rechecked at claim and ready, without waiting for the scheduler tick.
export const deadlineDeliverySql=`(r.event_id IS NOT NULL OR r.title NOT LIKE '[PA-22:%' OR (
  r.title NOT LIKE '[PA-22:config:v1]%' AND t.id IS NOT NULL AND t.deleted_at IS NULL
  AND t.status IN ('pending','in_progress','partial') AND t.due_at>UTC_TIMESTAMP()
  AND COALESCE(JSON_UNQUOTE(JSON_EXTRACT(t.result,'$.daily_completion.outcome')),'')<>'not_completed'
  AND r.advance_minutes IS NOT NULL
  AND r.remind_at=TIMESTAMPADD(MINUTE,-r.advance_minutes,t.due_at)
  AND NOT EXISTS (SELECT 1 FROM personal_reminders cfg WHERE cfg.user_id=r.user_id
    AND cfg.task_id=r.task_id AND cfg.event_id IS NULL AND cfg.title LIKE '[PA-22:config:v1]%'
    AND (JSON_EXTRACT(SUBSTRING(cfg.title,${DEADLINE_CONFIG.length+1}),'$.enabled')=false
      OR NOT JSON_CONTAINS(JSON_EXTRACT(SUBSTRING(cfg.title,${DEADLINE_CONFIG.length+1}),'$.minutes'),CAST(r.advance_minutes AS JSON))))))
  AND (r.title NOT LIKE '${PLAN_DEADLINE}%' OR EXISTS (SELECT 1 FROM personal_plans warning_plan
    WHERE warning_plan.user_id=r.user_id AND warning_plan.status='active'
      AND r.title LIKE CONCAT('${PLAN_DEADLINE}',warning_plan.id,':%')))
  AND (r.title NOT LIKE '%[PA-DAILY:%' OR (t.id IS NOT NULL AND t.deleted_at IS NULL
    AND t.status IN ('pending','in_progress','partial')
    AND COALESCE(JSON_UNQUOTE(JSON_EXTRACT(t.result,'$.daily_completion.outcome')),'')=''
    AND UTC_TIMESTAMP()<CONVERT_TZ(TIMESTAMP(DATE(CONVERT_TZ(r.remind_at,'+00:00','+07:00')),'23:00:00'),'+07:00','+00:00')))
  AND (r.title NOT LIKE '%[PA-15:%' OR (t.id IS NOT NULL AND t.deleted_at IS NULL
    AND t.status IN ('pending','in_progress','partial')
    AND JSON_UNQUOTE(JSON_EXTRACT(t.result,'$.daily_completion.outcome'))='not_completed'))
  AND (r.title NOT LIKE '%[PA-12:%' OR EXISTS (SELECT 1 FROM personal_plans behind_plan
    WHERE behind_plan.user_id=r.user_id AND behind_plan.status='active'
      AND r.title LIKE CONCAT('%[PA-12:',behind_plan.id,':%')))`;

export function deadlineMessage(title:string,due:string|Date,zone:string,now=new Date()) {
  const deadline=new Date(due),minutes=Math.max(1,Math.ceil((deadline.getTime()-now.getTime())/60000));
  const remaining=minutes>=1440?`${Math.ceil(minutes/1440)} ngày`:minutes>=60?`${Math.ceil(minutes/60)} giờ`:`${minutes} phút`;
  const when=new Intl.DateTimeFormat('vi-VN',{timeZone:zone,day:'2-digit',month:'2-digit',year:'numeric',hour:'2-digit',minute:'2-digit'}).format(deadline);
  return `Công việc ${title.slice(0,100)}, hạn ${when}, còn ${remaining}.`;
}
