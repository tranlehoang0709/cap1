'use client';

import { useRef, useState } from 'react';
import { z } from 'zod';
import { api } from '@/lib/client';
import { object, rows } from '@/lib/contracts';
import { validatePersonalAssistantBody } from '@/lib/personal-assistant';
import { formatScheduleDate, SCHEDULE_TIME_ZONE, scheduleRange } from '@/lib/personal-planning';
import { Button } from '../ui/button';
import styles from './ChatMarkdown.module.css';

const activity = z.object({
  title: z.string().max(255), start: z.string().max(16), end: z.string().max(16),
}).strict();
const schema = z.object({
  destination: z.enum(['calendar','plan']), title: z.string().max(255),
  activities: z.array(activity).min(1).max(30),
}).strict();
type Draft = z.infer<typeof schema>;
const marker = 'Bản nháp chưa lưu\n\n```aiva-itinerary\n';
export function readItinerary(content: string) {
  if (!content.startsWith(marker) || !content.endsWith('\n```')) return null;
  try { return schema.parse(JSON.parse(content.slice(marker.length,-4))); }
  catch { return null; }
}

function instant(value: string) {
  scheduleRange(value.slice(0,10), 'day', '');
  return new Date(value + ':00+07:00').toISOString();
}

async function checkSlots(draft: Draft) {
  const slots = draft.activities.map(({title,start,end}) => {
    if (!title.trim() || !start || !end || start >= end)
      throw new Error('Mỗi hoạt động cần có tên và giờ kết thúc sau giờ bắt đầu.');
    return {title:title.trim(), start_at:instant(start), end_at:instant(end), timezone:SCHEDULE_TIME_ZONE};
  }).sort((a,b)=>a.start_at.localeCompare(b.start_at));
  const from = slots[0].start_at;
  const to = slots[slots.length-1].end_at;
  for (let i=1;i<slots.length;i++) {
    if (slots[i].start_at < slots[i-1].end_at)
      throw new Error(`Trùng giờ giữa “${slots[i-1].title}” và “${slots[i].title}”.`);
  }
  // Use explicit bounds so recurring events are expanded for the actual draft dates.
  for (let page=1; ;page++) {
    const data=object(await api('personalEvents',{query:{from,to,page:String(page),limit:'100'}}));
    if (!Array.isArray(data.items) || !Number.isSafeInteger(data.total_pages))
      throw new Error('Chưa kiểm tra được lịch bận.');
    for (const event of rows(data.items)) {
      if (event.status==='cancelled') continue;
      const start=Date.parse(String(event.start_at));
      const end=event.end_at ? Date.parse(String(event.end_at)) : start+1;
      if (!Number.isFinite(start+end)) throw new Error('Lịch bận có thời gian không hợp lệ.');
      if (slots.some(s=>Date.parse(s.start_at)<end && start<Date.parse(s.end_at)))
        throw new Error(`Trùng với “${event.title}” lúc ${formatScheduleDate(String(event.start_at))}. Hãy đổi giờ.`);
    }
    if (page>=Number(data.total_pages)) break;
  }
  return slots;
}

