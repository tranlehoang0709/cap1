from pathlib import Path
directory=Path(__file__).parent
source=(directory/'runtime-final.py').read_text(encoding='utf-8')
# Preserve exactly the current real-native request/dispatcher implementation.
prefix=source[:source.index('  import subprocess\n')]
body=source[source.index('  import subprocess\n'):]
body=body[:body.index('  try:\n   candidates=')]+'''  title='FixturePlanningb74f2fMoi';engine._saved='17'
  report.update(title=title,plan_id='17',earlier_native_evidence='native-final.json')
  try:
   await exercise('decrease',f'Thay đổi tổng số buổi của kế hoạch {title} thành 3 buổi.','plan_update_proposal',lambda a,b:a['total_sessions']==3)
   await exercise('cancel_session',f'Hủy buổi thứ 2 của kế hoạch {title}.','plan_delete_proposal',lambda a,b:next(s for s in a['sessions'] if s['session_number']==2)['status']=='cancelled')
   await exercise('cancel_remaining',f'Hủy phần còn lại của kế hoạch {title}, giữ các buổi đã hoàn thành.','plan_delete_proposal',lambda a,b:a['status']=='cancelled')
   report['db_after']=db(engine._saved)
   for field in ('schema_hash','protected_event_hash','protected_plan10_hash'):assert report['db_after'][field]==report['db_before'][field]
   report['status']='PASS_NATIVE_BACKEND_MYSQL_CRUD_FINAL_RESUMED'
  except Exception as error:report.update(status='FAIL',error=type(error).__name__+': '+str(error));print(report['error'],flush=True)
  report['http_trace']=backend.http_trace;save();await provider.aclose()
if __name__=='__main__':asyncio.run(main())
'''
result=(prefix+body).replace("OUT/'native-final.json'", "OUT/'native-final-resume.json'")
(directory/'runtime-final-resume.py').write_text(result,encoding='utf-8')
