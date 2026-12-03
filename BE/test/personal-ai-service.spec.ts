import { PersonalAIService } from '../src/modules/ai-providers/personal-ai.service';

describe('Personal AI proof-scoped transaction contract (mock DB, not MySQL proof)', () => {
  let service: PersonalAIService;
  let receipts: Map<string, any>, messages: any[], save: number|undefined;
  let owner: string;
  const input = () => ({deviceUid:'robot',credential:'a'.repeat(43),expectedOwnerUserId:'1'});
  beforeEach(() => {
    receipts=new Map(); messages=[]; save=undefined; owner='1';
    const tx:any={ownership:{}, profile:async()=>({preferredProviderId:'1',preferredLlmModelId:'1'}),
      rows:jest.fn(async(sql:string,args:any[]=[])=>{
        if(sql.includes('save_history AS save'))return save===undefined?[]:[{save}];
        if(sql.startsWith('SELECT CAST(id AS CHAR) id FROM conversations'))return [{id:'7'}];
        if(sql.startsWith('SELECT fingerprint'))return receipts.has(args[1])?[receipts.get(args[1])]:[];
        if(sql.startsWith('INSERT INTO personal_ai_receipts')){receipts.set(args[1],{fingerprint:args[3],result_json:args[4]});return [];}
        if(sql.startsWith('INSERT INTO messages')){messages.push(args);return [];}
        if(sql.includes('LAST_INSERT_ID'))return [{id:'8'}];
        return [];
      })};
    const ai:any={database:async(fn:any)=>fn(tx),checkProviderPermission:async()=>({provider:{code:'LOCAL'},model:{modelCode:'gemma4:12b'}})};
    const ownership:any={authorizeDeviceConnection:async()=>({}),validateAuthorizedDevice:async()=>({ownerUserId:owner,deviceId:'2'})};
    service=new PersonalAIService(ai,ownership,{} as never);
  });
  it('saves 12 identical-content turns separately and replay does not append',async()=>{
    for(let i=0;i<12;i++) await service.execute('turn',{...input(),requestId:'request_'+String(i).padStart(16,'0'),content:'same',response:'same'});
    expect(messages).toHaveLength(12);
    await service.execute('turn',{...input(),requestId:'request_'+String(0).padStart(16,'0'),content:'same',response:'same'});
    expect(messages).toHaveLength(12);
  });
  it('rejects changed payload for an existing request',async()=>{
    const data={...input(),requestId:'a'.repeat(32),content:'x',response:'y'};
    await service.execute('turn',data);
    await expect(service.execute('turn',{...data,content:'different'})).rejects.toThrow('IDEMPOTENCY_CONFLICT');
  });
  it('does not create persistent rows when privacy is off',async()=>{
    save=0;
    expect(await service.execute('turn',{...input(),requestId:'a'.repeat(32),content:'x',response:'y'})).toEqual({saved:false,conversationId:null});
    expect(messages).toHaveLength(0);expect(receipts.size).toBe(0);
  });
  it('rejects owner changed after voice confirmation',async()=>{
    owner='9';
    await expect(service.execute('remember',{...input(),requestId:'a'.repeat(32),content:'x',consent:true})).rejects.toThrow('OWNER_CHANGED');
  });
  it('rejects consent false and unknown query kinds',async()=>{
    await expect(service.execute('remember',{...input(),requestId:'a'.repeat(32),content:'x',consent:false})).rejects.toThrow('CONSENT_REQUIRED');
    await expect(service.execute('query',{...input(),kind:'DELETE FROM users'})).rejects.toThrow('READ_OPERATION_NOT_ALLOWED');
  });
  it('rejects caller-supplied userId',async()=>{
    await expect(service.execute('query',{...input(),userId:'9',kind:'tasks'})).rejects.toThrow();
  });
  it('does not backfill a turn captured while history was off',async()=>{
    save=1;
    const result=await service.execute('turn',{...input(),requestId:'b'.repeat(32),content:'off-period',response:'answer',historyEligible:false});
    expect(result).toEqual({saved:false,conversationId:null});
    expect(messages).toHaveLength(0);
  });
});
