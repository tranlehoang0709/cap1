import { BadRequestException, ConflictException, ForbiddenException, HttpException, Inject, Injectable,
  InternalServerErrorException, Logger, NotFoundException, Optional, ServiceUnavailableException,
  UnauthorizedException } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import { createHash } from 'node:crypto';
import { CurrentUser } from '../auth/access-role.guard';
import { deviceId } from './dto/device-query.dto';
import { authorizationInput, renameInput } from './dto/ownership.dto';
import { OwnershipRepository, OwnershipTransaction } from './ownership.repository';
import { heartbeatInput } from '../monitoring/dto/heartbeat.dto';
import { memoryDeleteInput, memoryUpdateInput } from './dto/memory-update.dto';
import { memoryTypeForUpdate } from './memory-update-content';
import { MEMORY_UPDATE_CONFIRMATION_VERIFIER, MemoryUpdateConfirmationBinding,
  MemoryUpdateConfirmationVerifier } from './memory-update-confirmation';

@Injectable()
export class OwnershipService {
  private readonly logger = new Logger(OwnershipService.name);
  constructor(private readonly repository:OwnershipRepository,private readonly config:ConfigService,
    @Optional() @Inject(MEMORY_UPDATE_CONFIRMATION_VERIFIER)
    private readonly memoryUpdateVerifier?: MemoryUpdateConfirmationVerifier) {}
  private user(actor:CurrentUser):string {
    if (!actor || actor.role!=='USER') throw new ForbiddenException('USER role required');
    return deviceId(actor.userId);
  }
  async getUserDevices(actor:CurrentUser) {
    const userId=this.user(actor);
    return this.database(async()=>{const devices=await this.repository.getUserDevices(userId);return {devices,total:devices.length};});
  }
  async canAccessDashboard(actor:CurrentUser) {
    const userId=this.user(actor);
    return this.database(async()=>{
      const allowed=await this.repository.canAccessDashboard(userId);
      return {allowed,reason:allowed?null:'NO_APPROVED_DEVICE'};
    });
  }
  async verifyOwnershipInTransaction(tx:OwnershipTransaction,userId:string,id:string) {
    const device=await tx.devices.findDeviceById(id);
    if (!device) throw new NotFoundException('Device not found');
    const assignment=await tx.devices.getActiveAssignment(id);
    // Avoid leaking whether another User's device exists.
    if (!assignment || assignment.userId!==userId) throw new NotFoundException('Device not found');
    const user=await tx.devices.users.findByIdForUpdate(userId);
    const roles=user?await tx.devices.users.findUserRoles(userId):[];
    if (!user || user.status!=='active' || user.email_verified_at===null || roles.length!==1 || roles[0].code!=='USER') {
      throw new ForbiddenException('Active verified USER required');
    }
    const owned=await tx.verifyDeviceOwnership(userId,id);
    if (!owned) throw new ConflictException('Device access is blocked');
    return owned;
  }
  async verifyDeviceOwnership(actor:CurrentUser,input:unknown) {
    const userId=this.user(actor);const id=deviceId(input);
    return this.database(()=>this.repository.withTransaction(tx=>this.verifyOwnershipInTransaction(tx,userId,id)));
  }
  async renameUserDevice(actor:CurrentUser,input:unknown,body:unknown) {
    const userId=this.user(actor);const id=deviceId(input);const name=renameInput(body);
    return this.database(()=>this.repository.withTransaction(async tx=>{
      await this.verifyOwnershipInTransaction(tx,userId,id);
      await tx.renameUserDevice(id,userId,name);
      return {id,displayName:name};
    }));
  }
  async authorizeDeviceConnection(body:unknown) {
    // Also gate direct service invocation. This flag is not proof of external agreement.
    if (this.config.get<string>('DEVICE_AUTH_CONTRACT_APPROVED')!=='true') {
      throw new ForbiddenException({allowed:false,reason:'CONTRACT_NOT_APPROVED'});
    }
    const {deviceUid,credential}=authorizationInput(body);
    return this.database(()=>this.repository.withTransaction(async tx=>{
      return this.validateAuthorizedDevice(tx,deviceUid,credential);
    }),true);
  }
  async recordDeviceHeartbeat(body:unknown) {
    if (this.config.get<string>('DEVICE_AUTH_CONTRACT_APPROVED')!=='true') {
      throw new ForbiddenException({allowed:false,reason:'CONTRACT_NOT_APPROVED'});
    }
    const input=heartbeatInput(body);
    const timeoutValue=this.config.get<string>('HEARTBEAT_TIMEOUT_SECONDS');
    if(!timeoutValue||!/^[1-9][0-9]*$/.test(timeoutValue)||Number(timeoutValue)>2147483) {
      throw new ConflictException('INVALID_HEARTBEAT_TIMEOUT');
    }
    return this.database(()=>this.repository.withTransaction(async tx=>{
      const authorization=await this.validateAuthorizedDevice(tx,input.deviceUid,input.credential,404);
      const now=await tx.now();
      if(input.observedAt>now)throw new ConflictException('HEARTBEAT_FROM_FUTURE');
      const previous=await tx.presence(authorization.deviceId);
      const stale=now.getTime()-input.observedAt.getTime()>=Number(timeoutValue)*1000;
      if(stale || previous && input.observedAt<=previous) {
        return {accepted:false as const,deviceId:authorization.deviceId,
          lastSeenAt:previous?.toISOString()??null,reason:'STALE_OR_DUPLICATE' as const};
      }
      await tx.recordHeartbeat(authorization.deviceId,input.observedAt,input.telemetry);
      return {accepted:true as const,deviceId:authorization.deviceId,lastSeenAt:input.observedAt.toISOString()};
    }),true);
  }
  async reminderReceipt(body: unknown) {
    if (this.config.get<string>('DEVICE_AUTH_CONTRACT_APPROVED') !== 'true') {
      throw new ForbiddenException('CONTRACT_NOT_APPROVED');
    }
    if (!body || typeof body !== 'object' || Array.isArray(body)) throw new BadRequestException('INVALID_INPUT');
    const { deviceUid, credential, expectedOwner, reminderId, deliveryId, ...extra } = body as Record<string, unknown>;
    if (Object.keys(extra).length) throw new BadRequestException('INVALID_INPUT');
    const proof = authorizationInput({ deviceUid, credential });
    const expected = deviceId(expectedOwner);
    const reminder = deviceId(reminderId);
    const delivery = deviceId(deliveryId);
    return this.database(() => this.repository.withTransaction(async tx => {
      const authorized = await this.validateAuthorizedDevice(tx, proof.deviceUid, proof.credential);
      if (authorized.ownerUserId !== expected) throw new ForbiddenException('DEVICE_ACCESS_DENIED');
      return tx.confirmReminderReceipt(authorized.ownerUserId, authorized.deviceId, reminder, delivery);
    }), true);
  }

