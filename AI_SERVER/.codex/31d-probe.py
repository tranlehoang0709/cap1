import asyncio,json,time
from pathlib import Path
from dotenv import load_dotenv
load_dotenv('.env.local')
from app.clients.local.llama import LlamaServerAdapter,LocalLLMSettings
from app.personal_assistant.dialogue import DialogueManager
from app.personal_assistant.understanding import IntentUnderstanding
from app.models.llm import ConversationKey
from app.services.audio_context import AudioContext
async def main():
 a=LlamaServerAdapter(LocalLLMSettings()); sent=[]; events=[]
 async def hook(req):
  if req.method=='POST': sent.append(json.loads(req.content))
 a._http().event_hooks['request'].append(hook)
 lines=a._lines
 async def capture(response,ctx):
  async for line in lines(response,ctx):
   if line.startswith('data:') and line[5:].strip()!='[DONE]':events.append([round(time.monotonic()-start,4),json.loads(line[5:])])
   yield line
 a._lines=capture
 p=Path('../.codex/prompt31-acceptance/turn-20261204-010837.jsonl')
 text=next(x['text'] for x in map(json.loads,p.read_text(encoding='utf8').splitlines()) if x['stage']=='CP02.stt_final' and x['turn_ref'].startswith('f632'))
 d=DialogueManager(IntentUnderstanding(a),None)
 start=time.monotonic()
 try:
  r=await d.resolve_recovery(text,{'domain':'dialogue','operation':'route','state':'IDLE','timezone':'Asia/Ho_Chi_Minh'},ConversationKey('7','probe','9'),AudioContext(deadline=start+25))
  print('kind',r.kind)
 except Exception as e: print(type(e).__name__,str(e))
 print('seconds',round(time.monotonic()-start,3))
 print([(e.get('usage'),e.get('timings')) for _,e in events if e.get('usage') or e.get('timings')])
 for k in ('content','reasoning_content'):
  parts=[(t,c['delta'][k]) for t,e in events for c in e.get('choices',[]) if c.get('delta',{}).get(k)]
  print(k,parts[0][0] if parts else None,ascii(''.join(v for _,v in parts)))
 print('finish',[c['finish_reason'] for _,e in events for c in e.get('choices',[]) if c.get('finish_reason')])
 Path('.codex/31d-probe.json').write_text(json.dumps({'requests':sent,'events':events},ensure_ascii=False),encoding='utf8')
asyncio.run(main())
