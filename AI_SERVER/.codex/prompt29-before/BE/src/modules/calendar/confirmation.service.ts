import { ConflictException, Injectable } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import { createHash, createHmac, randomUUID } from 'node:crypto';

type TaskConfirmationScope = 'plan.update' | 'plan.create.conflict' | 'deadline.configure' | 'task.create' | 'task.update' | 'reminder.create' | 'reminder.update' | 'reminder.delete';
export type PendingCalendarOperation = { id:string; userId:string; deviceId:string; sessionId:string; operation:'create'|'update'|'delete'|TaskConfirmationScope; payload:any; payloadHash:string; expiresAt:number; used:boolean };

@Injectable()
export class CalendarConfirmationService {
  private readonly pending = new Map<string, PendingCalendarOperation>();
  constructor(private readonly secretProvider: ConfigService) {}
  private hash(payload:any){ return createHash('sha256').update(JSON.stringify(payload,Object.keys(payload).sort())).digest('hex'); }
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
    this.pending.set(id,{...input,id,payloadHash,expiresAt:Date.now()+(input.ttlMs??300000),used:false});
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
    return pending.payload;
  }
  confirm(id:string, userId:string, deviceId:string, sessionId:string, payload:any, scope?: string){
    const p=this.pending.get(id); if(!p || p.used || p.expiresAt<Date.now()) throw new ConflictException('Calendar confirmation expired or unavailable');
    if(p.userId!==userId || p.deviceId!==deviceId || p.sessionId!==sessionId || this.hash(payload)!==p.payloadHash) throw new ConflictException('Calendar confirmation binding mismatch');
    if (scope !== undefined && scope !== 'event.' + p.operation) throw new ConflictException('Calendar confirmation scope mismatch');
    p.used=true;
    const body={userId,deviceId,sessionId,operation:p.operation,operationId:payload.idempotency_key,eventId:payload.event_id,title:payload.title,startsAt:payload.starts_at,endsAt:payload.ends_at,timezone:payload.timezone,expectedVersion:payload.expected_version,conflictVersion:payload.conflict_version,allowConflict:payload.allow_conflict};
    const fields = p.operation === 'delete' ? {...body,editScope:payload.edit_scope,occurrenceStart:payload.occurrence_start} : p.operation === 'update' ? {...body,editScope:payload.edit_scope,
      description:payload.description,location:payload.location,occurrenceStart:payload.occurrence_start,
      exceptionsPolicy:payload.exceptions_policy} : body;
    return { confirmation_proof:createHmac('sha256',this.secretProvider.get<string>('toolExecution.voiceMutationSecret')??'').update(JSON.stringify(fields,Object.keys(fields).sort())).digest('base64url'), payload_hash:p.payloadHash };
  }
}