  async personalMemory(body: unknown, trace: {requestId?: unknown; sessionRef?: unknown} = {}) {
    if (this.config.get<string>('DEVICE_AUTH_CONTRACT_APPROVED') !== 'true') {
      throw new ForbiddenException('CONTRACT_NOT_APPROVED');
    }
    if (!body || typeof body !== 'object' || Array.isArray(body)) throw new BadRequestException('INVALID_INPUT');
    const { deviceUid, credential, expectedOwner, write, habitMetadata, ...extra } = body as Record<string, unknown>;
    if (Object.keys(extra).length || typeof expectedOwner !== 'string') throw new BadRequestException('INVALID_INPUT');
    const proof = authorizationInput({ deviceUid, credential });
    const expectedUserId = deviceId(expectedOwner);
    const values: Array<[string, string]> = [];
    if (write !== undefined) {
      if (!write || typeof write !== 'object' || Array.isArray(write)) throw new BadRequestException('INVALID_INPUT');
      for (const [key, value] of Object.entries(write)) {
        if (!(key === 'name' || key === 'residence' || key === 'education' || /^(preference|habit)\.item\.[0-9a-f]{16}$/.test(key)) || typeof value !== 'string' ||
            !value.trim() || Array.from(value.trim()).length > 120 || /[\p{Cc}\p{Cf}]/u.test(value)) {
          throw new BadRequestException('INVALID_INPUT');
        }
        values.push([key, value.trim()]);
      }
      if (!values.length) throw new BadRequestException('INVALID_INPUT');
    }
    if (habitMetadata !== undefined && (!habitMetadata || typeof habitMetadata !== 'object' || Array.isArray(habitMetadata))) {
      throw new BadRequestException('INVALID_INPUT');
    }
    const traceId = typeof trace.requestId === 'string' && /^[0-9a-f]{16}$/.test(trace.requestId)
      ? trace.requestId : undefined;
    const sessionRef = typeof trace.sessionRef === 'string' && /^[0-9a-f]{16}$/.test(trace.sessionRef)
      ? trace.sessionRef : undefined;
    const traceEvent = (event: string, fields: Record<string, unknown> = {}) => {
      try { this.logger.log(JSON.stringify({event, request_id: traceId, session_ref: sessionRef, ...fields})); }
      catch { /* tracing is observational */ }
    };
    const operation = values.length ? 'memory.create' : 'memory.read';
    return this.database(async () => {
      let writeCounts = {insertedCount: 0, updatedCount: 0};
      try {
      const ownerUserId = await this.repository.withTransaction(async tx => {
        const authorized = await this.validateAuthorizedDevice(tx, proof.deviceUid, proof.credential);
        // The session's prior owner is a binding check, never the storage principal.
        if (authorized.ownerUserId !== expectedUserId) throw new ForbiddenException('DEVICE_ACCESS_DENIED');
        traceEvent(`${operation}.authenticated`, {owner_bound: true,
          owner_ref: createHash('sha256').update(authorized.ownerUserId).digest('hex').slice(0, 16),
          expected_count: values.length});
        const metadata = (body as Record<string, unknown>).habitMetadata;
        writeCounts = await tx.voicePersonalMemory(authorized.ownerUserId, values,
          metadata && typeof metadata === 'object' ? metadata as Record<string, Record<string, string | null>> : undefined);
        return authorized.ownerUserId;
      });
      traceEvent(`${operation}.transaction_committed`, {...writeCounts, owner_bound: true});
      // Verify persisted consented rows through the pool only after the owner
      // transaction has committed. Never acknowledge from pending/write input.
      const result = await this.repository.readVoicePersonalMemory(ownerUserId, values);
      traceEvent(`${operation}.readback`, {owner_bound: true, consent_valid: result.saved,
        expected_count: values.length, returned_count: result.items.length,
        readback_match: result.saved === true});
      return result;
      } catch (error) {
        traceEvent(`${operation}.error`, {
          error_type: error instanceof Error ? error.constructor.name : 'UnknownError',
          error_category: error instanceof HttpException ? 'request_rejected' : 'persistence_failure'});
        throw error;
      }
    }, true);
  }

