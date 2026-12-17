import { ConflictException, Inject, Injectable } from '@nestjs/common';
import { Pool, PoolConnection, ResultSetHeader, RowDataPacket } from 'mysql2/promise';
import { lockUserDevices, requireApprovedRobot, ownedConversationHistory } from '../devices/assignment-access';
import { MYSQL_POOL } from '../../database/database.constants';
import { OwnershipTransaction } from '../devices/ownership.repository';
import { AiServiceError } from './ai.errors';
import { createHash } from 'node:crypto';
const historySourceProjection=`COALESCE((SELECT JSON_UNQUOTE(JSON_EXTRACT(a.metadata,'$.source')) FROM audit_logs a
  WHERE a.actor_user_id=c.user_id AND a.action='ai.conversation.opened' AND a.entity_type='conversation' AND a.entity_id=CAST(c.id AS CHAR)
  ORDER BY a.id DESC LIMIT 1),'unknown') AS capture_source`;

@Injectable()
export class AiRepository {
  constructor(@Inject(MYSQL_POOL) private readonly pool: Pool) {}
  async providers() { const [rows] = await this.pool.execute<ProviderRow[]>('SELECT id, code, name, is_enabled, health_status FROM ai_providers ORDER BY code'); return rows.map(provider); }
  async models(providerId:string){const [rows]=await this.pool.execute<RowDataPacket[]>('SELECT id,provider_id,model_code,capability,is_enabled FROM ai_models WHERE provider_id=? ORDER BY capability,model_code',[providerId]);return rows.map((r)=>({id:String(r.id),provider_id:String(r.provider_id),model_code:r.model_code,capability:r.capability,is_enabled:Boolean(r.is_enabled)}));}
  async allModels(){const [rows]=await this.pool.execute<RowDataPacket[]>('SELECT id,provider_id,model_code,capability,is_enabled FROM ai_models ORDER BY provider_id,capability,model_code');return rows.map(model);}
  async createModel(providerId:string,modelCode:string,capability:string,enabled:boolean){const[r]=await this.pool.execute<ResultSetHeader>('INSERT INTO ai_models(provider_id,model_code,capability,is_enabled) VALUES(?,?,?,?)',[providerId,modelCode,capability,enabled]);return this.model(String(r.insertId));}
  async updateModel(id:string,input:{model_code?:string;is_enabled?:boolean}){const fields:string[]=[],values:(string|boolean)[]=[];if(input.model_code!==undefined){fields.push('model_code=?');values.push(input.model_code);}if(input.is_enabled!==undefined){fields.push('is_enabled=?');values.push(input.is_enabled);}if(!fields.length)return null;values.push(id);const[r]=await this.pool.execute<ResultSetHeader>(`UPDATE ai_models SET ${fields.join(',')} WHERE id=?`,values);return r.affectedRows?this.model(id):null;}
  async model(id:string){const[rows]=await this.pool.execute<RowDataPacket[]>('SELECT id,provider_id,model_code,capability,is_enabled FROM ai_models WHERE id=? LIMIT 1',[id]);return rows[0]?model(rows[0]):null;}
  async compatibleModel(id:string,providerId:string){const[rows]=await this.pool.execute<RowDataPacket[]>('SELECT id FROM ai_models WHERE id=? AND provider_id=? AND capability=\'llm\' AND is_enabled=1 LIMIT 1',[id,providerId]);return !!rows[0];}
  async provider(id: string) { const [rows] = await this.pool.execute<ProviderRow[]>('SELECT id, code, name, is_enabled, health_status FROM ai_providers WHERE id = ? LIMIT 1', [id]); return rows[0] ? provider(rows[0]) : null; }
  async setProvider(id: string, enabled: boolean, health: string | null) { await this.pool.execute('UPDATE ai_providers SET is_enabled = ?, health_status = ? WHERE id = ?', [enabled, health, id]); return this.provider(id); }
  private async transaction<T>(work:(c:PoolConnection)=>Promise<T>):Promise<T> {
    const c=await this.pool.getConnection();
    try {
      await c.query('SET TRANSACTION ISOLATION LEVEL READ COMMITTED');
      await c.beginTransaction();
      const result=await work(c);await c.commit();return result;
    } catch(error){await c.rollback();throw error;} finally{c.release();}
  }
  async canPreviewRobot(userId:string,deviceId:string) {
    return this.transaction(async c=>{
      await requireApprovedRobot(this.pool,c,userId);
      return !!await new OwnershipTransaction(this.pool,c).verifyDeviceOwnership(userId,deviceId);
    });
  }
  private async readProfile(c:PoolConnection,userId:string) {
    const [rows]=await c.execute<ProfileRow[]>(`SELECT p.user_id,p.assistant_name,p.system_prompt,p.language_code,p.voice_code,
      p.preferred_provider_id,p.preferred_llm_model_id,p.updated_at FROM ai_profiles p WHERE p.user_id=? LIMIT 1`,[userId]);
    return rows[0] ?? null;
  }
  async profile(userId:string) {
    return this.transaction(async c=>{
      await requireApprovedRobot(this.pool,c,userId);
      return this.readProfile(c,userId);
    });
  }
  async upsertProfile(userId:string,data:ProfileInput) {
    return this.transaction(async c=>{
      await requireApprovedRobot(this.pool,c,userId);
      await c.execute(`INSERT INTO ai_profiles (user_id,assistant_name,system_prompt,language_code,voice_code,preferred_provider_id,preferred_llm_model_id,updated_at)
        VALUES (?,?,?,?,?,?,?,CURRENT_TIMESTAMP) ON DUPLICATE KEY UPDATE assistant_name=VALUES(assistant_name),system_prompt=VALUES(system_prompt),language_code=VALUES(language_code),voice_code=VALUES(voice_code),preferred_provider_id=VALUES(preferred_provider_id),preferred_llm_model_id=VALUES(preferred_llm_model_id),updated_at=CURRENT_TIMESTAMP`,
        [userId,data.assistant_name,data.system_prompt,data.language_code,data.voice_code,data.preferred_provider_id,data.preferred_llm_model_id]);
      return this.readProfile(c,userId);
    });
  }
  async createCredential(providerId: string, userId: string, label: string, encrypted: string, hint: string) {
    const [r] = await this.pool.execute<ResultSetHeader>(`INSERT INTO api_credentials (provider_id,owner_scope,owner_user_id,label,secret_ciphertext,secret_hint,is_active,created_at) VALUES (?,'USER',?,?,?,?,1,CURRENT_TIMESTAMP)`, [providerId,userId,label,encrypted,hint]); return String(r.insertId);
  }
  async replaceCredential(id:string,userId:string,label:string,encrypted:string,hint:string){const[r]=await this.pool.execute<ResultSetHeader>(`UPDATE api_credentials SET label=?,secret_ciphertext=?,secret_hint=? WHERE id=? AND owner_scope='USER' AND owner_user_id=? AND is_active=1 AND revoked_at IS NULL`,[label,encrypted,hint,id,userId]);if(r.affectedRows!==1)return null;const[rows]=await this.pool.execute<RowDataPacket[]>('SELECT id,provider_id,label,is_active FROM api_credentials WHERE id=? AND owner_scope=\'USER\' AND owner_user_id=? LIMIT 1',[id,userId]);const row=rows[0];return row?{id:String(row.id),provider_id:String(row.provider_id),label:row.label,is_active:Boolean(row.is_active)}:null;}
  async listCredentials(userId: string) { const [rows] = await this.pool.execute<CredentialRow[]>(`SELECT id,provider_id,label,secret_hint,is_active,created_at,revoked_at FROM api_credentials WHERE owner_scope='USER' AND owner_user_id=? ORDER BY created_at DESC`,[userId]); return rows.map(credential); }
  async listSystemCredentials() { const [rows] = await this.pool.execute<CredentialRow[]>(`SELECT id,provider_id,label,secret_hint,is_active,created_at,revoked_at FROM api_credentials WHERE owner_scope='SYSTEM' ORDER BY created_at DESC`); return rows.map(credential); }
  async createSystemCredential(providerId:string,label:string,encrypted:string,hint:string){const[r]=await this.pool.execute<ResultSetHeader>(`INSERT INTO api_credentials(provider_id,owner_scope,owner_user_id,label,secret_ciphertext,secret_hint,is_active,created_at) VALUES(?,'SYSTEM',NULL,?,?,?,1,CURRENT_TIMESTAMP)`,[providerId,label,encrypted,hint]);return String(r.insertId);}
  async revokeSystemCredential(id:string){const[r]=await this.pool.execute<ResultSetHeader>(`UPDATE api_credentials SET is_active=0,revoked_at=CURRENT_TIMESTAMP WHERE id=? AND owner_scope='SYSTEM' AND revoked_at IS NULL`,[id]);return r.affectedRows===1;}
  async revokeCredential(id: string,userId: string) { const [r] = await this.pool.execute<ResultSetHeader>(`UPDATE api_credentials SET is_active=0,revoked_at=CURRENT_TIMESTAMP WHERE id=? AND owner_scope='USER' AND owner_user_id=? AND revoked_at IS NULL`,[id,userId]); return r.affectedRows === 1; }
  async providerEnabled(id: string) { const [rows] = await this.pool.execute<ProviderRow[]>('SELECT id,code,name,is_enabled,health_status FROM ai_providers WHERE id=? LIMIT 1',[id]); return rows[0] ? provider(rows[0]) : null; }
  async quota(userId: string, providerId: string) { const [rows] = await this.pool.execute<QuotaRow[]>(`SELECT requests_per_minute,requests_per_day,tokens_per_month FROM quota_policies WHERE is_active=1 AND (user_id=? OR user_id IS NULL) AND (provider_id=? OR provider_id IS NULL) ORDER BY user_id IS NULL,provider_id IS NULL,id DESC`,[userId,providerId]); return rows[0] ?? null; }
  async quotas(userId: string | null) { const [rows] = await this.pool.execute<QuotaPolicyRow[]>(`SELECT id,user_id,provider_id,requests_per_minute,requests_per_day,tokens_per_month,is_active,created_at,updated_at FROM quota_policies WHERE (? IS NULL OR user_id=?) ORDER BY updated_at DESC`,[userId,userId]); return rows.map((r)=>({...r,id:String(r.id),user_id:r.user_id===null?null:String(r.user_id),provider_id:r.provider_id===null?null:String(r.provider_id),is_active:Boolean(r.is_active)})); }
  async upsertQuota(userId: string | null, providerId: string | null, rpm: number | null, rpd: number | null, monthly: string | null) {
    const [existing] = await this.pool.execute<RowDataPacket[]>('SELECT id FROM quota_policies WHERE user_id <=> ? AND provider_id <=> ? ORDER BY id DESC LIMIT 1', [userId, providerId]);
    if (existing[0]) {
      await this.pool.execute('UPDATE quota_policies SET requests_per_minute=?,requests_per_day=?,tokens_per_month=?,is_active=1,updated_at=CURRENT_TIMESTAMP WHERE id=?', [rpm, rpd, monthly, existing[0].id]);
    } else {
      await this.pool.execute(`INSERT INTO quota_policies (user_id,provider_id,requests_per_minute,requests_per_day,tokens_per_month,is_active,created_at,updated_at) VALUES (?,?,?,?,?,1,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)`, [userId, providerId, rpm, rpd, monthly]);
    }
    return this.quotas(userId);
  }
  async deactivateQuota(id:string){const[r]=await this.pool.execute<ResultSetHeader>('UPDATE quota_policies SET is_active=0,updated_at=CURRENT_TIMESTAMP WHERE id=? AND is_active=1',[id]);return r.affectedRows===1;}
  async useCount(userId:string,providerId:string, from: Date) { const [rows]=await this.pool.execute<CountRow[]>('SELECT COUNT(*) total FROM usage_records WHERE user_id=? AND provider_id=? AND occurred_at>=? AND status=\'success\'',[userId,providerId,from]); return Number(rows[0]?.total ?? 0); }
  async usageSince(userId:string,providerId:string,from:Date) { const [rows]=await this.pool.execute<UsageRow[]>('SELECT COUNT(*) requests, COALESCE(SUM(input_tokens+output_tokens),0) tokens FROM usage_records WHERE user_id=? AND provider_id=? AND occurred_at>=? AND status=\'success\'',[userId,providerId,from]); return {requests:Number(rows[0]?.requests??0),tokens:Number(rows[0]?.tokens??0)}; }
  async usageSummary(userId:string,from:Date,to:Date){const [rows]=await this.pool.execute<RowDataPacket[]>(`SELECT provider_id,COUNT(*) requests,COALESCE(SUM(input_tokens),0) input_tokens,COALESCE(SUM(output_tokens),0) output_tokens FROM usage_records WHERE user_id=? AND occurred_at>=? AND occurred_at<? GROUP BY provider_id ORDER BY requests DESC`,[userId,from,to]);return rows.map((r)=>({provider_id:String(r.provider_id),requests:Number(r.requests),input_tokens:Number(r.input_tokens),output_tokens:Number(r.output_tokens),tokens:Number(r.input_tokens)+Number(r.output_tokens)}));}
  async createConversation(userId:string,title:string,providerId:string,content:string,response:string) {
    const c=await this.pool.getConnection(); try { await c.beginTransaction(); const [r]=await c.execute<ResultSetHeader>(`INSERT INTO conversations (user_id,channel,title,status,started_at) VALUES (?,'WEB',?,'active',CURRENT_TIMESTAMP)`,[userId,title]); const id=String(r.insertId); await c.execute(`INSERT INTO messages (conversation_id,role,content,created_at) VALUES (?, 'user', ?, CURRENT_TIMESTAMP), (?, 'assistant', ?, CURRENT_TIMESTAMP)`,[id,content,id,response]); await c.execute(`INSERT INTO usage_records (user_id,conversation_id,provider_id,request_kind,input_tokens,output_tokens,status,occurred_at) VALUES (?,?,?,'LLM',?,?, 'success', CURRENT_TIMESTAMP)`,[userId,id,providerId,estimate(content),estimate(response)]); await c.commit(); return this.conversation(id,userId); } catch(e){await c.rollback();throw e;} finally{c.release();}
  }
  async conversation(id:string,userId:string) {
    return this.transaction(async c=>{
      await lockUserDevices(this.pool,c,userId);
      const [rows]=await c.execute<ConversationRow[]>(`SELECT c.id,c.user_id,c.device_id,c.channel,c.title,c.status,c.started_at,c.ended_at,${historySourceProjection}
        FROM conversations c WHERE c.id=? AND c.user_id=? AND c.deleted_at IS NULL AND ${ownedConversationHistory} LIMIT 1`,[id,userId]);
      if(!rows[0])return null;
      const [messages]=await c.execute<MessageRow[]>('SELECT id,role,content,provider_id,created_at FROM messages WHERE conversation_id=? ORDER BY created_at,id',[id]);
      return {...conversation(rows[0]),messages:messages.map(message)};
    });
  }
  async conversations(userId:string,page:number,limit:number) {
    return this.transaction(async c=>{
      await lockUserDevices(this.pool,c,userId);
      const visible=`c.user_id=? AND c.deleted_at IS NULL AND ${ownedConversationHistory}
        AND COALESCE(c.title,'') NOT LIKE '[FIXTURE]%'
        AND NOT EXISTS(SELECT 1 FROM audit_logs f WHERE f.actor_user_id=c.user_id AND f.entity_type='conversation'
          AND f.action='ai.conversation.opened' AND f.entity_id=CAST(c.id AS CHAR) AND JSON_UNQUOTE(JSON_EXTRACT(f.metadata,'$.source'))='fixture')`;
      const [n]=await c.execute<CountRow[]>(`SELECT COUNT(*) total FROM conversations c WHERE ${visible}`,[userId]);
      const [rows]=await c.execute<ConversationRow[]>(`SELECT c.id,c.user_id,c.device_id,c.channel,c.title,c.status,c.started_at,c.ended_at,${historySourceProjection}
        FROM conversations c WHERE ${visible}
        ORDER BY c.started_at DESC,c.id DESC LIMIT ? OFFSET ?`,[userId,limit,(page-1)*limit]);
      return {items:rows.map(conversation),total:Number(n[0]?.total??0)};
    });
  }
  async deleteConversation(id:string,userId:string) {
    return this.transaction(async c=>{
      await lockUserDevices(this.pool,c,userId);
      const [r]=await c.execute<ResultSetHeader>(`UPDATE conversations c SET deleted_at=CURRENT_TIMESTAMP,status='deleted'
        WHERE c.id=? AND c.user_id=? AND c.deleted_at IS NULL AND ${ownedConversationHistory}`,[id,userId]);
      return r.affectedRows===1;
    });
  }
  async renameConversation(id:string,userId:string,title:string){return this.transaction(async c=>{await lockUserDevices(this.pool,c,userId);const [r]=await c.execute<ResultSetHeader>(`UPDATE conversations c SET title=? WHERE c.id=? AND c.user_id=? AND c.deleted_at IS NULL AND ${ownedConversationHistory}`,[title,id,userId]);return r.affectedRows===1;});}
  async setConversationStatus(id:string,userId:string,status:'active'|'ended'){
    const detail=await this.conversation(id,userId);
    if(!detail)return false;
    if(!detail.web_eligible)throw new ConflictException('This conversation is read-only on Website. Start a new Website conversation.');
    return this.transaction(async c=>{await lockUserDevices(this.pool,c,userId);const sql=status==='ended'?`UPDATE conversations c SET status=?,ended_at=CURRENT_TIMESTAMP WHERE c.id=? AND c.user_id=? AND c.deleted_at IS NULL AND ${ownedConversationHistory}`:`UPDATE conversations c SET status=?,ended_at=NULL WHERE c.id=? AND c.user_id=? AND c.deleted_at IS NULL AND ${ownedConversationHistory}`;const [r]=await c.execute<ResultSetHeader>(sql,[status,id,userId]);return r.affectedRows===1;});
  }
  async deleteAllUserAiData(userId:string){return this.transaction(async c=>{await lockUserDevices(this.pool,c,userId);const [conversations]=await c.execute<ResultSetHeader>(`UPDATE conversations c SET deleted_at=CURRENT_TIMESTAMP,status='deleted' WHERE c.user_id=? AND c.deleted_at IS NULL AND ${ownedConversationHistory}`,[userId]);const [keys]=await c.execute<ResultSetHeader>("UPDATE api_credentials SET is_active=0,revoked_at=CURRENT_TIMESTAMP WHERE owner_scope='USER' AND owner_user_id=? AND revoked_at IS NULL",[userId]);return {success:true,deleted_conversations:conversations.affectedRows,revoked_api_keys:keys.affectedRows};});}
  async usageTimeseries(userId:string,from:Date,to:Date){const [rows]=await this.pool.execute<RowDataPacket[]>(`SELECT DATE(occurred_at) AS day,provider_id,COUNT(*) AS requests,COALESCE(SUM(input_tokens),0) AS input_tokens,COALESCE(SUM(output_tokens),0) AS output_tokens FROM usage_records WHERE user_id=? AND occurred_at>=? AND occurred_at<? GROUP BY DATE(occurred_at),provider_id ORDER BY day,provider_id`,[userId,from,to]);return rows.map(r=>({day:r.day,provider_id:String(r.provider_id),requests:Number(r.requests),input_tokens:Number(r.input_tokens),output_tokens:Number(r.output_tokens),tokens:Number(r.input_tokens)+Number(r.output_tokens)}));}

