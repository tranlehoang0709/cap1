import { ConflictException, ForbiddenException } from '@nestjs/common';
import { PersonalAssistantService } from '../src/modules/personal-assistant/personal-assistant.service';
import { PersonalAssistantRepository } from '../src/modules/personal-assistant/personal-assistant.repository';
import { CalendarConfirmationService } from '../src/modules/calendar/confirmation.service';
import { ToolExecutionController } from '../src/modules/calendar/tool-execution.controller';
import { ToolReminderChangeDto, ToolReminderPrepareDto, ToolStandaloneReminderPrepareDto } from '../src/modules/calendar/tool-execution.dto';
import { validate } from 'class-validator';
import { plainToInstance } from 'class-transformer';
import { reminderStartSql,reminderBindingSql } from '../src/modules/calendar/reminder-storage';

const revision='a'.repeat(64), eventVersion='b'.repeat(64);
it('validates independent reminder time/message without requiring a Calendar offset',async()=>{
  const body={message:'Uống nước',remind_at:'2027-03-05T15:30:00+07:00',timezone:'Asia/Ho_Chi_Minh',both:true};
  expect(await validate(plainToInstance(ToolStandaloneReminderPrepareDto,body))).toHaveLength(0);
  expect((await validate(plainToInstance(ToolReminderPrepareDto,body))).map(e=>e.property)).toEqual(
    expect.arrayContaining(['offset_minutes','immediate']));
  for(const invalid of [{...body,message:''},{...body,remind_at:'invalid'}])
    expect((await validate(plainToInstance(ToolStandaloneReminderPrepareDto,invalid))).length).toBeGreaterThan(0);
});
it('accepts the independent reminder body the current AI_SERVER sends under the strict pipe',async()=>{
  // reminder_voice.py still adds offset_minutes/immediate; forbidNonWhitelisted must not reject them.
  const body={message:'Uống thuốc',remind_at:'2027-03-05T20:00:00+07:00',timezone:'Asia/Ho_Chi_Minh',
    offset_minutes:0,immediate:false,both:false};
  expect(await validate(plainToInstance(ToolStandaloneReminderPrepareDto,body),
    {whitelist:true,forbidNonWhitelisted:true})).toHaveLength(0);
  expect((await validate(plainToInstance(ToolStandaloneReminderPrepareDto,{...body,offset_minutes:-1}))).length)
    .toBeGreaterThan(0);
});
function fixture() {
  const row:any={id:'21',user_id:'7',event_id:'11',task_id:null,message:'Lesson',timezone:'Asia/Ho_Chi_Minh',
    remind_at:'2026-12-03T09:50:00.000Z',advance_minutes:10,status:'pending',channel:'BOTH',revision,
    deliveries:[{id:'31',channel:'WEB',status:'pending',attempt_count:0,device_id:null},
                {id:'32',channel:'VOICE',status:'pending',attempt_count:0,device_id:'9'}]};
  const event={id:'11',user_id:'7',starts_at:'2026-12-03T10:00:00.000Z',status:'scheduled',version:eventVersion};
  const repo:any={withTransaction:jest.fn(fn=>fn({})),findReminderByIdRaw:jest.fn(async()=>structuredClone(row)),
    reminderEvents:jest.fn(async()=>[event]),findDuplicateActiveReminder:jest.fn(async()=>false),
    updateReminderFields:jest.fn(async(_c,_id,f)=>({...row,...f,remind_at:f.remind_at.toISOString(),revision:'c'.repeat(64)}))};
  const service=new PersonalAssistantService(repo);
  const voice=(action:'update'|'enable'|'disable'|'delete',extra={})=>({action,expectedRevision:revision,deviceId:'9',...extra});
  return {row,event,repo,service,voice};
}
beforeEach(()=>{jest.useFakeTimers();jest.setSystemTime(new Date('2026-12-03T08:00:00Z'));});
afterEach(()=>jest.useRealTimers());

