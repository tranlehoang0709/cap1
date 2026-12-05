"""Read-only diagnostic calls, explicitly NOT model-selected native E2E."""
import asyncio,json,os,sys
from pathlib import Path
from uuid import uuid4
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
import httpx
from app.models.backend import DevicePersonalMemoryResult
from app.models.llm import NativeToolCall,LLMRequest,ConversationKey
from app.core.llm_config import LLMSettings
from app.personal_assistant.tool_registry import native_tool_analysis
from app.services.voice_memory import handle_voice_memory,handle_semantic_memory_query
from app.services.audio_context import AudioContext
OUT=Path(__file__).parent
CASES=[('summary','Bạn nhớ gì về tôi?',{}),('preference','Tôi có sở thích gì?',{'category':'preference'}),
       ('profile','Bạn biết những thông tin cá nhân nào của tôi?',{'category':'personal_information'})]
async def main():
 private=Path(json.loads((OUT/'private-evidence.json').read_text())['directory']);records=[];summary=[]
 async with httpx.AsyncClient(trust_env=False,timeout=15) as http:
  for owner,name,device in [('9','owner','4'),('10','other','5')]:
   class Session:
    key=ConversationKey(owner,'audit-'+uuid4().hex,device);valid=True
    reads=0
    async def personal_memory(self,context,*,write=None,habit_metadata=None):
     assert write is None,'Read-only diagnostic'
     self.reads+=1
     r=await http.post('http://127.0.0.1:43000/internal/devices/personal-memory',
        headers={'Authorization':'Bearer '+'c'*43},json={'deviceUid':'31i2-'+name,'credential':name*10,'expectedOwner':owner})
     r.raise_for_status();return DevicePersonalMemoryResult.model_validate(r.json())
   for case,text,args in CASES:
    session=Session();request=LLMRequest(session.key,'audit',text,'System',(),LLMSettings())
    analysis=native_tool_analysis(NativeToolCall('diagnostic','memory_query',json.dumps(args)),request,{'memory.query'})
    op=analysis.operations[0]
    native_reply=await handle_semantic_memory_query(session,op,AudioContext(deadline=None))
    native_reads=session.reads
    legacy_reply=await handle_voice_memory(session,text,AudioContext(deadline=None))
    row={'owner':owner,'case':case,'native_e2e':False,'category':op.entities.category,'query_fields':op.memory.query_fields,
         'native_bridge_reply':native_reply,'native_backend_reads':native_reads,'existing_reader_reply':legacy_reply,
         'existing_reader_backend_reads':session.reads-native_reads}
    print(owner,case,'native_reads=',native_reads,'existing_reads=',session.reads-native_reads,
          'existing_reply_available=',legacy_reply is not None,flush=True)
    assert native_reads==0
    records.append(row);summary.append({k:v for k,v in row.items() if not k.endswith('_reply')})
 (private/'bridge-audit.json').write_text(json.dumps(records,ensure_ascii=False,indent=2),encoding='utf-8')
 (OUT/'bridge-audit-summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
 print(json.dumps(summary,ensure_ascii=False,indent=2))
asyncio.run(main())
