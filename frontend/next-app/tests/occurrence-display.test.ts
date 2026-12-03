import test from 'node:test';
import assert from 'node:assert/strict';
import { parsePersonalEvents } from '../src/lib/personal-assistant';
import { parsePersonalReminders } from '../src/lib/personal-assistant';
import { validateBody } from '../src/lib/validation';

test('website keeps moved occurrence identity, replacement time and other rows',()=>{
  const original='2030-12-11T09:00:00.000Z';
  const rows=[{id:'21',occurrence_id:'21@2030-12-10T09:00:00.000Z',title:'Course',start_at:'2030-12-10T09:00:00.000Z'},
    {id:'21',occurrence_id:'21@'+original,original_start_at:original,title:'Edited',location:'B',description:'Changed',
      start_at:'2030-12-11T13:00:00.000Z',end_at:'2030-12-11T14:00:00.000Z',recurrence_exception:true,
      is_recurring:true,recurrence_rule:{freq:'DAILY',interval:1,count:3}}];
  const displayed=parsePersonalEvents({items:rows});
  assert.equal(displayed.length,2);assert.equal(displayed[0].start_at,rows[0].start_at);
  assert.equal(displayed[1].occurrence_id,'21@'+original);
  assert.equal(displayed[1].original_start_at,original);
  assert.equal(displayed[1].title,'Edited');assert.equal(displayed[1].location,'B');
  assert.equal(displayed[1].start_at,'2030-12-11T13:00:00.000Z');assert.equal(displayed[1].recurrence_exception,true);
  const again=parsePersonalEvents({items:[{...rows[1],start_at:'2030-12-11T15:00:00.000Z'}]});
  assert.equal(again[0].occurrence_id,displayed[1].occurrence_id);
});

test('reminder form contract carries selected original occurrence independently of event id',()=>{
  const origin='2030-12-11T09:00:00.000Z';
  const body=validateBody('personalReminderCreate',{message:'Course',event_id:'21',occurrence_start:origin,offset_minutes:10,channel:'BOTH'});
  assert.equal(body.event_id,'21');assert.equal(body.occurrence_start,origin);
  const rows=parsePersonalReminders({items:[{id:'31',event_id:'21',original_start_at:origin,
    message:'Course',remind_at:'2030-12-11T12:50:00.000Z',event_starts_at:'2030-12-11T13:00:00.000Z',status:'pending',channel:'BOTH',deliveries:[]}]});
  assert.equal(rows[0].original_start_at,origin);assert.equal(rows[0].event_starts_at,'2030-12-11T13:00:00.000Z');
});