describe('PA02 confirmed reminder mutations',()=>{
  it('previews relative update without write, then commits against reminder and event snapshots',async()=>{
    const {service,repo,voice}=fixture();
    const preview=await service.updateReminder('7','21',{offset_minutes:15},voice('update',{preview:true}));
    expect(preview.remind_at).toBe('2026-12-03T09:45:00.000Z');expect(preview.event_version).toBe(eventVersion);
    expect(repo.updateReminderFields).not.toHaveBeenCalled();
    await service.updateReminder('7','21',{offset_minutes:15},voice('update',{expectedEventVersion:eventVersion}));
    expect(repo.updateReminderFields).toHaveBeenCalledWith({},'21',expect.objectContaining({user_id:'7',advance_minutes:15,reset_delivery:true,status:'pending'}));
    expect(repo.findReminderByIdRaw).toHaveBeenCalledWith('21',{},true,'7');
  });
  it('computes the absolute replacement offset from verified event time',async()=>{
    const {service,repo,voice}=fixture();await service.updateReminder('7','21',{remind_at:'2026-12-03T09:17:00Z'},voice('update'));
    expect(repo.updateReminderFields.mock.calls[0][2].advance_minutes).toBe(43);
  });
  it.each(['queued','delivered','acknowledged'])('never resets %s delivery',async status=>{
    const {service,row,repo,voice}=fixture();row.deliveries[1].status=status;
    await expect(service.updateReminder('7','21',{offset_minutes:5},voice('update'))).rejects.toThrow(ConflictException);
    expect(repo.updateReminderFields).not.toHaveBeenCalled();
  });
  it('does not rearm any attempted delivery even when marked failed',async()=>{
    const {service,row,voice}=fixture();row.status='disabled';row.deliveries[1].status='failed';row.deliveries[1].attempt_count=1;
    await expect(service.updateReminder('7','21',{},voice('enable'))).rejects.toThrow(ConflictException);
  });
  it('disables without changing due time and permits preserving an in-flight delivery',async()=>{
    const {service,row,repo,voice}=fixture();row.deliveries[1].status='queued';
    await service.updateReminder('7','21',{},voice('disable'));
    expect(repo.updateReminderFields.mock.calls[0][2]).toMatchObject({status:'disabled',advance_minutes:10,reset_delivery:false});
    expect(repo.updateReminderFields.mock.calls[0][2].remind_at.toISOString()).toBe(row.remind_at);
  });
  it('enables an expired due time only with immediate confirmation and future event',async()=>{
    const {service,row,repo,voice}=fixture();row.status='disabled';jest.setSystemTime(new Date('2026-12-03T09:55:00Z'));
    await expect(service.updateReminder('7','21',{},voice('enable'))).rejects.toThrow(ConflictException);
    await service.updateReminder('7','21',{immediate:true},voice('enable'));
    expect(repo.updateReminderFields.mock.calls[0][2]).toMatchObject({advance_minutes:10,status:'pending',reset_delivery:true});
    expect(repo.updateReminderFields.mock.calls[0][2].remind_at.toISOString()).toBe('2026-12-03T09:55:00.000Z');
  });
  it.each(['cancelled','started','missing'])('blocks enable for %s event',async state=>{
    const {service,event,row,repo,voice}=fixture();row.status='disabled';
    if(state==='cancelled')event.status='cancelled';
    if(state==='started')event.starts_at='2026-12-03T07:00:00Z';
    if(state==='missing')repo.reminderEvents.mockResolvedValue([]);
    await expect(service.updateReminder('7','21',{immediate:true},voice('enable'))).rejects.toThrow(ConflictException);
  });
  it('rejects foreign owner/device and stale snapshots before writing',async()=>{
    const {service,row,repo,voice}=fixture();
    await expect(service.updateReminder('7','21',{},voice('disable',{expectedRevision:'z'.repeat(64)}))).rejects.toThrow(ConflictException);
    await expect(service.updateReminder('7','21',{},voice('disable',{deviceId:'other'}))).rejects.toThrow(ForbiddenException);
    row.user_id='other';await expect(service.updateReminder('7','21',{},voice('disable'))).rejects.toThrow(ForbiddenException);
    row.user_id='7';await expect(service.updateReminder('7','21',{offset_minutes:2},voice('update',{expectedEventVersion:'z'.repeat(64)}))).rejects.toThrow(ConflictException);
    expect(repo.updateReminderFields).not.toHaveBeenCalled();
  });
  it('prevents resurrection and cancels rather than physically deleting history',async()=>{
    const {service,row,repo,voice}=fixture();row.status='cancelled';
    await expect(service.updateReminder('7','21',{},voice('enable'))).rejects.toThrow(ConflictException);
    row.status='pending';expect(await service.deleteReminder('7','21')).toEqual({success:true,id:'21'});
    expect(repo.updateReminderFields.mock.calls[0][2].status).toBe('cancelled');
  });
  it('rejects duplicate active configuration',async()=>{
    const {service,repo,voice}=fixture();repo.findDuplicateActiveReminder.mockResolvedValue(true);
    await expect(service.updateReminder('7','21',{offset_minutes:15},voice('update'))).rejects.toThrow(ConflictException);
  });
});

