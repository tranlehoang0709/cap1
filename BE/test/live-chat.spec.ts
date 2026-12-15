import { ConfigService } from '@nestjs/config';
import { AiService } from '../src/modules/ai/ai.service';
import { AiProvidersService } from '../src/modules/ai-providers/ai-providers.service';

describe('BE live chat boundary',()=>{
  const token='t'.repeat(43);
  const config=new ConfigService({AI_SERVER_URL:'http://127.0.0.1:8000',AI_SERVER_WEB_TOKEN:token});
  const service=new AiService({} as never,{} as never,config);
  afterEach(()=>jest.restoreAllMocks());
  it('checks the specific robot before forwarding a dashboard pose',async()=>{
    const repo={canPreviewRobot:jest.fn().mockResolvedValueOnce(false).mockResolvedValueOnce(true)};
    const ai=new AiService(repo as never,{} as never,new ConfigService({toolExecution:{serviceToken:token}}));
    const send=jest.spyOn(global,'fetch').mockResolvedValue(Response.json({status:'completed'}));
    await expect(ai.previewRobot('2','4','wave')).rejects.toMatchObject({status:403});
    expect(send).not.toHaveBeenCalled();
    expect(await ai.previewRobot('2','3','thinking')).toEqual({status:'completed'});
    expect(repo.canPreviewRobot).toHaveBeenLastCalledWith('2','3');
    expect(JSON.parse(String(send.mock.calls[0][1]?.body))).toEqual({user_id:'2',device_id:'3',pose:'thinking'});
  });
  it('streams deltas and persists only the full terminal response once',async()=>{
    const repo={persistWebChatTurn:jest.fn().mockResolvedValue('42')};
    const auth={issueToolDelegation:jest.fn().mockResolvedValue({delegation_token:'test'})};
    const svc=new AiService(repo as never,{} as never,
      new ConfigService({WEB_CHAT_AUTO_TOOLS:'false',toolExecution:{serviceToken:'a'.repeat(48)}}),auth as never);
    const deltas:string[]=[];
    const stream=['event: delta\ndata: {"content":"Xin "}','event: delta\ndata: {"content":"chào"}',
      'event: done\ndata: {"content":"Xin chào"}',''].join('\n\n');
    const f=jest.spyOn(globalThis,'fetch').mockResolvedValue(new Response(stream,{headers:{'Content-Type':'text/event-stream'}}));
    const result=await svc.chat('7','Hi',undefined,'42','request-test-stream',chunk=>deltas.push(chunk));
    expect(auth.issueToolDelegation).not.toHaveBeenCalled();
    expect(JSON.parse(f.mock.calls[0][1]?.body as string)).not.toHaveProperty('delegation');
    expect(result.content).toEqual('Xin chào');
    expect(deltas).toEqual(['Xin ','chào']);
    expect(repo.persistWebChatTurn).toHaveBeenCalledTimes(1);
    expect(JSON.parse(f.mock.calls[0][1]?.body as string).stream).toBe(true);
    f.mockResolvedValue(new Response(stream.split('event: done')[0],{headers:{'Content-Type':'text/event-stream'}}));
    await expect(svc.chat('7','Hi',undefined,'42','request-test-failed',()=>{})).rejects.toBeDefined();
    expect(repo.persistWebChatTurn).toHaveBeenCalledTimes(1);
  });
  it.each([['WEB_CHAT_AUTO_TOOLS','auto_tools'],['WEB_CHAT_REQUIRED_TOOLS','required_tools']])(
    'offers only read delegation for %s',async(flag,field)=>{
    const auth={issueToolDelegation:jest.fn().mockResolvedValue({delegation_token:'read-grant'})};
    const svc=new AiService({} as never,{} as never,
      new ConfigService({[flag]:'true',toolExecution:{serviceToken:'a'.repeat(48)}}),auth as never);
    const f=jest.spyOn(globalThis,'fetch').mockResolvedValue(new Response(JSON.stringify({content:'Hello'})));
    await svc.chat('7','Hi',undefined,'42');
    expect(auth.issueToolDelegation.mock.calls).toEqual([['7','schedule.query','web_conv_42']]);
    expect(JSON.parse(f.mock.calls[0][1]?.body as string)).toMatchObject({
      [field]:true,delegation:'read-grant',session_id:'web_conv_42',user_id:'7'});
  });
  it('forwards trusted user ID and returns only safe response fields',async()=>{
    const f=jest.spyOn(globalThis,'fetch').mockResolvedValue(new Response(JSON.stringify({content:'Hello',conversation_id:'11',
      credential:'must-not-leak',usage:{input_tokens:2,output_tokens:3,credential:'must-not-leak'}}),{headers:{'Content-Type':'application/json'}}));
    const result=await service.chat('7','Hi','2');
    expect(result).toEqual({content:'Hello',conversation_id:'11',usage:{input_tokens:2,output_tokens:3}});
    expect(JSON.parse(f.mock.calls[0][1]?.body as string)).toEqual({userId:'7',providerId:'2',content:'Hi'});
    expect(JSON.stringify(result)).not.toContain('must-not-leak');
  });
  it('forwards conversationId for multi-turn continuation and resolves provider when omitted',async()=>{
    const repo={providers:jest.fn().mockResolvedValue([{id:'3',code:'LOCAL',is_enabled:true}])};
    const svc=new AiService(repo as never,{} as never,config);
    const f=jest.spyOn(globalThis,'fetch').mockResolvedValue(new Response(JSON.stringify({content:'Next turn',conversation_id:'11',
      usage:{input_tokens:5,output_tokens:4}}),{headers:{'Content-Type':'application/json'}}));
    const result=await svc.chat('7','Continue please',undefined,'11');
    expect(result).toEqual({content:'Next turn',conversation_id:'11',usage:{input_tokens:5,output_tokens:4}});
    expect(JSON.parse(f.mock.calls[0][1]?.body as string)).toEqual({userId:'7',providerId:'3',content:'Continue please',conversationId:'11'});
  });
  it('propagates quota denial without provider retries',async()=>{
    const f=jest.spyOn(globalThis,'fetch').mockResolvedValue(new Response('{}',{status:429}));
    await expect(service.chat('7','Hi','2')).rejects.toMatchObject({status:429});
    expect(f).toHaveBeenCalledTimes(1);
  });
  it('normalizes unavailable AI Server without exposing exceptions',async()=>{
    jest.spyOn(globalThis,'fetch').mockRejectedValue(new Error('private-token-value'));
    await expect(service.chat('7','Hi','2')).rejects.toMatchObject({code:'AI_PIPELINE_UNAVAILABLE'});
  });
  it('accepts private LAN HTTP AI Server origin for two-machine deployment',async()=>{
    const lanConfig=new ConfigService({AI_SERVER_URL:'http://192.168.1.50:8001',AI_SERVER_WEB_TOKEN:token});
    const lanService=new AiService({} as never,{} as never,lanConfig);
    jest.spyOn(globalThis,'fetch').mockResolvedValue(new Response(JSON.stringify({content:'LAN reply',conversation_id:'12',
      usage:{input_tokens:3,output_tokens:4}}),{headers:{'Content-Type':'application/json'}}));
    await expect(lanService.chat('7','Hi','1')).resolves.toEqual({content:'LAN reply',conversation_id:'12',usage:{input_tokens:3,output_tokens:4}});
  });
});

