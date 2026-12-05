import {createHash} from 'node:crypto';
import {boundReminderEvent} from '../../src/modules/calendar/reminder-storage';
import {executeVoiceMutation,updateConflictSnapshot} from '../../src/modules/calendar/voice-mutation';
export const at=(day:number,h=9,m=0)=>new Date(Date.UTC(2030,11,day,h,m));
export const original=at(11).toISOString(),other=at(12).toISOString();
export function fixture() {
  const event:any={id:'21',user_id:'7',title:'Course',start_at:at(10),end_at:at(10,10),timezone:'UTC',status:'scheduled',
    recurrence_rule:'FREQ=DAILY;COUNT=3',recurrence_exceptions:{version:1,overrides:{},bindings:{
      '31':{original_start_at:original,delivery_ids:['41','42']},'32':{original_start_at:other,delivery_ids:['43','44']}}},voice_mutation_receipts:{}};
  const reminders:any[]=[{id:'31',user_id:'7',event_id:'21',remind_at:at(11,8,50),advance_minutes:10,status:'scheduled'},
    {id:'32',user_id:'7',event_id:'21',remind_at:at(12,8,40),advance_minutes:20,status:'disabled'}];
  const deliveries:any[]=[['41','31','WEB'],['42','31','VOICE'],['43','32','WEB'],['44','32','VOICE']].map(([id,reminder_id,delivery_channel])=>
    ({id,reminder_id,delivery_channel,device_id:delivery_channel==='VOICE'?'9':null,status:reminder_id==='32'?'cancelled':'pending',attempt_count:0}));
  const version=()=>createHash('sha256').update(JSON.stringify(event)).digest('hex');
  const conn:any={beginTransaction:jest.fn(),commit:jest.fn(),rollback:jest.fn(),release:jest.fn(),
    execute:jest.fn(async(sql:string,p:any[])=>{
      sql=sql.trim();
      if(sql.includes('information_schema.COLUMNS'))return [[...Object.keys(event).map(name=>({name}))]];
      if(sql.startsWith('SELECT id FROM users'))return [[{id:'7'}]];
      if(sql.startsWith('INSERT INTO personal_reminders') || sql.includes('INSERT INTO personal_reminders'))return [{insertId:'33'}];
      if(sql.includes('INSERT INTO reminder_deliveries'))return [{insertId:String(45+conn.execute.mock.calls.filter((c:any)=>c[0].includes('INSERT INTO reminder_deliveries')).length-1)}];
      if(sql.startsWith('UPDATE personal_events SET recurrence_exceptions=')){event.recurrence_exceptions=JSON.parse(p[0]);return [{affectedRows:1}];}
      if(sql.startsWith("UPDATE personal_events SET status='cancelled'")){event.status='cancelled';event.deleted_at=new Date();return [{affectedRows:1}];}
      if(sql.startsWith("UPDATE personal_reminders SET status='cancelled'")) {
        const r=reminders.find(r=>r.id===p[0] && r.user_id===p[1]);
        if(r && !['cancelled','delivered','acknowledged','completed'].includes(r.status))r.status='cancelled';
        return [{affectedRows:1}];
      }
      if(sql.startsWith('UPDATE personal_reminders SET remind_at=')){reminders.find(r=>r.id===p[1]).remind_at=p[0];return [{affectedRows:1}];}
      if(sql.startsWith('UPDATE reminder_deliveries SET status')) {
        if(sql.includes("status='cancelled'")) for(const d of deliveries.filter(d=>d.reminder_id===p[0] && ['pending','failed'].includes(d.status))) {d.status='cancelled';d.next_retry_at=null;}
        if(sql.includes("status='queued'")){const d=deliveries.find(d=>d.id===p[sql.includes('device_id=?')?1:0]);if(sql.includes('device_id=?'))d.device_id=p[0];d.status='queued';d.attempt_count++;}
        if(sql.includes("status = 'acknowledged'")){const d=deliveries.find(d=>d.id===p[1]);d.status='acknowledged';d.acknowledged_at=p[0];}
        return [{affectedRows:1}];
      }
      if(sql.includes('FROM personal_events')) {
        const owned=sql.includes('WHERE id=? AND user_id=?') ? p[0]===event.id && p[1]===event.user_id : p[0]===event.user_id;
        return [owned?[{...event,version:version()}]:[]];
      }
      if(sql.includes('FROM personal_reminders') && !sql.includes('JOIN personal_reminders r'))return [reminders.filter(r=>r.user_id===p[0] && r.event_id===p[1])];
      if(sql.includes('FROM reminder_deliveries') && !sql.includes('JOIN personal_reminders'))return [deliveries.filter(d=>d.reminder_id===p[0])];
      if(sql.includes('JOIN personal_reminders')) {
        if(sql.includes('SELECT d.status')) {
          const d=deliveries.find(d=>d.id===p[2] && d.reminder_id===p[1]);return [d?[d]:[]];
        }
        if(sql.includes('UPDATE reminder_deliveries d')) {
          const d=deliveries.find(d=>d.id===p[0] && d.reminder_id===p[1] && d.status==='queued');
          if(d)d.status='delivered';return [{affectedRows:d?1:0}];
        }
        const voice=p.length>1,queued=voice && p[2]==='queued';
        const d=deliveries.find(d=>d.delivery_channel===(voice?'VOICE':'WEB') && d.status===(queued?'queued':'pending') &&
          !event.deleted_at && ['scheduled','pending','delivered'].includes(reminders.find(r=>r.id===d.reminder_id)?.status) &&
          boundReminderEvent(event,d.reminder_id,d.id).status!=='cancelled');
        if(!d)return [[]];
        const r=reminders.find(r=>r.id===d.reminder_id),bound=boundReminderEvent(event,r.id,d.id);
        return [[{...event,id:r.id,reminder_id:r.id,delivery_id:d.id,message:bound.title,
          anchor_start_at:event.start_at,start_at:new Date(bound.start_at),checked_at:new Date()}]];
      }
      if(sql.includes('SELECT UTC_TIMESTAMP()'))return [[{acknowledged_at:new Date()}]];
      throw new Error('Unhandled mock SQL '+sql);
    }),query:jest.fn(async(sql:string,p:any[])=>{
      if(sql.startsWith("UPDATE personal_events SET status='cancelled'")) {
        event.status='cancelled';event.deleted_at=new Date();
        const key=p[0].match(/"([a-f0-9]+)"/)[1];event.voice_mutation_receipts[key]={payload_hash:p[5],queued_deliveries:p[6]};
        return [{affectedRows:1}];
      }
      const single=sql.startsWith('UPDATE personal_events SET recurrence_exceptions=');
      event.recurrence_exceptions=JSON.parse(p[single?0:3]);
      if(!single){event.title=p[0];if(p[1]!=null)event.description=p[1];if(p[2]!=null)event.location=p[2];}
      const key=p[single?1:4].match(/"([a-f0-9]+)"/)[1];event.voice_mutation_receipts[key]={payload_hash:p[single?6:9],
        ...(p[single?5:8]==='delete'?{queued_deliveries:p[single?7:10]}:{})};
      return [{affectedRows:1}];
    })};
  const pool:any={getConnection:async()=>conn,execute:conn.execute};
  const change=async(scope:'single'|'series',hour:number,policy?:'keep'|'apply')=>{
    const start=scope==='single'?at(11,hour):at(10,hour),end=new Date(start.getTime()+3600000);
    const changes={exceptionsPolicy:policy};
    const snapshot=await updateConflictSnapshot(conn,'7','21',start,end,scope,false,scope==='single'?original:undefined,changes);
    const mutation={userId:'7',deviceId:'9',sessionId:'s',operation:'update' as const,operationId:'op'+conn.query.mock.calls.length,eventId:'21',
      title:event.title,timezone:'UTC',expectedVersion:version(),conflictVersion:snapshot.conflict_version,allowConflict:snapshot.has_conflict,
      editScope:scope,occurrenceStart:scope==='single'?original:undefined,exceptionsPolicy:policy,startsAt:start.toISOString(),endsAt:end.toISOString()};
    await executeVoiceMutation(pool,mutation);return mutation;
  };
  return {event,reminders,deliveries,conn,pool,change,version};
}
