import { ReminderSchedulerService } from '../src/modules/personal-assistant/reminder-scheduler.service';
import { dailyReviewDue, dailyCompletionDue } from '../src/modules/calendar/deadline-warning';

describe('Approved daily completion cutoff',()=>{
  const task={status:'pending',due_at:new Date('2026-12-10T13:00:00Z')};
  it.each(['22:29','22:30','22:59','23:00','23:01'])('%s finalizes only at cutoff',clock=>{
    const now=new Date(`2026-12-10T${clock}:00+07:00`);
    expect(dailyCompletionDue(task,now)).toBe(clock>='23:00');
    expect(dailyCompletionDue({...task,status:'completed'},now)).toBe(false);
    expect(dailyCompletionDue({...task,result:{daily_completion:{outcome:'not_completed'}}},now)).toBe(false);
    expect(dailyCompletionDue({...task,due_at:new Date('2026-12-09T13:00:00Z')},now)).toBe(false);
  });
  it('uses the approved22:30 review time',()=>expect(dailyReviewDue(task,new Date('2026-12-10T15:30:00Z'))).toBe(true));
});

describe('Daily review clock injection; no system time change',()=>{
  it.each([
    ['22:29','2026-12-10T15:29:00Z',false],
    ['22:30','2026-12-10T15:30:00Z',true],
    ['22:59','2026-12-10T15:59:00Z',true],
    ['23:00','2026-12-10T16:00:00Z',false],
    ['23:01','2026-12-10T16:01:00Z',false],
  ])('passes the injected Vietnam %s clock through the existing Scheduler',async(_,iso,expected)=>{
    const now=new Date(iso as string);
    const task:any={id:'1',status:'pending',due_at:new Date('2026-12-10T13:00:00Z')};
    const before=JSON.stringify(task);
    const sweep=jest.fn(async(clock:Date)=>{
      expect(dailyReviewDue(task,clock,'22:30')).toBe(expected);
      expect(dailyReviewDue({...task,result:{daily_completion:{outcome:'not_completed'}}},clock,'22:30')).toBe(false);
    });
    const process=jest.fn(async()=>({processed:0,delivered:0,retried:0}));
    const scheduler=new ReminderSchedulerService({sweepTaskAlerts:sweep,processDueWebReminders:process} as any);
    await scheduler.tick(50,now);
    expect(sweep).toHaveBeenCalledWith(now);
    expect(process).toHaveBeenCalledTimes(1);
    expect(JSON.stringify(task)).toBe(before);
  });
});
