"""Internal evidence-grounded representation; contains no execution authority."""
import unicodedata
from typing import Literal
from pydantic import Field
from app.core.logging import trace_event
from app.personal_assistant.schema import StrictModel, CalendarUpdateProposal, CalendarDeleteProposal

class SemanticRole(StrictModel):
    role: Literal['INTENT', 'ACTION', 'TARGET_ENTITY', 'SOURCE_DATE', 'SOURCE_TIME',
                  'REPLACEMENT_DATE', 'REPLACEMENT_TIME', 'REPLACEMENT_TITLE',
                  'REPLACEMENT_CONTENT', 'SUBJECT', 'OBJECT', 'SPEAKER',
                  'THIRD_PARTY', 'MODIFIER', 'REFERENCE', 'AMBIGUITY']
    text: str = Field(min_length=1, max_length=255)
    source: Literal['current', 'context']
    slot: Literal['none', 'start', 'end', 'shift']

class SemanticRepresentation(StrictModel):
    intent: Literal['calendar.update', 'calendar.delete', 'cancel', 'non_update', 'unknown']
    roles: list[SemanticRole] = Field(max_length=24)

def normalize_utterance(text):
    return unicodedata.normalize('NFC', text)

def extract_semantic_roles(raw):
    return SemanticRepresentation.model_validate_json(raw)

def validate_role_evidence(representation, utterance, contexts=()):
    for item in representation.roles:
        sources = (utterance,) if item.source == 'current' else contexts
        if not any(item.text in source for source in sources):
            raise ValueError('Ungrounded semantic role')

def clarification_proposal(utterance):
    """Fail closed using genuine input evidence rather than fabricated model spans."""
    evidence = utterance.strip()[:255]
    if not evidence:
        raise ValueError('Empty utterance')
    return CalendarUpdateProposal.model_validate(dict(
        intent='unknown', entities={}, target_selector={}, changes={},
        ambiguities=[{'field': 'intent', 'evidence': evidence}], evidence=[evidence]))

def resolve_temporal_roles(representation):
    """Role labels determine destination; lexical time words never change titles."""
    return [r for r in representation.roles if r.role in
            ('SOURCE_DATE', 'SOURCE_TIME', 'REPLACEMENT_DATE', 'REPLACEMENT_TIME')]

def map_semantic_fields(representation):
    selector, changes, issues = {}, {}, []
    destinations = {'TARGET_ENTITY': (selector, 'title'), 'SOURCE_DATE': (selector, 'date_text'),
                    'SOURCE_TIME': (selector, 'time_text'),
                    'REPLACEMENT_DATE': (changes, 'date_text'),
                    'REPLACEMENT_TITLE': (changes, 'title')}
    for item in representation.roles:
        destination = destinations.get(item.role)
        if item.role == 'REPLACEMENT_TIME':
            destination = (changes, {'start': 'start_text', 'end': 'end_text',
                                     'shift': 'shift_text'}.get(item.slot, ''))
        if destination:
            target, field = destination
            if not field or (field in target and target[field] != item.text):
                issues.append(item.text)
            else:
                target[field] = item.text
        if item.role in ('AMBIGUITY', 'REPLACEMENT_CONTENT', 'REFERENCE'):
            issues.append(item.text)
    return selector, changes, issues

def validate_semantic_consistency(representation, selector, changes, issues):
    # Identity roles describe language; they never grant authority or identify owners.
    if any(r.role in ('THIRD_PARTY', 'REFERENCE') for r in representation.roles):
        issues.extend(r.text for r in representation.roles
                      if r.role in ('THIRD_PARTY', 'REFERENCE'))
    if representation.intent not in ('calendar.update', 'calendar.delete'):
        changes.clear()
    if representation.intent == 'calendar.delete' and changes:
        issues.extend(changes.values())
        changes.clear()
    if changes.get('shift_text') and (changes.get('start_text') or changes.get('end_text')):
        issues.extend(changes.values())
    if issues:
        changes.clear()  # clarification proposals cannot carry an executable patch

def build_business_proposal(representation, utterance, contexts=()):
    try:
        validate_role_evidence(representation, utterance, contexts)
    except ValueError:
        return clarification_proposal(utterance)
    if representation.intent == 'calendar.update' and not any(
            r.role in ('ACTION', 'INTENT') and r.source == 'current'
            for r in representation.roles):
        return clarification_proposal(utterance)
    if representation.intent == 'calendar.delete' and not any(
            r.role == 'ACTION' and r.source == 'current' for r in representation.roles):
        return clarification_proposal(utterance)
    # Validate temporal slot metadata before mapping it to public fields.
    for role in resolve_temporal_roles(representation):
        if role.role == 'REPLACEMENT_TIME' and role.slot == 'none':
            return clarification_proposal(utterance)
    selector, changes, issues = map_semantic_fields(representation)
    validate_semantic_consistency(representation, selector, changes, issues)
    return CalendarUpdateProposal.model_validate(dict(
        intent=representation.intent, entities={}, target_selector=selector, changes=changes,
        ambiguities=[{'field': 'changes', 'evidence': value} for value in dict.fromkeys(issues)][:4],
        evidence=list(dict.fromkeys(r.text for r in representation.roles))[:8]))

def build_delete_proposal(representation, utterance, contexts=(), *, request_id=None):
    """Map ISR DELETE into an analysis-only selector, never execution fields."""
    clarification = utterance.strip()[:255]
    try:
        validate_role_evidence(representation, utterance, contexts)
    except ValueError:
        trace_event('gemma.calendar_delete.analysis', 'END', request_id=request_id,
                    reason_code='delete_ungrounded_roles')
        return CalendarDeleteProposal.model_validate(dict(
            intent='unknown', target_selector={}, evidence=[clarification],
            ambiguities=[{'field': 'target_selector', 'evidence': clarification}]))
    if representation.intent != 'calendar.delete' or not any(
            r.role == 'ACTION' and r.source == 'current' for r in representation.roles):
        reason_code = ('delete_action_not_established' if representation.intent == 'calendar.delete'
                       else 'delete_unsupported_intent')
        trace_event('gemma.calendar_delete.analysis', 'END', request_id=request_id, reason_code=reason_code)
        return CalendarDeleteProposal.model_validate(dict(
            intent='unknown', target_selector={}, evidence=[clarification],
            ambiguities=[{'field': 'intent', 'evidence': clarification}]))
    selector, _, issues = map_semantic_fields(representation)
    temporal = next((r.text for r in representation.roles
                     if r.role in ('SOURCE_DATE', 'SOURCE_TIME')), None)
    ambiguity_evidence = list(dict.fromkeys(issues + [r.text for r in representation.roles
        if r.role in ('AMBIGUITY', 'REFERENCE', 'THIRD_PARTY', 'MODIFIER')]))[:4]
    if not selector and not ambiguity_evidence:
        trace_event('gemma.calendar_delete.analysis', 'END', request_id=request_id,
                    reason_code='delete_target_missing')
        ambiguity_evidence.append(clarification)
    return CalendarDeleteProposal.model_validate(dict(
        intent='calendar.delete', target_selector=selector,
        scope='single' if selector.get('title') and not ambiguity_evidence else 'unspecified',
        action_evidence=next(r.text for r in representation.roles
                             if r.role == 'ACTION' and r.source == 'current'),
        temporal_reference=temporal,
        evidence=list(dict.fromkeys(r.text for r in representation.roles))[:8],
        ambiguities=[{'field': 'target_selector', 'evidence': value}
                     for value in ambiguity_evidence]))
