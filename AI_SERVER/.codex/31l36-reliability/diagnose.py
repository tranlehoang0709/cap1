import json
from pathlib import Path
from app.models.llm import ConversationKey,LLMRequest,NativeToolCall,Message
from app.core.llm_config import LLMSettings
from app.personal_assistant.tool_registry import native_tool_analysis,native_tool_definitions,_NATIVE
OUT=Path(__file__).parent
source=json.loads((OUT.parent/'31l35-session-review/session.json').read_text(encoding='utf-8'))
caps={entry[0] for entry in _NATIVE.values()}
history=[];results=[]
for turn in source['turns']:
    for row in turn['calls']:
        if row['tool']=='pending_response':continue
        req=LLMRequest(ConversationKey('2','offline-no-execution','3'),turn['turn'],turn['stt'],'System',tuple(history),LLMSettings(),
            tools=native_tool_definitions(caps,proposals=True,controls=True),tool_choice='required')
        result={'turn':turn['turn'],'tool':row['tool'],'transcript':turn['stt'],'arguments':row['arguments']}
        try:
            analysis=native_tool_analysis(NativeToolCall('c',row['tool'],json.dumps(row['arguments'],ensure_ascii=False)),req,caps,proposals=True,controls=True)
            result['analysis']=analysis.model_dump(mode='json')
        except Exception as error:result.update(error_type=type(error).__name__,error=str(error))
        results.append(result)
    history.append(Message('user',turn['stt']))
    if turn['reply']:history.append(Message('assistant',turn['reply']))
(OUT/'native-validation.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps([{'tool':r['tool'],'error':r.get('error'),'turn':r['turn']} for r in results],ensure_ascii=False))

# Reuse the same production validator for the actual phase36 SSE already
# captured by live_compare. No new model request or synthetic tool selection.
live=[]
for wirefile in sorted(OUT.glob('*-request.json')):
    case=wirefile.name.removesuffix('-request.json')
    wire=json.loads(wirefile.read_text(encoding='utf-8'))
    fragments={}
    for line in wirefile.with_name(case+'-sse.txt').read_text(encoding='utf-8').splitlines():
        if not line.startswith('data: ') or line=='data: [DONE]':continue
        packet=json.loads(line[6:])
        for choice in packet.get('choices',[]):
            for part in choice.get('delta',{}).get('tool_calls',[]):
                current=fragments.setdefault(part.get('index',0),{'name':'','arguments':''})
                f=part.get('function',{})
                current['name']+=f.get('name','');current['arguments']+=f.get('arguments','')
    text=wire['messages'][-1]['content']
    request=LLMRequest(ConversationKey('2','offline-recorded','3'),case,text,'System',(),
        LLMSettings(model=wire['model']),tools=tuple(wire['tools']),tool_choice=wire['tool_choice'])
    for call in fragments.values():
        if call['name']=='pending_response':continue
        row={'case':case,'tool':call['name'],'transcript':text,'arguments':json.loads(call['arguments'])}
        try:
            result=native_tool_analysis(NativeToolCall('recorded',call['name'],call['arguments']),request,caps,proposals=True,controls=True)
            row['normalized']=result.model_dump(mode='json')
        except Exception as error:row.update(error_type=type(error).__name__,error=str(error))
        live.append(row)
(OUT/'live-validation.json').write_text(json.dumps(live,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps([{'case':r['case'],'error':r.get('error')} for r in live],ensure_ascii=False))
