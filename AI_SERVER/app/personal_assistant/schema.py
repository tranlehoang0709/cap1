"""Validated analysis proposals, deliberately without execution capabilities."""
from datetime import datetime
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, model_validator, model_serializer

Feature = Literal['PA-01', 'PA-02', 'PA-04', 'PA-05', 'PA-06', 'PA-08', 'PA-09',
                  'PA-10', 'PA-11', 'PA-12', 'PA-14', 'PA-15', 'PA-18', 'PA-22', 'PA-23']
Action = Literal['query', 'create', 'update', 'cancel', 'delete', 'set_status',
                 'propose', 'confirm', 'orchestrate']


class StrictModel(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True, hide_input_in_errors=True)


UpdateQuote = Annotated[str, Field(min_length=1, max_length=255, pattern=r'\S')]


class UpdateSelector(StrictModel):
    title: UpdateQuote | None = None
    date_text: UpdateQuote | None = None
    time_text: UpdateQuote | None = None


class UpdateChanges(StrictModel):
    title: UpdateQuote | None = None
    location: UpdateQuote | None = None
    description: UpdateQuote | None = None
    scope_text: UpdateQuote | None = None
    date_text: UpdateQuote | None = None
    start_text: UpdateQuote | None = None
    end_text: UpdateQuote | None = None
    shift_text: UpdateQuote | None = None
    duration_text: UpdateQuote | None = None

    @model_serializer(mode='wrap')
    def sparse_patch(self, handler):
        return {key:value for key,value in handler(self).items() if key in self.model_fields_set}

    @model_validator(mode='after')
    def validate_patch(self):
        if any(getattr(self, field) is None for field in self.model_fields_set):
            raise ValueError('Omit unchanged fields instead of setting null')
        if self.shift_text and (self.start_text or self.end_text):
            raise ValueError('A relative shift cannot be combined with absolute hours')
        if self.duration_text and self.end_text:
            raise ValueError('Specify either a finish time or a duration')
        return self


class UpdateEntities(StrictModel):
    reference_text: UpdateQuote | None = None


class UpdateAmbiguity(StrictModel):
    field: Literal['intent', 'target_selector', 'changes', 'date', 'start', 'end']
    evidence: UpdateQuote


class CalendarUpdateProposal(StrictModel):
    """Opt-in NLU output; contains no trusted identity or execution fields."""
    intent: Literal['calendar.update', 'cancel', 'non_update', 'unknown']
    entities: UpdateEntities
    target_selector: UpdateSelector
    changes: UpdateChanges
    ambiguities: list[UpdateAmbiguity] = Field(max_length=4)
    evidence: list[UpdateQuote] = Field(max_length=8)

    @model_validator(mode='after')
    def validate_intent(self):
        if self.intent != 'calendar.update' and self.changes.model_fields_set:
            raise ValueError('Only calendar.update may propose changes')
        return self


class CalendarDeleteProposal(StrictModel):
    """Analysis-only DELETE proposal; contains no identity or execution authority."""
    intent: Literal['calendar.delete', 'unknown']
    scope: Literal['single', 'multiple', 'all', 'unspecified'] = 'unspecified'
    occurrence_scope: Literal['single','series'] | None = None
    occurrence_scope_evidence: UpdateQuote | None = None
    object_type: Literal['event', 'activity', 'other', 'unspecified'] = 'unspecified'
    object_type_evidence: UpdateQuote | None = None
    explicit_name: bool = False
    explicit_name_evidence: UpdateQuote | None = None
    action_evidence: UpdateQuote | None = None
    reference: UpdateQuote | None = None
    target_selector: UpdateSelector
    temporal_reference: UpdateQuote | None = None
    evidence: list[UpdateQuote] = Field(max_length=8)
    ambiguities: list[UpdateAmbiguity] = Field(max_length=4)

    @model_validator(mode='after')
    def require_target_or_clarification(self):
        if self.occurrence_scope and not self.occurrence_scope_evidence:
            raise ValueError('Occurrence scope needs evidence')
        has_target = any((self.target_selector.title, self.target_selector.date_text,
                          self.target_selector.time_text))
        if self.intent == 'calendar.delete' and not has_target and not self.ambiguities:
            raise ValueError('Delete proposal needs a target or clarification')
        return self

    @property
    def can_lookup(self):
        return (self.intent == 'calendar.delete' and self.scope == 'single'
                and self.object_type in ('event', 'activity', 'unspecified')
                and bool((self.explicit_name and self.explicit_name_evidence)
                         or (self.object_type in ('event', 'activity') and self.object_type_evidence))
                and bool(self.action_evidence and self.target_selector.title)
                and not self.reference and not self.ambiguities)


class Temporal(StrictModel):
    raw: str = Field(min_length=1, max_length=300)
    date: str | None = Field(default=None, pattern=r'^[0-9]{4}-[0-9]{2}-[0-9]{2}$')
    time: str | None = Field(default=None, pattern=r'^([01][0-9]|2[0-3]):[0-5][0-9]$')

    @model_validator(mode='after')
    def valid_date(self):
        if self.date:
            from datetime import date
            date.fromisoformat(self.date)
        return self


