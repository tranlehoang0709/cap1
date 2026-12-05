import test from 'node:test';
import assert from 'node:assert/strict';
import { resolveOperation } from '../src/lib/operations';
import { parsePersonalEvents } from '../src/lib/personal-assistant';

test('website delete uses original UTC identity and version, not moved time or numeric index',()=>{
  const operation=resolveOperation('personalEventDelete','USER',{id:'21'});
  assert.equal(operation.method,'DELETE');assert.equal(operation.path,'/user/events/21');
  assert.deepEqual(operation.query,['scope','original_start_at','expected_version']);
  assert.throws(()=>resolveOperation('personalEventDelete','ADMIN',{id:'21'}));
  const original='2030-12-11T09:00:00.000Z';
  const [record]=parsePersonalEvents({items:[{id:'21',title:'Course',start_at:'2030-12-11T13:00:00.000Z',
    original_start_at:original,occurrence_id:'21@'+original,version:'a'.repeat(64),is_recurring:true}]});
  assert.equal(record.original_start_at,original);assert.equal(record.version,'a'.repeat(64));
  assert.notEqual(record.original_start_at,record.start_at);
});