describe('turn persistence requires committed real usage',()=>{
  function setup(){
    const tx={users:{findByIdForUpdate:jest.fn().mockResolvedValue({status:'active',email_verified_at:new Date()}),findUserRoles:jest.fn().mockResolvedValue([{code:'USER'}])},
      rows:jest.fn(),ownership:{verifyDeviceOwnership:jest.fn().mockResolvedValue({id:'42'})}};
    const repo={transaction:jest.fn(async(work)=>work(tx))};
    return {tx,service:new AiProvidersService(repo as never,{} as never,new ConfigService())};
  }
  const body={userId:'7',sessionId:'12',requestId:'r'.repeat(16),content:'Hi',response:'Hello'};
  it('accepts the provider ID only for assistant message persistence', async () => {
    const {tx, service} = setup();
    const message = {userId:'7', sessionId:'12', content:'Hello', providerId:'2'};
    await expect(service.recordUserMessage(message)).rejects.toMatchObject({status:400});
    expect(tx.rows).not.toHaveBeenCalled();
    tx.rows.mockResolvedValueOnce([{conversationId:'11', status:'active', deviceId:null}])
      .mockResolvedValueOnce([{save:1}]).mockResolvedValueOnce([]).mockResolvedValueOnce([]);
    await expect(service.recordAssistantMessage(message)).resolves.toMatchObject({recorded:true});
    expect(tx.rows.mock.calls.find(([sql]) => sql.startsWith('INSERT INTO messages'))?.[1])
      .toEqual(['11', 'assistant', 'Hello', '2']);
  });
  it('refuses messages before usage settlement',async()=>{
    const {tx,service}=setup();tx.rows.mockResolvedValueOnce([{conversationId:'11',status:'active',deviceId:null}]).mockResolvedValueOnce([]);
    await expect(service.completeTurn(body)).rejects.toThrow('USAGE_NOT_SETTLED');
    expect(tx.rows.mock.calls.some(c=>c[0].startsWith('INSERT'))).toBe(false);
  });
  it('writes user/assistant messages once after success and closes the session',async()=>{
    const {tx,service}=setup();tx.rows.mockResolvedValueOnce([{conversationId:'11',status:'active',deviceId:null}]).mockResolvedValueOnce([{providerId:'2'}]).mockResolvedValueOnce([{save:1}]).mockResolvedValue([]);
    await expect(service.completeTurn(body)).resolves.toEqual({conversationId:'11',sessionId:'12',saved:true});
    expect(tx.rows.mock.calls.filter(c=>c[0].startsWith('INSERT INTO messages'))).toHaveLength(2);
    expect(tx.rows.mock.calls.filter(c=>c[0].startsWith('INSERT INTO audit_logs'))).toHaveLength(2);
  });
  it('honors disabled history without persisting message content',async()=>{
    const {tx,service}=setup();tx.rows.mockResolvedValueOnce([{conversationId:'11',status:'active',deviceId:null}]).mockResolvedValueOnce([{providerId:'2'}]).mockResolvedValueOnce([{save:0}]).mockResolvedValue([]);
    await expect(service.completeTurn(body)).resolves.toMatchObject({saved:false});
    expect(tx.rows.mock.calls.some(c=>c[0].startsWith('INSERT INTO messages'))).toBe(false);
  });
  it('replays identical completed turns without duplicate message writes',async()=>{
    const {tx,service}=setup();tx.rows.mockResolvedValueOnce([{conversationId:'11',status:'completed',deviceId:null}]).mockResolvedValueOnce([{providerId:'2'}]).mockResolvedValueOnce([{save:1}]).mockResolvedValueOnce([{role:'user',content:'Earlier'},{role:'assistant',content:'Earlier reply'},{role:'user',content:'Hi'},{role:'assistant',content:'Hello'}]);
    await expect(service.completeTurn(body)).resolves.toMatchObject({saved:true});
    expect(tx.rows.mock.calls.some(c=>c[0].startsWith('INSERT'))).toBe(false);
  });
  it('starts a multi-turn continuation on an existing web conversation and loads history',async()=>{
    const {tx,service}=setup();
    tx.rows
      .mockResolvedValueOnce([{id:'11',userId:'7',deviceId:null,channel:'web',status:'active',deletedAt:null}])
      .mockResolvedValueOnce([{role:'user',content:'First question'},{role:'assistant',content:'Hello there'}])
      .mockResolvedValueOnce([])
      .mockResolvedValueOnce([{id:'15'}]);
    const res=await service.startTurn({userId:'7',channel:'web',conversationId:'11'});
    expect(res).toEqual({
      conversationId:'11',
      sessionId:'15',
      history:[{role:'user',content:'First question'},{role:'assistant',content:'Hello there'}],
    });
  });
  it('rejects continuing a closed or deleted conversation',async()=>{
    const {tx,service}=setup();
    tx.rows.mockResolvedValueOnce([{id:'11',userId:'7',deviceId:null,channel:'web',status:'ended',deletedAt:null}]);
    await expect(service.startTurn({userId:'7',channel:'web',conversationId:'11'})).rejects.toMatchObject({status:409});
  });
  it.each([{userId:'8',deviceId:null,channel:'web'},{userId:'7',deviceId:'42',channel:'robot'}])('rejects continuing mismatched owner/device/channel %j',async row=>{
    const {tx,service}=setup();
    tx.rows.mockResolvedValueOnce([{id:'11',...row,status:'active',deletedAt:null}]);
    await expect(service.startTurn({userId:'7',channel:'web',conversationId:'11'})).rejects.toMatchObject({status:403});
  });
});