  async selectiveMemoryUpdate(body: unknown) {
    if (this.config.get<string>('DEVICE_AUTH_CONTRACT_APPROVED') !== 'true') {
      throw new ForbiddenException('CONTRACT_NOT_APPROVED');
    }
    const input = memoryUpdateInput(body);
    const verifier = this.memoryUpdateVerifier;
    if (!verifier) throw new ServiceUnavailableException('MEMORY_CONFIRMATION_UNAVAILABLE');

    return this.database(() => this.repository.withTransaction(async tx => {
      const authorized = await this.validateAuthorizedDevice(tx, input.deviceUid, input.credential);
      if (authorized.ownerUserId !== input.expectedOwner) throw new ForbiddenException('DEVICE_ACCESS_DENIED');

      const binding: MemoryUpdateConfirmationBinding = {
        operation: 'memory.update', ownerId: authorized.ownerUserId, deviceId: authorized.deviceId,
        memoryId: input.memory_id, expectedType: input.expected_memory_type,
        ...(input.expected_updated_at ? {expectedUpdatedAt: input.expected_updated_at} : {}),
        ...(input.expires_at ? {expiresAt: input.expires_at} : {}),
        expectedContent: input.expected_content, newContent: input.new_content,
        newType: memoryTypeForUpdate(input.expected_memory_type, input.new_content),
      };
      if (await verifier.verifyAndConsume(input.confirmation_proof, binding) !== true) {
        throw new ForbiddenException('MEMORY_CONFIRMATION_INVALID');
      }
      return tx.updateSelectiveMemory(binding);
    }));
  }

