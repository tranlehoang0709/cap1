import asyncio,json,time
import httpx,pytest
from pydantic import SecretStr
from app.clients.local.llama import LlamaServerAdapter
from app.core.runtime_config import LocalLLMSettings
from app.core.llm_config import LLMSettings
from app.models.llm import LLMRequest,ConversationKey,LLMError
from app.services.audio_context import AudioContext
from app.models.llm import Message


def test_exact_count_happens_before_discarding_valid_user_clarification_history():
    sent=[]
    def response(req):
        body=json.loads(req.content)
        if req.url.path=='/apply-template':return httpx.Response(200,json={'prompt':'fits'})
        if req.url.path=='/tokenize':return httpx.Response(200,json={'tokens':list(range(100))})
        sent.append(body)
        return httpx.Response(200,content=b'data: {"choices":[{"delta":{"content":"OK."},"finish_reason":"stop"}]}\n\ndata: [DONE]\n\n')
    async def run():
        p=LlamaServerAdapter(LocalLLMSettings(api_key=SecretStr('fixture'),max_context_tokens=512))
        p._model_id='fixture';p._client=httpx.AsyncClient(transport=httpx.MockTransport(response))
        tools=({'type':'function','function':{'name':'read','description':'x'*5000,'parameters':{'type':'object','properties':{}}}},)
        req=LLMRequest(ConversationKey('u','s','d'),'t','Ngày mai','system',
            (Message('user','Tạo lịch đọc sách'),Message('assistant','Bạn muốn ngày nào?')),
            LLMSettings(_env_file=None,model='fixture',max_output_tokens=64),tools=tools)
        try:
            _=[x async for x in p.stream(req,AudioContext(deadline=time.monotonic()+5))]
            assert any(m['role']=='user' and m['content']=='Tạo lịch đọc sách' for m in sent[0]['messages'])
        finally:await p.aclose()
    asyncio.run(run())


@pytest.mark.parametrize('actual,accepted',[(100,True),(448,True),(449,False),(600,False),('unavailable',False),('malformed',False),('empty',False)])
def test_exact_token_check_preserves_catalog_pending_and_fixed_budget(actual,accepted):
    sent=[]
    def response(req):
        body=json.loads(req.content) if req.content else {}
        if req.url.path=='/apply-template':
            assert body['messages'][-2]['content'].endswith('{"title":"verified draft"}')
            assert len(body['tools'])==1
            return httpx.Response(200,json={'prompt':'serialized exact template'})
        if req.url.path=='/tokenize':
            if actual=='unavailable':return httpx.Response(503)
            if actual=='empty':return httpx.Response(200,json={'tokens':[]})
            if actual=='malformed':return httpx.Response(200,json={'tokens':['invalid']})
            return httpx.Response(200,json={'tokens':list(range(actual))})
        sent.append(body)
        return httpx.Response(200,content=b'data: {"choices":[{"delta":{"content":"OK."},"finish_reason":"stop"}]}\n\ndata: [DONE]\n\n')
    async def run():
        p=LlamaServerAdapter(LocalLLMSettings(api_key=SecretStr('fixture'),max_context_tokens=512))
        p._model_id='fixture';p._client=httpx.AsyncClient(transport=httpx.MockTransport(response))
        tools=({'type':'function','function':{'name':'read','description':'x'*5000,'parameters':{'type':'object','properties':{}}}},)
        req=LLMRequest(ConversationKey('u','s','d'),'t','hello','system',(),
            LLMSettings(_env_file=None,model='fixture',max_output_tokens=64),tools=tools,pending_context='{"title":"verified draft"}')
        try:
            if accepted:
                events=[x async for x in p.stream(req,AudioContext(deadline=time.monotonic()+5))]
                assert events[-1].complete
                assert sent[0]['tools']==list(tools)
            else:
                with pytest.raises(LLMError,match='context_limit'):
                    _=[x async for x in p.stream(req,AudioContext(deadline=time.monotonic()+5))]
                assert not sent
        finally:await p.aclose()
    asyncio.run(run())
