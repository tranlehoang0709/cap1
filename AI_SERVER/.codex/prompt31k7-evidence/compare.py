
import importlib.util
import json
import os
import sys
import time
from pathlib import Path

ROOT=Path('.codex/prompt31k7-evidence')
sys.path.insert(0,str(Path('.codex/prompt31k6-evidence').resolve()))
from probe import Recorded, AnalysisProbe, LocalLLMSettings, RobotSettings, VoiceDeadlines
from app.personal_assistant.dialogue import DialogueManager
from app.services import live_local
from app.clients.backend import dto

source=Path('.codex/prompt31k7-before/AI_SERVER/app/personal_assistant/dialogue.py')
spec=importlib.util.spec_from_file_location('recovery_31k6_reference',source)
baseline=importlib.util.module_from_spec(spec)
sys.modules[spec.name]=baseline
spec.loader.exec_module(baseline)
exec(Path(os.environ['AIVA_31K_DIR']).joinpath('dispatcher.py').read_text(encoding='utf-8-sig').split('async def main():')[0])

class AuditVoice(Voice):
    async def personal_memory(self, context, *, write=None, habit_metadata=None):
        if write is not None:
            raise RuntimeError('Audit must not write memory')
        r=await self.http.post('/internal/devices/personal-memory',headers={'Authorization':'Bearer '+('c'*43)},
                              json={'deviceUid':'31i2-owner','credential':'owner'*10,'expectedOwner':'9'})
        r.raise_for_status()
        return dto.DevicePersonalMemoryResult.model_validate(r.json())

async def main():
    cases=list(map(json.loads,Path('.codex/prompt31k4-evidence/comparison.jsonl').read_text(encoding='utf8').splitlines()))
    ids={1,3,4,7,8,9,11,14,18,19,26,27}
    fixture_cases=[r for r in cases if r['index'] in ids]
    v=[(31,'Tôi muốn dùng 8 giờ sáng làm mốc đầu, 9 giờ sáng làm mốc cuối'),
       (32,'Phần tên cứ giữ, mốc mở đầu là 8 giờ sáng và mốc kết là 9 giờ sáng'),
       (33,'Từ 9 giờ sáng đến 10 giờ sáng nhé'),
       (34,'Tạm bỏ bản nháp này đi')]
    cfg=RobotSettings()
    limits=VoiceDeadlines(cfg.business_response_seconds,cfg.business_inference_cutoff_seconds,
                          cfg.business_simple_seconds,cfg.business_ambiguous_seconds,cfg.business_complex_seconds)
    adapter=Recorded(LocalLLMSettings())
    u=AnalysisProbe(adapter)
    profiles={'stable':baseline.DialogueManager,'compact':DialogueManager}
    async def ctx_reset():
        adapter.meta={};u.request={}
        c=AudioContext(deadline=None)
        t=time.monotonic()
        c.begin_response(t,limits)
        return c,t
    def write(file,row):
        with (ROOT/file).open('a',encoding='utf8') as out:
            out.write(json.dumps(row,ensure_ascii=False,default=str)+chr(10))
    try:
        async with httpx.AsyncClient(base_url=BASE,timeout=12,trust_env=False) as http:
            def voice():
                return AuditVoice(http,ConversationKey('9','31k7-'+uuid4().hex,'4'),None)
            for row in cases:
                i=row['index']; case=voice()
                if i in (27,28,29):await case.say('Tạo lịch gặp nhóm thiết kế ngày 20/12/2026')
                if i==30:await case.say('Ngày 20/12/2026 lịch Luyện phát âm e69656 bắt đầu lúc nào?')
                answer=await case.say(row['input'])
                write('direct.jsonl',dict(index=i,input=row['input'],expected=row['expected'],reply=answer))
            for row in fixture_cases:
                i=row['index']
                snap=row.get('snapshot') or dict(domain='dialogue',operation='route',state='IDLE',timezone='Asia/Ho_Chi_Minh')
                for name in list(profiles)[::(-1 if i%2 else 1)]:
                    ctx,start=await ctx_reset()
                    answer=None
                    error=None
                    try:
                        answer=await profiles[name](u,None).resolve_recovery(row['input'],snap,voice().key,ctx)
                    except Exception as exc:
                        error=f'{type(exc).__name__}: {exc}'
                    write('paired.jsonl',dict(index=i,input=row['input'],expected=row['expected'],profile=name,
                          result=answer.model_dump(mode='json',exclude_defaults=True,exclude_none=True) if answer else None,
                          validated=bool(answer),error=error,request=u.request,provider=adapter.meta,
                          timeout=ctx.inference_timeout,elapsed_ms=(time.monotonic()-start)*1000))
                    print('PAIRED',i,name,error or (answer.kind if answer else None),flush=True)
            for i,q in v+[(23,cases[22]['input']),(25,cases[24]['input']),(26,cases[25]['input'])]:
                for name in list(profiles)[::(-1 if i%2 else 1)]:
                    live_local.DialogueManager=profiles[name]
                    case=voice()
                    if i>=31:await case.say('Tạo lịch gặp nhóm thiết kế ngày 20/12/2026')
                    before=[dict(d) for d in case.flow._drafts.values()]
                    ctx,start=await ctx_reset()
                    answer=await live_local.handle_local_voice_transcript(case,q,ctx,case.adapter,case.flow,case.key.session_id,understanding=u)
                    after=[dict(d) for d in case.flow._drafts.values()]
                    write('dispatcher-paired.jsonl',dict(index=i,input=q,profile=name,reply=answer,
                          before=[{k:d.get(k) for k in ('state','starts_at','ends_at','title','date')} for d in before],
                          after=[{k:d.get(k) for k in ('state','starts_at','ends_at','title','date')} for d in after],
                          request=u.request,provider=adapter.meta,timeout=ctx.inference_timeout,
                          elapsed_ms=(time.monotonic()-start)*1000))
                    print('FLOW',i,name,answer,ctx.inference_timeout,flush=True)
    finally:
        live_local.DialogueManager=DialogueManager
        await adapter.aclose()

asyncio.run(main())
