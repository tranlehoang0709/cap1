from app.personal_assistant.prompt import capability_catalog
from app.personal_assistant.schema import generation_schema
from app.personal_assistant.dialogue import RecoveryTurn, turn_schema
import asyncio
import json
from types import SimpleNamespace
import pytest
from app.models.llm import ConversationKey
from app.personal_assistant.dialogue import DialogueManager
from app.services.audio_context import AudioContext


def test_memory_catalog_matches_supported_crud():
    tools = {item['tool_id'] for item in capability_catalog(('PA-04',))}
    assert {'memory.create', 'memory.query', 'memory.update', 'memory.delete'} <= tools


def test_memory_analysis_accepts_supported_mutations():
    schema = generation_schema(('PA-04',))
    actions = schema['$defs']['Operation']['properties']['action']['enum']
    assert {'update', 'delete'} <= set(actions)
    assert 'complete' not in actions  # status changes use set_status internally


def test_memory_recovery_reuses_scoped_entities_without_system_fields():
    schema = turn_schema(compact=True, turn_type=RecoveryTurn, features=('PA-04',))
    assert 'feature' not in schema['properties']  # known scoped domain is application-owned
    assert 'memory' not in schema['properties']  # policy is application-owned
    fields = schema['properties']
    assert {'content', 'target_query', 'category'} <= fields.keys()
    assert 'entities' not in fields
    assert {'content', 'target_query'} <= set(schema['required'])
    assert 'planning' not in schema['properties']
    assert 'operation_id' not in schema['properties']


def test_generic_recovery_keeps_other_workflow_contracts():
    schema = turn_schema(compact=True, turn_type=RecoveryTurn)
    assert 'planning' in schema['properties']
    assert 'deadline' in schema['$defs']['Entities']['properties']


@pytest.mark.parametrize('target,kind', [('thức dậy', 'new'), ('thời gian thức dậy', 'clarify')])
def test_scoped_extraction_is_grounded_and_never_executes(target, kind):
    async def run():
        calls = []
        async def model(): return 'fixture'
        async def structured(request, context, schema):
            calls.append(request)
            return json.dumps(dict(kind='new', action='update', target_query=target,
                                   content='thức dậy lúc 7 giờ sáng', category='habit'))
        analyzer = SimpleNamespace(adapter=SimpleNamespace(discover_model=model), structured=structured)
        context = AudioContext(deadline=None)
        turn = await DialogueManager(analyzer, None).resolve_recovery(
            'Trước đây tôi thức dậy lúc 6 giờ sáng, bây giờ tôi thường thức dậy lúc 7 giờ sáng.',
            dict(domain='memory', state='IDLE'), ConversationKey('owner', 'session', 'device'), context)
        assert turn.kind == kind and len(calls) == 1
        if kind == 'new':
            op = turn.independent_analysis.operations[0]
            assert op.action == 'update' and op.entities.target_query == target
            assert op.memory.storage_policy == 'CONSENT_REQUIRED'
            assert not turn.independent_analysis.executed
        else:
            assert turn.independent_analysis is None
    asyncio.run(run())


def test_pending_supplement_keeps_existing_contract():
    async def run():
        async def model(): return 'fixture'
        async def structured(request, context, schema):
            assert 'entities' in schema['properties']
            return '{"kind":"supplement","entities":{"content":"7 giờ sáng"}}'
        analyzer = SimpleNamespace(adapter=SimpleNamespace(discover_model=model), structured=structured)
        turn = await DialogueManager(analyzer, None).resolve_recovery('7 giờ sáng',
            dict(domain='memory', state='MISSING_INFORMATION'),
            ConversationKey('owner', 'session', 'device'), AudioContext(deadline=None))
        assert turn.kind == 'supplement'
        assert turn.independent_analysis is None
        assert turn.entities.content == '7 giờ sáng'
    asyncio.run(run())
