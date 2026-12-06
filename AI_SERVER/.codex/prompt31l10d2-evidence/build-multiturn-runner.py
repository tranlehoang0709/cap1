from pathlib import Path
root=Path(__file__).resolve().parents[2]
source=(root/'.codex/prompt31l10d-evidence/runtime-integration.py').read_text(encoding='utf-8')
source=source[:source.index('  if smoke:')]
source=source.replace('  response=await original_send(client,request,**kwargs)', '''  sent=time.monotonic()
  response=await original_send(client,request,**kwargs)
  if request.url.port==8001 and request.url.path.endswith('/chat/completions'):
   tag='wire-'+uuid.uuid4().hex[:8]
   (OUT/(tag+'-request.json')).write_text(json.dumps(json.loads(request.content),ensure_ascii=False,indent=2),encoding='utf-8')
   metric={'request':tag+'-request.json','sse':tag+'-sse.txt','http_headers_ms':round((time.monotonic()-sent)*1000,2)}
   report.setdefault('raw_inference',[]).append(metric)
   original_lines=response.aiter_lines
   async def lines():
    async for line in original_lines():
     with (OUT/(tag+'-sse.txt')).open('a',encoding='utf-8') as stream:stream.write(line+'\\n')
     if line.startswith('data:') and line[5:].strip()!='[DONE]':
      item=json.loads(line[5:])
      delta=(item.get('choices') or [{}])[0].get('delta',{})
      if (delta.get('content') or delta.get('tool_calls') or delta.get('reasoning_content')) and 'first_generation_delta_ms' not in metric:
       metric['first_generation_delta_ms']=round((time.monotonic()-sent)*1000,2)
     yield line
   response.aiter_lines=lines''')
