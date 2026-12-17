import { HttpException, Injectable } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import { AiRepository, ProfileInput } from './ai.repository';
import { AiServiceError } from './ai.errors';
import { SecretCipherService } from '../../common/crypto/secret-cipher.service';
import { AuthService } from '../auth/auth.service';
import { randomUUID } from 'node:crypto';

// The AI server answered with an error frame: a terminal rejection, not a lost connection.
class StreamRejected extends Error {}

async function readWebStream(response:Response,onDelta:(text:string)=>void){
  if(!response.body)throw new Error('Missing stream');
  const reader=response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer='',text='';
  try{
    while(true){
      const chunk=await reader.read();
      if(chunk.done)throw new Error('Incomplete stream');
      buffer+=chunk.value;
      const frames=buffer.split('\n\n');
      buffer=frames.pop()!;
      if(buffer.length>64000)throw new Error('Oversized stream frame');
      for(const frame of frames){
        const [kind,line]=frame.split('\n');
        if(!line?.startsWith('data: '))throw new Error('Invalid stream frame');
        if(kind==='event: error')throw new StreamRejected('Generation failed');
        const data=JSON.parse(line.slice(6));
        if(typeof data.content!=='string')throw new Error('Generation failed');
        if(kind==='event: done' && text===data.content)return data;
        if(kind!=='event: delta'||text.length+data.content.length>8000)throw new Error('Invalid stream');
        text+=data.content;
        onDelta(data.content);
      }
    }
  }finally{await reader.cancel().catch(()=>{});}
}

