import { UpdatePlanDto } from '../personal-assistant/dto/personal-assistant.dto';
import { ToolDeadlineQueryDto,ToolDeadlineConfigureDto,ToolDeadlineReceiptDto, ToolSavedPlanPrepareDto, ToolSavedPlanCommitDto } from './tool-execution.dto';
import { BadRequestException, Body, ConflictException, Controller, Get, Headers, HttpCode, NotFoundException, Post, Query, ServiceUnavailableException, UnauthorizedException, ForbiddenException } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import { JwtService } from '@nestjs/jwt';
import { Public } from '../../common/decorators/public.decorator';
import { UsersService } from '../users/users.service';
import { CalendarService } from './calendar.service';
import { CalendarRepository } from './calendar.repository';
import { verifyConfirmationProof, voiceMutationInput } from './voice-mutation';
import { ToolDelegatedEventDto, ToolDelegatedDeleteDto, ToolDelegatedEventQueryDto, ToolDelegationQueryDto, ToolAssistantQueryDto, ToolTaskLookupQueryDto, ToolTaskReadQueryDto, ToolTaskCreateDto, ToolTaskCommitDto } from './tool-execution.dto';
import { ListRemindersQueryDto, ListTasksQueryDto, ResolveTaskReferenceDto } from '../personal-assistant/dto/personal-assistant.dto';
import { PersonalAssistantService } from '../personal-assistant/personal-assistant.service';
import { ToolReminderAttemptDto, ToolReminderChangeDto, ToolReminderChangeCommitDto, ToolReminderEventQueryDto, ToolReminderPrepareDto, ToolSeriesReminderPrepareDto, ToolReminderQueryDto, ToolTaskUpdateDto } from './tool-execution.dto';
import { DevicesService, isolatedDeviceGrant } from '../devices/devices.service';
import { CalendarConfirmationService } from './confirmation.service';
import { ToolExecutionReceiptDto } from './tool-execution.dto';
import { ToolStandaloneReminderPrepareDto } from './tool-execution.dto';

@Controller('internal/tool-execution')
export class ToolExecutionController {
  constructor(private readonly jwt: JwtService, private readonly config: ConfigService,
    private readonly users: UsersService, private readonly calendar: CalendarService,
    private readonly devices: DevicesService, private readonly repository?: CalendarRepository,
    private readonly confirmations?: CalendarConfirmationService,
    private readonly personalAssistant?: PersonalAssistantService) {}

  @Public()
  @Post('execution-receipt')
  @HttpCode(200)
  async executionReceipt(@Headers('authorization') authorization:string|undefined,
    @Headers('x-ai-tool-service') serviceToken:string|undefined,@Query() query:ToolTaskReadQueryDto,
    @Body() body:ToolExecutionReceiptDto) {
    const scope=body.scope==='deadline.configure' || body.scope==='task.delete' ? 'task.update' : body.scope==='plan.update' ? 'planning.commit' : body.scope;
    const {user,payload}=await this.authorize(authorization,serviceToken,query.session_id,query.device_id,scope);
    if (!payload.did) throw new UnauthorizedException('Device-bound receipt required');
    if (body.scope==='planning.commit' || body.scope.startsWith('event.')) {
      if (!this.repository || !body.arguments) return {status:'UNKNOWN'};
      const result=await this.repository.executionReceipt(user.id,payload.did,query.session_id,body.scope,body.arguments);
      return {...result,user_id:user.id,device_id:payload.did,session_id:query.session_id,scope:body.scope};
    }
    if (!this.confirmations || !this.personalAssistant || !body.pending_id) return {status:'UNKNOWN'};
    const result=await this.confirmations.executionReceipt(body.pending_id,user.id,payload.did,query.session_id,body.scope,
      result=>body.scope.startsWith('reminder.') ? this.personalAssistant!.getReminder(user.id,result.id)
        : body.scope==='deadline.configure' ? this.personalAssistant!.taskWarningConfiguration(user.id,result.id)
        : body.scope==='plan.update' ? this.personalAssistant!.getPlan(user.id,result.id)
        : body.scope==='task.delete' ? this.personalAssistant!.taskDeletionReceipt(user.id,result.id)
        : this.personalAssistant!.getTask(user.id,result.id));
    return {...result,user_id:user.id,device_id:payload.did,session_id:query.session_id,scope:body.scope};
  }

