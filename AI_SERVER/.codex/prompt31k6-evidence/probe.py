
import asyncio,json,re,sys,time
from pathlib import Path
from uuid import uuid4
from urllib.parse import urlsplit
from dotenv import load_dotenv
load_dotenv('.env.local',override=False)
import httpx
from app.clients.local.llama import LlamaServerAdapter
from app.core.runtime_config import LocalLLMSettings
from app.core.robot_config import RobotSettings
from app.models.llm import ConversationKey, ProviderDelta, ProviderDone
from app.personal_assistant.understanding import IntentUnderstanding
from app.personal_assistant.dialogue import DialogueManager
from app.services.audio_context import AudioContext, VoiceDeadlines

ROOT=Path('.codex/prompt31k6-evidence')
BASELINE=Path('.codex/prompt31k4-evidence/comparison.jsonl')
PAIRS={1:('calendar','query'),3:('calendar','query'),4:('calendar','query'),7:('calendar','create'),
       8:('calendar','update'),9:('calendar','update'),11:('calendar','delete'),14:('reminder','update'),
       18:('task','complete'),19:('task','reopen'),26:('unknown','clarify'),27:('calendar','supplement')}
SCHEMA={'type':'object','properties':{
 'domain':{'type':'string','enum':['calendar','reminder','task','planning','memory','unknown']},
 'operation':{'type':'string','enum':['query','create','update','delete','cancel','complete','reopen','supplement','clarify']},
 'target':{'type':'string'},'change':{'type':'string'}},
 'required':['domain','operation'],'additionalProperties':False}
CLASSIFY='Phân loại câu tiếng Việt. Chỉ trả JSON với domain và operation. Domain: calendar, reminder, task, planning, memory, unknown. Operation: query, create, update, delete, cancel, complete, reopen, supplement, clarify. Chưa rõ thì chọn clarify. Không thực thi.'
EXTRACT=CLASSIFY.replace('domain và operation.', 'domain, operation và nếu có target (đối tượng) và change (thay đổi hoặc mốc thời gian).')
class Recorded(LlamaServerAdapter):
    async def _lines(self,response,context):
        self.meta['headers_ms']=(time.monotonic()-self.started)*1000
        async for line in LlamaServerAdapter._lines(response,context):
            if line.startswith('data:'):
                try:
                    packet=json.loads(line[5:].strip())
                    if packet.get('timings'):self.meta['timings']=packet['timings']
                    if packet.get('usage'):self.meta['usage']=packet['usage']
                    choices=packet.get('choices') or [{}]
                    if (choices[0].get('delta') or {}).get('content') and 'first_token_ms' not in self.meta:
                        self.meta['first_token_ms']=(time.monotonic()-self.started)*1000
                except ValueError:pass
            yield line
    async def stream(self,*args,**kwargs):
        self.started=time.monotonic()
        self.meta={}
        async for event in super().stream(*args,**kwargs):
            if isinstance(event,ProviderDelta): self.meta['raw']=self.meta.get('raw','')+event.text
            if isinstance(event,ProviderDone): self.meta.update(complete=event.complete,finish=event.reason)
            yield event
class AnalysisProbe(IntentUnderstanding):
    async def structured(self,request,context,schema):
        self.request={'prompt':request.system_prompt,'schema':schema,'history':[{'role':m.role,'content':m.text} for m in request.history],
                      'maximum_output_tokens':request.config.max_output_tokens}
        answer=await super().structured(request,context,schema)
        return answer