class Entities(StrictModel):
    title: str | None = Field(default=None, max_length=500)
    content: str | None = Field(default=None, max_length=4000)
    goal: str | None = Field(default=None, max_length=1000)
    start: Temporal | None = None
    end: Temporal | None = None
    deadline: Temporal | None = None
    duration_minutes: int | None = Field(default=None, gt=0, le=525600, strict=True)
    deadline_warning_minutes: list[int] | None = Field(default=None, min_length=1, max_length=8)
    deadline_warning_enabled: bool | None = None
    reminder_action: Literal['update','enable','disable','delete'] | None = None
    reminder_offset_minutes: int | None = Field(default=None, ge=0, le=525600, strict=True)
    priority: Literal['low', 'medium', 'high', 'urgent'] | None = None
    recurrence: str | None = Field(default=None, max_length=500)
    category: str | None = Field(default=None, max_length=100)
    sessions_per_week: int | None = Field(default=None, ge=1, le=168, strict=True)
    session_count: int | None = Field(default=None, ge=1, le=100000, strict=True)
    preferred_period: str | None = Field(default=None, max_length=200)
    habit_period: str | None = Field(default=None, max_length=100)
    habit_time: str | None = Field(default=None, max_length=20)
    habit_frequency: str | None = Field(default=None, max_length=100)
    habit_recurrence: str | None = Field(default=None, max_length=200)
    status: Literal['not_started', 'in_progress', 'paused', 'completed', 'overdue',
                    'cancelled', 'not_completed', 'acknowledged'] | None = None
    target_query: str | None = Field(default=None, max_length=1000)
    reschedule_requested: bool = False


class MemoryUnderstanding(StrictModel):
    interaction: Literal['statement', 'proposal', 'save_request', 'update_request',
                         'query_request', 'delete_request', 'decline', 'confirmation']
    query_fields: list[Literal['content', 'period', 'time', 'frequency', 'recurrence']] = Field(
        default_factory=list, max_length=5)
    prohibited_categories: list[Literal['otp', 'password', 'payment', 'identity', 'medical',
                                       'business_secret', 'sensitive_other']] = Field(default_factory=list, max_length=7)
    issues: list[Literal['ambiguous', 'unusual', 'possible_stt_error',
                        'update_mode_unclear']] = Field(default_factory=list, max_length=4)
    original_text: str | None = Field(default=None, max_length=16000, repr=False)
    summary: str | None = Field(default=None, max_length=16000, repr=False)
    storage_policy: Literal['CONSENT_REQUIRED', 'PROHIBITED', 'CLARIFICATION_REQUIRED',
                            'READ_ONLY', 'DECLINED'] = 'CONSENT_REQUIRED'
    requires_clarification: bool = False
    first_person_subject_evidence: str | None = Field(default=None, min_length=1, max_length=100)


class Operation(StrictModel):
    id: str = Field(pattern=r'^op[1-9][0-9]*$')
    intent: str = Field(min_length=1, max_length=300)
    feature: Feature
    action: Action
    source_text: str = Field(min_length=1, max_length=16000)
    entities: Entities = Field(default_factory=Entities)
    memory: MemoryUnderstanding | None = None
    calendar_update: CalendarUpdateProposal | None = None
    calendar_delete: CalendarDeleteProposal | None = None
    planning: dict | None = None  # Registry-validated native metadata, never execution authority.
    depends_on: list[str] = Field(default_factory=list, max_length=20)
    missing_fields: list[str] = Field(default_factory=list, max_length=30)
    questions: list[str] = Field(default_factory=list, max_length=30)
    target_resolution: Literal['not_needed', 'lookup_required', 'selection_required'] = 'not_needed'
    confirmation_required: bool = False
    confirmation_prompt: str | None = Field(default=None, max_length=2000)
    constraints: list[str] = Field(default_factory=list, max_length=30)
    state: Literal['proposed', 'missing_information', 'awaiting_selection',
                   'awaiting_confirmation', 'unsupported'] = 'proposed'


class Interpretation(StrictModel):
    scope: Literal['pa', 'mixed', 'out_of_scope', 'ambiguous']
    operations: list[Operation] = Field(default_factory=list, max_length=20)
    unhandled: list[str] = Field(default_factory=list, max_length=20)

    @model_validator(mode='after')
    def valid_dependencies(self):
        seen = set()
        for op in self.operations:
            if op.id in seen or any(dep not in seen for dep in op.depends_on):
                raise ValueError('Operations must have unique IDs and topological dependencies')
            if len(set(op.depends_on)) != len(op.depends_on):
                raise ValueError('Duplicate dependency')
            seen.add(op.id)
        if self.scope == 'out_of_scope' and self.operations:
            raise ValueError('Out-of-scope input cannot contain PA operations')
        if self.scope == 'pa' and not self.operations:
            raise ValueError('PA input requires operations')
        return self


