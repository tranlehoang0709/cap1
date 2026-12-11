import { createHash } from 'node:crypto';
import { createConflictSnapshot, conflictVersion } from '../src/modules/calendar/voice-mutation';
import { overlappingOccurrences } from '../src/modules/personal-assistant/recurrence';

const at=(day:number,hour=9)=>new Date(Date.UTC(2030,11,day,hour));
const row=(id:string,title:string,start:Date,end:Date,extra:Record<string,unknown>={})=>({
  id,title,start_at:start,end_at:end,status:'scheduled',timezone:'UTC',version:'v-'+id,...extra,
}) as any;

it('adds effective event metadata without changing legacy single-conflict fingerprint',()=>{
  const rows=[row('1','Meeting',at(10),at(10,10)),row('2','Adjacent',at(10,10),at(10,11))];
  const before=JSON.stringify(rows);
  const result=createConflictSnapshot(rows,at(10),at(10,10));
  const hits=overlappingOccurrences(rows,at(10),at(10,10)).map(o=>({id:o.occurrence_id,version:rows.find(r=>r.id===o.id)!.version}));
  const expected=conflictVersion(hits);
  expect(result.conflict_version).toBe(expected);
  expect(result).toMatchObject({has_conflict:true,total_occurrences:1,conflicting_occurrences:1});
  expect(result.conflicts).toEqual([expect.objectContaining({event_id:'1',title:'Meeting',
    starts_at:at(10).toISOString(),ends_at:at(10,10).toISOString(),timezone:'UTC',
    proposed_starts_at:at(10).toISOString(),proposed_ends_at:at(10,10).toISOString()})]);
  expect(JSON.stringify(rows)).toBe(before);
});

it('maps every recurring proposal overlap while preserving the legacy recurring hash',()=>{
  const rows=[row('1','Daily meeting',at(10),at(10,10),{recurrence_rule:'FREQ=DAILY;COUNT=3'})];
  const rule='FREQ=DAILY;COUNT=3';
  const proposed=[10,11,12].map(day=>({startMs:+at(day),endMs:+at(day,10),original:at(day).toISOString()}));
  const hits=proposed.map(slot=>overlappingOccurrences(rows,new Date(slot.startMs),new Date(slot.endMs))
    .map(o=>({id:o.occurrence_id,version:rows.find(r=>r.id===o.id)!.version})));
  const expected=createHash('sha256').update(JSON.stringify([rule,'UTC',proposed,hits])).digest('hex');
  const result=createConflictSnapshot(rows,at(10),at(10,10),rule,'UTC');
  expect(result.conflict_version).toBe(expected);
  expect(result.conflicts).toHaveLength(3);
  expect(result.conflicts.map(c=>c.proposed_starts_at)).toEqual(proposed.map(p=>new Date(p.startMs).toISOString()));
});

it('reports overridden title/time and excludes cancelled occurrences',()=>{
  const rows=[row('7','Original',at(10),at(10,10),{recurrence_rule:'FREQ=DAILY;COUNT=3',
    recurrence_exceptions:{version:1,overrides:{
      [at(11).toISOString()]:{start_at:at(11,13).toISOString(),end_at:at(11,14).toISOString(),title:'Moved lesson'},
      [at(12).toISOString()]:{cancelled:true},
    }}})];
  expect(createConflictSnapshot(rows,at(11),at(11,10)).conflicts).toEqual([]);
  const moved=createConflictSnapshot(rows,at(11,13),at(11,14));
  expect(moved.conflicts).toEqual([expect.objectContaining({title:'Moved lesson',starts_at:at(11,13).toISOString(),
    occurrence_id:'7@'+at(11).toISOString()})]);
  expect(createConflictSnapshot(rows,at(12),at(12,10)).conflicts).toEqual([]);
});

it('returns an empty additive list when no conflict exists',()=>{
  expect(createConflictSnapshot([],at(10),at(10,10))).toMatchObject({has_conflict:false,conflicts:[],
    conflicting_occurrences:0,total_occurrences:1});
});