  @Public()
  @Get('reminders')
  async readReminders(@Headers('authorization') authorization: string | undefined,
    @Headers('x-ai-tool-service') serviceToken: string | undefined, @Query() query: ToolReminderQueryDto) {
    const { user, payload } = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, 'reminder.query');
    if (!payload.did) throw new UnauthorizedException('Device-bound reminder delegation required');
    if (!this.personalAssistant) throw new ServiceUnavailableException('Reminder reads unavailable');
    const filters = new ListRemindersQueryDto();
    filters.event_id = query.event_id;
    filters.page = query.page ?? 1;
    filters.limit = 50;
    const result = await this.personalAssistant.listReminders(user.id, filters);
    return result;
  }

  @Public()
  @Get('reminders/events')
  async readReminderEvents(@Headers('authorization') authorization: string | undefined,
    @Headers('x-ai-tool-service') serviceToken: string | undefined, @Query() query: ToolReminderEventQueryDto) {
    const { user, payload } = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, 'reminder.query');
    if (!payload.did) throw new UnauthorizedException('Device-bound reminder delegation required');
    if (!this.personalAssistant) throw new ServiceUnavailableException('Reminder reads unavailable');
    return this.personalAssistant.readReminderEvents(user.id, query.event_id, query.from, query.to,query.occurrence_start);
  }

  @Public()
  @Post('reminders/create-prepare')
  @HttpCode(200)
  async prepareReminder(@Headers('authorization') authorization: string | undefined,
    @Headers('x-ai-tool-service') serviceToken: string | undefined, @Query() query: ToolTaskReadQueryDto,
    @Body() body: ToolReminderPrepareDto) {
    const { user, payload } = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, 'reminder.create');
    if (!payload.did) throw new UnauthorizedException('Device-bound reminder delegation required');
    if (!this.personalAssistant || !this.confirmations) throw new ServiceUnavailableException('Reminder creation unavailable');
    if (body.event_id) {
      const { items } = await this.personalAssistant.readReminderEvents(user.id, body.event_id,undefined,undefined,body.occurrence_start);
      if (items[0]?.version !== body.expected_version) throw new ConflictException('Event snapshot changed');
    } else if (!body.message || !body.remind_at) {
      throw new BadRequestException('Independent reminder requires message and remind_at');
    }
    return this.confirmations.prepare({
      userId: user.id, deviceId: payload.did, sessionId: query.session_id,
      operation: 'reminder.create', payload: {
        event_id: body.event_id, expected_version: body.expected_version,
        offset_minutes: body.offset_minutes, immediate: body.immediate, both: body.both === true,
        message: body.message, remind_at: body.remind_at, timezone: body.timezone,
        occurrence_start:body.occurrence_start,
      },
    });
  }

  @Public()
  @Post('reminders/create-confirm')
  @HttpCode(200)
  async confirmReminder(@Headers('authorization') authorization: string | undefined,
    @Headers('x-ai-tool-service') serviceToken: string | undefined, @Query() query: ToolTaskReadQueryDto,
    @Body() body: ToolTaskCommitDto) {
    const { user, payload } = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, 'reminder.create');
    if (!payload.did) throw new UnauthorizedException('Device-bound reminder delegation required');
    if (!this.personalAssistant || !this.confirmations) throw new ServiceUnavailableException('Reminder creation unavailable');
    return this.confirmations.executeTask(body.pending_id,user.id,payload.did,query.session_id,'reminder.create',draft=>
      this.personalAssistant!.createReminder(user.id, {
      event_id: draft.event_id, offset_minutes: draft.offset_minutes,
      occurrence_start:draft.occurrence_start,
      channel: draft.both ? 'BOTH' : 'WEB', device_id: draft.both ? payload.did : undefined,
      message: draft.message || 'Nhắc nhở', remind_at: draft.remind_at, timezone: draft.timezone,
    }, draft.event_id ? { expectedVersion: draft.expected_version, immediate: draft.immediate } : undefined));
  }

  @Public()
  @Post('reminders/standalone-prepare')
  @HttpCode(200)
  async prepareStandaloneReminder(@Headers('authorization') authorization: string | undefined,
    @Headers('x-ai-tool-service') serviceToken: string | undefined, @Query() query: ToolTaskReadQueryDto,
    @Body() body: ToolStandaloneReminderPrepareDto) {
    const { user, payload } = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, 'reminder.create');
    if (!payload.did || !this.confirmations || !this.personalAssistant) throw new ServiceUnavailableException('Independent reminders unavailable');
    if (!body.message || !body.remind_at) throw new BadRequestException('Independent reminder requires message and remind_at');
    return this.confirmations.prepare({userId:user.id, deviceId:payload.did, sessionId:query.session_id,
      operation:'reminder.create', payload:{message:body.message, remind_at:body.remind_at,
        timezone:body.timezone, both:body.both === true}});
  }

  @Public()
  @Post('reminders/standalone-confirm')
  @HttpCode(200)
  async confirmStandaloneReminder(@Headers('authorization') authorization: string | undefined,
    @Headers('x-ai-tool-service') serviceToken: string | undefined, @Query() query: ToolTaskReadQueryDto,
    @Body() body: ToolTaskCommitDto) {
    const { user, payload } = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, 'reminder.create');
    if (!payload.did || !this.confirmations || !this.personalAssistant) throw new ServiceUnavailableException('Independent reminders unavailable');
    return this.confirmations.executeTask(body.pending_id,user.id,payload.did,query.session_id,'reminder.create',draft=>
      this.personalAssistant!.createReminder(user.id,{message:draft.message,remind_at:draft.remind_at,
        timezone:draft.timezone,channel:draft.both?'BOTH':'WEB',device_id:draft.both?payload.did:undefined}));
  }

  @Public()
  @Post('reminders/standalone-reject')
  @HttpCode(200)
  async rejectStandaloneReminder(@Headers('authorization') authorization: string | undefined,
    @Headers('x-ai-tool-service') serviceToken: string | undefined, @Query() query: ToolTaskReadQueryDto,
    @Body() body: ToolTaskCommitDto) {
    const { user, payload } = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, 'reminder.create');
    if (!payload.did || !this.confirmations) throw new ForbiddenException('Device confirmation required');
    this.confirmations.consumeTask(body.pending_id,user.id,payload.did,query.session_id,'reminder.create');
    return {rejected:true};
  }

  @Public()
  @Post('reminders/series-prepare')
  @HttpCode(200)
  async prepareSeriesReminder(@Headers('authorization') authorization: string | undefined,
    @Headers('x-ai-tool-service') serviceToken: string | undefined, @Query() query: ToolTaskReadQueryDto,
    @Body() body: ToolSeriesReminderPrepareDto) {
    const { user, payload } = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, 'reminder.create');
    if (!payload.did || !this.confirmations || !this.personalAssistant)
      throw new ServiceUnavailableException('Device-bound series reminders unavailable');
    if (Date.parse(body.from) >= Date.parse(body.to))
      throw new BadRequestException('Invalid reminder scope');
    const {items} = await this.personalAssistant.readReminderEvents(user.id,body.event_id,body.from,body.to);
    const approved = new Set(body.occurrence_starts);
    const slots = items.map(row=>({
      original_start_at:row.original_start_at, starts_at:row.starts_at, ends_at:row.ends_at,
      title:row.title, timezone:row.timezone, recurrence_rule:row.recurrence_rule,
      remind_at:new Date(Date.parse(row.starts_at)-body.offset_minutes*60000).toISOString(),
    }));
    if (slots.length !== approved.size || slots.some(slot=>!slot.recurrence_rule ||
        !approved.delete(slot.original_start_at) || Date.parse(slot.remind_at)<=Date.now()))
      throw new ConflictException('Series reminder scope changed or contains a past reminder time');
    const pending = this.confirmations.prepare({userId:user.id,deviceId:payload.did,sessionId:query.session_id,
      operation:'reminder.create.series',payload:{event_id:body.event_id,offset_minutes:body.offset_minutes,both:body.both,slots}});
    return {...pending,slots};
  }

  @Public()
  @Post('reminders/series-reject')
  @HttpCode(200)
  async rejectSeriesReminder(@Headers('authorization') authorization: string | undefined,
    @Headers('x-ai-tool-service') serviceToken: string | undefined, @Query() query: ToolTaskReadQueryDto,
    @Body() body: ToolTaskCommitDto) {
    const {user,payload} = await this.authorize(authorization,serviceToken,query.session_id,query.device_id,'reminder.create');
    if (!payload.did || !this.confirmations) throw new ForbiddenException('Device confirmation required');
    this.confirmations.consumeTask(body.pending_id,user.id,payload.did,query.session_id,'reminder.create.series');
    return {rejected:true};
  }

  @Public()
  @Post('reminders/series-confirm')
  @HttpCode(200)
  async confirmSeriesReminder(@Headers('authorization') authorization: string | undefined,
    @Headers('x-ai-tool-service') serviceToken: string | undefined, @Query() query: ToolTaskReadQueryDto,
    @Body() body: ToolTaskCommitDto) {
    const {user,payload} = await this.authorize(authorization,serviceToken,query.session_id,query.device_id,'reminder.create');
    const service=this.personalAssistant, deviceId=payload.did;
    if (!deviceId || !service || !this.confirmations)
      throw new ServiceUnavailableException('Device-bound series reminders unavailable');
    return this.confirmations.executeTask(body.pending_id,user.id,deviceId,query.session_id,'reminder.create.series',async draft=>{
      const results = [];
      for (const slot of draft.slots) {
        const key = slot.original_start_at;
        try {
          const {items} = await service.readReminderEvents(user.id,draft.event_id,undefined,undefined,key);
          const row = items[0];
          if (!row || row.status !== 'scheduled' || row.original_start_at !== key ||
              (['starts_at','ends_at','title','timezone','recurrence_rule'] as const).some(k=>row[k]!==slot[k]) ||
              Date.parse(slot.remind_at)<=Date.now()) {
            results.push({original_start_at:key,status:'FAILED'});
            continue;
          }
          const written = await service.createReminder(user.id,{
            event_id:draft.event_id,occurrence_start:key,offset_minutes:draft.offset_minutes,
            channel:draft.both?'BOTH':'WEB',device_id:draft.both?deviceId:undefined,message:slot.title,
          },{expectedVersion:row.version,immediate:false});
          const read = await service.getReminder(user.id,written.id);
          const verified = read.event_id===draft.event_id && read.original_start_at===key &&
            read.advance_minutes===draft.offset_minutes && Date.parse(read.remind_at)===Date.parse(slot.remind_at) &&
            read.deliveries.some(d=>d.channel==='WEB') &&
            (!draft.both || read.deliveries.some(d=>d.channel==='VOICE' && d.device_id===deviceId));
          results.push({original_start_at:key,status:verified?'SUCCESS':'UNKNOWN',...(verified?{data:read}:{})});
        } catch (error) {
          results.push({original_start_at:key,status:
            error && typeof error==='object' && 'transactionRolledBack' in error ? 'FAILED' : 'UNKNOWN'});
        }
      }
      return {results};
    });
  }

  @Public()
  @Post('reminders/change-prepare')
  @HttpCode(200)
  async prepareReminderChange(@Headers('authorization') authorization: string | undefined,
    @Headers('x-ai-tool-service') serviceToken: string | undefined, @Query() query: ToolTaskReadQueryDto,
    @Body() body: ToolReminderChangeDto) {
    const scope = body.action === 'delete' ? 'reminder.delete' : 'reminder.update';
    const {user, payload} = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, scope);
    if (!payload.did || !this.personalAssistant || !this.confirmations)
      throw new ServiceUnavailableException('Device-bound reminder changes unavailable');
    const preview = await this.personalAssistant.updateReminder(user.id, body.reminder_id, body,
      {action:body.action, expectedRevision:body.expected_revision, deviceId:payload.did, preview:true});
    const pending = this.confirmations.prepare({userId:user.id, deviceId:payload.did,
      sessionId:query.session_id, operation:scope, payload:{...body, event_version:preview.event_version}});
    return {...pending, preview};
  }

  @Public()
  @Post('reminders/change-confirm')
  @HttpCode(200)
  async confirmReminderChange(@Headers('authorization') authorization: string | undefined,
    @Headers('x-ai-tool-service') serviceToken: string | undefined, @Query() query: ToolTaskReadQueryDto,
    @Body() body: ToolReminderChangeCommitDto) {
    const scope = body.action === 'delete' ? 'reminder.delete' : 'reminder.update';
    const {user, payload} = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, scope);
    if (!payload.did || !this.personalAssistant || !this.confirmations)
      throw new ServiceUnavailableException('Device-bound reminder changes unavailable');
    return this.confirmations.executeTask(body.pending_id,user.id,payload.did,query.session_id,scope,async draft=>{
    if (draft.action !== body.action) throw new ConflictException('Reminder confirmation action changed');
    return this.personalAssistant!.updateReminder(user.id,draft.reminder_id,draft,
      {action:draft.action,expectedRevision:draft.expected_revision,
       expectedEventVersion:draft.event_version,deviceId:payload.did!});
    },body.action);
  }

  @Public()
  @Post('reminders/change-reject')
  @HttpCode(200)
  async rejectReminderChange(@Headers('authorization') authorization: string | undefined,
    @Headers('x-ai-tool-service') serviceToken: string | undefined, @Query() query: ToolTaskReadQueryDto,
    @Body() body: ToolReminderChangeCommitDto) {
    const scope = body.action === 'delete' ? 'reminder.delete' : 'reminder.update';
    const {user,payload} = await this.authorize(authorization,serviceToken,query.session_id,query.device_id,scope);
    if (!payload.did || !this.confirmations) throw new ForbiddenException('Device confirmation required');
    this.confirmations.consumeTask(body.pending_id,user.id,payload.did,query.session_id,scope);
    return {rejected:true};
  }

  @Public()
  @Post('reminders/voice-claim')
  @HttpCode(200)
  async claimVoiceReminder(@Headers('authorization') authorization: string | undefined,
    @Headers('x-ai-tool-service') serviceToken: string | undefined, @Query() query: ToolTaskReadQueryDto) {
    const { user, payload } = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, 'reminder.delivery');
    if (!payload.did || !this.personalAssistant) throw new UnauthorizedException('Device-bound delivery required');
    const item = await this.personalAssistant.voiceReminderDelivery(user.id, payload.did);
    if (!item) return { item: null };
    const grant = await this.jwt.signAsync({
      typ: 'reminder_playback', sub: user.id, did: payload.did, sid: query.session_id,
      delivery: item.delivery_id, reminder: item.reminder_id,
    }, { secret: this.config.getOrThrow<string>('auth.accessTokenSecret'),
      issuer: 'aiva-iot', audience: 'reminder-playback', expiresIn: 120 });
    return { item, grant };
  }

  @Public()
  @Post('reminders/voice-ready')
  @HttpCode(200)
  async readyVoiceReminder(@Headers('authorization') authorization: string | undefined,
    @Headers('x-ai-tool-service') serviceToken: string | undefined, @Query() query: ToolTaskReadQueryDto,
    @Body() body: ToolReminderAttemptDto) {
    const grant = await this.voiceGrant(authorization, serviceToken, query, body);
    return { item: await this.personalAssistant!.voiceReminderDelivery(grant.sub, grant.did, grant) };
  }

  @Public()
  @Post('reminders/voice-complete')
  @HttpCode(200)
  async completeVoiceReminder(@Headers('authorization') authorization: string | undefined,
    @Headers('x-ai-tool-service') serviceToken: string | undefined, @Query() query: ToolTaskReadQueryDto,
    @Body() body: ToolReminderAttemptDto) {
    const grant = await this.voiceGrant(authorization, serviceToken, query, body);
    return this.personalAssistant!.completeVoiceReminderDelivery(grant.sub, grant.did, grant.delivery, grant.reminder);
  }

  @Public()
  @Post('reminders/voice-fail')
  @HttpCode(200)
  async failVoiceReminder(@Headers('authorization') authorization: string | undefined,
    @Headers('x-ai-tool-service') serviceToken: string | undefined, @Query() query: ToolTaskReadQueryDto,
    @Body() body: ToolReminderAttemptDto) {
    const grant = await this.voiceGrant(authorization, serviceToken, query, body);
    return this.personalAssistant!.failVoiceReminderDelivery(grant.sub, grant.did, grant.delivery, grant.reminder);
  }

  private async voiceGrant(authorization: string | undefined, serviceToken: string | undefined,
    query: ToolTaskReadQueryDto, body: ToolReminderAttemptDto) {
    const { user, payload } = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, 'reminder.delivery');
    if (!payload.did || !this.personalAssistant) throw new UnauthorizedException('Device-bound delivery required');
    try {
      const grant = await this.jwt.verifyAsync<{ typ: string; sub: string; did: string; sid: string; delivery: string; reminder: string }>(
        body.grant, { secret: this.config.getOrThrow<string>('auth.accessTokenSecret'),
          issuer: 'aiva-iot', audience: 'reminder-playback' });
      if (grant.typ !== 'reminder_playback' || grant.sub !== user.id || grant.did !== payload.did ||
          grant.sid !== query.session_id || !/^[1-9]\d{0,18}$/.test(grant.delivery) ||
          !/^[1-9]\d{0,18}$/.test(grant.reminder)) throw new Error();
      return grant;
    } catch { throw new UnauthorizedException('Invalid playback grant'); }
  }

  @Public()
  @Post('tasks/deadline-receipts')
  @HttpCode(200)
  async deadlineReceipts(@Headers('authorization') authorization:string|undefined,
    @Headers('x-ai-tool-service') serviceToken:string|undefined,@Query() query:ToolTaskReadQueryDto) {
    const {user,payload}=await this.authorize(authorization,serviceToken,query.session_id,query.device_id,'reminder.query');
    if(!payload.did||!this.personalAssistant) throw new UnauthorizedException('Device-bound receipt required');
    return this.personalAssistant.deadlineReceiptTargets(user.id,payload.did);
  }

  @Public()
  @Post('tasks/deadline-acknowledge')
  @HttpCode(200)
  async acknowledgeDeadline(@Headers('authorization') authorization:string|undefined,
    @Headers('x-ai-tool-service') serviceToken:string|undefined,@Query() query:ToolTaskReadQueryDto,
    @Body() body:ToolDeadlineReceiptDto) {
    const {user,payload}=await this.authorize(authorization,serviceToken,query.session_id,query.device_id,'reminder.update');
    if(!payload.did||!this.personalAssistant) throw new UnauthorizedException('Device-bound receipt required');
    return this.personalAssistant.acknowledgeDeadlineWarning(user.id,payload.did,body.reminder_id,body.delivery_id);
  }

  @Public()
  @Post('tasks/deadline-query')
  @HttpCode(200)
  async readDeadlineConfig(@Headers('authorization') authorization:string|undefined,
    @Headers('x-ai-tool-service') serviceToken:string|undefined,@Query() query:ToolTaskReadQueryDto,
    @Body() body:ToolDeadlineQueryDto) {
    const {user,payload}=await this.authorize(authorization,serviceToken,query.session_id,query.device_id,'task.query');
    if(!payload.did||!this.personalAssistant) throw new UnauthorizedException('Device-bound task access required');
    return this.personalAssistant.taskWarningConfiguration(user.id,body.task_id);
  }

  @Public()
  @Post('tasks/deadline-prepare')
  @HttpCode(200)
  async prepareDeadlineConfig(@Headers('authorization') authorization:string|undefined,
    @Headers('x-ai-tool-service') serviceToken:string|undefined,@Query() query:ToolTaskReadQueryDto,
    @Body() body:ToolDeadlineConfigureDto) {
    const {user,payload}=await this.authorize(authorization,serviceToken,query.session_id,query.device_id,'task.update');
    if(!payload.did||!this.personalAssistant||!this.confirmations) throw new UnauthorizedException('Device-bound configuration required');
    if(body.enabled===undefined&&body.minutes===undefined) throw new BadRequestException('Configuration change required');
    const current=await this.personalAssistant.taskWarningConfiguration(user.id,body.task_id);
    if(current.revision!==body.expected_revision) throw new ConflictException('Deadline snapshot changed');
    return this.confirmations.prepare({userId:user.id,deviceId:payload.did,sessionId:query.session_id,
      operation:'deadline.configure',payload:{...body}});
  }

  @Public()
  @Post('tasks/deadline-reject')
  @HttpCode(200)
  async rejectDeadlineConfig(@Headers('authorization') authorization:string|undefined,
    @Headers('x-ai-tool-service') serviceToken:string|undefined,@Query() query:ToolTaskReadQueryDto,
    @Body() body:ToolTaskCommitDto) {
    const {user,payload}=await this.authorize(authorization,serviceToken,query.session_id,query.device_id,'task.update');
    if(!payload.did||!this.confirmations) throw new UnauthorizedException('Device-bound configuration required');
    this.confirmations.consumeTask(body.pending_id,user.id,payload.did,query.session_id,'deadline.configure');
    return {rejected:true};
  }

  @Public()
  @Post('tasks/deadline-confirm')
  @HttpCode(200)
  async confirmDeadlineConfig(@Headers('authorization') authorization:string|undefined,
    @Headers('x-ai-tool-service') serviceToken:string|undefined,@Query() query:ToolTaskReadQueryDto,
    @Body() body:ToolTaskCommitDto) {
    const {user,payload}=await this.authorize(authorization,serviceToken,query.session_id,query.device_id,'task.update');
    if(!payload.did||!this.personalAssistant||!this.confirmations) throw new UnauthorizedException('Device-bound configuration required');
    return this.confirmations.executeTask(body.pending_id,user.id,payload.did,query.session_id,'deadline.configure',
      draft=>this.personalAssistant!.taskWarningConfiguration(user.id,draft.task_id,draft));
  }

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
        description: body.description, parent_task_id: body.parent_task_id, priority:body.priority},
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
    return this.confirmations.executeTask(body.pending_id,user.id,payload.did,query.session_id,'task.create',
      draft=>this.personalAssistant!.createTask(user.id,draft));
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
      page.priority = query.priority;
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
    if (body.action === 'delete') {
      if (body.title !== undefined || body.description !== undefined || body.due_at !== undefined ||
          body.priority !== undefined || body.transition !== undefined) {
        throw new BadRequestException('Delete action cannot be mixed with other task changes');
      }
      return this.confirmations.prepare({ userId: user.id, deviceId: payload.did, sessionId: query.session_id,
        operation: 'task.delete', payload: { task_id: current.id, expected_version: body.expected_version, action: 'delete' } });
    }
    const changes = {
      ...(typeof body.title === 'string' ? { title: body.title.trim() } : {}),
      ...(typeof body.description === 'string' ? { description: body.description.trim() } : {}),
      ...(typeof body.due_at === 'string' ? { due_at: body.due_at } : {}),
    };
    if ((body.transition || body.priority) && (Object.keys(changes).length || (body.transition && body.priority))) {
      throw new BadRequestException('Task transition or priority requires separate confirmation');
    }
    if ((!Object.keys(changes).length && !body.priority && !body.transition) || changes.title === '') throw new BadRequestException('Valid task changes required');
    return this.confirmations.prepare({userId: user.id, deviceId: payload.did, sessionId: query.session_id,
      operation: 'task.update', payload: {task_id: current.id, expected_version: body.expected_version, changes: { ...changes,
        ...(body.priority ? { priority: body.priority } : {}),
        ...(body.transition ? { transition: body.transition } : {}),
      }}});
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
    if (body.action === 'delete') {
      return this.confirmations.executeTask(body.pending_id, user.id, payload.did, query.session_id, 'task.delete',
        async draft => ({ ...(await this.personalAssistant!.deleteTask(user.id, draft.task_id, draft.expected_version)), deleted: true }),
        'delete');
    }
    return this.confirmations.executeTask(body.pending_id,user.id,payload.did,query.session_id,'task.update',
      draft => {
        const service = this.personalAssistant!;
        const { task_id: id, expected_version: version, changes } = draft;
        if (changes.priority) return service.updateTaskPriority(user.id, id, { priority: changes.priority }, version);
        switch (changes.transition) {
          case 'complete': return service.completeTask(user.id, id, undefined, version);
          case 'not_completed': return service.confirmTaskResult(user.id, id, false, undefined, version);
          case 'reopen': return service.reopenTask(user.id, id, undefined, version);
          case 'cancel': return service.cancelTask(user.id, id, undefined, version);
          default: return service.updateTask(user.id, id, changes, version);
        }
      });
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
    try {
      const match = await this.personalAssistant.resolveTaskReference(user.id, body.reference, true,body);
      const task = await this.personalAssistant.getTask(user.id, match.id);
      return { items: [task], total: 1 };
    } catch (error) {
      if (error instanceof ConflictException) {
        const detail = error.getResponse();
        if (typeof detail === 'object' && 'error' in detail && detail.error === 'AMBIGUOUS_TASK_REFERENCE'
            && 'candidates' in detail && Array.isArray(detail.candidates)) {
          return { error: detail.error, candidates: detail.candidates };
        }
      }
      throw error;
    }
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
    let preview;
    if (body.operation==='delete') {
      if (!this.repository || !body.payload?.event_id) throw new BadRequestException('Calendar delete target required');
      preview=await this.repository.deleteScoped(owner.payload.sub,body.payload.event_id,
        body.payload.edit_scope,body.payload.occurrence_start,body.payload.expected_version,true);
    }
    return {...this.confirmations.prepare({userId:owner.payload.sub,deviceId:query.device_id,sessionId:query.session_id,operation:body.operation,payload:body.payload}),
      ...(preview?{delete_preview:preview}:{})};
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
    const missed_plans = query.mode === 'incomplete' && query.include_tasks !== false && this.personalAssistant
      ? await this.personalAssistant.missedPlanSessions(user.id) : undefined;
    return { events, tasks, ...(missed_plans !== undefined ? { missed_plans } : {}) };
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
  @Post('tasks/plan-update-prepare')
  @HttpCode(200)
  async prepareSavedPlan(@Headers('authorization') authorization:string|undefined,
    @Headers('x-ai-tool-service') serviceToken:string|undefined,@Query() query:ToolTaskReadQueryDto,
    @Body() body:ToolSavedPlanPrepareDto) {
    const {user,payload}=await this.authorize(authorization,serviceToken,query.session_id,query.device_id,'planning.commit');
    if(!payload.did||!this.personalAssistant||!this.confirmations) throw new UnauthorizedException('Device-bound plan update required');
    this.assertPlanningWriteAllowed(user.id,payload.did,query.session_id);
    const matches=await this.personalAssistant.resolveSavedPlan(user.id,body.reference);
    const selected=body.plan_id ? matches.find(match=>match.id===body.plan_id) : matches.length===1 ? matches[0] : undefined;
    if(!selected) return {matches};
    const id=String(selected.id);
    if (body.cancel_scope) {
      if (body.snapshot_only || body.slots || body.total_sessions || body.additional_sessions || body.remove_session_ids || body.title || body.description || body.start_date ||
          body.end_date || body.starts_at || body.ends_at)
        throw new BadRequestException('Cancellation requires a separate request');
      const preview=await this.personalAssistant.cancelSavedPlan(user.id,id,body.cancel_scope,body.session_number);
      if (!('version' in preview)) return {unchanged:preview};
      return {...this.confirmations.prepare({userId:user.id,deviceId:payload.did,sessionId:query.session_id,
        operation:'plan.update',payload:{id,cancelScope:body.cancel_scope,sessionNumber:body.session_number,
          version:preview.version}}),preview};
    }
    if (body.snapshot_only) return this.personalAssistant.reschedulingSnapshot(user.id,id);
    if (body.slots && !body.source_version) throw new ConflictException('Source version required for rescheduling');
    const changes:UpdatePlanDto={title:body.title,description:body.description,start_date:body.start_date,end_date:body.end_date,
      slots:body.slots,source_version:body.source_version,total_sessions:body.total_sessions,
      additional_sessions:body.additional_sessions,remove_session_ids:body.remove_session_ids};
    if (body.total_sessions!==undefined && !body.source_version) throw new ConflictException('Source version required for resize');
    if (body.session_number !== undefined || body.starts_at || body.ends_at) {
      if (!body.session_number || !body.starts_at || !body.ends_at)
        throw new BadRequestException('Session and both timestamps are required');
      const plan = await this.personalAssistant.getPlan(user.id,id);
      const sessions = plan.sessions.filter(slot=>slot.session_number===body.session_number);
      if (sessions.length!==1) throw new ConflictException('Plan session is ambiguous or unavailable');
      changes.slots=[{task_id:sessions[0].task_id,starts_at:body.starts_at,ends_at:body.ends_at}];
    }
    const preview=await this.personalAssistant.updatePlan(user.id,id,changes,true);
    if (!('version' in preview)) throw new ConflictException('Plan preview unavailable');
    return {...this.confirmations.prepare({userId:user.id,deviceId:payload.did,sessionId:query.session_id,
      operation:'plan.update',payload:{id,changes,version:preview.version}}),preview};
  }

  @Public()
  @Post('tasks/plan-update-confirm')
  @HttpCode(200)
  async confirmSavedPlan(@Headers('authorization') authorization:string|undefined,
    @Headers('x-ai-tool-service') serviceToken:string|undefined,@Query() query:ToolTaskReadQueryDto,
    @Body() body:ToolSavedPlanCommitDto) {
    const {user,payload}=await this.authorize(authorization,serviceToken,query.session_id,query.device_id,'planning.commit');
    if(!payload.did||!this.personalAssistant||!this.confirmations) throw new UnauthorizedException('Device-bound plan update required');
    this.assertPlanningWriteAllowed(user.id,payload.did,query.session_id);
    if (body.rejected) {
      this.confirmations.consumeTask(body.pending_id,user.id,payload.did,query.session_id,'plan.update');
      return {rejected:true};
    }
    return this.confirmations.executeTask(body.pending_id,user.id,payload.did,query.session_id,'plan.update',draft=>
      draft.cancelScope ? this.personalAssistant!.cancelSavedPlan(user.id,draft.id,draft.cancelScope,draft.sessionNumber,draft.version)
      : this.personalAssistant!.updatePlan(user.id,draft.id,{...draft.changes,confirmed:true,
        expected_version:draft.version,allow_conflict:body.allow_conflict}));
  }

  @Public()
  @Post('tasks/plan-conflict-prepare')
  @HttpCode(200)
  async preparePlanningConflict(@Headers('authorization') authorization:string|undefined,
    @Headers('x-ai-tool-service') serviceToken:string|undefined,@Query() query:ToolTaskReadQueryDto,
    @Body() body:unknown) {
    const {user,payload}=await this.authorize(authorization,serviceToken,query.session_id,query.device_id,'planning.commit');
    if (!payload.did || !this.repository || !this.confirmations)
      throw new ForbiddenException('Device-bound planning confirmation required');
    this.assertPlanningWriteAllowed(user.id,payload.did,query.session_id);
    const snapshot=await this.repository.commitPlanningDraft(user.id,body,{preview:true});
    if (!('conflicting_sessions' in snapshot)) throw new ConflictException('Planning preview unavailable');
    if (!snapshot.conflicting_sessions) return snapshot;
    return {...snapshot,...this.confirmations.prepare({userId:user.id,deviceId:payload.did,
      sessionId:query.session_id,operation:'plan.create.conflict',payload:snapshot})};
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
    this.assertPlanningWriteAllowed(user.id,payload.did,query.session_id);
    if (!this.repository) throw new ServiceUnavailableException('Calendar repository unavailable');
    return this.repository.commitPlanningDraft(user.id, body, {
      binding:{deviceId:payload.did,sessionId:query.session_id},
      authorizeConflict:(pendingId,snapshot)=>{
        const pending=this.confirmations?.consumeTask(pendingId,user.id,payload.did!,query.session_id,'plan.create.conflict');
        if (!pending || pending.fingerprint!==snapshot.fingerprint || pending.conflict_version!==snapshot.conflict_version)
          throw new ConflictException('Planning conflict confirmation changed');
      },
    });
  }

  @Public()
  @Get('assistant-plan-progress')
  async assistantPlanProgress(@Headers('authorization') authorization: string | undefined,
    @Headers('x-ai-tool-service') serviceToken: string | undefined,
    @Query() query: ToolDelegationQueryDto) {
    const { user } = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, 'schedule.query');
    if (this.personalAssistant) {
      const result=await this.personalAssistant.listPlans(user.id,{page:1,limit:100});
      if (query.reference || query.include_sessions) {
        const matches=query.reference ? await this.personalAssistant.resolveSavedPlan(user.id,query.reference) : result.items;
        const plans=[];
        for (const match of matches) {
          const plan=await this.personalAssistant.getPlan(user.id,match.id);
          const snapshot=await this.personalAssistant.reschedulingSnapshot(user.id,match.id);
          plans.push({...plan,sessions:plan.sessions.map(session=>{
            const stored=snapshot.sessions.find(s=>s.task_id===session.task_id);
            return {...session,due_at:stored?.due_at,event_id:stored?.event?.id,
              starts_at:stored?.event?.start_at,ends_at:stored?.event?.end_at};
          })});
        }
        return {plans,total:plans.length};
      }
      return {plans:result.items,total:result.total};
    }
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
    if (body.recurrence_rule !== undefined && (typeof body.recurrence_rule !== 'string' ||
        !body.recurrence_rule.trim() || body.recurrence_rule.length > 500))
      throw new BadRequestException('Invalid recurrence rule');
    return { ...checked, ...await this.repository.voiceCreateConflict(
      user.id, new Date(checked.starts_at), new Date(checked.ends_at), body.recurrence_rule,
      typeof body.timezone === 'string' ? body.timezone : undefined) };
  }

  @Public()
  @Post('event-create')
  async eventCreate(@Headers('authorization') authorization: string | undefined, @Headers('x-ai-tool-service') serviceToken: string | undefined, @Query() query: ToolDelegatedEventQueryDto, @Body() body: ToolDelegatedEventDto) {
    const owner = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, 'event.create');
    if (body.confirmed !== true) throw new BadRequestException('Calendar confirmation required');
    if (!body.confirmation_proof) throw new BadRequestException('Calendar confirmation proof required');
    if (typeof body.allow_conflict !== 'boolean' || !/^[a-f0-9]{64}$/.test(body.conflict_version ?? ''))
      throw new BadRequestException('Calendar conflict consent and snapshot are required');
    const quota = await this.assertCalendarWriteAllowed('create', owner.payload.sub, query.device_id, body, undefined, query.session_id);
    const secret = this.config.get<string>('toolExecution.voiceMutationSecret');
    if (!secret || !query.device_id) throw new ForbiddenException('Calendar voice write proof is not configured');
    const operation = voiceMutationInput(owner.payload.sub,query.device_id,query.session_id,'event.create',body);
    verifyConfirmationProof(body.confirmation_proof, operation, secret);
    if (!this.repository) throw new ServiceUnavailableException('Calendar repository unavailable');
    return this.repository.executeVoiceMutation(operation, quota);
  }

  @Public()
  @Post('event-update')
  async eventUpdate(@Headers('authorization') authorization: string | undefined, @Headers('x-ai-tool-service') serviceToken: string | undefined, @Query() query: ToolDelegatedEventQueryDto, @Body() body: ToolDelegatedEventDto) {
    const owner = await this.authorize(authorization, serviceToken, query.session_id, query.device_id, 'event.update');
    if (body.confirmed !== true) throw new BadRequestException('Calendar confirmation required');
    const secret = this.config.get<string>('toolExecution.voiceMutationSecret');
    if (!query.event_id) throw new BadRequestException('Event ID required');
    await this.assertCalendarWriteAllowed('update', owner.payload.sub, query.device_id, body, query.event_id, query.session_id);
    if (!secret || !query.device_id) throw new ForbiddenException('Calendar writes are disabled');
    const operation = voiceMutationInput(owner.payload.sub,query.device_id,query.session_id,'event.update',{...body,event_id:query.event_id});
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
    await this.assertCalendarWriteAllowed('delete', owner.payload.sub, query.device_id, body, body.event_id, query.session_id);
    if (!secret || !query.device_id) throw new ForbiddenException('Calendar writes are disabled');
    const operation = voiceMutationInput(owner.payload.sub,query.device_id,query.session_id,'event.delete',body);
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
      if (payload.did !== undefined) {
        await this.devices.getOwned(payload.sub, payload.did);
        const grant = isolatedDeviceGrant(this.config, payload.sub, payload.did);
        if (['event.create','event.update','event.delete','planning.commit'].includes(scope) && grant?.allowReconnect === true)
          this.devices.assertToolSession(payload.sub, payload.did, sessionId, grant.expiresAt);
      }
      const user = await this.users.getUserById(payload.sub); const role = await this.users.getUserRole(payload.sub);
      if (user.status !== 'active' || !user.email_verified_at) throw new Error();
      return { user: { id: user.id, email: user.email, display_name: user.display_name, role }, payload };
    } catch { throw new UnauthorizedException('Invalid or expired delegation'); }
  }

  private assertPlanningWriteAllowed(userId:string,deviceId:string,sessionId:string) {
    // The existing finite device grant is authoritative for isolated development.
    // Production behavior/flags are not widened by this integration.
    if (process.env.NODE_ENV !== 'test' || this.config.get<number>('database.port') !== 43316) return;
    const grant=isolatedDeviceGrant(this.config,userId,deviceId);
    if (!grant || grant.mode!=='development' || !grant.scopes.includes('planning.commit'))
      throw new ForbiddenException('Planning development scope not granted');
    this.devices.assertToolSession(userId,deviceId,sessionId,grant.expiresAt);
  }

  private async assertCalendarWriteAllowed(operation: 'create'|'update'|'delete', userId: string,
    deviceId: string | undefined, body: Partial<ToolDelegatedEventDto>, eventId?: string, sessionId?: string) {
    if (this.config.get<boolean>('toolExecution.calendarWritesEnabled') === true) return;
    // Exact, expiring grants for the isolated integration database only.
    // This does not authorize prepare/confirm, replace proof, or open other writes.
    if (process.env.NODE_ENV === 'test'
      && this.config.get<string>('database.host') === '127.0.0.1'
      && this.config.get<number>('database.port') === 43316
      && this.config.get<string>('database.name') === 'aiva_iot_test_31i2') {
      let grants: unknown;
      try { grants = JSON.parse(this.config.get<string>('toolExecution.isolatedCalendarCreateGrants') || '[]'); }
      catch { throw new ForbiddenException('Invalid isolated Calendar grant'); }
      if (Array.isArray(grants)) {
        const natural = deviceId && isolatedDeviceGrant(this.config, userId, deviceId);
        if (natural && sessionId) {
          if (natural.allowReconnect === true) this.devices.assertToolSession(userId, deviceId!, sessionId, natural.expiresAt);
          else if (natural.sessionId !== sessionId) throw new ForbiddenException('Calendar grant session mismatch');
          if (natural.mode === 'development') {
            if (!natural.scopes.includes(`event.${operation}`)) throw new ForbiddenException('Calendar scope not granted');
            return;
          }
          if (operation !== 'create') throw new ForbiddenException('Natural grant is create-only');
          return {userId,deviceId:deviceId!,sessionId,expiresAt:natural.expiresAt,maxCreates:10};
        }
      }
      if (operation === 'create' && Array.isArray(grants) && grants.some(g => g && typeof g === 'object'
        && g.userId === userId && g.deviceId === deviceId && !!deviceId
        && g.sessionId === sessionId && !!sessionId
        && Number.isFinite(Date.parse(g.expiresAt)) && Date.now() < Date.parse(g.expiresAt)
        && g.title === body.title && g.startsAt === body.starts_at && g.endsAt === body.ends_at
        && g.timezone === body.timezone && (g.recurrenceRule ?? null) === (body.recurrence_rule ?? null))) return;
    }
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