const officialLive=process.env.AIVA_31L391_LIVE==='true'?describe:describe.skip;
officialLive('31L39.1 official service/Gemma/MySQL conversation acceptance',()=>{
  it('keeps two real turns, reload context, lifecycle and request replay isolated',async()=>{
    require('dotenv').config({quiet:true});
    const {createPool}=require('mysql2/promise');
    const {randomUUID}=require('node:crypto');
    const {writeFileSync,mkdirSync}=require('node:fs');
    const {join}=require('node:path');
    const runtime=require('../src/config/configuration').default();
    if(runtime.database.name!=='aiva_iot'||runtime.database.port!==3306)throw new Error('Official V9 database required');
    const pool=createPool({host:runtime.database.host,port:runtime.database.port,user:runtime.database.user,password:runtime.database.password,database:runtime.database.name,timezone:'Z',supportBigNumbers:true,bigNumberStrings:true,connectionLimit:4});
    const {AiRepository}=require('../src/modules/ai/ai.repository');
    const {AuthRepository}=require('../src/modules/auth/auth.repository');
    const {AuthService}=require('../src/modules/auth/auth.service');
    const {UsersService}=require('../src/modules/users/users.service');
    const {UsersRepository}=require('../src/modules/users/users.repository');
    const {JwtService}=require('@nestjs/jwt');
    const {SecretCipherService}=require('../src/common/crypto/secret-cipher.service');
    const config=new ConfigService({...process.env,...runtime});
    const repo=new AiRepository(pool);
    const auth=new AuthService(new AuthRepository(pool),new UsersService(new UsersRepository(pool)),new JwtService(),config);
    const svc=new AiService(repo,new SecretCipherService(config),config,auth);
    const firstId=randomUUID(),secondId=randomUUID();
    const evidence:any={level:'PASS_INTEGRATION_REAL_GEMMA_WORKFLOW_MYSQL_NOT_BROWSER_OR_DEVICE_E2E',source:'automated fixture',turns:[]};
    let conv:string|undefined;
    try{
      await expect(repo.validateWebConversation('2','476')).rejects.toMatchObject({code:'CONVERSATION_NOT_FOUND'});
      const failed=jest.spyOn(globalThis,'fetch').mockResolvedValueOnce(new Response(null,{status:429}));
      try {
        await expect(svc.chat('2','Xin chào. Tôi đang đọc sách về thiên văn.',undefined,undefined,firstId)).rejects.toMatchObject({status:429});
      } finally {failed.mockRestore();}
      const [attempts]=await pool.execute("SELECT action,JSON_UNQUOTE(JSON_EXTRACT(metadata,'$.conversation_id')) conv FROM audit_logs WHERE actor_user_id=2 AND entity_type='web_chat' AND entity_id=? ORDER BY id",[firstId]);
      expect(attempts.map((row:any)=>row.action)).toEqual(['chat.request.started','chat.request.failed']);
      const started=Date.now();
      const first=await svc.chat('2','Xin chào. Tôi đang đọc sách về thiên văn.',undefined,undefined,firstId);
      conv=String(first.conversation_id);
      expect(conv).toBe(attempts[0].conv);
      expect(conv).toMatch(/^[1-9]\d*$/);
      evidence.turns.push({input:'Xin chào. Tôi đang đọc sách về thiên văn.',response:first.content,latency_ms:Date.now()-started,request_id:firstId});
      const t2=Date.now();
      const second=await svc.chat('2','Trong lượt trước tôi đang đọc sách về chủ đề gì?',undefined,conv,secondId);
      expect(second.conversation_id).toBe(conv);
      expect(second.content.toLocaleLowerCase('vi')).toContain('thiên văn');
      evidence.turns.push({input:'Trong lượt trước tôi đang đọc sách về chủ đề gì?',response:second.content,latency_ms:Date.now()-t2,request_id:secondId});
      const replay=await svc.chat('2','Trong lượt trước tôi đang đọc sách về chủ đề gì?',undefined,conv,secondId);
      expect(replay.content).toBe(second.content);
      expect((replay as any).replay).toBe(true);
      await expect(svc.chat('2','Different request content',undefined,conv,secondId)).rejects.toMatchObject({status:409});
      await expect(svc.chat('5','hello',undefined,conv,randomUUID())).rejects.toMatchObject({code:'CONVERSATION_NOT_FOUND'});
      await svc.closeConversation('2',conv!);
      await expect(svc.chat('2','hello',undefined,conv,randomUUID())).rejects.toMatchObject({status:409});
      await svc.resumeConversation('2',conv!);
      const [messages]=await pool.execute('SELECT id,role,content FROM messages WHERE conversation_id=? ORDER BY id',[conv]);
      expect(messages.map((m:any)=>m.role)).toEqual(['user','assistant','user','assistant']);
      evidence.conversation_id=conv;evidence.messages=messages;
      await svc.renameConversation('2',conv!,'[FIXTURE] 31L39.1 two-turn integration');
      await expect(svc.chat('2','hello',undefined,conv,randomUUID())).rejects.toMatchObject({status:409});
      const old=await repo.conversation('476','2');
      expect(old.web_eligible).toBe(false);expect(old.source).toBe('xiaozhi');
      const fixture=await repo.conversation(conv,'2');
      expect(fixture.source).toBe('fixture');expect(fixture.web_eligible).toBe(false);
      const listed=await repo.conversations('2',1,20);
      expect(listed.items.some((r:{source:string})=>r.source==='fixture')).toBe(false);
      expect(listed.items.some((r:{id:string})=>r.id===conv)).toBe(false);
      const dest=join(process.cwd(),'../AI_SERVER/.codex/31l40/chat');mkdirSync(dest,{recursive:true});
      writeFileSync(join(dest,'integration.json'),JSON.stringify(evidence,null,2),'utf8');
      console.log(JSON.stringify(evidence));
    }finally{await pool.end();}
  },180000);
});