class Analysis(Interpretation):
    schema_version: Literal['1.0'] = '1.0'
    mode: Literal['analysis_only'] = 'analysis_only'
    raw_input: str = Field(min_length=1, max_length=16000, repr=False)
    reference_time: datetime
    timezone: str
    model: str
    executed: Literal[False] = False

    @model_validator(mode='after')
    def valid_reference(self):
        ZoneInfo(self.timezone)
        if self.reference_time.utcoffset() is None:
            raise ValueError('Reference time requires timezone')
        for op in self.operations:
            if op.source_text not in self.raw_input:
                raise ValueError('Source text must quote current input')
        return self


def interpretation_payload(payload, content):
    """Hydrate analysis-only Operation metadata; never resolve Backend identity."""
    if not isinstance(payload, dict) or not isinstance(payload.get('operations', []), list):
        raise ValueError('Invalid semantic operations')
    for index, operation in enumerate(payload.get('operations', []), 1):
        if not isinstance(operation, dict):
            raise ValueError('Invalid semantic operation')
        operation_id = f'op{index}'
        if operation.setdefault('id', operation_id) != operation_id:
            raise ValueError('Operation ID conflicts with its position')
        source = operation.setdefault('source_text', content)
        if not isinstance(source, str) or not source or source not in content:
            raise ValueError('Ungrounded semantic source')
        operation.setdefault('intent', source[:300])
    return payload


def generation_schema(features=None, *, server_operation_ids=False, strict_scope_contract=False):
    """Omit server-derived fields and nulls from Gemma's output grammar."""
    schema = Interpretation.model_json_schema()
    operation = schema['$defs']['Operation']
    if server_operation_ids:
        for name in ('id', 'intent', 'source_text'):
            operation['properties'].pop(name)
            operation['required'].remove(name)
    for name in ('planning','calendar_update', 'calendar_delete', 'missing_fields', 'questions', 'confirmation_required',
                 'confirmation_prompt', 'constraints'):
        operation['properties'].pop(name)
    memory = schema['$defs']['MemoryUnderstanding']['properties']
    for name in ('original_text', 'summary', 'storage_policy', 'requires_clarification'):
        memory.pop(name)
    if features is not None:
        selected = set(features)
        known = set(operation['properties']['feature']['enum'])
        if not selected or not selected <= known:
            raise ValueError('Invalid semantic capability scope')
        operation['properties']['feature']['enum'] = sorted(selected)
        if selected == {'PA-01'}:
            operation['properties']['action']['enum'] = ['create', 'query', 'update', 'delete']
            calendar_fields = {'title', 'start', 'end', 'duration_minutes', 'target_query'}
            properties = schema['$defs']['Entities']['properties']
            for name in tuple(properties):
                if name not in calendar_fields:
                    properties.pop(name)
        if selected == {'PA-04'}:
            operation['properties']['action']['enum'] = ['create', 'propose', 'query', 'update', 'delete']
            properties = schema['$defs']['Entities']['properties']
            memory_fields = {'content', 'category', 'recurrence', 'sessions_per_week',
                             'session_count', 'preferred_period', 'target_query',
                             'habit_period', 'habit_time', 'habit_frequency', 'habit_recurrence'}
            for name in tuple(properties):
                if name not in memory_fields:
                    properties.pop(name)
        if 'PA-04' not in selected:
            operation['properties'].pop('memory', None)
            schema['$defs'].pop('MemoryUnderstanding', None)
        if 'PA-06' not in selected:
            for name in ('goal', 'session_count', 'sessions_per_week', 'preferred_period',
                         'reschedule_requested'):
                schema['$defs']['Entities']['properties'].pop(name, None)

    def compact(value):
        if isinstance(value, list):
            return [compact(item) for item in value]
        if not isinstance(value, dict):
            return value
        result = {key: compact(item) for key, item in value.items()
                  if key != 'default' and not (key == 'title' and isinstance(item, str))}
        if 'anyOf' in result:
            options = [item for item in result['anyOf'] if item.get('type') != 'null']
            if len(options) == 1:
                result.pop('anyOf')
                result.update(options[0])
        return result
    # Encode the validator's scope/operation invariant in the generation grammar.
    # Keep the shared root properties for existing schema consumers.
    import copy
    schema['anyOf'] = []
    for scopes, minimum, maximum in ((['pa'], 1, 20),
                                      (['out_of_scope'], 0, 0),
                                      (['ambiguous', 'mixed'], 0, 20)):
        properties = copy.deepcopy(schema['properties'])
        properties['scope'] = {'type': 'string', 'enum': scopes}
        properties['operations']['minItems'] = minimum
        properties['operations']['maxItems'] = maximum
        schema['anyOf'].append({'type': 'object', 'properties': properties,
                               'required': list(dict.fromkeys([*schema['required'], 'operations'])),
                               'additionalProperties': False})
    variants = schema.pop('anyOf')
    if strict_scope_contract:
        # llama.cpp selects the root union; sibling root properties would bypass it.
        return compact({'$defs': schema['$defs'], 'anyOf': variants})
    return compact(schema)