source=source.replace("  if output.exists():", "  output=OUT/'native-multiturn.json'\n  if output.exists():")
source=source.replace("  async def native(kind,text,expected,arguments=None):", "  history=[]\n  async def native(kind,text,expected,arguments=None):")
start=source.index('   request=LLMRequest(')
end=source.index('\n   start=time.monotonic()',start)
source=source[:start]+'''   from dataclasses import replace
   from app.services.live_local import handle_local_voice_transcript
   from app.personal_assistant.tool_registry import native_pending_context
   from app.models.llm import Message
   ac=audio()
   if engine.current and engine._saved is None:
    await handle_local_voice_transcript(session,text,ac,backend,calendar,b['websocket_session'],planning_flow=flow,native_mode=True,native_required=True,history=tuple(history))
   snapshot=getattr(ac,'native_pending_snapshot',None)
   request=LLMRequest(session.key,uuid.uuid4().hex,text,prompt,tuple(history),LLMSettings(model=config.model.modelCode,max_output_tokens=settings.voice_chat_max_output_tokens,max_output_chars=settings.voice_chat_max_output_chars,voice_chat_streaming=True),
       tools=native_tool_definitions(allowed,proposals=True,controls=True,pending=snapshot),tool_choice='required',
       pending_context=json.dumps(native_pending_context(snapshot),ensure_ascii=False) if snapshot else None)
'''+source[end:]
source=source.replace("provider.stream(request,audio())", "provider.stream(request,ac)")
source=source.replace("tuple(calls),audio(),session=", "tuple(calls),ac,session=")
source=source.replace("   if engine.current:\n", "   history.extend([Message('user',text),Message('assistant','',tool_calls=tuple(calls))])\n   for call,result in zip(calls,row['result']):history.append(Message('tool',json.dumps(result,ensure_ascii=False),tool_call_id=call.id))\n   history[:]=history[-9:]\n   if engine.current:\n")
source=source.replace("   assert len(calls)==1 and calls[0].name==expected,row", "   assert len(calls)==1 and calls[0].name in expected.split('|'),row\n   assert all(r['status']!='validation_error' for r in row['result']),row")
source+='''  import subprocess
  helper=ROOT/'.codex/prompt31l10d-evidence/planning-db-evidence.cjs'
  def db(plan_id=None):
   return json.loads(subprocess.check_output(['node',str(helper)]+([str(plan_id)] if plan_id else []),cwd=ROOT,
       env={**os.environ,'TS_NODE_PROJECT':str(ROOT.parent/'BE/tsconfig.json')},text=True,encoding='utf-8'))
  async def confirm(kind,create=False):
   ac=audio()
   if create:reply=await flow.handle('Xác nhận',ac,tool_context=context,adapter=backend)
   else:reply=await calendar.continue_task_creation('Xác nhận',context,backend,ac,other_pending=False,planning_engine=engine)
   row={'case':kind,'confirmation':'Xác nhận','reply':reply,'business':getattr(ac,'business_result',None)}
   report['cases'].append(row);save()
   assert row['business'] and row['business']['status']=='SUCCESS',row
   return row
  report['db_before']=db();save()
  try:
   await native('create_missing',f'Tôi muốn lập một kế hoạch mới tên {title}, tổng cộng 3 buổi, mỗi buổi 30 phút, chỉ buổi chiều.','plan_create_proposal')
   assert engine.current and engine.current.allocation.missing
   assert engine.current.dialogue.analysis.operations[0].entities.session_count==3
   await native('supplement_dates','Từ ngày 20/01/2027 đến ngày 26/01/2027.','pending_response|plan_create_proposal')
   assert engine.current.allocation.feasible and len(engine.current.allocation.slots)==3
   assert not (await read(title))['plans'],'proposal mutated'
   await confirm('create_execution',create=True)
   report['plan_id']=engine._saved;report['create_readback']=await read(title);save()
   assert report['create_readback']['plans'][0]['total_sessions']==3
   for attr,question in [('summary','chi tiết'),('progress','tiến độ'),('deadline','hạn kết thúc'),('next_session','buổi tiếp theo')]:
    await native('query_'+attr,f'Cho tôi xem {question} của kế hoạch {title}.','planning_query')
   renamed=title+'Moi'
   await native('rename',f'Đổi tên kế hoạch {title} thành {renamed}.','plan_update_proposal')
   await confirm('rename_execution');title=renamed
   await native('start_day',f'Đổi ngày bắt đầu kế hoạch {title} sang ngày 21/01/2027.','plan_update_proposal')
   await confirm('start_execution')
   await native('session_time',f'Dời buổi thứ 2 của kế hoạch {title} vào ngày 24/01/2027 từ 16 giờ đến 16 giờ 30 chiều.','plan_update_proposal')
   await confirm('time_execution')
   await native('increase',f'Tăng kế hoạch {title} lên tổng cộng 4 buổi.','plan_update_proposal')
   await confirm('increase_execution')
   await native('decrease',f'Giảm kế hoạch {title} còn tổng cộng 3 buổi.','plan_update_proposal')
   await confirm('decrease_execution')
   await native('reschedule',f'Sắp xếp lại lịch kế hoạch {title}, chỉ buổi tối.','plan_update_proposal')
   await confirm('reschedule_execution')
   await native('cancel_session',f'Hủy buổi thứ 2 của kế hoạch {title}.','plan_delete_proposal')
   await confirm('session_cancel_execution')
   await native('cancel_remaining',f'Hủy phần còn lại của kế hoạch {title}, giữ các buổi đã hoàn thành.','plan_delete_proposal')
   await confirm('remaining_cancel_execution')
   report['db_after']=db(engine._saved)
   assert report['db_after']['plan']['status']=='cancelled'
   assert report['db_after']['schema_hash']==report['db_before']['schema_hash']
   assert report['db_after']['protected_event_hash']==report['db_before']['protected_event_hash']
   report['status']='PASS_NATIVE_BACKEND_MYSQL_MULTITURN_CRUD'
  except Exception as error:report.update(status='FAIL',error=type(error).__name__+': '+str(error));print(report['error'],flush=True)
  report['http_trace']=backend.http_trace;save();await provider.aclose()
if __name__=='__main__':asyncio.run(main())
'''
(Path(__file__).parent/'runtime-multiturn.py').write_text(source,encoding='utf-8')
