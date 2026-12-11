import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from tests.test_native_planning_31l10d import analysis, ALLOWED, ConversationKey, LLMRequest, NativeToolCall, LLMSettings, native_tool_definitions
from app.personal_assistant.tool_registry import native_pending_turn
p={'domain':'planning','operation':'plan.create','state':'PLANNING_DRAFT','revision':1,'fields':{'goal':'Python'},'missing':['duration_minutes']}
r=LLMRequest(ConversationKey('2','audit','3'),'audit','Mỗi buổi 45 phút','System',(),LLMSettings(),tools=native_tool_definitions(ALLOWED,proposals=True,controls=True,pending=p),tool_choice='required')
t=native_pending_turn(NativeToolCall('p','pending_response',json.dumps({'kind':'supplement','planning_arguments':{'duration_minutes':300}})),r,p)
a=analysis('Lập kế hoạch học đàn 3 buổi từ ngày 28/12/2026','plan_create_proposal',{'goal':'học đàn','session_count':3,'sessions_per_week':1})
d={'invented_duration':{'operations':len(t.operations),'patch':getattr(t,'_planning_patch',None)},'invented_frequency':{'total':a.operations[0].entities.session_count,'weekly':a.operations[0].entities.sessions_per_week},'existing_tests':'2 FAIL: expect exception; V9 drops these unsupported values. This inspection performs no Backend mutation.'}
Path('.codex/31l24c2-planning-v9/two-fail-analysis.json').write_text(json.dumps(d,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(d,ensure_ascii=False))