describe('runtime schema transaction writes',()=>{
  it.each(['pending','disabled','cancelled'])('uses runtime columns and preserves delivery history for %s',async status=>{
    const {row}=fixture();const execute=jest.fn(async()=>[{affectedRows:1}]);
    const repo=new PersonalAssistantRepository({} as any);jest.spyOn(repo,'findReminderByIdRaw').mockResolvedValue(row);
    await repo.updateReminderFields({execute} as any,'21',{user_id:'7',message:'Lesson',remind_at:new Date(row.remind_at),timezone:'UTC',status:status as any,advance_minutes:10,reset_delivery:status==='pending'});
    const sql=execute.mock.calls.map((x:any)=>x[0]).join('\n');
    expect(sql).toContain('title=?');expect(sql).not.toMatch(/SET message|SET channel|error_message|DELETE FROM/);
    expect(sql).toContain('WHERE id=? AND user_id=?');
    if(status==='pending'){expect(sql).toContain('attempt_count=0');expect(sql).toContain('last_error=NULL');}
    else {expect(sql).toContain("status IN ('pending','failed')");expect(sql).not.toContain("'queued'");}
  });
});

describe('confirmation authority and DTO',()=>{
  it('binds scope/owner/device/session, retires replaced drafts, and rejects replay',()=>{
    const confirmations=new CalendarConfirmationService({get:()=> 'test-secret'} as any);
    const prepare=(id:string)=>confirmations.prepare({userId:'7',deviceId:'9',sessionId:'s',operation:'reminder.update',payload:{reminder_id:id,action:'disable'}});
    const first=prepare('21'),independent=prepare('22');
    expect(()=>confirmations.consumeTask(first.pending_id,'8','9','s','reminder.update')).toThrow(ConflictException);
    expect(()=>confirmations.consumeTask(first.pending_id,'7','x','s','reminder.update')).toThrow(ConflictException);
    expect(()=>confirmations.consumeTask(first.pending_id,'7','9','other','reminder.update')).toThrow(ConflictException);
    expect(()=>confirmations.consumeTask(first.pending_id,'7','9','s','reminder.delete')).toThrow(ConflictException);
    const next=prepare('21');expect(()=>confirmations.consumeTask(first.pending_id,'7','9','s','reminder.update')).toThrow(ConflictException);
    expect(confirmations.consumeTask(independent.pending_id,'7','9','s','reminder.update').reminder_id).toBe('22');
    confirmations.consumeTask(next.pending_id,'7','9','s','reminder.update');
    expect(()=>confirmations.consumeTask(next.pending_id,'7','9','s','reminder.update')).toThrow(ConflictException);
  });
  it('validates change intent, version and relative bounds',async()=>{
    const valid={reminder_id:'21',expected_revision:revision,action:'update',offset_minutes:5,immediate:false};
    expect(await validate(plainToInstance(ToolReminderChangeDto,valid))).toHaveLength(0);
    for(const patch of [{expected_revision:'bad'},{action:'drop'},{offset_minutes:-1},{offset_minutes:1.5}])
      expect((await validate(plainToInstance(ToolReminderChangeDto,{...valid,...patch}))).length).toBeGreaterThan(0);
  });
  it('connects prepare and confirm endpoints to the existing mutation service once',async()=>{
    const confirmations=new CalendarConfirmationService({get:()=> 'test-secret'} as any);
    const {service}=fixture();const controller=new ToolExecutionController({} as any,{} as any,{} as any,{} as any,{} as any,undefined,confirmations,service);
    const mutation=jest.spyOn(service,'updateReminder');
    const authorize=jest.spyOn(controller as any,'authorize').mockResolvedValue({user:{id:'7'},payload:{did:'9'}});
    const body:any={reminder_id:'21',expected_revision:revision,action:'disable',immediate:false};
    const prepared=await controller.prepareReminderChange('auth','service',{session_id:'s',device_id:'9'},body);
    expect(authorize.mock.calls[0][4]).toBe('reminder.update');
    const result=await controller.confirmReminderChange('auth','service',{session_id:'s',device_id:'9'},{pending_id:prepared.pending_id,action:'disable'});
    expect(result.status).toBe('disabled');
    const calls=mutation.mock.calls.length;
    await expect(controller.confirmReminderChange('auth','service',{session_id:'s',device_id:'9'},{pending_id:prepared.pending_id,action:'disable'})).resolves.toEqual(result);
    expect(mutation).toHaveBeenCalledTimes(calls);
  });
});


