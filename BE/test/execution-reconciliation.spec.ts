import {ConfigService} from '@nestjs/config';
import {createHash} from 'node:crypto';
import {CalendarConfirmationService} from '../src/modules/calendar/confirmation.service';
import {ToolExecutionController} from '../src/modules/calendar/tool-execution.controller';
import {PersonalAssistantRepository} from '../src/modules/personal-assistant/personal-assistant.repository';
import {CalendarRepository} from '../src/modules/calendar/calendar.repository';
import {payloadHash,voiceMutationInput} from '../src/modules/calendar/voice-mutation';

describe('PA-23 controller receipt and replay, isolated storage',()=>{
  function fixture() {
    const confirmation=new CalendarConfirmationService(new ConfigService());
    const row={id:'31',user_id:'7',title:'Report',due_at:'2030-12-06T02:00:00Z',priority:'HIGH',
      description:null,parent_task_id:null,status:'pending'};
    const service={createTask:jest.fn().mockResolvedValue(row),getTask:jest.fn().mockResolvedValue(row)};
    const controller=new ToolExecutionController({} as never,{} as never,{} as never,{} as never,{} as never,
      undefined,confirmation,service as never);
    (controller as any).authorize=jest.fn().mockResolvedValue({user:{id:'7'},payload:{did:'9'}});
    const query={session_id:'session',device_id:'9'};
    const body=confirmation.prepare({userId:'7',deviceId:'9',sessionId:'session',operation:'task.create',
      payload:{title:'Report',due_at:row.due_at,priority:'HIGH'}});
    const commit=()=>controller.confirmTaskCreate('auth','service',query,body);
    const receipt=()=>controller.executionReceipt('auth','service',query,{scope:'task.create',pending_id:body.pending_id});
    return {confirmation,controller,service,query,body,row,commit,receipt};
  }

  it('reconciles a committed write after the HTTP response is lost, never resends',async()=>{
    const f=fixture();await f.commit(); // Transport loses this response after the controller finishes.
    expect(await f.receipt()).toMatchObject({status:'SUCCESS',execution_id:f.body.pending_id,data:f.row});
    expect(await f.commit()).toEqual(f.row);
    expect(f.service.createTask).toHaveBeenCalledTimes(1);
    expect(f.service.getTask).toHaveBeenCalledTimes(1);
  });

  it('does not infer failure from a missing receipt or an in-flight execution',async()=>{
    const f=fixture();
    expect(await f.receipt()).toMatchObject({status:'UNKNOWN'}); // A late request may still be admitted.
    let finish!:(value:any)=>void;
    f.service.createTask.mockImplementation(()=>new Promise(resolve=>{finish=resolve;}));
    const pending=f.commit();await new Promise(resolve=>setImmediate(resolve));
    expect(await f.receipt()).toMatchObject({status:'UNKNOWN'});
    await expect(f.commit()).rejects.toThrow('reconcile');
    expect(f.service.createTask).toHaveBeenCalledTimes(1);
    finish(f.row);await pending;
    expect(await f.controller.executionReceipt('auth','service',f.query,{scope:'task.create',
      pending_id:'00000000-0000-4000-8000-000000000001'})).toMatchObject({status:'UNKNOWN'});
  });

  it('proves non-admission only after an unused confirmation expires',async()=>{
    const f=fixture();const clock=jest.spyOn(Date,'now').mockReturnValue(Date.now()+300_001);
    try {
      expect(await f.receipt()).toMatchObject({status:'FAILED'});
      await expect(f.commit()).rejects.toThrow('expired');
      expect(f.service.createTask).not.toHaveBeenCalled();
    } finally {clock.mockRestore();}
  });

  it('fails closed when current readback differs or owner/device/session changes',async()=>{
    const f=fixture();await f.commit();
    f.service.getTask.mockResolvedValue({...f.row,title:'Changed'});
    expect(await f.receipt()).toMatchObject({status:'UNKNOWN'});
    for (const [owner,device,session] of [['8','9','session'],['7','10','session'],['7','9','reconnect']]) {
      (f.controller as any).authorize.mockResolvedValue({user:{id:owner},payload:{did:device}});
      expect(await f.controller.executionReceipt('auth','service',{session_id:session,device_id:device},
        {scope:'task.create',pending_id:f.body.pending_id})).toMatchObject({status:'UNKNOWN'});
    }
    expect(f.service.createTask).toHaveBeenCalledTimes(1);
  });

  it.each([false,true])('records proven rollback, preserves commit uncertainty=%s',async(commitStarted)=>{
    const f=fixture();
    const connection={beginTransaction:jest.fn(),commit:jest.fn().mockRejectedValue(new Error('lost commit response')),
      rollback:jest.fn(),release:jest.fn()};
    const repository=new PersonalAssistantRepository({getConnection:async()=>connection} as never);
    f.service.createTask.mockImplementation(()=>repository.withTransaction(async()=>{
      if (!commitStarted) throw new Error('write rolled back');
      return f.row;
    }));
    await expect(f.commit()).rejects.toThrow();
    expect(await f.receipt()).toMatchObject({status:commitStarted?'UNKNOWN':'FAILED'});
    await expect(f.commit()).rejects.toThrow('reconcile');
    expect(f.service.createTask).toHaveBeenCalledTimes(1);
    expect(connection.rollback).toHaveBeenCalledTimes(1);
  });

  it('does not change action on replay and freezes nested confirmation payload',async()=>{
    const f=fixture();const input={action:'disable',changes:{time:'09:00'}};
    const p=f.confirmation.prepare({userId:'7',deviceId:'9',sessionId:'session',operation:'reminder.update',payload:input});
    input.changes.time='10:00';
    const work=jest.fn().mockImplementation(async value=>{expect(value.changes.time).toBe('09:00');return {id:'31'};});
    await f.confirmation.executeTask(p.pending_id,'7','9','session','reminder.update',work,'disable');
    await expect(f.confirmation.executeTask(p.pending_id,'7','9','session','reminder.update',work,'enable')).rejects.toThrow('changed');
    expect(work).toHaveBeenCalledTimes(1);
  });

  it('reads durable Calendar receipts through the controller without a write',async()=>{
    const f=fixture();const args={idempotency_key:'stable-key',title:'Piano',starts_at:'2030-12-04T02:00:00Z',
      ends_at:'2030-12-04T03:00:00Z',timezone:'Asia/Ho_Chi_Minh',conflict_version:'a'.repeat(64),allow_conflict:false};
    const v=voiceMutationInput('7','9','session','event.create',args);
    const key=createHash('sha256').update('create:stable-key').digest('hex');
    const row={id:'51',user_id:'7',title:'Piano',start_at:args.starts_at,end_at:args.ends_at,timezone:args.timezone,
      recurrence_rule:null,recurrence_exceptions:null,voice_mutation_receipts:{[key]:{
        user_id:'7',device_id:'9',session_id:'session',payload_hash:payloadHash(v),status:'committed'}}};
    const execute=jest.fn().mockResolvedValue([[row]]);
    const repository=new CalendarRepository({execute} as never);
    const controller=new ToolExecutionController({} as never,{} as never,{} as never,{} as never,{} as never,repository);
    (controller as any).authorize=jest.fn().mockResolvedValue({user:{id:'7'},payload:{did:'9'}});
    expect(await controller.executionReceipt('auth','service',f.query,{scope:'event.create',arguments:args}))
      .toMatchObject({status:'SUCCESS',data:{id:'51'}});
    expect(execute.mock.calls.every(([sql])=>sql.startsWith('SELECT'))).toBe(true);
    expect(await controller.executionReceipt('auth','service',f.query,
      {scope:'event.create',arguments:{...args,title:'Other'}})).toMatchObject({status:'UNKNOWN'});
  });
});
