import asyncio, json, re, sys, time
from pathlib import Path
from uuid import uuid4
from dotenv import load_dotenv

load_dotenv('.env.local', override=False)
from app.clients.local.llama import LlamaServerAdapter
from app.core.runtime_config import LocalLLMSettings
from app.core.llm_config import LLMSettings
from app.core.robot_config import RobotSettings
from app.models.llm import ConversationKey, LLMRequest, Message, ProviderDelta, ProviderDone
from app.services.audio_context import AudioContext, VoiceDeadlines

async def main():
    phase = sys.argv[1]
    cases = list(map(json.loads, Path('.codex/prompt31k4-evidence/comparison.jsonl').read_text(encoding='utf8').splitlines()))
    robot = RobotSettings()
    limits = VoiceDeadlines(robot.business_response_seconds, robot.business_inference_cutoff_seconds,
                             robot.business_simple_seconds, robot.business_ambiguous_seconds,
                             robot.business_complex_seconds)
    adapter = LlamaServerAdapter(LocalLLMSettings())
    try:
        for row in cases:
            if Path(f'.codex/prompt31k5-evidence/{phase}.jsonl').exists() and any(json.loads(entry)['index']==row['index'] for entry in Path(f'.codex/prompt31k5-evidence/{phase}.jsonl').read_text(encoding='utf8').splitlines()):
                continue
            original = row['gemma_requests'][0]
            info, schema = original['request'], original['schema']
            recovery = bool(row.get('snapshot'))
            history = (Message('user', json.dumps(row['snapshot'], ensure_ascii=False, separators=(',', ':'), sort_keys=True)),) if recovery else ()
            prompt = info['system_prompt']
            if phase == 'C' and not recovery:
                continue
            if phase != 'A':
                from app.personal_assistant.prompt import compact_business_context
                hints = () if recovery else row['feature_hints']
                prompt += '\n' + compact_business_context(hints, row.get('snapshot'))
            if phase == 'C' and recovery:
                from app.personal_assistant.dialogue import recovery_output_schema, RECOVERY_FIELD_GUIDANCE
                prompt += ' ' + RECOVERY_FIELD_GUIDANCE
                schema = recovery_output_schema(schema)
            key = ConversationKey('31k5-fixture', uuid4().hex,'fixture')
            tokens = int(re.search(r'max_output_tokens=(\d+)', info['config'])[1])
            request = LLMRequest(key, uuid4().hex, row['input'], prompt, history,
                                 LLMSettings(_env_file=None, max_output_tokens=tokens, model=await adapter.discover_model()))
            start = time.monotonic()
            ctx = AudioContext(deadline=None)
            ctx.begin_response(start, limits)
            timing = 'simple' if recovery else 'ambiguous'
            inference = ctx.for_inference(timing)
            chunks, done = [], None
            result = dict(index=row['index'], expected=row['expected'], input=row['input'], timing=timing,
                          prompt=prompt, schema=schema, snapshot=row.get('snapshot'), max_tokens=tokens)
            try:
                from contextlib import aclosing
                async with aclosing(adapter.stream(request,inference,response_schema=schema)) as stream:
                    async for event in stream:
                        if isinstance(event,ProviderDelta): chunks.append(event.text)
                        elif isinstance(event,ProviderDone): done=event
            except Exception as error:
                result['error']=type(error).__name__+': '+str(error)
            result.update(raw=''.join(chunks), complete=bool(done and done.complete), seconds=round(time.monotonic()-start,3))
            if done:
                result['finish']=done.reason
                if done.usage:
                    result.update(input_tokens=done.usage.input_tokens,output_tokens=done.usage.output_tokens)
            if result['complete']:
                try:
                    if recovery:
                        from app.personal_assistant.dialogue import RecoveryTurn
                        result['parsed']=RecoveryTurn.model_validate_json(result['raw']).model_dump(mode='json',exclude_none=True,exclude_defaults=True)
                    else:
                        from app.personal_assistant.schema import Interpretation
                        body=json.loads(result['raw'])
                        for i,op in enumerate(body.get('operations',()),1): op.setdefault('id',f'op{i}')
                        result['parsed']=Interpretation.model_validate(body).model_dump(mode='json',exclude_none=True,exclude_defaults=True)
                except Exception as error: result['validation_error']=type(error).__name__
            with (Path('.codex/prompt31k5-evidence')/f'{phase}.jsonl').open('a',encoding='utf8') as out:
                out.write(json.dumps(result,ensure_ascii=False,default=str)+'\n')
            print(phase,row['index'],result.get('finish',result.get('error')),result['seconds'],flush=True)
    finally: await adapter.aclose()

asyncio.run(main())