  async getWebPersonalizationContext(userId: string): Promise<{
    profile: { assistant_name: string | null; system_prompt: string | null; language_code: string | null; voice_code: string | null } | null;
    saveHistory: boolean;
    memories: { key: string; value: string; category: string | null }[];
  }> {
    if (!this.pool || typeof this.pool.execute !== 'function') {
      return { profile: null, saveHistory: true, memories: [] };
    }
    let profile: { assistant_name: string | null; system_prompt: string | null; language_code: string | null; voice_code: string | null } | null = null;
    try {
      const [pRows] = await this.pool.execute<RowDataPacket[]>(
        `SELECT assistant_name, system_prompt, language_code, voice_code FROM ai_profiles WHERE user_id = ? LIMIT 1`,
        [userId]
      );
      if (pRows[0]) {
        profile = {
          assistant_name: pRows[0].assistant_name ?? null,
          system_prompt: pRows[0].system_prompt ?? null,
          language_code: pRows[0].language_code ?? null,
          voice_code: pRows[0].voice_code ?? null,
        };
      }
    } catch {
      profile = null;
    }

    let saveHistory = true;
    try {
      const [prefRows] = await this.pool.execute<RowDataPacket[]>(
        `SELECT save_history FROM privacy_preferences WHERE user_id = ? LIMIT 1`,
        [userId]
      );
      if (prefRows[0] && prefRows[0].save_history !== undefined && prefRows[0].save_history !== null) {
        saveHistory = Boolean(Number(prefRows[0].save_history));
      }
    } catch {
      saveHistory = true;
    }

    let memories: { key: string; value: string; category: string | null }[] = [];
    try {
      const [mRows] = await this.pool.execute<RowDataPacket[]>(
        `SELECT memory_key, memory_value, category FROM personal_memories WHERE user_id = ? ORDER BY updated_at DESC, id DESC LIMIT 20`,
        [userId]
      );
      memories = mRows.map((r) => ({
        key: String(r.memory_key),
        value: String(r.memory_value),
        category: r.category === null || r.category === undefined ? null : String(r.category),
      }));
    } catch {
      memories = [];
    }

    return { profile, saveHistory, memories };
  }

