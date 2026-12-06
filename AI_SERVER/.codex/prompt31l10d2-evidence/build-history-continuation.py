from pathlib import Path
directory=Path(__file__).parent
source=(directory/'runtime-multiturn.py').read_text(encoding='utf-8')
# Keep the prior actual model clarification as conversation history; do not
# inject a CREATE operation or rerun the already recorded first inference.
start=source.index("   await native('create_missing',")
end=source.index('   assert engine.current.allocation.feasible',start)
source=source[:start]+'''   from app.models.llm import Message
   candidates=[]
   for path in sorted(OUT.glob('native-multiturn-*.json')):
    item=json.loads(path.read_text(encoding='utf-8'))
    if item.get('cases') and item['cases'][0].get('calls',[{}])[0].get('name')=='clarification_request':candidates.append((path,item))
   seed_path,seed=candidates[-1]
   first=seed['cases'][0]
   assert first['calls'][0]['name']=='clarification_request'
   title=seed['title'];report['title']=title
   report['restored_real_history']={'evidence':seed_path.name,'input':first['input'],'result':first['result']}
   call=NativeToolCall('restored-clarification','clarification_request',json.dumps(first['calls'][0]['arguments'],ensure_ascii=False))
   history.extend([Message('user',first['input']),Message('assistant','',tool_calls=(call,)),
       Message('tool',json.dumps(first['result'][0],ensure_ascii=False),tool_call_id=call.id)])
   await native('supplement_dates','Mục tiêu học tiếng Anh, từ ngày 20/01/2027 đến ngày 26/01/2027.','pending_response|plan_create_proposal')
'''+source[end:]
(directory/'runtime-history-continuation.py').write_text(source,encoding='utf-8')
