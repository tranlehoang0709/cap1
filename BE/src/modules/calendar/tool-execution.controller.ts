import { BadRequestException, Body, ConflictException, Controller, Get, Headers, HttpCode, NotFoundException, Post, Query, ServiceUnavailableException, UnauthorizedException, ForbiddenException } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import { JwtService } from '@nestjs/jwt';
import { Public } from '../../common/decorators/public.decorator';
import { UsersService } from '../users/users.service';
import { CalendarService } from './calendar.service';
import { CalendarRepository } from './calendar.repository';
import { verifyConfirmationProof } from './voice-mutation';
import { ToolDelegatedEventDto, ToolDelegatedDeleteDto, ToolDelegatedEventQueryDto, ToolDelegationQueryDto, ToolAssistantQueryDto, ToolTaskLookupQueryDto, ToolTaskReadQueryDto, ToolTaskCreateDto, ToolTaskCommitDto } from './tool-execution.dto';
import { ListTasksQueryDto, ResolveTaskReferenceDto } from '../personal-assistant/dto/personal-assistant.dto';
import { PersonalAssistantService } from '../personal-assistant/personal-assistant.service';
import { ToolTaskUpdateDto } from './tool-execution.dto';
import { DevicesService } from '../devices/devices.service';
import { CalendarConfirmationService } from './confirmation.service';

@Controller('internal/tool-execution')
export class ToolExecutionController {
  constructor(private readonly jwt: JwtService, private readonly config: ConfigService,
    private readonly users: UsersService, private readonly calendar: CalendarService,
    private readonly devices: DevicesService, private readonly repository?: CalendarRepository,
    private readonly confirmations?: CalendarConfirmationService,
    private readonly personalAssistant?: PersonalAssistantService) {}

