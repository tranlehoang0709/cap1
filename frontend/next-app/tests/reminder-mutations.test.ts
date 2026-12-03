import test from 'node:test';
import assert from 'node:assert/strict';
import { validateBody } from '../src/lib/validation';
import { parsePersonalReminders } from '../src/lib/personal-assistant';

const revision='a'.repeat(64);
test('reminder mutation BFF preserves revision, enable/disable and immediate decision',()=>{
  for(const status of ['pending','disabled','cancelled']){
    const body=validateBody('personalReminderUpdate',{status,expected_revision:revision,immediate:true});
    assert.equal(body.status,status);assert.equal(body.expected_revision,revision);assert.equal(body.immediate,true);
  }
  assert.equal(validateBody('personalReminderUpdate',{offset_minutes:5,expected_revision:revision}).offset_minutes,5);
  assert.throws(()=>validateBody('personalReminderUpdate',{status:'disabled',user_id:'other'}));
  assert.throws(()=>validateBody('personalReminderUpdate',{expected_revision:'bad',offset_minutes:5}));
  assert.throws(()=>validateBody('personalReminderUpdate',{offset_minutes:-1}));
});
test('reminder mapping preserves disabled configuration and independent delivery history',()=>{
  const [reminder]=parsePersonalReminders({items:[{id:'21',event_id:'11',message:'Toán',revision,
    advance_minutes:10,event_starts_at:'2026-12-03T10:00:00+07:00',remind_at:'2026-12-03T09:50:00+07:00',
    status:'disabled',channel:'BOTH',deliveries:[{id:'31',channel:'WEB',status:'cancelled'},
      {id:'32',channel:'VOICE',status:'queued',device_id:'9'}]}]});
  assert.equal(reminder.revision,revision);assert.equal(reminder.status,'disabled');
  assert.equal(reminder.advance_minutes,10);assert.equal(reminder.event_id,'11');
  assert.deepEqual(reminder.deliveries.map(d=>d.status),['cancelled','queued']);
});
