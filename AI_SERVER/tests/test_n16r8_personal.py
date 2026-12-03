import pytest
import asyncio
import functools

def run_async(fn):
    @functools.wraps(fn)
    def wrapped(*args, **kwargs):
        return asyncio.run(fn(*args, **kwargs))
    return wrapped
from app.services.n16r8_personal import PersonalDialogue
from app.services.n16r8_personal import PersonalLLM, PersonalBackend, data_context
from app.models.llm import ConversationKey, LLMRequest, Message, ProviderDelta, ProviderDone
from app.core.llm_config import LLMSettings


class Backend:
    def __init__(self):
        self.calls = []
        self.owner = '1'
        self.available = True

    async def call(self, operation, **data):
        if not self.available:
            raise ConnectionError()
        self.calls.append((operation, data))
        if operation == 'context':
            return {'ownerUserId': self.owner, 'deviceId': '2', 'profile': {}, 'history': [], 'saveHistory': True}
        return {'saved': True, 'items': []}


@run_async
async def test_consent_is_bound_and_saved_only_after_confirmation():
    b = Backend()
    d = PersonalDialogue(b, clock=lambda: 10)
    result = await d.prepare('hãy nhớ tôi thích cà phê', 't1')
    assert 'xác nhận' in result.reply.lower()
    assert not any(op == 'remember' for op, _ in b.calls)
    result = await d.prepare('đúng', 't2')
    assert 'đã lưu' in result.reply.lower()
    assert len([op for op, _ in b.calls if op == 'remember']) == 1


@run_async
async def test_owner_change_cancels_pending_and_clears_context():
    b = Backend(); d = PersonalDialogue(b)
    await d.prepare('hãy nhớ thích trà', 't1')
    b.owner = '9'
    result = await d.prepare('đúng', 't2')
    assert result.reset
    assert not any(op == 'remember' for op, _ in b.calls)


@run_async
async def test_outage_never_reuses_personal_context():
    b = Backend(); d = PersonalDialogue(b)
    await d.prepare('xin chào', 't1')
    b.available = False
    result = await d.prepare('hãy nhớ bí mật', 't2')
    assert result.reset and not result.context
    assert 'chưa' in result.reply.lower()


@run_async
async def test_timeout_and_no_do_not_store():
    now = [0]; b = Backend(); d = PersonalDialogue(b, clock=lambda: now[0])
    await d.prepare('hãy nhớ thích trà', 'a')
    now[0] = 61
    await d.prepare('đúng', 'b')
    await d.prepare('hãy nhớ thích trà', 'c')
    await d.prepare('không', 'd')
    assert not any(op == 'remember' for op, _ in b.calls)


def test_large_context_is_explicit_not_silent_truncation():
    result=data_context({'memory':[{'text':'x'*5000}]},None)
    assert 'CONTEXT_LIMIT' in result
    assert 'x'*5000 not in result

def test_backend_credentials_cannot_be_sent_to_a_remote_host():
    with pytest.raises(ValueError):
        PersonalBackend('https://remote.example','test','uid','proof')


@run_async
async def test_delegate_never_receives_stale_orchestrator_history_during_outage():
    class Delegate:
        requests=[]
        async def stream(self, request, context):
            self.requests.append(request)
            yield ProviderDelta('Xin chào.')
            yield ProviderDone(True,'completed')
    backend=Backend();backend.available=False
    delegate=Delegate();wrapped=PersonalLLM(delegate,PersonalDialogue(backend))
    request=LLMRequest(ConversationKey('owner','s','d'),'t','xin chào','Trả lời tiếng Việt',
        (Message('user','PRIVATE OLD OWNER DATA'),),LLMSettings())
    events=[event async for event in wrapped.stream(request,None)]
    assert delegate.requests[0].history == ()
    assert 'PRIVATE OLD OWNER DATA' not in delegate.requests[0].system_prompt
    assert isinstance(events[-1],ProviderDone)


@run_async
async def test_disconnect_cancels_voice_confirmation():
    b=Backend();d=PersonalDialogue(b)
    await d.prepare('hãy nhớ thích trà','t1')
    d.disconnect()
    await d.prepare('đúng','t2')
    assert not any(op=='remember' for op,_ in b.calls)


@run_async
async def test_long_memory_is_not_silently_saved_as_a_shorter_fact():
    b=Backend();d=PersonalDialogue(b)
    result=await d.prepare('hãy nhớ '+ 'a'*181,'t1')
    assert 'quá dài' in result.reply
    await d.prepare('đúng','t2')
    assert not any(op=='remember' for op,_ in b.calls)
