"""Read-only historical capture and pure production-boundary comparison. No dispatch."""
import json, hashlib, wave
from pathlib import Path
from datetime import datetime
from app.models.llm import ConversationKey, LLMRequest, NativeToolCall
from app.core.llm_config import LLMSettings
from app.personal_assistant.tool_registry import native_pending_turn
from app.personal_assistant.confirmation import classify_confirmation
from app.personal_assistant.semantic_roles import grounded_native_value
from app.personal_assistant.understanding import UnderstandingError
from app.services.calendar_voice import CalendarVoiceWorkflow

out=Path(__file__).parent
capture=Path.home()/'AppData/Local/AIVA-IoT/native-dev/business-capture/official-live/turn.jsonl'
rows=[]
for line in capture.read_text(encoding='utf-8-sig').splitlines():
    try: rows.append(json.loads(line))
    except ValueError: pass
rows=[r for r in rows if r.get('session_ref')=='bbf563707d9b3843']
turns=[]
for st in (r for r in rows if r.get('stage')=='CP02.stt_final'):
    rs=[r for r in rows if r.get('turn_ref')==st['turn_ref']]
    pcm=next((r for r in rs if r.get('stage')=='stt.pcm'),{})
    wav=capture.parent/pcm.get('file','missing')
    meta={}
    if wav.is_file():
        with wave.open(str(wav)) as w:
            meta=dict(rate=w.getframerate(),channels=w.getnchannels(),samples=w.getnframes())
        meta['sha256']=hashlib.sha256(wav.read_bytes()).hexdigest()
    turns.append(dict(turn=st['turn_ref'],utc=st['timestamp'],stt=st['text'],wav=meta,
        trace=[r for r in rs if r.get('stage') in {'native.call','native.validation','native.pending_result','CREATE.parse_result','CREATE.draft_before','CREATE.draft_after','calendar.conflict','confirmation.direct','CREATE.post_stt_handler','CP04.pre_tts_response'}]))

# Same fixed synthetic trusted snapshot, no Backend/pending/proof or mutation.
# This tests the real production validation boundary, NOT Gemma or device E2E.
snapshot={'domain':'calendar','state':'PREPARED','fields':{'title':'tập thể dục'}}
tools=({'type':'function','function':{'name':'pending_response','parameters':{'type':'object'}}},)
cases=[]
for text in ['Hello, Aiba. Sát nhận.','Hello Ava. Xác nhận.','Xác nhận.','Sạc nhạm!','Hủy']:
    kind='cancel' if text=='Hủy' else 'reject' if text=='Sạc nhạm!' else 'confirm'
    req=LLMRequest(ConversationKey('2','offline-no-authority','3'),'audit',text,'',(),LLMSettings(),tools=tools,tool_choice='required')
    call=NativeToolCall('audit','pending_response',json.dumps({'kind':kind,'evidence':text},ensure_ascii=False))
    result=native_pending_turn(call,req,snapshot)
    cases.append(dict(text=text,model_kind_fixture=kind,fast=str(classify_confirmation(text)),validated_kind=result.kind))

grounding=[]
for text in ['Tạo nên tập hay dục ngày mai từ 1h chiều đến 3h chiều.',
             'Tạo lịch tập thể dục ngày mai từ 1h chiều đến 3h chiều.']:
    try:
        value=grounded_native_value('tập thể dục',text,approximate_title=True)
        grounding.append({'source':text,'value':value,'status':'accepted'})
    except UnderstandingError as error:
        grounding.append({'source':text,'status':'rejected','error':str(error)})
result={'scope':'READ ONLY audit; pure boundary comparisons only, not full text/Gemma E2E',
    'session_ref':'bbf563707d9b3843','turns':turns,'confirmation_boundary':cases,'title_grounding':grounding,
    'missing_evidence':['Historical full wire system prompt/messages/tool catalog and raw native SSE not present in this capture. Exact same-context Gemma A/B not established.',
    'Intended corrected utterances are diagnostic candidates, not verified verbatim user ground truth.',
    'WAV metadata/hash verified; no independent listening/phonetic correctness claim.']}
(out/'evidence.json').write_text(json.dumps(result,ensure_ascii=False,indent=2,default=str),encoding='utf-8')
print(json.dumps({'turn_count':len(turns),'comparison':cases,'evidence':str(out/'evidence.json')},ensure_ascii=False))