export function ChatItinerary({initial,active,onBusy}:{initial:Draft;active:boolean;onBusy:(value:boolean)=>void}) {
  const [draft,setDraft]=useState(initial);
  const [review,setReview]=useState(false);
  const [busy,setBusy]=useState(false);
  const [locked,setLocked]=useState(false);
  const [status,setStatus]=useState('');
  const inFlight=useRef(false);
  const plan=draft.destination==='plan';
  const editable=active && !locked;
  function change(index:number, patch:Partial<Draft['activities'][number]>) {
    setStatus('');
    setDraft({...draft,activities:draft.activities.map((a,i)=>i===index?{...a,...patch}:a)});
  }
  async function submit() {
    if (!editable || inFlight.current) return;
    inFlight.current=true;
    onBusy(true);
    setBusy(true);
    setStatus('');
    const verified:string[]=[];
    let attempted=false;
    try {
      if(plan && !draft.title.trim()) throw new Error('Nhập tên kế hoạch.');
      const slots=await checkSlots(draft);
      if (!review) { setReview(true); return; }
      if (plan) {
        const title=draft.title.trim();
        const sessions=slots.map((s,i)=>({session_number:i+1,title:s.title,due_at:s.end_at,
          description:`${formatScheduleDate(s.start_at)} – ${formatScheduleDate(s.end_at)}`}));
        const body=validatePersonalAssistantBody('personalPlanCreate',{
          title,goal:title,confirmed:true,total_sessions:sessions.length,sessions,
          start_date:draft.activities.map(a=>a.start).sort()[0].slice(0,10),
          end_date:draft.activities.map(a=>a.end).sort().reverse()[0].slice(0,10),
        });
        attempted=true;
        const created=object(await api('personalPlanCreate',{body}));
        if(!created.id) throw new Error();
        const saved=object(await api('personalPlanDetail',{params:{id:String(created.id)}}));
        const steps=rows(saved.sessions);
        if(String(saved.id)!==String(created.id) || saved.title!==title || steps.length!==sessions.length)
          throw new Error();
        for (const session of sessions) {
          const step=steps.find(t=>t.session_number===session.session_number);
          if(!step?.task_id || step.title!==session.title || step.description!==session.description)
            throw new Error();
          const task=object(await api('personalTaskDetail',{params:{id:String(step.task_id)}}));
          if(String(task.plan_id)!==String(saved.id) || String(task.id)!==String(step.task_id) ||
             Date.parse(String(task.due_at))!==Date.parse(session.due_at)) throw new Error();
        }
        verified.push('#'+saved.id);
      } else {
        for(const slot of slots) {
          const body=validatePersonalAssistantBody('personalEventCreate',slot);
          attempted=true;
          const created=object(await api('personalEventCreate',{body}));
          if(!created.id) throw new Error();
          const saved=object(await api('personalEventDetail',{params:{id:String(created.id)}}));
          if(String(saved.id)!==String(created.id) || saved.title!==slot.title ||
            Date.parse(String(saved.start_at))!==Date.parse(slot.start_at) ||
            Date.parse(String(saved.end_at))!==Date.parse(slot.end_at)) throw new Error();
          verified.push('#'+saved.id);
        }
      }
      setLocked(true);
      setStatus(`Đã lưu ${plan?'kế hoạch':'sự kiện'} ${verified.join(', ')}.`);
    } catch (err) {
      if(attempted) {
        setLocked(true);
        setStatus((verified.length?'Đã xác minh '+verified.join(', ')+'. ':'')+
          'Chưa xác minh được toàn bộ kết quả. Kiểm tra trang Tổng quan trước khi thử lại.');
      } else {
        setReview(false);
        setStatus(err instanceof Error?err.message:'Chưa kiểm tra được lịch.');
      }
    } finally { inFlight.current=false; setBusy(false); onBusy(false); }
  }
  return <div className={styles.itinerary}>
    <strong>{locked?'Kết quả':editable?'Bản nháp chưa lưu':'Đề xuất trong lịch sử'} · Giờ Việt Nam</strong>
    <fieldset disabled={!editable || review || busy}>
      <label>Lưu vào<select value={draft.destination} onChange={e=>setDraft({...draft,destination:e.target.value==='plan'?'plan':'calendar'})}>
        <option value="calendar">Lịch cá nhân</option><option value="plan">Kế hoạch</option>
      </select></label>
      {plan && <label>Tên kế hoạch<input maxLength={255} value={draft.title} onChange={e=>setDraft({...draft,title:e.target.value})}/></label>}
      {draft.activities.map((a,i)=><div key={i} className={styles.activity}>
        <label>Hoạt động {i+1}<input maxLength={255} value={a.title} onChange={e=>change(i,{title:e.target.value})}/></label>
        <label>Bắt đầu<input type="datetime-local" value={a.start} onChange={e=>change(i,{start:e.target.value})}/></label>
        <label>Kết thúc<input type="datetime-local" value={a.end} onChange={e=>change(i,{end:e.target.value})}/></label>
        {editable && !review && draft.activities.length>1 && <Button variant="outline" onClick={()=>setDraft({...draft,activities:draft.activities.filter((_,j)=>j!==i)})}>Bỏ mục</Button>}
      </div>)}
    </fieldset>
    {editable && <small>{plan?'Mỗi hoạt động là một bước có hạn hoàn thành, không tạo sự kiện.':'Mỗi hoạt động tạo một sự kiện riêng.'} {review?'Bấm Xác nhận lưu để hoàn tất.':'Bấm Kiểm tra lịch bận, rồi Xác nhận lưu.'}</small>}
    {status && <div role="status">{status}</div>}
    {editable && <div className="row-actions">
      {!review && draft.activities.length<30 && <Button disabled={busy} variant="outline" onClick={()=>setDraft({...draft,activities:[...draft.activities,{title:'',start:'',end:''}]})}>Thêm mục</Button>}
      {review && <Button disabled={busy} variant="outline" onClick={()=>setReview(false)}>Chỉnh sửa</Button>}
      <Button disabled={busy} onClick={submit}>{busy?'Đang kiểm tra…':review?'Xác nhận lưu':'Kiểm tra lịch bận'}</Button>
      <Button disabled={busy} variant="outline" onClick={()=>{setLocked(true);setStatus('Đã hủy bản nháp.')}}>Hủy</Button>
    </div>}
  </div>;
}
