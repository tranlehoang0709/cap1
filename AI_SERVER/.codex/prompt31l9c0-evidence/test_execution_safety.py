"""Characterize the proven safety gap without changing production behavior."""
import asyncio
import pytest
from app.core.llm_config import LLMSettings
from app.models.audio import TranscriptionResult
from app.models.llm import NativeToolCall, ProviderDelta, ProviderDone, ProviderToolCall, TextChunk
from app.services.llm import LLMRunner
from tests.test_llm import make_conversation, make_turn
from tests.test_native_tools_31l9a import TOOLS


@pytest.mark.parametrize('answer', [
    'Tôi đã thực hiện thao tác tạo lịch theo yêu cầu của bạn.',
    'Hiện tại tôi chưa có thông tin cá nhân nào được lưu về bạn cả.',
])
@pytest.mark.xfail(strict=True, reason='Confirmed: native text-only has no semantic evidence gate')
def test_unverified_business_claim_must_not_reach_tts(answer):
    async def run():
        class Adapter:
            async def stream(self, request, context):
                yield ProviderDelta(answer)
                yield ProviderDone(True, 'completed')
        async def handler(*args):
            raise AssertionError('No call was emitted')
        conv=make_conversation();turn=make_turn()
        try:
            chunks=[e async for e in LLMRunner(LLMSettings()).stream(Adapter(),conv,conv.key,
                turn,TranscriptionResult('Đã tạo chưa?',True),'System',turn.audio.context,
                tools=TOOLS,tool_handler=handler) if isinstance(e,TextChunk)]
            assert not chunks
        finally:
            await turn.aclose();conv.release(turn)
    asyncio.run(run())


@pytest.mark.parametrize('status,reply', [
    ('workflow_proposal','Đề xuất đang chờ bạn xác nhận.'),
    ('workflow_failed','Backend chưa xác minh thao tác thành công.'),
    ('workflow_success','Đã lưu; Backend đã đọc lại kết quả.'),
    ('workflow_rejected','Đã hủy đề xuất, dữ liệu chưa thay đổi.'),
])
def test_terminal_workflow_reply_is_authoritative(status,reply):
    async def run():
        requests=[]
        class Adapter:
            async def stream(self,request,context):
                requests.append(request)
                yield ProviderToolCall(NativeToolCall('call','schedule_query','{}'))
                yield ProviderDone(True,'tool_calls')
        async def handler(*args):
            return [dict(status=status,reply=reply,terminal=True,mutated=False)]
        conv=make_conversation();turn=make_turn()
        try:
            chunks=[e.text async for e in LLMRunner(LLMSettings()).stream(Adapter(),conv,conv.key,
                turn,TranscriptionResult('query',True),'System',turn.audio.context,
                tools=TOOLS,tool_handler=handler) if isinstance(e,TextChunk)]
            assert ''.join(chunks)==reply
            assert len(requests)==1
        finally:
            await turn.aclose();conv.release(turn)
    asyncio.run(run())


@pytest.mark.xfail(strict=True, reason='Assistant history is conversation, not execution receipt')
def test_followup_cannot_treat_previous_assistant_claim_as_receipt():
    async def run():
        seen=[]
        class Adapter:
            async def stream(self,request,context):
                seen.append(request)
                yield ProviderDelta('Tôi đã tạo lịch.')
                yield ProviderDone(True,'completed')
        async def handler(*args):raise AssertionError('No tool call')
        conv=make_conversation();runner=LLMRunner(LLMSettings())
        for i in range(2):
            turn=make_turn('t'+str(i))
            try:
                chunks=[e async for e in runner.stream(Adapter(),conv,conv.key,turn,
                    TranscriptionResult('Đã tạo chưa?',True),'System',turn.audio.context,
                    tools=TOOLS,tool_handler=handler) if isinstance(e,TextChunk)]
            finally:
                await turn.aclose();conv.release(turn)
        assert seen[1].history
        assert not chunks
    asyncio.run(run())
