"""Independent readback only, using existing test fixture credentials."""
import json,asyncio
from pathlib import Path
exec(Path('.codex/prompt31l3-evidence/integration.py').read_text(encoding='utf-8-sig').split('\nasync def main():')[0])
from app.personal_assistant.tool_boundary import TrustedToolContext
OUT=Path('.codex/prompt31l9b2-evidence')
async def main():
 async with httpx.AsyncClient(base_url=BASE,trust_env=False,timeout=15) as http:
  voice=await login(http,'owner','9','4')
  saved=json.loads((OUT/'fixtures.json').read_text(encoding='utf-8'))
  headers={'Authorization':'Bearer '+voice.token}
  result={}
  for kind,path in [('event','/user/calendar/events/'),('task','/user/tasks/')]:
   r=await http.get(path+saved[kind]['id'],headers=headers);r.raise_for_status()
   result[kind]=r.json()
   for field in (('id','title','starts_at','ends_at') if kind=='event' else ('id','title','status','due_at','effective_progress_percent')):
    assert result[kind].get(field)==saved[kind].get(field),(kind,field)
  ctx=TrustedToolContext(voice.key.user_id,voice.key.session_id,'readback',device_id=voice.key.device_id,
       dialogue_ready=True,delegation_token=voice.delegation_token)
  reminders=await voice.adapter.reminder_exchange('query',{'event_id':saved['event']['id']},ctx,AudioContext(deadline=None))
  assert reminders is not None and isinstance(reminders.get('items'),list)
  assert not [x for x in reminders['items'] if str(x.get('event_id'))==saved['event']['id']]
  result.update(reminder_readback=reminders,fixtures_unchanged=True,reminder_absence_verified=True)
  (OUT/'fixture-readback-final.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
  print(json.dumps(result,ensure_ascii=False))
asyncio.run(main())

