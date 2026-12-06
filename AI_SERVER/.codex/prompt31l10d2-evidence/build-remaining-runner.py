from pathlib import Path
root=Path(__file__).resolve().parents[2]
source=(root/'.codex/prompt31l10d-evidence/runtime-integration.py').read_text(encoding='utf-8')
source=source[:source.index('  if smoke:')]
source=source.replace("  if output.exists():", "  output=OUT/'native-remaining.json'\n  if output.exists():")
source+='''  import subprocess
  title='FixturePlanningfee4b5';report.update(title=title,plan_id='16',create_evidence='native-multiturn.json: actual history continuation + native CREATE + confirmation/readback')
  engine._saved='16'
  helper=OUT/'planning-db-evidence.cjs'
  def db():return json.loads(subprocess.check_output(['node',str(helper),'16'],cwd=ROOT,
       env={**os.environ,'TS_NODE_PROJECT':str(ROOT.parent/'BE/tsconfig.json')},text=True,encoding='utf-8'))
  report['db_before']=db();save()
  async def exercise(kind,text,expected,write=False):
   nonlocal title
   previous=next(p for p in (await read(None))['plans'] if p['id']=='16')
   try:
    row=await native(kind,text,expected)
    assert all(r['status']!='validation_error' for r in row['result']),row
    if write:
     pending=calendar._task_drafts[calendar._key(context)]
     assert str(pending['preview']['id'])=='16','wrong fixture target'
     assert next(p for p in (await read(None))['plans'] if p['id']=='16')==previous,'proposal mutated'
     answer='Đồng ý lưu dù trùng lịch' if pending.get('preview',{}).get('conflicting_sessions') else 'Xác nhận'
     pending_id=pending['pending_id'];ac=audio()
     reply=await calendar.continue_task_creation(answer,context,backend,ac,other_pending=False,planning_engine=engine)
     receipt=await backend.execution_receipt('plan.update',{'pending_id':pending_id},context,audio())
     after=next(p for p in (await read(None))['plans'] if p['id']=='16')
     executed={'case':kind+'_execution','confirmation':answer,'reply':reply,'business':getattr(ac,'business_result',None),'receipt':receipt,'readback':after}
     report['cases'].append(executed);save()
     assert executed['business'] and executed['business']['status']=='SUCCESS' and receipt['status']=='SUCCESS',executed
     title=after['title']
    row['acceptance']='PASS_NATIVE_EXECUTION' if write else 'PASS_NATIVE_READ'
   except Exception as error:
    report.setdefault('failures',[]).append({'case':kind,'error':type(error).__name__+': '+str(error)})
    current=calendar._task_drafts.get(calendar._key(context))
    if current and current.get('state') in ('EXECUTING','RECONCILING'):raise
    if current:
     reply=await calendar.continue_task_creation('Không đồng ý',context,backend,audio(),other_pending=False,planning_engine=engine)
     report['cases'].append({'case':kind+'_decline_after_failed_test','reply':reply})
   save()
  try:
   for attr,question in [('progress','tiến độ'),('deadline','hạn kết thúc'),('next_session','buổi tiếp theo')]:
    await exercise('query_'+attr,f'Cho tôi xem {question} của kế hoạch {title}.','planning_query')
   await exercise('rename',f'Đổi tên kế hoạch {title} thành {title}Moi.','plan_update_proposal',True)
   await exercise('start_day',f'Đổi ngày bắt đầu kế hoạch {title} sang ngày 21/01/2027.','plan_update_proposal',True)
   await exercise('session_time',f'Dời buổi thứ 2 của kế hoạch {title} vào ngày 24/01/2027 từ 16 giờ đến 16 giờ 30 chiều.','plan_update_proposal',True)
   await exercise('increase',f'Tăng kế hoạch {title} lên tổng cộng 4 buổi.','plan_update_proposal',True)
   await exercise('decrease',f'Giảm kế hoạch {title} còn tổng cộng 3 buổi.','plan_update_proposal',True)
   await exercise('reschedule',f'Xếp lại kế hoạch {title} vào buổi tối.','plan_update_proposal',True)
   await exercise('cancel_session',f'Hủy buổi thứ 2 của kế hoạch {title}.','plan_delete_proposal',True)
   await exercise('cancel_remaining',f'Hủy phần còn lại của kế hoạch {title}, giữ các buổi đã hoàn thành.','plan_delete_proposal',True)
   report['db_after']=db()
   assert report['db_after']['schema_hash']==report['db_before']['schema_hash']
   assert report['db_after']['protected_event_hash']==report['db_before']['protected_event_hash']
   assert report['db_after']['protected_plan10_hash']==report['db_before']['protected_plan10_hash']
   report['status']='PARTIAL_NATIVE_CRUD' if report.get('failures') else 'PASS_NATIVE_BACKEND_MYSQL_REMAINING_CRUD'
  except Exception as error:report.update(status='FAIL',error=type(error).__name__+': '+str(error));print(report['error'],flush=True)
  report['http_trace']=backend.http_trace;save();await provider.aclose()
if __name__=='__main__':asyncio.run(main())
'''
(Path(__file__).parent/'runtime-remaining.py').write_text(source,encoding='utf-8')
