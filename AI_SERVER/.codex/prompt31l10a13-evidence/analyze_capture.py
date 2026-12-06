import json, os
from pathlib import Path

out=Path(__file__).parent
private=Path(os.environ['LOCALAPPDATA'])/'AIVA-IoT/native-dev/business-capture'
rows=[]
for folder in private.glob('capture-20261205T04*'):
    if folder.name < 'capture-20261205T042201':
        continue
    target=folder/'turn.jsonl'
    if not target.exists(): continue
    for line in target.read_text(encoding='utf-8-sig').splitlines():
        try: rows.append(json.loads(line))
        except ValueError: pass
rows.sort(key=lambda r:r.get('timestamp',''))
turns=[]
for row in rows:
    stage=row.get('stage')
    if stage=='native.turn':
        turns.append({'time':row.get('timestamp'),'session':row.get('dialogue_session_id'),
            'turn':row.get('turn_id'),'stt':row.get('transcript'),'tools':[], 'validation':[],
            'backend':[], 'responses':[], 'latency':[], 'parser':[], 'playback':[]})
    if not turns:continue
    turn=turns[-1]
    if stage=='native.validation':
        turn['tools'].append({'tool':row.get('tool'),'arguments':row.get('arguments')})
        turn['validation'].append(row.get('status'))
    elif stage=='native.workflow_result':turn['workflow']=row.get('results')
    elif stage=='CP04.pre_tts_response':turn['responses'].append(row.get('text'))
    elif stage in ('native.provider_error','native.provider_done'):
        turn['latency'].append({k:row.get(k) for k in ('stage','elapsed_ms','code') if row.get(k) is not None})
    elif stage=='CREATE.parse_result':
        turn['parser'].append({'reason':row.get('reason_code'),'fields':row.get('fields')})
    elif stage=='native.workflow_backend':
        turn['backend'].append({k:row.get(k) for k in ('tool','elapsed_ms','status','http_status') if row.get(k) is not None})
    elif stage.startswith('playback.'):
        turn['playback'].append({k:row.get(k) for k in ('stage','status','state','ack_state','completed') if row.get(k) is not None})
(out/'device-conversations.json').write_text(json.dumps(turns,ensure_ascii=False,indent=2),encoding='utf-8')
for t in turns:
    print(json.dumps({k:t[k] for k in ('time','turn','stt','responses','validation','latency')},ensure_ascii=False))
