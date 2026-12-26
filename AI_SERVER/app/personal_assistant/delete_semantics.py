"""DELETE-only semantic contract and deterministic proposal guards."""

import unicodedata
from typing import Literal

from pydantic import Field

from app.core.logging import trace_event
from app.personal_assistant.schema import CalendarDeleteProposal, StrictModel, UpdateQuote


class DeleteSpan(StrictModel):
    text: UpdateQuote
    source: Literal['current', 'context'] = 'current'
    anchor: UpdateQuote | None = None


class DeleteSemanticRepresentation(StrictModel):
    version: Literal[2]
    intent: Literal['calendar.delete', 'unknown']
    action: DeleteSpan | None = None
    object_type: Literal['event', 'activity', 'other', 'unspecified'] = 'unspecified'
    object_type_text: DeleteSpan | None = None
    target_name: DeleteSpan | None = None
    explicit_name: bool = False
    scope: Literal['single', 'multiple', 'all', 'unspecified'] = 'unspecified'
    scope_evidence: DeleteSpan | None = None
    occurrence_scope: Literal['single','series'] | None = None
    occurrence_scope_evidence: DeleteSpan | None = None
    date: DeleteSpan | None = None
    time: DeleteSpan | None = None
    reference: DeleteSpan | None = None
    evidence: list[DeleteSpan] = Field(default_factory=list, max_length=8)
    ambiguities: list[DeleteSpan] = Field(default_factory=list, max_length=4)


def extract_delete_semantics(raw):
    return DeleteSemanticRepresentation.model_validate_json(raw)


def _normalized(text):
    return unicodedata.normalize('NFC', unicodedata.normalize('NFC', text).casefold())


def _source_offsets(text):
    """Map complete normalized clusters to their original UTF-8-safe string offsets."""
    pieces, boundaries = [], {0: 0}
    start = normalized_end = 0
    for index in range(1, len(text) + 1):
        if index < len(text):
            char = text[index]
            if unicodedata.combining(char):
                continue
            # Hangul Jamo can compose with the preceding cluster at class zero.
            if '\u1160' <= char <= '\u11ff':
                continue
        piece = _normalized(text[start:index])
        pieces.append(piece)
        normalized_end += len(piece)
        boundaries[normalized_end] = index
        start = index
    return ''.join(pieces), boundaries


def _word(char):
    return char == '_' or unicodedata.category(char)[0] in 'LMN'


def _matches(quote, source):
    needle = _normalized(quote)
    haystack, bounds = _source_offsets(source)
    start = haystack.find(needle)
    while start != -1:
        end = start + len(needle)
        if start in bounds and end in bounds:
            left, right = bounds[start], bounds[end]
            if ((not left or not (_word(source[left - 1]) and _word(source[left])))
                    and (right == len(source) or not (_word(source[right - 1]) and _word(source[right])))):
                yield left, right
        start = haystack.find(needle, start + 1)


def recover_delete_span(span, utterance, trusted_contexts=()):
    """Return the unique original substring or fail closed on uncertain evidence."""
    alternatives = []
    sources = (utterance,) if span.source == 'current' else trusted_contexts
    for source in sources:
        if span.anchor is not None:
            anchors = list(_matches(span.anchor, source))
            if len(anchors) != 1:
                continue
            start, end = anchors[0]
            source = source[start:end]
        for start, end in _matches(span.text, source):
            alternatives.append(source[start:end])
            if len(alternatives) > 1:
                raise ValueError('ambiguous_delete_evidence')
    if not alternatives:
        raise ValueError('ungrounded_delete_evidence')
    return alternatives[0]


def build_delete_v2_proposal(representation, utterance, trusted_contexts=(), *, request_id=None):
    fallback = utterance.strip()[:255]
    if representation.intent != 'calendar.delete' or not representation.action or representation.action.source != 'current':
        reason = ('delete_unsupported_intent' if representation.intent != 'calendar.delete'
                  else 'delete_action_not_established')
        trace_event('gemma.calendar_delete.analysis', 'END', request_id=request_id, reason_code=reason)
        return CalendarDeleteProposal(intent='unknown', target_selector={}, evidence=[fallback],
                                      ambiguities=[{'field': 'intent', 'evidence': fallback}])

    fields = ('action', 'object_type_text', 'target_name', 'scope_evidence', 'occurrence_scope_evidence','date', 'time', 'reference')
    try:
        grounded = {field: recover_delete_span(span, utterance, trusted_contexts)
                    for field in fields if (span := getattr(representation, field)) is not None}
        issues = [recover_delete_span(span, utterance, trusted_contexts)
                  for span in representation.ambiguities]
        evidence = [recover_delete_span(span, utterance, trusted_contexts)
                    for span in representation.evidence]
    except ValueError as error:
        trace_event('gemma.calendar_delete.analysis', 'END', request_id=request_id, reason_code=str(error))
        return CalendarDeleteProposal(intent='unknown', target_selector={}, evidence=[fallback],
                                      ambiguities=[{'field': 'target_selector', 'evidence': fallback}])

    title = grounded.get('target_name')
    kind = grounded.get('object_type_text')
    name_evidence = None
    if title and representation.explicit_name and representation.target_name.anchor:
        anchor = representation.target_name.anchor
        if _normalized(anchor) != _normalized(title):
            name_evidence = recover_delete_span(DeleteSpan(text=anchor, source=representation.target_name.source),
                                                utterance, trusted_contexts)
    typed_target = representation.object_type in ('event', 'activity') and kind
    if title and not name_evidence and (not typed_target or _normalized(title) == _normalized(kind)):
        title = None
        issues.append(kind or fallback)
    if (not title or representation.scope != 'single' or representation.object_type == 'other'
            or grounded.get('reference')):
        if not title:
            trace_event('gemma.calendar_delete.analysis', 'END', request_id=request_id,
                        reason_code='delete_target_missing')
        issues.append(grounded.get('reference') or grounded.get('scope_evidence') or fallback)
    selector = {field: value for field, value in (
        ('title', title), ('date_text', grounded.get('date')), ('time_text', grounded.get('time')))
        if value is not None}
    return CalendarDeleteProposal.model_validate(dict(
        intent='calendar.delete', scope=representation.scope, object_type=representation.object_type,
        occurrence_scope=representation.occurrence_scope,
        occurrence_scope_evidence=grounded.get('occurrence_scope_evidence'),
        object_type_evidence=kind, explicit_name=bool(name_evidence), explicit_name_evidence=name_evidence,
        action_evidence=grounded['action'],
        reference=grounded.get('reference'), target_selector=selector,
        temporal_reference=grounded.get('date') or grounded.get('time'),
        evidence=list(dict.fromkeys([*grounded.values(), *evidence]))[:8],
        ambiguities=[{'field': 'target_selector', 'evidence': value}
                     for value in list(dict.fromkeys(issues))[:4]]))
