import { BadRequestException, ConflictException, Injectable } from '@nestjs/common';
import { createHash } from 'node:crypto';
import { OwnershipService } from '../devices/ownership.service';
import { authorizationInput } from '../devices/dto/ownership.dto';
import { AiProvidersService } from './ai-providers.service';
import { AITransaction } from './ai-providers.repository';
import { objectInput, text, id } from './ai.dto';
import { historyAllowed, validRequestId } from './personal-ai.policy';
import { PersonalAssistantService } from '../personal-assistant/personal-assistant.service';

@Injectable()
export class PersonalAIService {
  constructor(private readonly ai: AiProvidersService, private readonly ownership: OwnershipService,
    private readonly pa: PersonalAssistantService) {}

  async execute(operation: 'context'|'query'|'turn'|'remember'|'memory-change', body: unknown) {
    const fields = {context: [], query: ['kind','page','search','from','to','incomplete'],
      turn: ['requestId','content','response','conversationId','historyEligible'], remember: ['requestId','content','consent'],
      'memory-change':['requestId','content','consent','memoryId','action']}[operation];
    const input = objectInput(body, ['deviceUid','credential','expectedOwnerUserId', ...fields]);
    const proof = authorizationInput({deviceUid: input.deviceUid, credential: input.credential});
    // Contract flag and service guard are required independently of this proof.
    await this.ownership.authorizeDeviceConnection(proof);
    return this.ai.database(async tx => {
      // Recheck under the same locked device transaction as the read/write.
      const owner = await this.ownership.validateAuthorizedDevice(tx.ownership, proof.deviceUid, proof.credential);
      const userId = owner.ownerUserId, deviceId = owner.deviceId;
      if (operation !== 'context' && id(input.expectedOwnerUserId) !== userId) throw new ConflictException('OWNER_CHANGED');
      const row = (await tx.rows<{save:number}>('SELECT save_history AS save FROM privacy_preferences WHERE user_id=? FOR UPDATE', [userId]))[0];
      const save = historyAllowed(row);
      if (operation === 'context') {
        const profile = await tx.profile(userId);
        if (!profile?.preferredProviderId) throw new ConflictException('PROVIDER_REQUIRED');
        const permission = await this.ai.checkProviderPermission(tx,userId,profile.preferredProviderId,profile.preferredLlmModelId);
        if (permission.provider.code !== 'LOCAL') throw new ConflictException('LOCAL_PROVIDER_REQUIRED');
        const conversation = save ? await this.latest(tx,userId,deviceId) : null;
        const history = conversation ? await tx.rows('SELECT role,content FROM (SELECT id,role,content FROM messages WHERE conversation_id=? ORDER BY id DESC LIMIT 20) recent ORDER BY id', [conversation.id]) : [];
        const memory = await this.memories(tx,userId,1);
        return {...owner, profile, modelCode:permission.model.modelCode, saveHistory:save, conversationId:conversation?.id ?? null, history, memory:memory.items, memoryHasMore:memory.hasMore};
      }
      if (operation === 'query') {
        const page = input.page === undefined ? 1 : Number(input.page);
        if (!Number.isSafeInteger(page) || page < 1 || page > 100000) throw new BadRequestException('INVALID_PAGE');
        if (input.kind === 'profile') return {items:[await tx.profile(userId)],hasMore:false};
        if (input.kind === 'memory') return this.memories(tx,userId,page);
        const offset = (page-1)*10;
        if (input.kind === 'history') {
          const search = input.search === '' || input.search === undefined ? '' : text(input.search,300) as string;
          const items = await tx.rows(`SELECT CAST(c.id AS CHAR) conversationId,m.role,m.content,m.created_at FROM messages m JOIN conversations c ON c.id=m.conversation_id WHERE c.user_id=? AND c.deleted_at IS NULL AND (?='' OR LOCATE(?,m.content)>0) ORDER BY m.id DESC LIMIT 11 OFFSET ${offset}`, [userId,search,search]);
          return {items:items.slice(0,10),hasMore:items.length>10,page};
        }
        // Reuse domain services: owner scope and deleted/status filters remain centralized.
        if (input.kind === 'tasks') return input.incomplete === true
          ? this.pa.listIncompleteTasks(userId,{page,limit:10} as never)
          : this.pa.listTasks(userId,{page,limit:10});
        if (input.kind === 'plans') return this.pa.listPlans(userId,{page,limit:10});
        if (input.kind === 'reminders') return this.pa.listReminders(userId,{page,limit:10});
        if (input.kind === 'events') {
          const dates: {from?:string;to?:string} = {};
          for(const key of ['from','to'] as const)if(input[key]!==undefined){
            if(typeof input[key]!=='string'||!/^\d{4}-\d\d-\d\dT/.test(input[key] as string)||!Number.isFinite(Date.parse(input[key] as string)))throw new BadRequestException('INVALID_DATE');
            dates[key]=input[key] as string;
          }
          return this.pa.listEvents(userId,{page,limit:10,...dates});
        }
        throw new BadRequestException('READ_OPERATION_NOT_ALLOWED');
      }
      if (!validRequestId(input.requestId)) throw new BadRequestException('INVALID_REQUEST_ID');
      const content = text(input.content, operation === 'turn' ? 16000 : 4000,false,true) as string;
      const response = operation === 'turn' ? text(input.response,4000,false,true) as string : null;
      if (operation !== 'turn' && input.consent !== true) throw new BadRequestException('CONSENT_REQUIRED');
      const fingerprint = createHash('sha256').update(JSON.stringify([userId,operation,content,response,input.conversationId ?? null,input.memoryId??null,input.action??null])).digest('hex');
      const prior = (await tx.rows<{fingerprint:string;result_json:unknown}>('SELECT fingerprint,result_json FROM personal_ai_receipts WHERE device_id=? AND request_id=? AND operation=? FOR UPDATE',[deviceId,input.requestId,operation]))[0];
      if (prior) {
        if (prior.fingerprint !== fingerprint) throw new ConflictException('IDEMPOTENCY_CONFLICT');
        return typeof prior.result_json === 'string' ? JSON.parse(prior.result_json) : prior.result_json;
      }
      let result: Record<string,unknown>;
      if (operation === 'memory-change') {
        const memoryId=id(input.memoryId);
        const memory=(await tx.rows<{id:string}>('SELECT id FROM personal_memories WHERE id=? AND user_id=? AND deleted_at IS NULL AND consent_revoked_at IS NULL FOR UPDATE',[memoryId,userId]))[0];
        if(!memory)throw new ConflictException('MEMORY_NOT_AVAILABLE');
        if(input.action==='delete'){
          await tx.rows('UPDATE personal_memories SET consent_revoked_at=UTC_TIMESTAMP(),deleted_at=UTC_TIMESTAMP() WHERE id=? AND user_id=?',[memoryId,userId]);
        } else if(input.action==='update'){
          await tx.rows('UPDATE personal_memories SET content=?,consented_at=UTC_TIMESTAMP(),updated_at=UTC_TIMESTAMP() WHERE id=? AND user_id=? AND deleted_at IS NULL AND consent_revoked_at IS NULL',[content,memoryId,userId]);
        } else throw new BadRequestException('MEMORY_ACTION_NOT_ALLOWED');
        result={saved:true,memoryId,action:input.action};
      } else if (operation === 'remember') {
        // Consent is recorded only for this explicitly confirmed memory, never inferred for legacy rows.
        await tx.rows("INSERT INTO personal_memories(user_id,memory_type,content,source,consented_at,created_at,updated_at) VALUES(?,'personal_information',?,'xiaozhi_voice',UTC_TIMESTAMP(),UTC_TIMESTAMP(),UTC_TIMESTAMP())",[userId,content]);
        const memoryId = (await tx.rows<{id:string}>('SELECT CAST(LAST_INSERT_ID() AS CHAR) id'))[0].id;
        result = {saved:true,memoryId};
      } else if (!save || input.historyEligible === false) {
        // No persistent conversation, session or receipt containing text when history is off.
        return {saved:false,conversationId:null};
      } else {
        let conversation = await this.latest(tx,userId,deviceId);
        if (input.conversationId != null) {
          const requested = id(input.conversationId);
          if (!conversation || conversation.id !== requested) throw new ConflictException('CONVERSATION_NO_LONGER_CURRENT');
        }
        if (!conversation) {
          await tx.rows("INSERT INTO conversations(user_id,device_id,channel,status,started_at) VALUES(?,?,'robot','active',UTC_TIMESTAMP())",[userId,deviceId]);
          conversation = (await tx.rows<{id:string}>('SELECT CAST(LAST_INSERT_ID() AS CHAR) id'))[0];
        }
        await tx.rows("INSERT INTO ai_sessions(conversation_id,device_id,status,started_at,ended_at) VALUES(?,?,'completed',UTC_TIMESTAMP(),UTC_TIMESTAMP())",[conversation.id,deviceId]);
        const sessionId = (await tx.rows<{id:string}>('SELECT CAST(LAST_INSERT_ID() AS CHAR) id'))[0].id;
        await tx.rows("INSERT INTO messages(conversation_id,role,content,created_at) VALUES(?,'user',?,UTC_TIMESTAMP()),(?,'assistant',?,UTC_TIMESTAMP())",[conversation.id,content,conversation.id,response]);
        result = {saved:true,conversationId:conversation.id,sessionId};
      }
      await tx.rows('INSERT INTO personal_ai_receipts(device_id,request_id,operation,fingerprint,result_json) VALUES(?,?,?,?,?)',[deviceId,input.requestId,operation,fingerprint,JSON.stringify(result)]);
      return result;
    });
  }
  private async latest(tx:AITransaction,user:string,device:string) {
    return (await tx.rows<{id:string}>("SELECT CAST(id AS CHAR) id FROM conversations WHERE user_id=? AND device_id=? AND channel='robot' AND status='active' AND deleted_at IS NULL ORDER BY id DESC LIMIT 1 FOR UPDATE",[user,device]))[0] ?? null;
  }
  private async memories(tx:AITransaction,user:string,page:number) {
    const items = await tx.rows(`SELECT CAST(m.id AS CHAR) id,m.memory_type,m.content FROM personal_memories m WHERE m.user_id=? AND m.consented_at IS NOT NULL AND m.consent_revoked_at IS NULL AND m.deleted_at IS NULL AND (m.expires_at IS NULL OR m.expires_at>UTC_TIMESTAMP()) ORDER BY m.id DESC LIMIT 11 OFFSET ${(page-1)*10}`,[user]);
    return {items:items.slice(0,10),hasMore:items.length>10,page};
  }
}
