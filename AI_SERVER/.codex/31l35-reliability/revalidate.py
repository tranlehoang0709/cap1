"""Revalidate actual recorded native calls after the final shared guard change."""
import json
from pathlib import Path
from app.models.llm import ConversationKey,LLMRequest,NativeToolCall
from app.core.llm_config import LLMSettings
from app.personal_assistant.tool_registry import native_pending_turn,native_tool_definitions
OUT=Path(__file__).parent
data=json.loads((OUT/'live-final.json').read_text(encoding='utf-8'))
rows=[]
for case in data['cases']:
    tools=native_tool_definitions({'event.create'},proposals=True,controls=True,pending=case['pending'])
    request=LLMRequest(ConversationKey('2','recorded-no-execution','3'),'audit',case['text'],'System',(),LLMSettings(),tools=tools,tool_choice='required')
    for c in case['calls']:
        row={'id':case['id'],'actual_model_arguments':c['arguments'],'live_selection':True,'model_rerun':False}
        try:
            result=native_pending_turn(NativeToolCall('c',c['name'],json.dumps(c['arguments'])),request,case['pending'])
            row.update(decision=result.kind,entities=result.entities.model_dump(exclude_none=True,exclude_defaults=True))
        except Exception as e:row.update(validation_error=type(e).__name__,reason=str(e))
        rows.append(row)
(OUT/'final-validation.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(rows,ensure_ascii=False))