  async selectiveMemoryDelete(body: unknown) {
    if (this.config.get<string>('DEVICE_AUTH_CONTRACT_APPROVED') !== 'true') {
      throw new ForbiddenException('CONTRACT_NOT_APPROVED');
    }
    const input = memoryDeleteInput(body);
    const verifier = this.memoryUpdateVerifier;
    if (!verifier) throw new ServiceUnavailableException('MEMORY_CONFIRMATION_UNAVAILABLE');
    return this.database(() => this.repository.withTransaction(async tx => {
      const authorized = await this.validateAuthorizedDevice(tx, input.deviceUid, input.credential);
      if (authorized.ownerUserId !== input.expectedOwner) throw new ForbiddenException('DEVICE_ACCESS_DENIED');
      const binding: MemoryUpdateConfirmationBinding = {
        operation: 'memory.delete', ownerId: authorized.ownerUserId, deviceId: authorized.deviceId,
        memoryId: input.memory_id, expectedType: input.expected_memory_type,
        ...(input.expected_updated_at ? {expectedUpdatedAt: input.expected_updated_at} : {}),
        ...(input.expires_at ? {expiresAt: input.expires_at} : {}),
        expectedContent: input.expected_content,
      };
      if (await verifier.verifyAndConsume(input.confirmation_proof, binding) !== true) {
        throw new ForbiddenException('MEMORY_CONFIRMATION_INVALID');
      }
      return tx.deleteSelectiveMemory(binding);
    }));
  }

  /** Reuse on the caller's transaction so authorization and heartbeat cannot race revoke. */
  async validateAuthorizedDevice(tx:OwnershipTransaction,deviceUid:string,credential:string,unknownDeviceStatus:401|404=401) {
    const hash=createHash('sha256').update(credential,'utf8').digest('hex');
    const id=await tx.findDeviceIdByUid(deviceUid);
    if(!id&&unknownDeviceStatus===404)throw new NotFoundException('Device not found');
    if (!id || !await tx.devices.findDeviceById(id)
      || !await tx.validateDeviceCredential(id,hash)) {
      throw new UnauthorizedException({allowed:false,reason:'DEVICE_UNAUTHORIZED'});
    }
    const assignment=await tx.devices.getActiveAssignment(id);
    if (!assignment) throw new ForbiddenException({allowed:false,reason:'DEVICE_ACCESS_DENIED'});
    const owner=await tx.devices.users.findByIdForUpdate(assignment.userId);
    const roles=owner?await tx.devices.users.findUserRoles(assignment.userId):[];
    if (!owner || owner.status!=='active' || owner.email_verified_at===null
      || roles.length!==1 || roles[0].code!=='USER'
      || !await tx.verifyDeviceOwnership(assignment.userId,id)) {
      throw new ForbiddenException({allowed:false,reason:'DEVICE_ACCESS_DENIED'});
    }
    return {allowed:true as const,deviceId:id,ownerUserId:assignment.userId};
  }
  private async database<T>(operation:()=>Promise<T>,internal=false):Promise<T> {
    try {return await operation();}
    catch(error){
      if(error instanceof HttpException)throw error;
      const code=(error as {code?:string})?.code;
      if(['ER_LOCK_DEADLOCK','ER_LOCK_WAIT_TIMEOUT'].includes(code??'')) {
        throw new ConflictException(internal?{allowed:false,reason:'AUTHORIZATION_RETRY'}:'Device state changed; refresh before retrying');
      }
      if (internal) {
        const detail = error instanceof Error ? `${error.message}\n${error.stack ?? ''}` : String(code ?? 'unknown');
        this.logger.error(`Device authorization database failure${code ? ` (${code})` : ''}: ${detail}`);
      }
      throw new InternalServerErrorException(internal?{allowed:false,reason:'AUTHORIZATION_UNAVAILABLE'}:'Unable to access devices');
    }
  }
}