  @Public()
  @Post('tasks/create-prepare')
  @HttpCode(200)
  async prepareTaskCreate(@Headers('authorization') authorization: string | undefined,
    @Headers('x-ai-tool-service') serviceToken: string | undefined, @Query() query: ToolTaskReadQueryDto,
    @Body() body: ToolTaskCreateDto) {
    const { user, payload } = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, 'task.create');
    if (!payload.did) throw new UnauthorizedException('Device-bound task delegation required');
    if (!this.personalAssistant || !this.confirmations) throw new ServiceUnavailableException('Task creation unavailable');
    if (!body.title.trim()) throw new BadRequestException('Task title is required');
    if (!body.due_at || !Number.isFinite(Date.parse(body.due_at))) {
      throw new BadRequestException('Task deadline is required');
    }
    if (body.parent_task_id) await this.personalAssistant.getTask(user.id, body.parent_task_id);
    return this.confirmations.prepare({
      userId: user.id, deviceId: payload.did, sessionId: query.session_id, operation: 'task.create',
      payload: {title: body.title.trim(), due_at: body.due_at,
        description: body.description, parent_task_id: body.parent_task_id},
    });
  }

  @Public()
  @Post('tasks/create-confirm')
  @HttpCode(200)
  async confirmTaskCreate(@Headers('authorization') authorization: string | undefined,
    @Headers('x-ai-tool-service') serviceToken: string | undefined, @Query() query: ToolTaskReadQueryDto,
    @Body() body: ToolTaskCommitDto) {
    const { user, payload } = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, 'task.create');
    if (!payload.did) throw new UnauthorizedException('Device-bound task delegation required');
    if (!this.personalAssistant || !this.confirmations) throw new ServiceUnavailableException('Task creation unavailable');
    const draft = this.confirmations.consumeTask(body.pending_id, user.id, payload.did, query.session_id);
    return this.personalAssistant.createTask(user.id, draft);
  }

  @Public()
  @Get('tasks')
  async readTasks(@Headers('authorization') authorization: string | undefined,
    @Headers('x-ai-tool-service') serviceToken: string | undefined, @Query() query: ToolTaskLookupQueryDto) {
    const { user, payload } = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, 'task.query');
    if (!payload.did) throw new UnauthorizedException('Device-bound task delegation required');
    if (!this.personalAssistant) throw new ServiceUnavailableException('Task reads unavailable');
    if (!query.task_id) {
      const page = new ListTasksQueryDto();
      page.limit = 10;
      return this.personalAssistant.listTasks(user.id, page);
    }
    try {
      const task = await this.personalAssistant.getTask(user.id, query.task_id);
      return { items: [{ ...task, version: this.personalAssistant.taskVersion(task) }], total: 1 };
    } catch (error) {
      if (error instanceof ForbiddenException) throw new NotFoundException('Task was not found');
      throw error;
    }
  }

  @Public()
  @Post('tasks/update-prepare')
  @HttpCode(200)
  async prepareTaskUpdate(@Headers('authorization') authorization: string | undefined,
    @Headers('x-ai-tool-service') serviceToken: string | undefined, @Query() query: ToolTaskReadQueryDto,
    @Body() body: ToolTaskUpdateDto) {
    const { user, payload } = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, 'task.update');
    if (!payload.did) throw new UnauthorizedException('Device-bound task delegation required');
    if (!this.personalAssistant || !this.confirmations) throw new ServiceUnavailableException('Task updates unavailable');
    const current = await this.personalAssistant.getTask(user.id, body.task_id);
    if (this.personalAssistant.taskVersion(current) !== body.expected_version) {
      throw new ConflictException('Task was modified before preparation');
    }
    if (body.priority !== undefined) {
      if (body.title !== undefined || body.description !== undefined || body.due_at !== undefined
          || body.status !== undefined || body.action !== undefined) {
        throw new BadRequestException('Priority change cannot be mixed with other fields');
      }
      if (current.status === 'cancelled') {
        throw new ConflictException('Cannot change priority of a cancelled task');
      }
      if (current.priority === body.priority) {
        throw new ConflictException('Task already has this priority');
      }
      return this.confirmations.prepare({userId: user.id, deviceId: payload.did, sessionId: query.session_id,
        operation: 'task.priority', payload: {task_id: current.id, expected_version: body.expected_version, priority: body.priority}});
    }
    if (body.action !== undefined) {
      if (body.title !== undefined || body.description !== undefined || body.due_at !== undefined || body.status !== undefined) {
        throw new BadRequestException('Cancel/delete action cannot be mixed with other fields');
      }
      if (body.action === 'cancel') {
        if (current.status === 'completed' || current.status === 'cancelled') {
          throw new ConflictException(`Cannot cancel a ${current.status} task`);
        }
        return this.confirmations.prepare({userId: user.id, deviceId: payload.did, sessionId: query.session_id,
          operation: 'task.cancel', payload: {task_id: current.id, expected_version: body.expected_version, action: 'cancel',
            ...(body.reason?.trim() ? { reason: body.reason.trim() } : {})}});
      }
      return this.confirmations.prepare({userId: user.id, deviceId: payload.did, sessionId: query.session_id,
        operation: 'task.delete', payload: {task_id: current.id, expected_version: body.expected_version, action: 'delete'}});
    }
    if (body.status !== undefined) {
      if (body.title !== undefined || body.description !== undefined || body.due_at !== undefined) {
        throw new BadRequestException('Status change cannot be mixed with field edits');
      }
      if (current.status === 'cancelled') {
        throw new ConflictException('Cancelled task status cannot be changed');
      }
      if (body.status === 'completed' && current.status === 'completed') {
        throw new ConflictException('Task is already completed');
      }
      if (body.status === 'pending' && current.status !== 'completed') {
        throw new ConflictException('Task is not completed');
      }
      return this.confirmations.prepare({userId: user.id, deviceId: payload.did, sessionId: query.session_id,
        operation: 'task.update', payload: {task_id: current.id, expected_version: body.expected_version, changes: { status: body.status }}});
    }
    const changes = {
      ...(typeof body.title === 'string' ? { title: body.title.trim() } : {}),
      ...(typeof body.description === 'string' ? { description: body.description.trim() } : {}),
      ...(typeof body.due_at === 'string' ? { due_at: body.due_at } : {}),
    };
    if (!Object.keys(changes).length || changes.title === '') throw new BadRequestException('Valid task changes required');
    return this.confirmations.prepare({userId: user.id, deviceId: payload.did, sessionId: query.session_id,
      operation: 'task.update', payload: {task_id: current.id, expected_version: body.expected_version, changes}});
  }

  @Public()
  @Post('tasks/update-confirm')
  @HttpCode(200)
  async confirmTaskUpdate(@Headers('authorization') authorization: string | undefined,
    @Headers('x-ai-tool-service') serviceToken: string | undefined, @Query() query: ToolTaskReadQueryDto,
    @Body() body: ToolTaskCommitDto) {
    const { user, payload } = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, 'task.update');
    if (!payload.did) throw new UnauthorizedException('Device-bound task delegation required');
    if (!this.personalAssistant || !this.confirmations) throw new ServiceUnavailableException('Task updates unavailable');
    const scope = body.action === 'cancel' ? 'task.cancel'
      : body.action === 'delete' ? 'task.delete'
      : body.action === 'priority' ? 'task.priority'
      : 'task.update';
    const draft = this.confirmations.consumeTask(body.pending_id, user.id, payload.did, query.session_id, scope);
    if (scope === 'task.priority') {
      return this.personalAssistant.updateTaskPriority(
        user.id, draft.task_id, { priority: draft.priority }, draft.expected_version,
      );
    }
    if (scope === 'task.cancel') {
      return this.personalAssistant.cancelTask(
        user.id, draft.task_id, draft.reason ? { reason: draft.reason } : undefined, draft.expected_version,
      );
    }
    if (scope === 'task.delete') {
      return this.personalAssistant.softDeleteTask(user.id, draft.task_id, draft.expected_version);
    }
    if (draft.changes?.status === 'completed') {
      return this.personalAssistant.completeTask(user.id, draft.task_id, undefined, draft.expected_version);
    }
    if (draft.changes?.status === 'pending') {
      return this.personalAssistant.reopenTask(user.id, draft.task_id, undefined, draft.expected_version);
    }
    return this.personalAssistant.updateTask(user.id, draft.task_id, draft.changes, draft.expected_version);
  }

  @Public()
  @Post('tasks/resolve')
  @HttpCode(200)
  async resolveTask(@Headers('authorization') authorization: string | undefined,
    @Headers('x-ai-tool-service') serviceToken: string | undefined, @Query() query: ToolTaskReadQueryDto,
    @Body() body: ResolveTaskReferenceDto) {
    const { user, payload } = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, 'task.query');
    if (!payload.did) throw new UnauthorizedException('Device-bound task delegation required');
    if (!this.personalAssistant) throw new ServiceUnavailableException('Task reads unavailable');
    const match = await this.personalAssistant.resolveTaskReference(user.id, body.reference, true);
    const task = await this.personalAssistant.getTask(user.id, match.id);
    return { items: [task], total: 1 };
  }

  @Public()
  @Post('event-prepare')
  async eventPrepare(@Headers('authorization') authorization: string | undefined, @Headers('x-ai-tool-service') serviceToken: string | undefined, @Query() query: ToolDelegatedEventQueryDto, @Body() body: any) {
    const owner = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, query.scope);
    if (!this.confirmations || !query.device_id || !body.operation) throw new BadRequestException('Confirmation prepare data required');
    if (body.operation !== query.scope.slice('event.'.length) || !['event.create','event.update','event.delete'].includes(query.scope))
      throw new BadRequestException('Calendar confirmation scope mismatch');
    if (body.operation === 'create' && (!body.payload
        || typeof body.payload.allow_conflict !== 'boolean'
        || !/^[a-f0-9]{64}$/.test(body.payload.conflict_version ?? '')))
      throw new BadRequestException('Calendar conflict consent and snapshot are required');
    return this.confirmations.prepare({userId:owner.payload.sub,deviceId:query.device_id,sessionId:query.session_id,operation:body.operation,payload:body.payload});
  }

  @Public()
  @Post('event-confirm')
  async eventConfirm(@Headers('authorization') authorization: string | undefined, @Headers('x-ai-tool-service') serviceToken: string | undefined, @Query() query: ToolDelegatedEventQueryDto, @Body() body: any) {
    const owner = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, query.scope);
    if (!this.confirmations || !query.device_id || !body.pending_id || !body.payload) throw new BadRequestException('Confirmation data required');
    return this.confirmations.confirm(body.pending_id, owner.payload.sub, query.device_id, query.session_id, body.payload, query.scope);
  }

  @Public()
  @Get('schedule')
  async schedule(@Headers('authorization') authorization: string | undefined,
    @Headers('x-ai-tool-service') serviceToken: string | undefined,
    @Query() query: ToolDelegationQueryDto) {
    const expected = this.config.get<string>('toolExecution.serviceToken') ?? '';
    if (!expected || !serviceToken || serviceToken !== expected) {
      throw new UnauthorizedException('Tool service authentication required');
    }
    const [scheme, token] = (authorization ?? '').split(' ');
    if (scheme?.toLowerCase() !== 'bearer' || !token) throw new UnauthorizedException('Delegation required');
    try {
      const payload = await this.jwt.verifyAsync<{ sub: string; typ: string; scope: string; sid: string; did?: string }>(token, {
        secret: this.config.getOrThrow<string>('auth.accessTokenSecret'),
        issuer: 'aiva-iot', audience: 'aiva-backend-tool-execution',
      });
      if (payload.typ !== 'tool_delegation' || payload.scope !== 'schedule.query' || !payload.sub || !payload.sid) throw new Error();
      if (payload.sid !== query.session_id) throw new Error();
      if (payload.did !== undefined) {
        if (!query.device_id || query.device_id !== payload.did) throw new Error();
        await this.devices.getOwned(payload.sub, payload.did);
      }
      const user = await this.users.getUserById(payload.sub);
      const role = await this.users.getUserRole(payload.sub);
      if (user.status !== 'active' || !user.email_verified_at) throw new Error();
      return this.calendar.listEvents({ id: user.id, email: user.email, display_name: user.display_name, role }, query.from, query.to);
    } catch {
      throw new UnauthorizedException('Invalid or expired delegation');
    }
  }

  @Public()
  @Get('event-query')
  async eventQuery(@Headers('authorization') authorization: string | undefined, @Headers('x-ai-tool-service') serviceToken: string | undefined, @Query() query: ToolDelegatedEventQueryDto) {
    const { user } = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, 'event.query');
    if (query.event_id) {
      if (!this.repository) throw new ServiceUnavailableException('Calendar repository unavailable');
      const target = await this.repository.voiceEventState(user.id, query.event_id);
      return {items: target && target.deleted_at == null ? [target] : [], target};
    }
    return this.calendar.listEvents(user, query.from, query.to, true);
  }

  @Public()
  @Get('assistant-summary')
  async assistantSummary(@Headers('authorization') authorization: string | undefined,
    @Headers('x-ai-tool-service') serviceToken: string | undefined,
    @Query() query: ToolAssistantQueryDto) {
    const { user } = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, 'schedule.query');
    if (!this.repository) throw new ServiceUnavailableException('Calendar repository unavailable');
    const from = query.from ? new Date(query.from) : undefined;
    const to = query.to ? new Date(query.to) : undefined;
    const events = query.include_events === false ? [] : (await this.calendar.listEvents(user, query.from, query.to)).items;
    const tasks = query.include_tasks === false ? [] : await this.repository.listAssistantTasks(user.id,
      query.mode ?? 'date', from, to);
    return { events, tasks };
  }

  @Public()
  @Get('assistant-report')
  async assistantReport(@Headers('authorization') authorization: string | undefined,
    @Headers('x-ai-tool-service') serviceToken: string | undefined,
    @Query() query: ToolDelegationQueryDto) {
    const { user } = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, 'schedule.query');
    if (!this.repository || !query.from || !query.to) throw new BadRequestException('Report range required');
    const from = new Date(query.from); const to = new Date(query.to);
    if (Number.isNaN(from.getTime()) || Number.isNaN(to.getTime()) || from >= to) {
      throw new BadRequestException('Invalid report range');
    }
    return this.repository.getAssistantTaskReport(user.id, from, to);
  }

  @Public()
  @Get('planning-context')
  async planningContext(@Headers('authorization') authorization: string | undefined,
    @Headers('x-ai-tool-service') serviceToken: string | undefined,
    @Query() query: ToolDelegationQueryDto) {
    const { user } = await this.authorize(authorization, serviceToken, query.session_id,
      query.device_id, 'schedule.query');
    const from = query.from ? Date.parse(query.from) : NaN;
    const to = query.to ? Date.parse(query.to) : NaN;
    if (!Number.isFinite(from) || !Number.isFinite(to) || from >= to) {
      throw new BadRequestException('A valid planning range is required');
    }
    if (!this.repository) throw new ServiceUnavailableException('Calendar repository unavailable');
    return this.repository.listPlanningContext(user.id, new Date(from), new Date(to));
  }

  @Public()
  @Post('planning-commit')
  async planningCommit(@Headers('authorization') authorization: string | undefined,
    @Headers('x-ai-tool-service') serviceToken: string | undefined,
    @Query() query: ToolDelegationQueryDto, @Body() body: unknown) {
    const { user, payload } = await this.authorize(authorization, serviceToken, query.session_id,
      query.device_id, 'planning.commit');
    if (!payload.did || payload.did !== query.device_id) {
      throw new ForbiddenException('A device-bound planning delegation is required');
    }
    if (!this.repository) throw new ServiceUnavailableException('Calendar repository unavailable');
    return this.repository.commitPlanningDraft(user.id, body);
  }

  @Public()
  @Get('assistant-plan-progress')
  async assistantPlanProgress(@Headers('authorization') authorization: string | undefined,
    @Headers('x-ai-tool-service') serviceToken: string | undefined,
    @Query() query: ToolDelegationQueryDto) {
    const { user } = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, 'schedule.query');
    if (!this.repository) throw new ServiceUnavailableException('Calendar repository unavailable');
    return { plans: await this.repository.listAssistantPlanProgress(user.id) };
  }

  @Public()
  @Post('event-check-conflict')
  async eventConflict(@Headers('authorization') authorization: string | undefined, @Headers('x-ai-tool-service') serviceToken: string | undefined, @Query() query: ToolDelegatedEventQueryDto, @Body() body: Record<string, unknown>) {
    const { user } = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, 'event.check_conflict');
    const checked = await this.calendar.checkConflict(user, body);
    if (typeof body.event_id === 'string') return checked;
    if (!('starts_at' in checked) || !('ends_at' in checked))
      throw new BadRequestException('Calendar conflict range is required');
    if (!this.repository) throw new ServiceUnavailableException('Calendar repository unavailable');
    return { ...checked, ...await this.repository.voiceCreateConflict(
      user.id, new Date(checked.starts_at), new Date(checked.ends_at)) };
  }

  @Public()
  @Post('event-create')
  async eventCreate(@Headers('authorization') authorization: string | undefined, @Headers('x-ai-tool-service') serviceToken: string | undefined, @Query() query: ToolDelegatedEventQueryDto, @Body() body: ToolDelegatedEventDto) {
    const owner = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, 'event.create');
    if (body.confirmed !== true) throw new BadRequestException('Calendar confirmation required');
    if (!body.confirmation_proof) throw new BadRequestException('Calendar confirmation proof required');
    if (typeof body.allow_conflict !== 'boolean' || !/^[a-f0-9]{64}$/.test(body.conflict_version ?? ''))
      throw new BadRequestException('Calendar conflict consent and snapshot are required');
    await this.assertCalendarWriteAllowed('create', owner.payload.sub, query.device_id, body);
    const secret = this.config.get<string>('toolExecution.voiceMutationSecret');
    if (!secret || !query.device_id) throw new ForbiddenException('Calendar voice write proof is not configured');
    const operation = { userId: owner.payload.sub, deviceId: query.device_id, sessionId: query.session_id,
      operation: 'create' as const, operationId: body.idempotency_key, title: body.title,
      startsAt: body.starts_at, endsAt: body.ends_at, timezone: body.timezone ?? 'UTC',
      conflictVersion: body.conflict_version, allowConflict: body.allow_conflict };
    verifyConfirmationProof(body.confirmation_proof, operation, secret);
    if (!this.repository) throw new ServiceUnavailableException('Calendar repository unavailable');
    return this.repository.executeVoiceMutation(operation);
  }

  @Public()
  @Post('event-update')
  async eventUpdate(@Headers('authorization') authorization: string | undefined, @Headers('x-ai-tool-service') serviceToken: string | undefined, @Query() query: ToolDelegatedEventQueryDto, @Body() body: ToolDelegatedEventDto) {
    const owner = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, 'event.update');
    if (body.confirmed !== true) throw new BadRequestException('Calendar confirmation required');
    const secret = this.config.get<string>('toolExecution.voiceMutationSecret');
    if (!query.event_id) throw new BadRequestException('Event ID required');
    await this.assertCalendarWriteAllowed('update', owner.payload.sub, query.device_id, body, query.event_id);
    if (!secret || !query.device_id) throw new ForbiddenException('Calendar writes are disabled');
    const operation = { userId: owner.payload.sub, deviceId: query.device_id, sessionId: query.session_id, operation: 'update' as const, operationId: body.idempotency_key, eventId: query.event_id, title: body.title, startsAt: body.starts_at, endsAt: body.ends_at, timezone: body.timezone ?? 'UTC', expectedVersion: body.expected_version, conflictVersion: body.conflict_version };
    verifyConfirmationProof(body.confirmation_proof, operation, secret);
    if (!this.repository) throw new ServiceUnavailableException('Calendar repository unavailable');
    return this.repository.executeVoiceMutation(operation);
  }

  @Public()
  @Post('event-delete')
  async eventDelete(@Headers('authorization') authorization: string | undefined, @Headers('x-ai-tool-service') serviceToken: string | undefined, @Query() query: ToolDelegatedEventQueryDto, @Body() body: ToolDelegatedDeleteDto) {
    const owner = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, 'event.delete');
    if (body.confirmed !== true) throw new BadRequestException('Calendar confirmation required');
    const secret = this.config.get<string>('toolExecution.voiceMutationSecret');
    await this.assertCalendarWriteAllowed('delete', owner.payload.sub, query.device_id, body, body.event_id);
    if (!secret || !query.device_id) throw new ForbiddenException('Calendar writes are disabled');
    const operation = { userId: owner.payload.sub, deviceId: query.device_id, sessionId: query.session_id, operation: 'delete' as const, operationId: body.idempotency_key, eventId: body.event_id, expectedVersion: body.expected_version };
    verifyConfirmationProof(body.confirmation_proof, operation, secret);
    if (!this.repository) throw new ServiceUnavailableException('Calendar repository unavailable');
    return this.repository.executeVoiceMutation(operation);
  }

  private async authorize(authorization: string | undefined, serviceToken: string | undefined, sessionId: string, deviceId: string | undefined, scope: string) {
    const expected = this.config.get<string>('toolExecution.serviceToken') ?? '';
    if (!expected || serviceToken !== expected) throw new UnauthorizedException('Tool service authentication required');
    const [scheme, token] = (authorization ?? '').split(' ');
    if (scheme?.toLowerCase() !== 'bearer' || !token) throw new UnauthorizedException('Delegation required');
    try {
      const payload = await this.jwt.verifyAsync<{ sub: string; typ: string; scope: string; sid: string; did?: string }>(token, { secret: this.config.getOrThrow<string>('auth.accessTokenSecret'), issuer: 'aiva-iot', audience: 'aiva-backend-tool-execution' });
      if (payload.typ !== 'tool_delegation' || payload.scope !== scope || payload.sid !== sessionId || !payload.sub) throw new Error();
      if (payload.did !== undefined && (!deviceId || payload.did !== deviceId)) throw new Error();
      if (payload.did !== undefined) await this.devices.getOwned(payload.sub, payload.did);
      const user = await this.users.getUserById(payload.sub); const role = await this.users.getUserRole(payload.sub);
      if (user.status !== 'active' || !user.email_verified_at) throw new Error();
      return { user: { id: user.id, email: user.email, display_name: user.display_name, role }, payload };
    } catch { throw new UnauthorizedException('Invalid or expired delegation'); }
  }

  private async assertCalendarWriteAllowed(operation: 'create'|'update'|'delete', userId: string,
    deviceId: string | undefined, body: Partial<ToolDelegatedEventDto>, eventId?: string) {
    if (this.config.get<boolean>('toolExecution.calendarWritesEnabled') === true) return;
    const test = this.config.get<any>('toolExecution.productionCalendarTest');
    const expiresAt = Date.parse(test?.expiresAt ?? '');
    if (!test?.enabled || this.config.get<string>('database.name') !== 'aiva_iot'
      || !Number.isFinite(expiresAt) || Date.now() >= expiresAt
      || userId !== test.userId || !deviceId || deviceId !== test.deviceId) {
      throw new ForbiddenException('Calendar writes are disabled');
    }
    if (operation === 'update') throw new ForbiddenException('Calendar test updates are disabled');
    if (operation === 'create') {
      if (body.title !== test.title || Date.parse(body.starts_at ?? '') !== Date.parse(test.startsAt)
        || Date.parse(body.ends_at ?? '') !== Date.parse(test.endsAt)
        || body.timezone !== test.timezone) {
        throw new ForbiddenException('Calendar test payload is outside the approved scope');
      }
      return;
    }
    if (!eventId || !this.repository) throw new ForbiddenException('Calendar test cleanup target is unavailable');
    const existing = await this.repository.findEvent(userId, eventId);
    if (!existing || existing.title !== test.title || existing.timezone !== test.timezone
      || existing.starts_at.getTime() !== Date.parse(test.startsAt)
      || existing.ends_at?.getTime() !== Date.parse(test.endsAt)) {
      throw new ForbiddenException('Calendar test cleanup target is outside the approved scope');
    }
  }
}