describe('delivery preservation and transaction regression',()=>{
  it('updates configuration while keeping a disabled reminder disabled',async()=>{
    const {service,row,repo,voice}=fixture();row.status='disabled';row.deliveries.forEach((d:{status:string})=>d.status='cancelled');
    await service.updateReminder('7','21',{offset_minutes:20},voice('update'));
    expect(repo.updateReminderFields.mock.calls[0][2]).toMatchObject({status:'disabled',advance_minutes:20,reset_delivery:false});
  });
  it('rolls back reminder and both-channel change together when delivery SQL fails',async()=>{
    const {row}=fixture();const conn:any={beginTransaction:jest.fn(),commit:jest.fn(),rollback:jest.fn(),release:jest.fn(),
      execute:jest.fn().mockResolvedValueOnce([{affectedRows:1}]).mockRejectedValueOnce(new Error('delivery write failed'))};
    const repo=new PersonalAssistantRepository({getConnection:async()=>conn} as any);
    jest.spyOn(repo,'findReminderByIdRaw').mockResolvedValue(row);
    await expect(repo.withTransaction(c=>repo.updateReminderFields(c,'21',{user_id:'7',message:'Lesson',
      remind_at:new Date(row.remind_at),timezone:'UTC',status:'disabled',advance_minutes:10,reset_delivery:false}))).rejects.toThrow('delivery write failed');
    expect(conn.rollback).toHaveBeenCalledTimes(1);expect(conn.commit).not.toHaveBeenCalled();expect(conn.release).toHaveBeenCalledTimes(1);
  });
  it.each([true,false])('WEB and VOICE claims guard owner/device when plan deleted_at exists: %s',async planHasDeletedAt=>{
    const sql:string[]=[];const conn:any={beginTransaction:jest.fn(),commit:jest.fn(),rollback:jest.fn(),release:jest.fn(),
      execute:jest.fn(async(q:string,args:unknown[])=>{sql.push(q);expect(args[0]).toBe('7');return [[]];})};
    const execute=jest.fn(async()=>[planHasDeletedAt ? [{TABLE_NAME:'personal_plans',COLUMN_NAME:'deleted_at'}] : []]);
    const repo=new PersonalAssistantRepository({execute,getConnection:async()=>conn} as any);
    await repo.claimWebReminderDeliveries('7');await repo.voiceReminderDelivery('7','9');
    expect(sql).toHaveLength(2);
    expect(execute).toHaveBeenCalledTimes(1);
    expect(sql[0].includes('p.deleted_at IS NULL')).toBe(planHasDeletedAt);
    expect(sql[0]).toContain("p.status<>'cancelled'");
    for(const q of sql){expect(q).toContain("r.status IN ('scheduled','pending','delivered')");expect(q.replace(/\s/g,'')).toContain((reminderStartSql+'>UTC_TIMESTAMP()').replace(/\s/g,''));expect(q).toContain(reminderBindingSql)}
    expect(conn.execute.mock.calls[1][1][1]).toBe('9');
  });
  it('rejection consumes authority without calling the business mutation',async()=>{
    const confirmations=new CalendarConfirmationService({get:()=> 'test-secret'} as any);
    const {service,repo}=fixture();const controller=new ToolExecutionController({} as any,{} as any,{} as any,{} as any,{} as any,undefined,confirmations,service);
    jest.spyOn(controller as any,'authorize').mockResolvedValue({user:{id:'7'},payload:{did:'9'}});
    const p=await controller.prepareReminderChange('a','b',{session_id:'s',device_id:'9'},
      {reminder_id:'21',expected_revision:revision,action:'delete',immediate:false});
    expect(await controller.rejectReminderChange('a','b',{session_id:'s',device_id:'9'},{pending_id:p.pending_id,action:'delete'})).toEqual({rejected:true});
    await expect(controller.confirmReminderChange('a','b',{session_id:'s',device_id:'9'},{pending_id:p.pending_id,action:'delete'})).rejects.toThrow(ConflictException);
    expect(repo.updateReminderFields).not.toHaveBeenCalled();
  });
});

describe('series reminder confirmation', () => {
  it('binds the queue to owner, device and session, and replays only its receipt', async () => {
    const service = new CalendarConfirmationService({get:()=> 'test-secret'} as any);
    const scope = 'reminder.create.series' as const;
    const fixture = {userId:'7',deviceId:'9',sessionId:'series-test',operation:scope,
      payload:{slots:['2030-12-07T00:00:00.000Z','2030-12-08T00:00:00.000Z'],offset_minutes:10}};
    const {pending_id:id} = service.prepare(fixture);
    const result = {results:[{status:'SUCCESS'},{status:'FAILED'}]};
    const work = jest.fn(async (payload:unknown)=> {
      expect(payload).toEqual(fixture.payload);
      return result;
    });
    await expect(service.executeTask(id,'8','9','series-test',scope,work)).rejects.toThrow();
    await expect(service.executeTask(id,'7','10','series-test',scope,work)).rejects.toThrow();
    await expect(service.executeTask(id,'7','9','other',scope,work)).rejects.toThrow();
    await expect(service.executeTask(id,'7','9','series-test','reminder.create',work)).rejects.toThrow();
    expect(await service.executeTask(id,'7','9','series-test',scope,work)).toEqual(result);
    expect(await service.executeTask(id,'7','9','series-test',scope,work)).toEqual(result);
    expect(work).toHaveBeenCalledTimes(1);
    const rejected = service.prepare(fixture).pending_id;
    service.consumeTask(rejected,'7','9','series-test',scope);
    await expect(service.executeTask(rejected,'7','9','series-test',scope,work)).rejects.toThrow();
  });
});