async def diagnostic(client,adapter,model,row,level):
    messages=[]
    if level!='A':messages.append({'role':'system','content':CLASSIFY if level=='B' else EXTRACT})
    if row.get('snapshot'):
        messages.append({'role':'user','content':json.dumps(row['snapshot'],ensure_ascii=False,sort_keys=True)})
    messages.append({'role':'user','content':row['input']})
    payload={'model':model,'messages':messages,'stream':True,'stream_options':{'include_usage':True},
             'chat_template_kwargs':{'enable_thinking':False},'temperature':adapter.settings.structured_temperature,
             'top_p':adapter.settings.top_p,'top_k':adapter.settings.top_k,'max_tokens':96}
    if level=='D':payload['response_format']={'type':'json_schema','json_schema':{'name':'audit','schema':SCHEMA}}
    start=time.monotonic()
    info={'request':payload,'raw':''}
    try:
        async with asyncio.timeout(25):
            async with client.stream('POST',adapter.settings.base_url+'/chat/completions',headers=adapter._headers(),json=payload) as response:
                info['headers_ms']=(time.monotonic()-start)*1000
                info['http']=response.status_code
                response.raise_for_status()
                async for line in response.aiter_lines():
                    if not line.startswith('data:'):continue
                    value=line[5:].strip()
                    if value=='[DONE]':break
                    chunk=json.loads(value)
                    if chunk.get('timings'):info['timings']=chunk['timings']
                    if chunk.get('usage'):info['usage']=chunk['usage']
                    for choice in chunk.get('choices',[]):
                        delta=choice.get('delta') or {}
                        if delta.get('reasoning_content'):info['reasoning_chars']=info.get('reasoning_chars',0)+len(delta['reasoning_content'])
                        if delta.get('content'):
                            info.setdefault('first_token_ms',(time.monotonic()-start)*1000)
                            info['raw']+=delta['content']
                        if choice.get('finish_reason'):info['finish']=choice['finish_reason']
    except Exception as e:info['error']=type(e).__name__
    info['elapsed_ms']=(time.monotonic()-start)*1000
    if level!='A':
        try:
            raw=info['raw'].strip()
            if raw.startswith(chr(96)*3):
                raw=raw[raw.index('{'):raw.rindex('}')+1]
            result=json.loads(raw)
            if not isinstance(result,dict):raise ValueError
            assert result['domain'] in SCHEMA['properties']['domain']['enum']
            assert result['operation'] in SCHEMA['properties']['operation']['enum']
            if level=='D' and set(result)-set(SCHEMA['properties']):raise ValueError
            info['parsed']=result
        except (ValueError,KeyError,AssertionError,TypeError):info['validation']='invalid_or_incomplete'
    return info
async def main():
    rows=list(map(json.loads,BASELINE.read_text(encoding='utf8').splitlines()))
    settings=RobotSettings()
    limits=VoiceDeadlines(settings.business_response_seconds,settings.business_inference_cutoff_seconds,
                         settings.business_simple_seconds,settings.business_ambiguous_seconds,settings.business_complex_seconds)
    adapter=Recorded(LocalLLMSettings())
    url=urlsplit(adapter.settings.base_url)
    assert url.hostname in ('127.0.0.1','localhost','::1') and url.port==8001
    analyzer=AnalysisProbe(adapter);dialogue=DialogueManager(analyzer,None)
    model=await adapter.discover_model()
    levels=sys.argv[1] if len(sys.argv)>1 else 'ABCDE'
    dest=ROOT/('matrix-'+levels+'.jsonl')
    existing={(r['index'],r['level']) for r in map(json.loads,dest.read_text(encoding='utf8').splitlines())} if dest.exists() else set()
    async with httpx.AsyncClient(trust_env=False,timeout=30) as client:
        try:
            for row in rows:
                i=row['index']
                if len(sys.argv)>2 and i not in {int(x) for x in sys.argv[2].split(',')}:continue
                if i not in PAIRS and levels!='E':continue
                for level in levels:
                    if (i,level) in existing:continue
                    if level!='E':info=await diagnostic(client,adapter,model,row,level)
                    else:
                        now=time.monotonic();ctx=AudioContext(deadline=None);ctx.begin_response(now,limits)
                        key=ConversationKey('31k6-fixture',uuid4().hex,'fixture')
                        adapter.meta={};analyzer.request={}
                        info={}
                        try:
                            if row.get('snapshot'):
                                result=await dialogue.resolve_recovery(row['input'],row['snapshot'],key,ctx)
                            else:
                                result=await analyzer.analyze(row['input'],key=key,context=ctx,features=row['feature_hints'] or None,
                                                              timezone='Asia/Ho_Chi_Minh')
                            if result:info['validated']=result.model_dump(mode='json',exclude_defaults=True,exclude_none=True)
                        except Exception as e:info['error']=type(e).__name__+': '+str(e)
                        info.update(adapter.meta,elapsed_ms=(time.monotonic()-now)*1000,request=analyzer.request,timeout=ctx.inference_timeout)
                    info.update(index=i, level=level,input=row['input'],expected=PAIRS.get(i,row['expected']))
                    with dest.open('a',encoding='utf8') as f:f.write(json.dumps(info,ensure_ascii=False,default=str)+chr(10))
                    print(i,level,info.get('error',info.get('finish')),round(info.get('elapsed_ms',0)),flush=True)
            if levels!='E':
                row=next(r for r in rows if r['index']==1)
                with (ROOT/'cold-warm.jsonl').open('w',encoding='utf8') as f:
                    for tag,q in [('first_new_prefix','Sequence 31K6 diagnostic '+uuid4().hex),('repeat_same_prefix',None)]:
                        if q:probe={**row,'snapshot':{'diagnostic_nonce':q}}
                        result=await diagnostic(client,adapter,model,probe,'D')
                        result['condition']=tag
                        f.write(json.dumps(result,ensure_ascii=False)+chr(10))
        finally:await adapter.aclose()
if __name__ == '__main__':
    asyncio.run(main())
