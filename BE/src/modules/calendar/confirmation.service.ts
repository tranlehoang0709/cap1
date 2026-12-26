import { ConflictException, Injectable } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import { createHash, createHmac, randomUUID } from 'node:crypto';

type TaskConfirmationScope = 'plan.update' | 'plan.create.conflict' | 'deadline.configure' | 'task.create' | 'task.update' | 'task.delete' | 'reminder.create' | 'reminder.create.series' | 'reminder.update' | 'reminder.delete';
export type PendingCalendarOperation = { id:string; userId:string; deviceId:string; sessionId:string; operation:'create'|'update'|'delete'|TaskConfirmationScope; payload:any; payloadHash:string; expiresAt:number; used:boolean;
  execution?: {status:'SUCCESS'|'FAILED'|'UNKNOWN'; result?:any} };

@Injectable()
export class CalendarConfirmationService {
  private readonly pending = new Map<string, PendingCalendarOperation>();
  constructor(private readonly secretProvider: ConfigService) {}
  private hash(payload:any){
    const canonical=(value:any):any=>value instanceof Date ? value.toJSON() : Array.isArray(value) ? value.map(canonical) : value && typeof value==='object'
      ? Object.fromEntries(Object.keys(value).sort().map(key=>[key,canonical(value[key])])) : value;
    return createHash('sha256').update(JSON.stringify(canonical(payload))).digest('hex');
  }
  prepare(input: Omit<PendingCalendarOperation,'id'|'payloadHash'|'expiresAt'|'used'> & {ttlMs?:number}) {
    if (input.operation === 'plan.create.conflict') {
      for (const [id,pending] of this.pending) {
        if (pending.operation !== input.operation) continue;
        if (pending.expiresAt <= Date.now() || (pending.userId===input.userId &&
            pending.sessionId===input.sessionId && pending.deviceId===input.deviceId))
          this.pending.delete(id);
      }
    }
    if (input.operation.startsWith('task.') || input.operation.startsWith('reminder.') || ['deadline.configure','plan.update'].includes(input.operation)) {
      for (const [key, pending] of this.pending) {
        if ((pending.operation.startsWith('task.') || pending.operation.startsWith('reminder.') || ['deadline.configure','plan.update'].includes(pending.operation))
            && pending.expiresAt <= Date.now()) this.pending.delete(key);
      }
    }
    if (input.operation.startsWith('reminder.') && input.payload.reminder_id) {
      for (const p of this.pending.values()) {
        if (p.operation.startsWith('reminder.') && p.payload.reminder_id === input.payload.reminder_id
            && p.userId === input.userId && p.deviceId === input.deviceId && p.sessionId === input.sessionId)
          p.used = true;
      }
    }
    if (input.operation === 'plan.update') {
      for (const pending of this.pending.values()) {
        if (pending.operation === input.operation && pending.payload.id === input.payload.id
            && pending.userId === input.userId && pending.deviceId === input.deviceId
            && pending.sessionId === input.sessionId) pending.used = true;
      }
    }
    const payloadHash=this.hash(input.payload); const id=randomUUID();
    this.pending.set(id,{...input,payload:structuredClone(input.payload),id,payloadHash,expiresAt:Date.now()+(input.ttlMs??300000),used:false});
    return { pending_id:id, payload_hash:payloadHash, expires_at:new Date(Date.now()+(input.ttlMs??300000)).toISOString() };
  }
  consumeTask(id: string, userId: string, deviceId: string, sessionId: string, scope: TaskConfirmationScope = 'task.create') {
    const pending = this.pending.get(id);
    if (!pending || pending.operation !== scope || pending.used || pending.expiresAt <= Date.now()
      || pending.userId !== userId || pending.deviceId !== deviceId || pending.sessionId !== sessionId) {
      throw new ConflictException('Confirmation expired or unavailable');
    }
    // Consume synchronously before invoking the asynchronous write.
    pending.used = true;
    return structuredClone(pending.payload);
  }
  async executeTask(id:string,userId:string,deviceId:string,sessionId:string,scope:TaskConfirmationScope,
    work:(payload:any)=>Promise<any>,expectedAction?:string) {
    const pending=this.bound(id,userId,deviceId,sessionId,scope);
    if (!pending) throw new ConflictException('Confirmation expired or unavailable');
    if (this.hash(pending.payload)!==pending.payloadHash ||
        (expectedAction!==undefined && pending.payload.action!==expectedAction))
      throw new ConflictException('Execution payload changed');
    if (pending.execution) {
      if (pending.execution.status==='SUCCESS') return structuredClone(pending.execution.result);
      throw new ConflictException('Execution already attempted; reconcile without replay');
    }
    const payload=this.consumeTask(id,userId,deviceId,sessionId,scope);
    pending.execution={status:'UNKNOWN'};
    try {
      const result=await work(payload);
      pending.execution={status:'SUCCESS',result:structuredClone(result)};
      return result;
    } catch(error) {
      // A rejected HTTP request or a missing response alone proves no rollback.
      if (error && typeof error==='object' && (error as any).transactionRolledBack===true)
        pending.execution={status:'FAILED'};
      throw error;
    }
  }
  private bound(id:string,userId:string,deviceId:string,sessionId:string,scope:string,includeExpired=false) {
    const p=this.pending.get(id);
    return p && p.userId===userId && p.deviceId===deviceId && p.sessionId===sessionId
      && p.operation===scope && (includeExpired || p.expiresAt>Date.now()) ? p : undefined;
  }
  async executionReceipt(id:string,userId:string,deviceId:string,sessionId:string,scope:string,
    readback:(result:any)=>Promise<any>) {
    const p=this.bound(id,userId,deviceId,sessionId,scope,true);
    if (!p) return {status:'UNKNOWN' as const};
    // An unused live proof can still be admitted by a delayed HTTP request.
    if (!p.used) return {status:p.expiresAt<=Date.now() ? 'FAILED' as const : 'UNKNOWN' as const};
    if (!p.execution || p.execution.status!=='SUCCESS')
      return {status:p.execution?.status ?? 'UNKNOWN'};
    try {
      const current=await readback(p.execution.result);
      const fields=scope.startsWith('reminder.')
        ? ['id','user_id','event_id','remind_at','advance_minutes','channel','original_start_at',
           ...(scope==='reminder.create'?[]:['status'])]
        : scope==='deadline.configure' ? ['id','user_id','minutes','enabled','revision']
          : scope==='plan.update' ? ['id','user_id','title','description','goal','start_date','end_date',
              'start_at','target_end_at','status','total_sessions','completed_sessions','progress_percent','sessions']
        : scope === 'task.delete' ? ['id','deleted']
        : ['id','user_id','title','description','due_at','parent_task_id','priority', ...(scope === 'task.update' ? ['status'] : [])];
      if (!current || fields.some(key=>JSON.stringify(current[key])!==JSON.stringify(p.execution!.result[key])))
        return {status:'UNKNOWN' as const};
      return {status:'SUCCESS' as const,execution_id:id,data:structuredClone(current)};
    } catch {return {status:'UNKNOWN' as const};}
  }
  confirm(id:string, userId:string, deviceId:string, sessionId:string, payload:any, scope?: string){
    const p=this.pending.get(id); if(!p || p.used || p.expiresAt<Date.now()) throw new ConflictException('Calendar confirmation expired or unavailable');
    if(p.userId!==userId || p.deviceId!==deviceId || p.sessionId!==sessionId || this.hash(payload)!==p.payloadHash) throw new ConflictException('Calendar confirmation binding mismatch');
    if (scope !== undefined && scope !== 'event.' + p.operation) throw new ConflictException('Calendar confirmation scope mismatch');
    p.used=true;
    const body={userId,deviceId,sessionId,operation:p.operation,operationId:payload.idempotency_key,eventId:payload.event_id,title:payload.title,startsAt:payload.starts_at,endsAt:payload.ends_at,timezone:payload.timezone,expectedVersion:payload.expected_version,conflictVersion:payload.conflict_version,allowConflict:payload.allow_conflict};
    const fields = p.operation === 'delete' ? {...body,editScope:payload.edit_scope,occurrenceStart:payload.occurrence_start} : p.operation === 'update' ? {...body,editScope:payload.edit_scope,
      description:payload.description,location:payload.location,occurrenceStart:payload.occurrence_start,
      exceptionsPolicy:payload.exceptions_policy} : {...body,recurrenceRule:payload.recurrence_rule};
    return { confirmation_proof:createHmac('sha256',this.secretProvider.get<string>('toolExecution.voiceMutationSecret')??'').update(JSON.stringify(fields,Object.keys(fields).sort())).digest('base64url'), payload_hash:p.payloadHash };
  }
}
