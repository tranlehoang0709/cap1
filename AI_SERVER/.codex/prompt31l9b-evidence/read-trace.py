"""Read-only replay for a stack trace; never counted as native E2E PASS."""
import os,json,asyncio,traceback
from pathlib import Path
exec(Path('.codex/prompt31l3-evidence/integration.py').read_text(encoding='utf-8-sig').split('\nasync def main():')[0])
from app.models.llm import LLMRequest,NativeToolCall
from app.core.llm_config import LLMSettings
from app.services.live_local import handle_native_tool_calls
OUT=Path('.codex/prompt31l9b-evidence')
async def main():
 rows=[json.loads(s) for s in (OUT/'acceptance-final.jsonl').read_text(encoding='utf-8').splitlines()]
 row=next(r for r in rows if r['case']=='progress_new');call=NativeToolCall(**row['calls'][0])
 assert call.name=='task_progress_query'
 async with httpx.AsyncClient(base_url=BASE,trust_env=False,timeout=15) as http:
  voice=await login(http,'owner','9','4');result=dict(case=row['case'],native_e2e=False)
  try:
   result['response']=await handle_native_tool_calls(LLMRequest(voice.key,'trace',row['input'],'System',(),LLMSettings()),
      (call,),AudioContext(deadline=None),session=voice,schedule=voice.adapter,
      calendar_workflow=voice.flow,voice_session_id=voice.key.session_id,allowed_tools={'task.query'})
  except Exception as error:result.update(error=type(error).__name__,traceback=traceback.format_exc())
  (OUT/'read-trace.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
  print(json.dumps(result,ensure_ascii=False))
if __name__=='__main__':asyncio.run(main())
