import asyncio, json, sys
from pathlib import Path
sys.path.insert(0, str(Path.cwd()))
from tests.test_multi_intent_dispatch import Fixture, task
from tests.test_recurring_update import fixture
from app.personal_assistant.tool_boundary import BackendToolReply

async def main():
    source=Path('../.codex/prompt31-acceptance/turn-restart-20261204-094234.jsonl')
    turns=[json.loads(line) for line in source.read_text(encoding='utf-8-sig').splitlines()]
    turns=[row for row in turns if row['stage']=='CP02.stt_final'][:18]
    assert len(turns)==18
    voice=Fixture([task(1,'Fixture')])
    async def unavailable(*a,**kw):
        voice.analyzer_calls+=1
        raise TimeoutError('Replay does not run inference')
    voice.analyze=unavailable
    _, _, _, backend=fixture()
    backend.rows[0].update(title='học tiếng Nhật', starts_at='2030-12-04T07:00:00+07:00',
        ends_at='2030-12-04T08:00:00+07:00', recurrence_rule=None)
    backend.rows.append({**backend.rows[0], 'id':'22', 'title':'học tiếng Anh',
        'starts_at':'2030-12-04T19:00:00+07:00', 'ends_at':'2030-12-04T20:00:00+07:00'})
    async def execute(tool,args,*a,**kw):
        if tool=='schedule.query':
            return BackendToolReply('SUCCESS', {'items':backend.rows})
        return await backend.execute(tool,args,*a,**kw)
    voice.adapter.execute=execute
    voice.adapter.prepare_confirmation=backend.prepare_confirmation
    voice.adapter.confirm_confirmation=backend.confirm_confirmation
    for row in turns:
        voice.analyzer_calls=0
        before=len(backend.calls)
        try:
            answer=await voice.say(row['text'])
            print(json.dumps(dict(turn=row['turn_ref'],text=row['text'],answer=answer,
                analyzer_calls=voice.analyzer_calls,backend=backend.calls[before:],
                pending=[d.get('operation') for d in voice.calendar._drafts.values()]),ensure_ascii=False,default=str))
        except Exception as e:
            print(json.dumps(dict(turn=row['turn_ref'],error=type(e).__name__,message=str(e)),ensure_ascii=False))
    print('REPLAY_COMPLETE',len(turns),'MOCK_BACKEND; non-Calendar semantics not accepted here')
asyncio.run(main())