  async validateWebConversation(userId: string, conversationId: string): Promise<void> {
    if (!this.pool || typeof this.pool.execute !== 'function') return;
    const [rows] = await this.pool.execute<RowDataPacket[]>(
      `SELECT CAST(c.id AS CHAR) AS id, CAST(c.user_id AS CHAR) AS user_id, c.device_id, LOWER(c.channel) AS channel, c.title, c.status, c.deleted_at,${historySourceProjection}
       FROM conversations c WHERE c.id = ? LIMIT 1`,
      [conversationId]
    );
    const row = rows[0];
    if (
      !row ||
      row.deleted_at !== null ||
      String(row.user_id) !== String(userId) ||
      row.device_id !== null ||
      String(row.channel) !== 'web'
    ) {
      throw new AiServiceError('CONVERSATION_NOT_FOUND', 'Conversation was not found');
    }
    if (row.capture_source==='fixture'||String(row.title ?? '').startsWith('[FIXTURE]')) {
      throw new ConflictException('Test conversations are read-only. Start a new Website conversation.');
    }
    if (String(row.status) === 'ended') {
      throw new ConflictException('CONVERSATION_CLOSED');
    }
  }

  async openWebConversation(userId:string,title:string):Promise<string> {
    const [row]=await this.pool.execute<ResultSetHeader>(`INSERT INTO conversations(user_id,device_id,channel,title,status,started_at)
      VALUES(?,NULL,'WEB',?,'active',UTC_TIMESTAMP())`,[userId,title.slice(0,80)]);
    return String(row.insertId);
  }
  async beginWebChatRequest(userId:string,requestId:string,content:string,conversationId?:string) {
    const fingerprint=createHash('sha256').update(content).digest('hex');
    return this.transaction(async c=>{
      await c.execute('SELECT id FROM users WHERE id=? FOR UPDATE',[userId]);
      const [prior]=await c.execute<RowDataPacket[]>(`SELECT metadata FROM audit_logs WHERE actor_user_id=? AND action='chat.request.started' AND entity_type='web_chat' AND entity_id=? ORDER BY id DESC LIMIT 1`,[userId,requestId]);
      if(prior.length){
        const meta=typeof prior[0].metadata==='string'?JSON.parse(prior[0].metadata):prior[0].metadata;
        if(meta.fingerprint!==fingerprint || conversationId && String(meta.conversation_id)!==conversationId)throw new ConflictException('CHAT_REQUEST_CONFLICT');
        const [saved]=await c.execute<RowDataPacket[]>(`SELECT m.content FROM audit_logs a JOIN messages m ON m.id=JSON_UNQUOTE(JSON_EXTRACT(a.metadata,'$.message_id')) JOIN conversations v ON v.id=m.conversation_id
          WHERE a.actor_user_id=? AND a.action='chat.request.completed' AND a.entity_type='web_chat' AND a.entity_id=? AND v.user_id=? AND v.device_id IS NULL AND LOWER(v.channel)='web' AND v.deleted_at IS NULL`,[userId,requestId,userId]);
        if(!saved.length){
          const [failed]=await c.execute<RowDataPacket[]>("SELECT id FROM audit_logs WHERE actor_user_id=? AND entity_type='web_chat' AND entity_id=? AND action='chat.request.failed' LIMIT 1",[userId,requestId]);
          throw new ConflictException({code:failed.length?'CHAT_REQUEST_FAILED':'CHAT_REQUEST_PENDING_OR_UNKNOWN',message:failed.length?'CHAT_REQUEST_FAILED':'CHAT_REQUEST_PENDING_OR_UNKNOWN'});
        }
        return {conversationId:String(meta.conversation_id),reply:String(saved[0].content)};
      }
      let active=conversationId;
      if(active){
        const [rows]=await c.execute<RowDataPacket[]>(`SELECT c.user_id,c.device_id,c.channel,c.status,c.deleted_at,c.title,${historySourceProjection} FROM conversations c WHERE c.id=? FOR UPDATE`,[active]);
        const r=rows[0];
        if(!r || String(r.user_id)!==userId || r.device_id!==null || String(r.channel).toLowerCase()!=='web' || r.deleted_at!==null)throw new AiServiceError('CONVERSATION_NOT_FOUND','Conversation was not found');
        if(r.status!=='active' || r.capture_source==='fixture'||String(r.title??'').startsWith('[FIXTURE]'))throw new ConflictException('CONVERSATION_READ_ONLY');
        const [inFlight]=await c.execute<RowDataPacket[]>(`SELECT a.id FROM audit_logs a WHERE a.actor_user_id=? AND a.action='chat.request.started' AND JSON_UNQUOTE(JSON_EXTRACT(a.metadata,'$.conversation_id'))=?
          AND NOT EXISTS(SELECT 1 FROM audit_logs b WHERE b.actor_user_id=a.actor_user_id AND b.entity_id=a.entity_id AND b.action IN ('chat.request.completed','chat.request.failed')) LIMIT 1`,[userId,active]);
        if(inFlight.length)throw new ConflictException({code:'CHAT_REQUEST_PENDING_OR_UNKNOWN',message:'CHAT_REQUEST_PENDING_OR_UNKNOWN'});
      }else{
        const [r]=await c.execute<ResultSetHeader>("INSERT INTO conversations(user_id,device_id,channel,title,status,started_at) VALUES(?,NULL,'WEB',?,'active',UTC_TIMESTAMP())",[userId,content.slice(0,80)]);
        active=String(r.insertId);
      }
      await c.execute("INSERT INTO messages(conversation_id,role,content,created_at) VALUES(?,'user',?,UTC_TIMESTAMP())",[active,content]);
      await c.execute(`INSERT INTO audit_logs(actor_user_id,action,entity_type,entity_id,metadata,occurred_at) VALUES(?,'chat.request.started','web_chat',?,JSON_OBJECT('fingerprint',?,'conversation_id',?,'user_message_id',LAST_INSERT_ID(),'source','website'),UTC_TIMESTAMP())`,[userId,requestId,fingerprint,active]);
      return {conversationId:active,reply:null};
    });
  }
  async failWebChatRequest(userId:string,requestId:string,conversationId:string,code:string) {
    return this.transaction(async c=>{
      await c.execute('SELECT id FROM users WHERE id=? FOR UPDATE',[userId]);
      await c.execute(`INSERT INTO audit_logs(actor_user_id,action,entity_type,entity_id,metadata,occurred_at)
        SELECT ?,'chat.request.failed','web_chat',?,JSON_OBJECT('conversation_id',?,'code',?,'outcome','REJECTED'),UTC_TIMESTAMP()
        FROM audit_logs a JOIN conversations v ON v.id=JSON_UNQUOTE(JSON_EXTRACT(a.metadata,'$.conversation_id'))
        WHERE a.actor_user_id=? AND a.entity_type='web_chat' AND a.entity_id=? AND a.action='chat.request.started'
          AND v.id=? AND v.user_id=? AND v.device_id IS NULL AND LOWER(v.channel)='web'
          AND NOT EXISTS(SELECT 1 FROM audit_logs b WHERE b.actor_user_id=a.actor_user_id AND b.entity_type='web_chat'
            AND b.entity_id=a.entity_id AND b.action IN ('chat.request.completed','chat.request.failed')) LIMIT 1`,
        [userId,requestId,conversationId,code,userId,requestId,conversationId,userId]);
    });
  }
  async webChatHistory(userId:string,conversationId:string,requestId?:string) {
    const detail=await this.conversation(conversationId,userId);
    if(!detail || !detail.web_eligible)throw new AiServiceError('CONVERSATION_NOT_FOUND','Conversation was not found');
    let currentUserId:string|undefined;
    if(requestId){
      const [current]=await this.pool.execute<RowDataPacket[]>("SELECT JSON_UNQUOTE(JSON_EXTRACT(metadata,'$.user_message_id')) AS id FROM audit_logs WHERE actor_user_id=? AND action='chat.request.started' AND entity_type='web_chat' AND entity_id=? ORDER BY id DESC LIMIT 1",[userId,requestId]);
      currentUserId=current[0]?.id;
    }
    const [failed]=await this.pool.execute<RowDataPacket[]>(`SELECT JSON_UNQUOTE(JSON_EXTRACT(a.metadata,'$.user_message_id')) AS id
      FROM audit_logs a JOIN audit_logs f ON f.actor_user_id=a.actor_user_id AND f.entity_id=a.entity_id
      WHERE a.actor_user_id=? AND a.entity_type='web_chat' AND a.action='chat.request.started'
        AND JSON_UNQUOTE(JSON_EXTRACT(a.metadata,'$.conversation_id'))=?
        AND f.entity_type='web_chat' AND f.action='chat.request.failed'`,[userId,conversationId]);
    const rejected=new Set(failed.map(row=>String(row.id)));
    const history=detail.messages.filter(m=>m.id!==currentUserId&&!rejected.has(String(m.id))&&(m.role==='user'||m.role==='assistant')).slice(-40).map(m=>({role:m.role,content:m.content}));
    while(history.length&&JSON.stringify(history).length>32000)history.splice(0,2);
    return history;
  }
  async persistWebChatTurn(
    userId: string,
    conversationId: string | undefined,
    userContent: string,
    assistantContent: string,
    saveHistory = true,
    requestId?: string
  ): Promise<string | null> {
    if (!saveHistory) return conversationId ?? null;
    if (!this.pool || typeof this.pool.getConnection !== 'function') return conversationId ?? null;
    return this.transaction(async (c) => {
      let activeConvId = conversationId;
      if (activeConvId) {
        const [rows] = await c.execute<RowDataPacket[]>(
          `SELECT CAST(id AS CHAR) AS id, CAST(user_id AS CHAR) AS user_id, device_id, LOWER(channel) AS channel, status, deleted_at
           FROM conversations WHERE id = ? LIMIT 1 FOR UPDATE`,
          [activeConvId]
        );
        const row = rows[0];
        if (
          !row ||
          row.deleted_at !== null ||
          String(row.user_id) !== String(userId) ||
          row.device_id !== null ||
          String(row.channel) !== 'web'
        ) {
          throw new AiServiceError('CONVERSATION_NOT_FOUND', 'Conversation was not found');
        }
        if (String(row.status) === 'ended') {
          throw new ConflictException('CONVERSATION_CLOSED');
        }
      } else {
        const title = userContent.trim().slice(0, 80) || 'Hội thoại Web';
        const [r] = await c.execute<ResultSetHeader>(
          `INSERT INTO conversations (user_id, device_id, channel, title, status, started_at)
           VALUES (?, NULL, 'WEB', ?, 'active', UTC_TIMESTAMP())`,
          [userId, title]
        );
        activeConvId = String(r.insertId);
      }
      if(requestId){
        const [saved]=await c.execute<RowDataPacket[]>("SELECT id FROM audit_logs WHERE actor_user_id=? AND action='chat.request.completed' AND entity_type='web_chat' AND entity_id=? LIMIT 1",[userId,requestId]);
        if(saved.length)return activeConvId;
      }
      if(requestId){
        const [started]=await c.execute<RowDataPacket[]>("SELECT metadata FROM audit_logs WHERE actor_user_id=? AND action='chat.request.started' AND entity_type='web_chat' AND entity_id=? ORDER BY id DESC LIMIT 1",[userId,requestId]);
        const meta=started[0]&&(typeof started[0].metadata==='string'?JSON.parse(started[0].metadata):started[0].metadata);
        if(!meta||String(meta.conversation_id)!==activeConvId||meta.fingerprint!==createHash('sha256').update(userContent).digest('hex'))throw new ConflictException('CHAT_REQUEST_CONFLICT');
        await c.execute("INSERT INTO messages(conversation_id,role,content,created_at) VALUES(?,'assistant',?,UTC_TIMESTAMP())",[activeConvId,assistantContent]);
      }else await c.execute(
        `INSERT INTO messages (conversation_id, role, content, created_at)
         VALUES (?, 'user', ?, UTC_TIMESTAMP()), (?, 'assistant', ?, UTC_TIMESTAMP())`,
        [activeConvId, userContent, activeConvId, assistantContent]
      );
      if(requestId){
        const [assistant]=await c.execute<RowDataPacket[]>("SELECT id FROM messages WHERE conversation_id=? AND role='assistant' ORDER BY id DESC LIMIT 1",[activeConvId]);
        await c.execute(`INSERT INTO audit_logs(actor_user_id,action,entity_type,entity_id,metadata,occurred_at) VALUES(?,'chat.request.completed','web_chat',?,JSON_OBJECT('message_id',?,'conversation_id',?),UTC_TIMESTAMP())`,[userId,requestId,String(assistant[0].id),activeConvId]);
      }
      return activeConvId;
    });
  }
}
export interface ProfileInput {assistant_name:string|null;system_prompt:string|null;language_code:string|null;voice_code:string|null;preferred_provider_id:string|null;preferred_llm_model_id:string|null}
interface ProviderRow extends RowDataPacket{id:string;code:string;name:string;is_enabled:number|boolean;health_status:string|null} const provider=(r:ProviderRow)=>({id:String(r.id),code:r.code,name:r.name,is_enabled:Boolean(r.is_enabled),health_status:r.health_status});
const model=(r:RowDataPacket)=>({id:String(r.id),provider_id:String(r.provider_id),model_code:String(r.model_code),capability:String(r.capability),is_enabled:Boolean(r.is_enabled)});
export interface ProfileRow extends RowDataPacket{user_id:string;assistant_name:string|null;system_prompt:string|null;language_code:string|null;voice_code:string|null;preferred_provider_id:string|null;preferred_llm_model_id:string|null;updated_at:Date}
interface CredentialRow extends RowDataPacket{id:string;provider_id:string;label:string;secret_hint:string|null;is_active:number|boolean;created_at:Date;revoked_at:Date|null} const credential=(r:CredentialRow)=>({id:String(r.id),provider_id:String(r.provider_id),label:r.label,secret_hint:r.secret_hint?`****${r.secret_hint}`:null,is_active:Boolean(r.is_active),created_at:r.created_at,revoked_at:r.revoked_at});
interface QuotaRow extends RowDataPacket{requests_per_minute:number|null;requests_per_day:number|null;tokens_per_month:string|null} interface CountRow extends RowDataPacket{total:string|number}
interface UsageRow extends RowDataPacket{requests:string|number;tokens:string|number}
interface QuotaPolicyRow extends RowDataPacket{id:string;user_id:string|null;provider_id:string|null;requests_per_minute:number|null;requests_per_day:number|null;tokens_per_month:string|null;is_active:number|boolean;created_at:Date;updated_at:Date}
interface ConversationRow extends RowDataPacket{id:string;user_id:string;device_id:string|null;channel:string;title:string|null;status:string;started_at:Date;ended_at:Date|null;capture_source?:string}
const conversation=(r:ConversationRow)=>{
  const source=r.capture_source==='fixture'||String(r.title??'').startsWith('[FIXTURE]')?'fixture':r.channel.toLowerCase()==='web'&&r.device_id===null?'website':'xiaozhi';
  const webEligible=source==='website';
  return {...r,id:String(r.id),user_id:String(r.user_id),device_id:r.device_id===null?null:String(r.device_id),
    source,web_eligible:webEligible,can_continue:webEligible&&r.status==='active',
    read_only_reason:webEligible?null:source==='fixture'?'Hội thoại kiểm thử chỉ được xem lịch sử. Hãy tạo cuộc trò chuyện Website mới.':'Đây là hội thoại Xiaozhi. Bạn có thể xem lịch sử tại Website; hãy tạo cuộc trò chuyện Website mới để gửi tin nhắn.'};
};
interface MessageRow extends RowDataPacket{id:string;role:string;content:string|null;provider_id:string|null;created_at:Date} const message=(r:MessageRow)=>({...r,id:String(r.id),provider_id:r.provider_id===null?null:String(r.provider_id)}); const estimate=(text:string)=>Math.ceil(text.length/4);
