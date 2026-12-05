"""Focused test of diagnostic wiring only; not Xiaozhi acceptance."""
import asyncio,importlib.util,json
from pathlib import Path
import httpx
spec=importlib.util.spec_from_file_location('isolated_launcher',Path(__file__).with_name('start_isolated.py'))
launch=importlib.util.module_from_spec(spec);spec.loader.exec_module(launch)
async def main():
 calls=[]
 async def respond(request):calls.append(request);return httpx.Response(200,json={'items':[]})
 checks=[]
 async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
  for name,url,body in [
    ('production','http://127.0.0.1:3000/internal/tool-execution/events',{}),
    ('event mutation','http://127.0.0.1:43000/internal/tool-execution/event-confirm',{}),
    ('reminder mutation','http://127.0.0.1:43000/internal/tool-execution/reminders/change-confirm',{}),
    ('task mutation','http://127.0.0.1:43000/internal/tool-execution/task-confirm',{}),
    ('memory mutation','http://127.0.0.1:43000/internal/devices/personal-memory',{'write':{'name':'NotSaved'}}),
    ('memory delete','http://127.0.0.1:43000/internal/devices/personal-memory/delete',{}),
    ('memory upsert','http://127.0.0.1:43000/internal/ai/memories/upsert',{}),
    ('website mutation','http://127.0.0.1:43000/user/calendar/events',{}),
    ('write delegation','http://127.0.0.1:43000/auth/tool-delegations/device',{'scope':'event.create'}),
    ('wrong origin','http://other.invalid/internal/tool-execution/events',{})]:
   try:await launch.guarded_send(client,client.build_request('POST',url,json=body))
   except PermissionError:checks.append({'case':name,'passed':True})
   else:raise AssertionError(name)
  assert not calls
  r=await launch.guarded_send(client,client.build_request('GET','http://127.0.0.1:43000/internal/tool-execution/reminders'))
  assert r.status_code==200 and len(calls)==1
  checks.append({'case':'read allowed','passed':True})
  # Factory and catalog use the same existing app; no fake auth/config result.
  app=launch.create_app()
  import app.personal_assistant.tool_registry as registry
  tools=registry.native_tool_definitions({'schedule.query','memory.query','task.query',
      'task.unfinished_query','reminder.query','plan.query','report.generate','event.create','memory.update'},proposals=True)
  assert len(tools)==8 and all('proposal' not in x['function']['name'] for x in tools)
  checks.append({'case':'eight native read tools only','passed':True,'tools':[x['function']['name'] for x in tools]})
  await app.state.local_llm.aclose();await app.state.backend_client.aclose()
 Path(__file__).with_name('guard-results.json').write_text(json.dumps(checks,indent=2),encoding='utf-8')
 print(json.dumps(checks,indent=2))
asyncio.run(main())
