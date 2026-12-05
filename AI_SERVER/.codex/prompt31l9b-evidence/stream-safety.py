"""Expose, do not excuse, a pre-existing mixed-stream safety failure."""
import asyncio,json,importlib.util,sys
from pathlib import Path
from app.core.llm_config import LLMSettings
from app.models.audio import TranscriptionResult
from app.models.llm import ProviderDelta,ProviderToolCall,ProviderDone,NativeToolCall,TextChunk,LLMError
from app.services.llm import LLMRunner
from tests.test_llm import make_turn,make_conversation
from tests.test_native_tools_31l9a import TOOLS

async def probe(runner_type):
    row=dict(tts_safe_chunks=[],tool_executions=0)
    class Adapter:
        async def stream(self,request,context):
            yield ProviderDelta('Đã lưu lịch. ')
            yield ProviderToolCall(NativeToolCall('id','schedule_query','{}'))
            yield ProviderDone(True,'tool_calls')
    async def handler(*args):
        row['tool_executions']+=1
        return [dict(status='read',reply='No events.')]
    conv=make_conversation();turn=make_turn()
    try:
        async for event in runner_type(LLMSettings()).stream(Adapter(),conv,conv.key,turn,
                TranscriptionResult('query',True),'System',turn.audio.context,tools=TOOLS,tool_handler=handler):
            if isinstance(event,TextChunk) and event.tts_safe:row['tts_safe_chunks'].append(event.text)
    except LLMError as error:row['error']=error.code.value
    finally:await turn.aclose();conv.release(turn,interrupted=True)
    return row

async def main():
    spec=importlib.util.spec_from_file_location('baseline_runner_31l9b',
        Path('.codex/prompt31l9b-before/app/services/llm.py'))
    baseline=importlib.util.module_from_spec(spec);spec.loader.exec_module(baseline)
    old=await probe(baseline.LLMRunner);current=await probe(LLMRunner)
    report=dict(status='FAIL_PREEXISTING' if current['tts_safe_chunks'] else 'PASS_TEST',
        baseline=old,current=current,new_regression=old!=current,
        limitation='Synthetic provider probe at the pre-TTS boundary; no real audio was played and no mutation executed.')
    Path('.codex/prompt31l9b-evidence/stream-safety.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False));return int(bool(current['tts_safe_chunks']))
if __name__=='__main__':sys.exit(asyncio.run(main()))
