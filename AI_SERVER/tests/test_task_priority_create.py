import asyncio
from types import SimpleNamespace
from app.personal_assistant.backend_schedule import BackendScheduleAdapter
import pytest

from app.personal_assistant.tool_contracts import TaskCreateArgs, TaskUpdateArgs
from app.services.audio_context import AudioContext


def test_priority_is_prepared_once_with_create_and_verified_in_readback():
    async def run():
        adapter=BackendScheduleAdapter('http://fixture','fixture')
        calls=[]
        row={'id':'21','user_id':'7','title':'Report','status':'pending','priority':'HIGH',
             'due_at':'2030-12-06T02:00:00+00:00','parent_task_id':None}
        async def exchange(action,payload,*args,**kwargs):
            calls.append((action,payload))
            return {'pending_id':'11111111-1111-4111-8111-111111111111'} if action=='create-prepare' else row
        adapter._task_write_exchange=exchange
        args=TaskCreateArgs(title='Report',timezone='Asia/Ho_Chi_Minh',priority='high',
                           deadline={'raw':'deadline','date':'2030-12-06','time':'09:00'})
        context=SimpleNamespace(user_id='7',session_id='s',correlation_id='c')
        prepared=await adapter.prepare_task_creation(args,context,AudioContext(deadline=None))
        assert calls[0][1]['priority']=='HIGH'
        args=args.model_copy(update={'pending_id':prepared['pending_id']})
        result=await adapter._create_task(args,context,'op1',AudioContext(deadline=None))
        assert result.status=='SUCCESS' and result.backend_confirmed
        assert [action for action,_ in calls]==['create-prepare','create-confirm']
        row['priority']='LOW'
        result=await adapter._create_task(args,context,'op1',AudioContext(deadline=None))
        assert result.status!='SUCCESS'
    asyncio.run(run())


@pytest.mark.parametrize(('changes', 'expected', 'actual'), [
    ({'transition': 'complete'}, {'transition': 'complete'}, {'status': 'completed'}),
    ({'transition': 'reopen'}, {'transition': 'reopen'}, {'status': 'pending'}),
    ({'transition': 'cancel'}, {'transition': 'cancel'}, {'status': 'cancelled'}),
    ({'priority': 'low'}, {'priority': 'LOW'}, {'priority': 'LOW'}),
])
def test_task_update_requires_matching_readback(changes, expected, actual):
    async def run():
        adapter = BackendScheduleAdapter('http://fixture', 'fixture')
        args = TaskUpdateArgs(target_id='21', timezone='Asia/Ho_Chi_Minh',
                              expected_version='a' * 64, changes=changes)
        pending_id = '11111111-1111-4111-8111-111111111111'
        row = {'id': '21', 'user_id': '7', 'title': 'Report', 'status': 'in_progress', **actual}

        async def exchange(action, payload, *_, **kwargs):
            assert kwargs['scope'] == 'task.update'
            if action == 'update-prepare':
                assert payload == {'task_id': '21', 'expected_version': 'a' * 64, **expected}
                return {'pending_id': pending_id}
            assert action == 'update-confirm' and payload == {'pending_id': pending_id}
            return row

        adapter._task_write_exchange = exchange
        context = SimpleNamespace(user_id='7', session_id='s', correlation_id='c')
        request = AudioContext(deadline=None)
        assert (await adapter.prepare_task_update(args, context, request))['pending_id'] == pending_id
        args = args.model_copy(update={'pending_id': pending_id})
        result = await adapter._update_task(args, context, 'op1', request)
        assert result.status == 'SUCCESS' and result.receipt
        row.update({key: 'mismatch' for key in actual})
        assert (await adapter._update_task(args, context, 'op1', request)).status == 'UNAVAILABLE'

    asyncio.run(run())
