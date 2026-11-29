import asyncio,os,sys,time
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4
from dotenv import dotenv_values
R=Path(__file__).resolve().parents[1];sys.path.insert(0,str(R));sys.stdout.reconfigure(encoding='utf-8')
for k,v in dotenv_values(R/'.env.local').items():
 if v is not None: os.environ.setdefault(k,v)
from app.clients.local.llama import LlamaServerAdapter
from app.core.runtime_config import LocalLLMSettings
from app.models.llm import ConversationKey
from app.personal_assistant.backend_schedule import BackendScheduleAdapter
from app.personal_assistant.dialogue import DialogueManager
from app.personal_assistant.understanding import IntentUnderstanding
from app.personal_assistant.workflow import WorkflowOrchestrator
from app.services.audio_context import AudioContext
from app.services.calendar_voice import CalendarVoiceWorkflow
from app.services.live_local import handle_local_voice_transcript
from app.services.local_chat import LocalChatSessions
async def main():
 a=LlamaServerAdapter(LocalLLMSettings());print('MODEL',await a.discover_model(),flush=True);s=LocalChatSessions(max_sessions=4,max_turns=20,max_history_chars=8000,ttl_seconds=300);d=DialogueManager(IntentUnderstanding(a),WorkflowOrchestrator(),max_turns=20);sid=uuid4().hex;ctx=AudioContext(deadline=time.monotonic()+300);ss=SimpleNamespace(key=ConversationKey('pa06-live',sid,'pa-analysis'),_proof=None,delegation_token=None);texts=['Tuần tới tôi muốn dành ba buổi học tiếng Anh, mỗi buổi 30 phút, xếp sao cho vừa lịch của tôi?','Buổi tối nhé.','Mỗi buổi một tiếng đi.','Đổi thành 5 buổi.']
 for i,t in enumerate(texts,1):
  r=await handle_local_voice_transcript(ss,t,ctx,BackendScheduleAdapter('', ''),CalendarVoiceWorkflow(),sid,d,s);p=await s.pending('pa06-live',sid+':planning');print('TURN',i,'REPLY',repr(r),'PENDING',p.model_dump(exclude_none=True) if p else None,flush=True)
 await a.aclose()
asyncio.run(main())