@Injectable()
export class AiService {
  constructor(private readonly repo: AiRepository, private readonly cipher: SecretCipherService,
    private readonly config: ConfigService = new ConfigService(), private readonly auth?: AuthService) {}
  providers(){return this.repo.providers();}
  async previewRobot(userId:string,deviceId:string,pose:'wave'|'thinking'|'success'){
    if(!await this.repo.canPreviewRobot(userId,deviceId)) throw new HttpException('DEVICE_NOT_OWNED',403);
    const token=this.config.get<string>('toolExecution.serviceToken');
    const origin=this.config.get<string>('AI_SERVER_LOCAL_URL')||'http://127.0.0.1:8002';
    if(!token || token.length<43) return {status:'unavailable'};
    try {
      const result=await fetch(new URL('/internal/robot/nova-preview',origin),{
        method:'POST',redirect:'error',signal:AbortSignal.timeout(14000),
        headers:{'X-AI-Tool-Service':token,'Content-Type':'application/json'},
        body:JSON.stringify({user_id:userId,device_id:deviceId,pose}),
      });
      if(!result.ok) return {status:'unavailable'};
      const {status}=await result.json() as {status:string};
      return {status:['completed','busy','interrupted','offline','unavailable','failed'].includes(status)?status:'unknown'};
    } catch { return {status:'unknown'}; }
  }
  models(providerId:string){return this.repo.models(providerId);}
  adminModels(){return this.repo.allModels();}
  async createModel(providerId:string,modelCode:string,capability:'llm'|'stt'|'tts',enabled:boolean){const p=await this.repo.provider(providerId);if(!p||!['OPENAI','GEMINI','LOCAL'].includes(p.code))throw new AiServiceError('PROVIDER_NOT_FOUND','Provider was not found');return this.repo.createModel(providerId,modelCode,capability,enabled);}
  async updateModel(id:string,input:{model_code?:string;is_enabled?:boolean}){if(input.model_code===undefined&&input.is_enabled===undefined)throw new AiServiceError('INVALID_MODEL_UPDATE','At least one model field is required');const model=await this.repo.updateModel(id,input);if(!model)throw new AiServiceError('MODEL_NOT_FOUND','Model was not found');return model;}
  async setProvider(id:string, enabled:boolean, health:string|null){const p=await this.repo.setProvider(id,enabled,health);if(!p)throw new AiServiceError('PROVIDER_NOT_FOUND','Provider was not found');return p;}
  async profile(userId:string){return (await this.repo.profile(userId)) ?? {user_id:userId,assistant_name:'Xiaozhi',system_prompt:null,language_code:'vi',voice_code:null,preferred_provider_id:null,preferred_llm_model_id:null};}
  async updateProfile(userId:string,input:ProfileInput){if(input.preferred_provider_id){const p=await this.repo.providerEnabled(input.preferred_provider_id);if(!p||!p.is_enabled)throw new AiServiceError('PROVIDER_UNAVAILABLE','Preferred provider is unavailable');if(input.preferred_llm_model_id&&!await this.repo.compatibleModel(input.preferred_llm_model_id,input.preferred_provider_id))throw new AiServiceError('MODEL_UNAVAILABLE','Preferred model does not belong to the selected provider');}else if(input.preferred_llm_model_id)throw new AiServiceError('PROVIDER_UNAVAILABLE','Provider is required for a model'); const saved=await this.repo.upsertProfile(userId,input); if(!saved)throw new AiServiceError('DATABASE_ERROR','Profile could not be saved');return saved;}
  async addKey(userId:string,providerId:string,label:string,secret:string){const p=await this.repo.providerEnabled(providerId);if(!p||!['OPENAI','GEMINI'].includes(p.code))throw new AiServiceError('PROVIDER_NOT_FOUND','Cloud provider was not found');const id=await this.repo.createCredential(providerId,userId,label.trim(),this.cipher.encrypt(secret),secret.slice(-4));return {id,label:label.trim(),provider_id:providerId,secret_hint:'configured'};}
  async replaceKey(userId:string,id:string,label:string,secret:string){const key=await this.repo.replaceCredential(id,userId,label.trim(),this.cipher.encrypt(secret),secret.slice(-4));if(!key)throw new AiServiceError('API_KEY_NOT_FOUND','Active API key was not found');return {...key,secret_hint:'configured'};}
  keys(userId:string){return this.repo.listCredentials(userId);}
  systemKeys(){return this.repo.listSystemCredentials();}
  async addSystemKey(providerId:string,label:string,secret:string){const p=await this.repo.providerEnabled(providerId);if(!p)throw new AiServiceError('PROVIDER_NOT_FOUND','Provider was not found');const id=await this.repo.createSystemCredential(providerId,label.trim(),this.cipher.encrypt(secret),secret.slice(-4));return {id,label:label.trim(),provider_id:providerId,secret_hint:`****${secret.slice(-4)}`};}
  async revokeSystemKey(id:string){if(!await this.repo.revokeSystemCredential(id))throw new AiServiceError('API_KEY_NOT_FOUND','System API key was not found');return {success:true};}
  async revokeKey(userId:string,id:string){if(!await this.repo.revokeCredential(id,userId))throw new AiServiceError('API_KEY_NOT_FOUND','API key was not found');return {success:true};}
  async chat(userId:string,content:string,providerId?:string,conversationId?:string,requestId?:string,onDelta?:(text:string)=>void) {
    const serviceToken=this.config.get<string>('toolExecution.serviceToken');
    const webToken=this.config.get<string>('AI_SERVER_WEB_TOKEN');
    const aiServerUrl=this.config.get<string>('AI_SERVER_URL');
    if((!this.auth||!serviceToken||serviceToken.length<43)&&webToken&&webToken.length>=43&&aiServerUrl){
      let resolvedProviderId=providerId;
      if(!resolvedProviderId&&this.repo&&typeof this.repo.providers==='function'){
        const list=await this.repo.providers();
        const enabled=list.find(p=>p.is_enabled);
        if(enabled)resolvedProviderId=String(enabled.id);
      }
      if(!resolvedProviderId)throw new AiServiceError('AI_PIPELINE_UNAVAILABLE','No enabled AI provider available');
      try{
        const res=await fetch(new URL('/internal/web-chat',aiServerUrl),{
          method:'POST',redirect:'error',
          headers:{Authorization:`Bearer ${webToken}`,'Content-Type':'application/json'},
          body:JSON.stringify({userId,providerId:resolvedProviderId,content,...(conversationId?{conversationId}:{})}),
          signal:AbortSignal.timeout(120000),
        });
        if(!res.ok){await res.body?.cancel();throw new HttpException('AI_REQUEST_FAILED',[400,401,403,404,409,422,429].includes(res.status)?res.status:503);}
        const data=await res.json() as {content?:unknown;conversation_id?:unknown;usage?:{input_tokens?:unknown;output_tokens?:unknown}};
        if(typeof data.content!=='string'||data.content.length>8000)throw new Error();
        return {
          content:data.content,
          ...(typeof data.conversation_id==='string'?{conversation_id:data.conversation_id}:{}),
          ...(data.usage&&typeof data.usage.input_tokens==='number'&&typeof data.usage.output_tokens==='number'
            ?{usage:{input_tokens:data.usage.input_tokens,output_tokens:data.usage.output_tokens}}:{}),
        };
      }catch(error){if(error instanceof HttpException||error instanceof AiServiceError)throw error;throw new AiServiceError('AI_PIPELINE_UNAVAILABLE','AI Server could not complete the request');}
    }
    if(!this.auth)throw new AiServiceError('AI_PIPELINE_UNAVAILABLE','Authentication service is unavailable');
    const origin=this.config.get<string>('AI_SERVER_LOCAL_URL')||'http://127.0.0.1:8002';
    if(!serviceToken||serviceToken.length<43)throw new AiServiceError('AI_PIPELINE_UNAVAILABLE','AI tool service authentication is not configured');
    if(conversationId&&typeof this.repo.validateWebConversation==='function'){
      await this.repo.validateWebConversation(userId,conversationId);
    }
    const ctx=(typeof this.repo.getWebPersonalizationContext==='function'
      ?await this.repo.getWebPersonalizationContext(userId)
      :null)??{profile:null,saveHistory:true,memories:[]};
    const assistantName=ctx.profile?.assistant_name?.trim()||null;
    const systemPrompt=ctx.profile?.system_prompt?.trim()||null;
    const memories=Array.isArray(ctx.memories)?ctx.memories:[];
    const hasPersonalization=Boolean(assistantName||systemPrompt||memories.length>0);
    const turnRequestId=requestId??randomUUID();
    if(ctx.saveHistory && typeof this.repo.beginWebChatRequest==='function'){
      const claim=await this.repo.beginWebChatRequest(userId,turnRequestId,content,conversationId);
      conversationId=claim.conversationId;
      if(claim.reply!==null)return {content:claim.reply,conversation_id:conversationId,replay:true};
    }else if(!conversationId && ctx.saveHistory && typeof this.repo.openWebConversation==='function')
      conversationId=await this.repo.openWebConversation(userId,content);
    let dispatched=false;
    try{
      const history=conversationId&&ctx.saveHistory&&typeof this.repo.webChatHistory==='function'
        ?await this.repo.webChatHistory(userId,conversationId,turnRequestId):undefined;
      const sessionId=conversationId?`web_conv_${conversationId}`:'web_'+randomUUID().replaceAll('-','');
      const delegation=await this.auth.issueToolDelegation(userId,'schedule.query',sessionId);
      // Opt-in read tools for Web chat. Without a flag the AI server keeps its current schedule path.
      const toolMode=this.config.get<string>('WEB_CHAT_REQUIRED_TOOLS')==='true'?{required_tools:true}
        :this.config.get<string>('WEB_CHAT_AUTO_TOOLS')==='true'?{auto_tools:true}:{};
      const aiUrl=new URL('/internal/pa08-chat',origin);
      dispatched=true;
      const result=await fetch(aiUrl,{method:'POST',redirect:'error',
        headers:{'X-AI-Tool-Service':serviceToken,'Content-Type':'application/json'},
        body:JSON.stringify({
          user_id:userId,
          session_id:sessionId,
          content,
          timezone:'Asia/Ho_Chi_Minh',
          delegation:delegation.delegation_token,
          ...toolMode,
          stream:Boolean(onDelta),
          personalize:hasPersonalization,
          ...(history?{history}:{}),
          ...(assistantName?{assistant_name:assistantName}:{}),
          ...(systemPrompt?{system_prompt:systemPrompt}:{}),
          ...(memories.length>0?{memories}:{}),
        }),
        signal:AbortSignal.timeout(120000)});
      if(!result.ok){
        // A received rejection is terminal. Network failures remain uncertain.
        let detail='';
        try { const body=await result.json() as {detail?:unknown}; if(typeof body.detail==='string')detail=body.detail; } catch {}
        const code=detail==='SEMANTIC_INTERPRETATION_FAILED'?'AI_INTERPRETATION_FAILED':
          detail==='SCHEDULE_BACKEND_UNAVAILABLE'?'AI_SCHEDULE_UNAVAILABLE':
          ['AI_INFERENCE_UNAVAILABLE','provider_error','timeout','local_llm_failed'].includes(detail)?'AI_INFERENCE_UNAVAILABLE':'AI_REQUEST_REJECTED';
        if(conversationId&&ctx.saveHistory&&typeof this.repo.failWebChatRequest==='function')
          await this.repo.failWebChatRequest(userId,turnRequestId,conversationId,code);
        throw new HttpException({code,message:'AI request was rejected'},[400,401,403,404,409,422,429].includes(result.status)?result.status:503);
      }
      let data:{content?:unknown;tool?:unknown;grounded?:unknown};
      try{
        data=onDelta && result.headers.get('content-type')?.includes('text/event-stream')
          ?await readWebStream(result,onDelta):await result.json() as typeof data;
      }catch(error){
        if(!(error instanceof StreamRejected))throw error;
        if(conversationId&&ctx.saveHistory&&typeof this.repo.failWebChatRequest==='function')
          await this.repo.failWebChatRequest(userId,turnRequestId,conversationId,'AI_INFERENCE_UNAVAILABLE');
        throw new HttpException({code:'AI_INFERENCE_UNAVAILABLE',message:'AI request was rejected'},503);
      }
      if(typeof data.content!=='string'||data.content.length>8000)throw new Error();
      const persistedConvId=typeof this.repo.persistWebChatTurn==='function'
        ?await this.repo.persistWebChatTurn(userId,conversationId,content,data.content,ctx.saveHistory,turnRequestId)
        :null;
      return {
        content:data.content,
        tool:data.tool??null,
        grounded:data.grounded===true,
        ...(persistedConvId?{conversation_id:persistedConvId}:{}),
      };
    }catch(error){
      if(!dispatched&&conversationId&&ctx.saveHistory&&typeof this.repo.failWebChatRequest==='function')
        await this.repo.failWebChatRequest(userId,turnRequestId,conversationId,'AI_REQUEST_REJECTED');
      if(error instanceof HttpException||error instanceof AiServiceError)throw error;
      throw new AiServiceError('AI_PIPELINE_UNAVAILABLE','Local AI Server could not complete the request');
    }
  }
  conversations(userId:string,page:number,limit:number){return this.repo.conversations(userId,page,limit);}
  quotas(userId:string|null){return this.repo.quotas(userId);}
  usage(userId:string,from:Date,to:Date){return this.repo.usageSummary(userId,from,to);}
  setQuota(userId:string|null,providerId:string|null,rpm:number|null,rpd:number|null,monthly:string|null){return this.repo.upsertQuota(userId,providerId,rpm,rpd,monthly);}
  async deactivateQuota(id:string){if(!await this.repo.deactivateQuota(id))throw new AiServiceError('QUOTA_NOT_FOUND','Quota policy was not found');return {success:true};}
  async conversation(userId:string,id:string){const c=await this.repo.conversation(id,userId);if(!c)throw new AiServiceError('CONVERSATION_NOT_FOUND','Conversation was not found');return c;}
  async renameConversation(userId:string,id:string,title:string){const c=await this.repo.renameConversation(id,userId,title.trim());if(!c)throw new AiServiceError('CONVERSATION_NOT_FOUND','Conversation was not found');return this.repo.conversation(id,userId);}
  async closeConversation(userId:string,id:string){const c=await this.repo.setConversationStatus(id,userId,'ended');if(!c)throw new AiServiceError('CONVERSATION_NOT_FOUND','Conversation was not found');return this.repo.conversation(id,userId);}
  async resumeConversation(userId:string,id:string){const c=await this.repo.setConversationStatus(id,userId,'active');if(!c)throw new AiServiceError('CONVERSATION_NOT_FOUND','Conversation was not found');return this.repo.conversation(id,userId);}
  async deleteConversation(userId:string,id:string){if(!await this.repo.deleteConversation(id,userId))throw new AiServiceError('CONVERSATION_NOT_FOUND','Conversation was not found');return {success:true};}
  deleteAllUserAiData(userId:string){return this.repo.deleteAllUserAiData(userId);}
  usageTimeseries(userId:string,from:Date,to:Date){return this.repo.usageTimeseries(userId,from,to);}
}
