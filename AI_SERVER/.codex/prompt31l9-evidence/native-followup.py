import ast,asyncio,json,time,importlib.util
from pathlib import Path
from dotenv import load_dotenv
import httpx
from app.clients.local.llama import LlamaServerAdapter
from app.core.runtime_config import LocalLLMSettings
ROOT=Path('.codex/prompt31l9-evidence')
spec=importlib.util.spec_from_file_location('registry_probe',ROOT/'native-registry.py')
probe=importlib.util.module_from_spec(spec);spec.loader.exec_module(probe)
tree=ast.parse((ROOT/'native-registry.py').read_text(encoding='utf-8'))
prompt=next(ast.literal_eval(n.value) for n in ast.walk(tree) if isinstance(n,ast.Assign)
            and any(isinstance(t,ast.Name) and t.id=='prompt' for t in n.targets))
FOLLOWUPS={
 'memory':'Đồng ý chuẩn bị đề xuất: thói quen của tôi là dậy lúc 7 giờ.',
 'task':'Công việc tên là database. Hãy chuẩn bị đề xuất đánh dấu hoàn thành.',
 'multi':'Đồng ý đọc cả lịch ngày mai và công việc còn dang dở.',
 'context':'Đồng ý, hãy chuẩn bị đề xuất dời buổi học tiếng Anh ngày mai muộn hơn một tiếng.',
}
async def main():
 load_dotenv('.env.local',override=False);a=LlamaServerAdapter(LocalLLMSettings())
 rows={r['case']:r for r in [json.loads(l) for l in (ROOT/'native-registry.jsonl').read_text(encoding='utf-8').splitlines()]}
 try:
  model=await a.discover_model()
  async with httpx.AsyncClient(trust_env=False,timeout=35) as c:
   for case,text in FOLLOWUPS.items():
    previous=rows[case];messages=[{'role':'system','content':prompt}]
    if case=='context':messages += [{'role':'user','content':'Ngày mai tôi học lúc nào?'},
      {'role':'assistant','content':'Backend đã xác minh: buổi học tiếng Anh ngày mai 07:00–08:00; người dùng hiện đang nói về buổi này.'}]
    messages += [{'role':'user','content':previous['input']},previous['response']['choices'][0]['message'],
                 {'role':'user','content':text}]
    payload=dict(model=model,messages=messages,tools=probe.tools(),tool_choice='auto',stream=False,
      max_tokens=192,temperature=a.settings.chat_temperature,top_p=a.settings.top_p,top_k=a.settings.top_k,
      chat_template_kwargs={'enable_thinking':False})
    row=dict(case=case,input=text,previous_input=previous['input']);start=time.monotonic()
    try:
     async with asyncio.timeout(30):
      r=await c.post(a.settings.base_url+'/chat/completions',headers=a._headers(),json=payload)
      row.update(http=r.status_code,response=r.json())
      if r.is_success:
       calls=row['response']['choices'][0]['message'].get('tool_calls',[])
       row['converted']=[probe.convert(call['function']['name'],json.loads(call['function']['arguments']),text,model) for call in calls]
    except Exception as e:row['error']=type(e).__name__+':'+str(e)[:160]
    row['elapsed_ms']=round((time.monotonic()-start)*1000,1)
    with (ROOT/'native-followup.jsonl').open('a',encoding='utf-8') as f:f.write(json.dumps(row,ensure_ascii=False,default=str)+'\n')
    print(case,row['elapsed_ms'],row.get('error') or json.dumps(row.get('response',{}).get('choices'),ensure_ascii=False),flush=True)
 finally:await a.aclose()
asyncio.run(main())
