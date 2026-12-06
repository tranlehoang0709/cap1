from pathlib import Path
root=Path(__file__).resolve().parents[2]
source=(root/'.codex/prompt31l10d-evidence/runtime-integration.py').read_text(encoding='utf-8')
source=source[:source.index('  if smoke:')]
source=source.replace("  if output.exists():", "  output=OUT/'native-crud-resume.json'\n  if output.exists():")
source+='''  import subprocess
  title='FixturePlanningc485ee'
  report.update(title=title,plan_id='15',create_evidence='native-crud.json: actual Gemma CREATE + confirmation + committed receipt/readback')
  async def confirm(kind):
   pending=calendar._task_drafts[calendar._key(context)]['pending_id']
   ac=audio();reply=await calendar.continue_task_creation('Xác nhận',context,backend,ac,other_pending=False,planning_engine=engine)
   receipt=await backend.execution_receipt('plan.update',{'pending_id':pending},context,audio())
   row={'case':kind,'reply':reply,'business':getattr(ac,'business_result',None),'receipt':receipt}
   report['cases'].append(row);save()
   assert row['business'] and row['business']['status']=='SUCCESS',row
   assert receipt['status']=='SUCCESS',receipt
  try:
   before=await read(title);assert before['plans'][0]['id']=='15'
   await native('query',f'Cho tôi xem các buổi của kế hoạch {title}.','planning_query')
   await native('deadline',f'Đổi ngày kết thúc kế hoạch {title} sang ngày 20/01/2027.','plan_update_proposal')
   assert (await read(title))==before,'proposal mutated'
   await confirm('deadline_execution')
   after=await read(title);assert after['plans'][0]['end_date']=='2027-01-20'
   assert after['plans'][0]['sessions']==before['plans'][0]['sessions'],'deadline moved sessions'
   report['deadline_readback']=after;save()
   await native('cancel',f'Hủy phần còn lại của kế hoạch {title}, giữ nguyên các buổi đã hoàn thành.','plan_delete_proposal')
   await confirm('cancel_execution')
   report['cancel_readback']=await read(title)
   assert report['cancel_readback']['plans'][0]['status']=='cancelled'
   helper=ROOT/'.codex/prompt31l10d-evidence/planning-db-evidence.cjs'
   report['mysql_readback']=json.loads(subprocess.check_output(['node',str(helper),'15'],cwd=ROOT,
       env={**os.environ,'TS_NODE_PROJECT':str(ROOT.parent/'BE/tsconfig.json')},text=True,encoding='utf-8'))
   report['status']='PASS_NATIVE_BACKEND_MYSQL_CORE_CRUD_WITH_CREATE_EVIDENCE'
  except Exception as error:report.update(status='FAIL',error=type(error).__name__+': '+str(error));print(report['error'],flush=True)
  report['http_trace']=backend.http_trace;save();await provider.aclose()
if __name__=='__main__':asyncio.run(main())
'''
(Path(__file__).parent/'runtime-resume.py').write_text(source,encoding='utf-8')
