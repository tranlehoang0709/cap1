import { PersonalAssistantRepository } from '../src/modules/personal-assistant/personal-assistant.repository';

describe('Planning date-only boundaries and UTC storage',()=>{
  const repo=new PersonalAssistantRepository({execute:async()=>[[]]} as any);
  const base={id:'1',user_id:'9',title:'Fixture',status:'active'} as any;
  it.each([
    ['2026-12-19T17:00:00Z','2026-12-26T17:00:00Z','2026-12-20','2026-12-26'],
    ['2026-11-30T17:00:00Z','2026-12-01T17:00:00Z','2026-12-01','2026-12-01'],
    ['2026-12-31T17:00:00Z','2027-01-02T17:00:00Z','2027-01-01','2027-01-02'],
  ])('projects local inclusive dates from exclusive datetime bounds %s',async(start,end,first,last)=>{
    const row=await repo.buildPlanRecord({...base,start_at:new Date(start),target_end_at:new Date(end)});
    expect([row.start_date,row.end_date]).toEqual([first,last]);
  });
  it('keeps date-only storage literal without timezone conversion',async()=>{
    const row=await repo.buildPlanRecord({...base,start_date:'2026-12-20',end_date:'2026-12-26'});
    expect([row.start_date,row.end_date]).toEqual(['2026-12-20','2026-12-26']);
  });
  it('counts completed sessions only, preserving partial work and the cancelled-session denominator',async()=>{
    const tasks=Array.from({length:5},(_,i)=>({id:String(i+1),step_order:i+1,title:'Session',status:'pending',progress_percent:0}));
    const progressRepo=new PersonalAssistantRepository({execute:async()=>[tasks]} as any);
    const read=()=>progressRepo.buildPlanRecord(base);
    expect((await read()).progress_percent).toBe(0);
    tasks[0].status='completed';tasks[0].progress_percent=100;
    expect((await read()).progress_percent).toBe(20);
    tasks[1].status='partial';tasks[1].progress_percent=40;
    expect((await read()).progress_percent).toBe(20);
    tasks[1].status='completed';tasks[1].progress_percent=100;
    expect((await read()).progress_percent).toBe(40);
    tasks[4].status='cancelled';
    expect(await read()).toMatchObject({total_sessions:5,completed_sessions:2,cancelled_sessions:1,progress_percent:40});
  });
  it('warns after three consecutive confirmed negative sessions, not two or interrupted sessions',async()=>{
    const tasks=Array.from({length:3},(_,i)=>({id:String(i+1),plan_id:'1',session_number:i+1,status:'pending',daily_outcome:'not_completed'}));
    const missedRepo=new PersonalAssistantRepository({execute:async()=>[tasks]} as any);
    (missedRepo as any).taskPlanSchema=async()=>({planHasDeletedAt:false,taskOrderCol:'step_order'});
    expect(await missedRepo.getMissedPlanSessions('9',new Date())).toMatchObject([{consecutive_missed_sessions:3}]);
    tasks[1].status='completed';
    expect(await missedRepo.getMissedPlanSessions('9',new Date())).toEqual([]);
    tasks[1].status='cancelled';
    expect(await missedRepo.getMissedPlanSessions('9',new Date())).toEqual([]);
    tasks.pop();tasks[1].status='pending';
    expect(await missedRepo.getMissedPlanSessions('9',new Date())).toEqual([]);
  });
  it('uses local midnight, next-day exclusive end when writing date-only website input to datetime columns',async()=>{
    const calls:any[]=[];const conn={execute:async(...args:any[])=>{calls.push(args);return [{insertId:2}];}};
    (repo as any).taskPlanSchema=async()=>({planStyle:'timestamps'});
    await repo.insertPlan(conn as any,{user_id:'9',title:'Fixture',description:null,goal:null,total_sessions:1,
      start_date:'2026-12-31',end_date:'2027-01-02'});
    expect(calls[0][1].slice(-2).map((x:Date)=>x.toISOString()))
      .toEqual(['2026-12-30T17:00:00.000Z','2027-01-02T17:00:00.000Z']);
  });
});
