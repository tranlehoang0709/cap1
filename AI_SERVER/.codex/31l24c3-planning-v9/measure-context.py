import json
from pathlib import Path
import httpx
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from dotenv import load_dotenv
load_dotenv(Path(__file__).resolve().parents[2]/'.env.local')
from app.core.runtime_config import LocalLLMSettings
p=Path(__file__).parent
d=json.loads((p/'natural-before-fix.json').read_text(encoding='utf-8'))
c=next(t['context_diagnostic'] for t in d['turns'] if t.get('context_diagnostic'))
parts={'messages':json.dumps(c['messages'],ensure_ascii=False),'tools':json.dumps(c['tools'],ensure_ascii=False)}
result={k:c[k] for k in ('file','line','limit','estimated_tokens_with_output','max_output_tokens')}
result['actual_tokenizer_counts']={}
with httpx.Client(timeout=30,headers={'Authorization':'Bearer '+LocalLLMSettings().api_key.get_secret_value()}) as client:
    for name,content in parts.items():
        r=client.post('http://127.0.0.1:8001/tokenize',json={'content':content,'add_special':False})
        r.raise_for_status();result['actual_tokenizer_counts'][name]=len(r.json()['tokens'])
    r=client.get('http://127.0.0.1:8001/props');r.raise_for_status()
    props=r.json();result['llama_context']=props.get('default_generation_settings',{}).get('n_ctx')
    r=client.post('http://127.0.0.1:8001/apply-template',json={
        'messages':c['messages'],'tools':c['tools'],'tool_choice':'required',
        'chat_template_kwargs':{'enable_thinking':False},'add_generation_prompt':True})
    result['apply_template_status']=r.status_code
    if r.is_success and isinstance(r.json().get('prompt'),str):
        tokens=client.post('http://127.0.0.1:8001/tokenize',json={'content':r.json()['prompt'],'add_special':False})
        tokens.raise_for_status()
        result['rendered_prompt_tokens']=len(tokens.json()['tokens'])
result['character_counts']={k:len(v) for k,v in parts.items()}
result['history_messages_remaining_after_trimming']=len(c['messages'])
result['tool_count']=len(c['tools'])
result['generation_request_sent']=False
(p/'context-before-fix.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(result,ensure_ascii=False))
