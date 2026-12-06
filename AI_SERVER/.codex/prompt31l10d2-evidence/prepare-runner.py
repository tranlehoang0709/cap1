from pathlib import Path
root=Path(__file__).resolve().parents[2]
source=(root/'.codex/prompt31l10d-evidence/runtime-integration.py').read_text(encoding='utf-8')
source=source[:source.index('  if smoke:')]
source=source.replace("output=OUT/('grant-revoked", "output=OUT/('grant-revoked")
source=source.replace("  if output.exists():", "  output=OUT/'native-planning-31l10d2.json'\n  if output.exists():")
source=source.replace("report={'level'", "report={'level'")
source=source.replace("   request=LLMRequest(", "   request=LLMRequest(")
source=source.replace("   row['result']=await handle_native_tool_calls", "   row['result']=await handle_native_tool_calls")
source+='''  report['level']='Real Gemma Required + dispatcher + isolated Backend; fixture only, not Xiaozhi'
  try:
   await native('create',f'Lập kế hoạch tên {title}, mục tiêu học đàn 3 buổi, mỗi buổi 30 phút, chỉ buổi chiều, từ ngày 28/12/2026 đến ngày 30/12/2026.','plan_create_proposal')
   report['status']='PASS_NATIVE_PROPOSAL' if engine.current and engine.current.allocation.feasible else 'FAIL_NATIVE_PROPOSAL'
  except Exception as error:report.update(status='FAIL',error=type(error).__name__+': '+str(error))
  report['http_trace']=backend.http_trace;save();await provider.aclose()
if __name__=='__main__':asyncio.run(main())
'''
(Path(__file__).parent/'runtime-native.py').write_text(source,encoding='utf-8')

# Reuse the existing actual-native CRUD runner, not injected fixture mode.
crud=(root/'.codex/prompt31l10d-evidence/runtime-integration.py').read_text(encoding='utf-8')
crud=crud.replace("  if output.exists():", "  output=OUT/'native-crud.json'\n  if output.exists():")
crud=crud.replace("f'Lập kế hoạch tên {title}, mục tiêu học Python, tổng cộng 5 buổi, mỗi buổi 45 phút, chỉ buổi tối, từ ngày 20/12/2026 đến ngày 26/12/2026'",
    "f'Lập kế hoạch {title} 5 buổi, mỗi buổi 45 phút, chỉ buổi tối, từ ngày 10/01/2027 đến ngày 16/01/2027'")
crud=crud.replace("sang ngày 30/12/2026", "sang ngày 20/01/2027").replace("=='2026-12-30'", "=='2027-01-20'")
crud=crud.replace("  if full:\n", "  if full:\n", 1)
crud=crud.replace("   report['plan_id']=engine._saved", "   report['plan_id']=engine._saved;save()")
crud=crud.replace("   report['status']='PASS_NATIVE_BACKEND_INTEGRATION_CORE_CRUD'", """   import subprocess
   helper=ROOT/'.codex/prompt31l10d-evidence/planning-db-evidence.cjs'
   report['mysql_readback']=json.loads(subprocess.check_output(['node',str(helper),str(engine._saved)],cwd=ROOT,
       env={**os.environ,'TS_NODE_PROJECT':str(ROOT.parent/'BE/tsconfig.json')},text=True,encoding='utf-8'))
   assert report['mysql_readback']['tables']==37
   assert report['mysql_readback']['plan']['status']=='cancelled'
   report['status']='PASS_NATIVE_BACKEND_INTEGRATION_CORE_CRUD'""")
(Path(__file__).parent/'runtime-crud.py').write_text(crud,encoding='utf-8')
