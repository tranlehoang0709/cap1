import asyncio
import importlib.util
import json
import os
import time
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest

pytestmark = pytest.mark.usefixtures('restore_process_environment')


@pytest.fixture
def wiring(monkeypatch,tmp_path):
    source=Path(__file__).parents[1]/'.codex/prompt31l9b2-evidence/start_isolated.py'
    with patch.dict(os.environ,{},clear=False):
        spec=importlib.util.spec_from_file_location('business_trace_test',source)
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        monkeypatch.setattr(module,'OUT',tmp_path)
        yield module


def test_new_process_gets_unique_capture_and_keeps_previous_file(wiring,tmp_path):
    root=tmp_path/'private'
    first=wiring.configure_capture(root)
    (first/'turn.jsonl').write_text('previous evidence',encoding='utf-8')
    second=wiring.configure_capture(root)
    assert first!=second
    assert (first/'turn.jsonl').read_text()=='previous evidence'
    assert not (second/'turn.jsonl').exists()  # Existing gate may create with x.
    assert Path(os.environ['PA01_DIAG_CAPTURE_FILE'])==second/'turn.jsonl'


def test_retention_removes_only_expired_owned_capture_dirs(wiring,tmp_path):
    root=tmp_path/'private';root.mkdir()
    old=root/'capture-old';old.mkdir();(old/'turn.jsonl').write_text('private')
    os.utime(old,(time.time()-90000,time.time()-90000))
    credentials=root/'credentials.json';credentials.write_text('keep')
    wiring.configure_capture(root)
    assert not old.exists() and credentials.read_text()=='keep'


def test_capture_redacts_nested_credentials_and_preserves_usage(wiring,monkeypatch):
    secret='sensitive-test-secret-0123456789'
    monkeypatch.setenv('LOCAL_LLM_API_KEY',secret)
    result=wiring.capture_safe({'body':{'credential':secret,'deviceCredential':'hidden','access_token':'hidden',
        'usage':{'prompt_tokens':123,'completion_tokens':45},'transcript':'Tôi ở Huế.'},'text':'value '+secret})
    assert secret not in json.dumps(result)
    assert result['body']['credential']=='[REDACTED]' and result['body']['deviceCredential']=='[REDACTED]'
    assert result['body']['usage']=={'prompt_tokens':123,'completion_tokens':45}
    assert result['body']['transcript']=='Tôi ở Huế.'


def test_existing_gate_records_original_transcript_only_for_bound_device(wiring,tmp_path,monkeypatch):
    import app.core.logging as diagnostic
    import hashlib
    wiring.configure_capture(tmp_path/'private')
    monkeypatch.setattr(diagnostic,'_pa01_capture_turns',set())
    monkeypatch.setattr(diagnostic,'_pa01_capture_deadline',time.monotonic()+900)
    monkeypatch.setenv('PA01_DIAG_CAPTURE_DEVICE_REF',hashlib.sha256(b'6').hexdigest()[:16])
    diagnostic.pa01_delete_diagnostic('CP02.stt_final',session_ref='a'*16,turn_ref='b'*16,capture_device_id='7',text='Other owner')
    target=Path(os.environ['PA01_DIAG_CAPTURE_FILE']);assert not target.exists()
    diagnostic.pa01_delete_diagnostic('CP02.stt_final',session_ref='a'*16,turn_ref='b'*16,capture_device_id='6',text='Tôi thường dậy lúc 7 giờ.')
    row=json.loads(target.read_text(encoding='utf-8'))
    assert row['text']=='Tôi thường dậy lúc 7 giờ.'
    assert (row['session_ref'],row['turn_ref'])==('a'*16,'b'*16)


def test_backend_capture_cannot_raise_duplicate_stage_error(wiring,monkeypatch):
    import app.core.logging as diagnostic
    records=[]
    monkeypatch.setattr(diagnostic,'pa01_delete_diagnostic',lambda stage,**fields:records.append((stage,fields)))
    async def run():
        async def send(request):return httpx.Response(200,json={'items':[]})
        async with httpx.AsyncClient(transport=httpx.MockTransport(send)) as client:
            s=diagnostic.pa01_diagnostic_session_ref.set('a'*16);t=diagnostic.voice_turn_ref.set('b'*16)
            try:
                response=await wiring.guarded_send(client,client.build_request('GET','http://127.0.0.1:43000/internal/tool-execution/reminders'))
                assert response.status_code==200
            finally:diagnostic.voice_turn_ref.reset(t);diagnostic.pa01_diagnostic_session_ref.reset(s)
    asyncio.run(run())
    assert records[-1][0]=='native.backend_read'
    assert records[-1][1]['result']=={'items':[]}


def test_diagnostic_failure_does_not_escape_into_workflow(wiring,monkeypatch):
    import app.core.logging as diagnostic
    def fail(*args,**kwargs):raise OSError('disk full')
    monkeypatch.setattr(diagnostic,'pa01_delete_diagnostic',fail)
    wiring.capture('native.validation',status='accepted')


def test_provider_instrumentation_preserves_keyword_options_and_closes(wiring,monkeypatch,tmp_path):
    from app.clients.local.llama import LlamaServerAdapter
    from app.models.llm import ProviderDone
    import app.services.live_local as live
    import app.personal_assistant.tool_registry as registry
    import app.api.lan_robot as lan
    import app.core.logging as diagnostic
    seen=[];closed=[]
    async def original(self,request,context,*,enable_thinking=False,response_schema=None):
        seen.append((enable_thinking,response_schema))
        try:yield ProviderDone(True,'completed')
        finally:closed.append(True)
    monkeypatch.setattr(LlamaServerAdapter,'stream',original)
    # Real capture arming (it writes the pointer create_app relies on), kept inside tmp_path.
    arm=wiring.configure_capture
    monkeypatch.setattr(wiring,'configure_capture',lambda:arm(tmp_path/'private'))
    # Register restoration for process-local wiring changed by create_app.
    for obj,name in [(httpx.AsyncClient,'send'),(live,'BackendScheduleAdapter'),
            (registry,'native_tool_definitions'),(registry,'native_tool_analysis'),
            (live,'handle_native_tool_calls'),(lan,'create_local_robot'),(diagnostic,'_PA01_CAPTURE_STAGES')]:
        monkeypatch.setattr(obj,name,getattr(obj,name))
    app=wiring.create_app()
    async def run():
        stream=app.state.local_llm.stream(None,None,enable_thinking=False,response_schema={'type':'object'})
        assert isinstance(await anext(stream),ProviderDone)
        await stream.aclose()
        assert closed and seen==[(False,{'type':'object'})]
        await app.state.local_llm.aclose();await app.state.backend_client.aclose()
    asyncio.run(run())
