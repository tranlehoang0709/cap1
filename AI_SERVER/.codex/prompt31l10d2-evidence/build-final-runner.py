from pathlib import Path
directory=Path(__file__).parent
source=(directory/'runtime-history-continuation.py').read_text(encoding='utf-8')
source=source[:source.index('  import subprocess\n')]
source=source.replace("OUT/'native-multiturn.json'", "OUT/'native-final.json'")
source+='''  import subprocess
  from datetime import datetime
  from zoneinfo import ZoneInfo
  from app.models.llm import Message
  helper=OUT/'planning-db-evidence.cjs'
  def db(plan_id=None):return json.loads(subprocess.check_output(['node',str(helper)]+([str(plan_id)] if plan_id else []),cwd=ROOT,
       env={**os.environ,'TS_NODE_PROJECT':str(ROOT.parent/'BE/tsconfig.json')},text=True,encoding='utf-8'))
  report['db_before']=db();save()
  async def full():
   return next(p for p in (await read(title))['plans'] if p['id']==engine._saved)
  async def exercise(kind,text,expected,check):
   nonlocal title
   history.clear() # These are independent explicit-name CRUD acceptance cases.
   previous=await full()
   row=await native(kind,text,expected)
   assert all(r['status']!='validation_error' for r in row['result']),row
   pending=calendar._task_drafts[calendar._key(context)]
   assert str(pending['preview']['id'])==engine._saved,'wrong fixture target'
   assert await full()==previous,'proposal mutated'
   answer='Đồng ý lưu dù trùng lịch' if pending.get('preview',{}).get('conflicting_sessions') else 'Xác nhận'
   pending_id=pending['pending_id'];ac=audio()
   reply=await calendar.continue_task_creation(answer,context,backend,ac,other_pending=False,planning_engine=engine)
   receipt=await backend.execution_receipt('plan.update',{'pending_id':pending_id},context,audio())
   after=next(p for p in (await read(None))['plans'] if p['id']==engine._saved);title=after['title']
   after=await full()
   result={'case':kind+'_execution','confirmation':answer,'reply':reply,'business':getattr(ac,'business_result',None),'receipt':receipt,'readback':after}
   report['cases'].append(result);save()
   assert result['business'] and result['business']['status']=='SUCCESS' and receipt['status']=='SUCCESS',result
   assert check(after,previous),result
   row['acceptance']='PASS_NATIVE_EXECUTION';save()
  try:
   candidates=[]
   for path in sorted(OUT.glob('native-multiturn-*.json')):
    item=json.loads(path.read_text(encoding='utf-8'))
    if item.get('cases') and item['cases'][0].get('calls',[{}])[0].get('name')=='clarification_request':candidates.append((path,item))
   seed_path,seed=candidates[-1];first=seed['cases'][0]
   report['restored_real_history']={'evidence':seed_path.name,'input':first['input'],'result':first['result']}
   call=NativeToolCall('restored-clarification','clarification_request',json.dumps(first['calls'][0]['arguments'],ensure_ascii=False))
   history.extend([Message('user',first['input']),Message('assistant','',tool_calls=(call,)),
       Message('tool',json.dumps(first['result'][0],ensure_ascii=False),tool_call_id=call.id)])
   await native('create',f'Vậy lập kế hoạch tên {title} với mục tiêu học tiếng Anh, từ ngày 08/02/2027 đến ngày 14/02/2027.','plan_create_proposal')
   assert engine.current and engine.current.allocation.feasible and len(engine.current.allocation.slots)==3
   fields=engine.current.dialogue.analysis.operations[0].entities
   assert fields.title==title and fields.end.date=='2027-02-14' and fields.deadline is None
   assert fields.session_count==3 and fields.duration_minutes==30
   assert not (await read(title))['plans']
   ac=audio();reply=await flow.handle('Xác nhận',ac,tool_context=context,adapter=backend)
   report['create_execution']={'reply':reply,'business':getattr(ac,'business_result',None)}
   report['plan_id']=engine._saved;save()
   assert ac.business_result and ac.business_result['status']=='SUCCESS',reply
   created=await full();report['create_readback']=created;save()
   assert (created['start_date'],created['end_date'],created['total_sessions'])==('2027-02-08','2027-02-14',3),created
   renamed=title+'Moi'
   await exercise('rename',f'Đổi tên kế hoạch {title} thành {renamed}.','plan_update_proposal',lambda a,b:a['title']==renamed and a['id']==b['id'])
   await exercise('start_day',f'Đổi ngày bắt đầu kế hoạch {title} sang ngày 09/02/2027.','plan_update_proposal',lambda a,b:a['start_date']=='2027-02-09' and a['end_date']=='2027-02-14')
   def verify_time(a,b):
    selected=next(s for s in a['sessions'] if s['session_number']==2)
    left=datetime.fromisoformat(selected['starts_at'].replace('Z','+00:00')).astimezone(ZoneInfo('Asia/Ho_Chi_Minh'))
    right=datetime.fromisoformat(selected['ends_at'].replace('Z','+00:00')).astimezone(ZoneInfo('Asia/Ho_Chi_Minh'))
    return left.strftime('%Y-%m-%d %H:%M')=='2027-02-12 16:00' and right.strftime('%H:%M')=='16:30'
   await exercise('session_time',f'Dời buổi thứ 2 của kế hoạch {title} vào ngày 12/02/2027 từ 16:00 đến 16:30.','plan_update_proposal',verify_time)
   await exercise('increase',f'Tăng kế hoạch {title} lên tổng cộng 4 buổi.','plan_update_proposal',lambda a,b:a['total_sessions']==4)
   await exercise('decrease',f'Giảm kế hoạch {title} còn tổng cộng 3 buổi.','plan_update_proposal',lambda a,b:a['total_sessions']==3)
   await exercise('cancel_session',f'Hủy buổi thứ 2 của kế hoạch {title}.','plan_delete_proposal',lambda a,b:next(s for s in a['sessions'] if s['session_number']==2)['status']=='cancelled')
   await exercise('cancel_remaining',f'Hủy phần còn lại của kế hoạch {title}, giữ các buổi đã hoàn thành.','plan_delete_proposal',lambda a,b:a['status']=='cancelled')
   report['db_after']=db(engine._saved)
   for field in ('schema_hash','protected_event_hash','protected_plan10_hash'):assert report['db_after'][field]==report['db_before'][field]
   report['status']='PASS_NATIVE_BACKEND_MYSQL_CRUD_FINAL'
  except Exception as error:report.update(status='FAIL',error=type(error).__name__+': '+str(error));print(report['error'],flush=True)
  report['http_trace']=backend.http_trace;save();await provider.aclose()
if __name__=='__main__':asyncio.run(main())
'''
(directory/'runtime-final.py').write_text(source,encoding='utf-8')
