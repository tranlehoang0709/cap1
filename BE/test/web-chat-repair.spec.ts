import { ConfigService } from '@nestjs/config';
import { AiService } from '../src/modules/ai/ai.service';

describe('web chat terminal failure handling',()=>{
  afterEach(()=>jest.restoreAllMocks());
  function setup(){
    const repo={getWebPersonalizationContext:jest.fn().mockResolvedValue({saveHistory:true,memories:[],profile:null}),
      beginWebChatRequest:jest.fn().mockResolvedValue({conversationId:'8',reply:null}),
      webChatHistory:jest.fn().mockResolvedValue([]),failWebChatRequest:jest.fn().mockResolvedValue(undefined)};
    const auth={issueToolDelegation:jest.fn().mockResolvedValue({delegation_token:'opaque'})};
    const config=new ConfigService({toolExecution:{serviceToken:'t'.repeat(43)}});
    return {repo,auth,svc:new AiService(repo as never,{} as never,config,auth as never)};
  }
  it.each([
    ['SEMANTIC_INTERPRETATION_FAILED','AI_INTERPRETATION_FAILED',422],
    ['SCHEDULE_BACKEND_UNAVAILABLE','AI_SCHEDULE_UNAVAILABLE',503],
    ['AI_INFERENCE_UNAVAILABLE','AI_INFERENCE_UNAVAILABLE',503],
  ])('records explicit rejection %s as failed without locking later turns',async(detail,code,status)=>{
    const {repo,svc}=setup();
    jest.spyOn(globalThis,'fetch').mockResolvedValue(new Response(JSON.stringify({detail}),{status:Number(status)}));
    await expect(svc.chat('7','hôm nay tôi có lịch gì',undefined,undefined,'request-id-123456')).rejects.toMatchObject({status:Number(status)});
    expect(repo.failWebChatRequest).toHaveBeenCalledWith('7','request-id-123456','8',code);
  });
  it('releases a claimed request when delegation fails before dispatch',async()=>{
    const {repo,auth,svc}=setup();
    auth.issueToolDelegation.mockRejectedValue(new Error('delegation unavailable'));
    const fetch=jest.spyOn(globalThis,'fetch');
    await expect(svc.chat('7','hello',undefined,undefined,'request-id-123456')).rejects.toMatchObject({code:'AI_PIPELINE_UNAVAILABLE'});
    expect(fetch).not.toHaveBeenCalled();
    expect(repo.failWebChatRequest).toHaveBeenCalledWith('7','request-id-123456','8','AI_REQUEST_REJECTED');
  });
  it('records an error frame in the middle of a streamed answer as failed',async()=>{
    const {repo,svc}=setup();
    const stream='event: delta\ndata: {"content":"Xin "}\n\nevent: error\ndata: {"error":"provider_error"}\n\n';
    jest.spyOn(globalThis,'fetch').mockResolvedValue(new Response(stream,{headers:{'Content-Type':'text/event-stream'}}));
    await expect(svc.chat('7','hello',undefined,undefined,'request-id-123456',()=>{})).rejects.toMatchObject({status:503});
    expect(repo.failWebChatRequest).toHaveBeenCalledWith('7','request-id-123456','8','AI_INFERENCE_UNAVAILABLE');
  });
  it('keeps transport timeout uncertain and does not permit automatic retry',async()=>{
    const {repo,svc}=setup();
    jest.spyOn(globalThis,'fetch').mockRejectedValue(new Error('timeout'));
    await expect(svc.chat('7','hôm nay tôi có lịch gì',undefined,undefined,'request-id-123456')).rejects.toMatchObject({code:'AI_PIPELINE_UNAVAILABLE'});
    expect(repo.failWebChatRequest).not.toHaveBeenCalled();
  });
});
import { AiRepository } from '../src/modules/ai/ai.repository';

describe('web chat history and failure receipts',()=>{
 it('omits rejected user inputs from the next inference while retaining completed history',async()=>{
   const execute=jest.fn().mockResolvedValueOnce([[{id:'4'}]]).mockResolvedValueOnce([[{id:'3'}]]);
   const repo=new AiRepository({execute} as never);
   jest.spyOn(repo,'conversation').mockResolvedValue({web_eligible:true,messages:[
     {id:'1',role:'user',content:'hello'},{id:'2',role:'assistant',content:'Xin chào'},
     {id:'3',role:'user',content:'failed question'},{id:'4',role:'user',content:'current question'},
   ]} as never);
   await expect(repo.webChatHistory('7','8','current-request')).resolves.toEqual([
     {role:'user',content:'hello'},{role:'assistant',content:'Xin chào'},
   ]);
 });
 it('writes only an owner/conversation-bound, non-duplicate failure receipt',async()=>{
   const execute=jest.fn().mockResolvedValue([[]]);
   const connection={execute,query:jest.fn(),beginTransaction:jest.fn(),commit:jest.fn(),rollback:jest.fn(),release:jest.fn()};
   const repo=new AiRepository({getConnection:jest.fn().mockResolvedValue(connection)} as never);
   await repo.failWebChatRequest('7','request-id','8','AI_SCHEDULE_UNAVAILABLE');
   const [sql,values]=execute.mock.calls[1];
   expect(sql).toContain("v.user_id=?");expect(sql).toContain('v.device_id IS NULL');
   expect(sql).toContain("b.action IN ('chat.request.completed','chat.request.failed')");
   expect(values).toEqual(['7','request-id','8','AI_SCHEDULE_UNAVAILABLE','7','request-id','8','7']);
   expect(connection.commit).toHaveBeenCalled();expect(connection.rollback).not.toHaveBeenCalled();
 });
});
