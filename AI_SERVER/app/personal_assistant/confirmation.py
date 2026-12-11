"""Shared deterministic classifier for explicit confirmation controls.

This is deliberately lexical and bounded: it recognizes only the short forms
already used by the Calendar and Memory workflows, never arbitrary text that
merely contains an affirmative phrase.
"""

from __future__ import annotations

from enum import StrEnum
import re
import unicodedata
from typing import Literal

from pydantic import Field, ValidationError

from app.personal_assistant.schema import StrictModel
from app.personal_assistant.semantic_roles import (
    SemanticRepresentation,
    SemanticRole,
    evidence_is_quoted,
    has_explicit_question_or_conditional_form,
    normalize_utterance,
    validate_role_evidence,
)


class ConfirmationKind(StrEnum):
    CONFIRM = 'CONFIRM'
    REJECT = 'REJECT'
    CANCEL = 'CANCEL'
    OTHER = 'OTHER'


def native_confirmation_for(context, domain):
    """Read a Server-bound native decision; a model label alone is insufficient."""
    binding=getattr(context,'native_pending_control',None)
    if binding and binding[0]==domain and binding[2]():
        return binding[1]
    return None


class SemanticConfirmationResult(StrictModel):
    """Evidence-grounded semantic fallback result; carries no execution authority."""

    decision: Literal['CONFIRM', 'REJECT', 'CANCEL', 'OTHER']
    target_domain: Literal['calendar', 'memory', 'unknown']
    speech_act: Literal[
        'affirmative', 'negative', 'cancel', 'question', 'conditional',
        'quoted', 'new_request', 'unrelated', 'ambiguous',
    ]
    semantic_evidence: list[SemanticRole] = Field(max_length=8)


def validate_semantic_confirmation(raw: str, utterance: str, pending_context: str,
                                   expected_domain: str) -> SemanticConfirmationResult | None:
    """Validate structured Gemma output against this turn and one trusted pending action.

    Invalid or weakly grounded output is deliberately returned as ``None`` so
    callers can ask for clarification without changing pending state.
    """
    if expected_domain not in {'calendar', 'memory'}:
        return None
    try:
        result = SemanticConfirmationResult.model_validate_json(raw)
        representation = SemanticRepresentation(intent='unknown', roles=result.semantic_evidence)
        validate_role_evidence(representation, utterance, (pending_context,))
    except (ValidationError, TypeError, ValueError):
        return None

    if result.decision == 'OTHER':
        return result
    if result.target_domain != expected_domain:
        return None
    if has_explicit_question_or_conditional_form(utterance):
        return None

    current_roles = {item.role for item in result.semantic_evidence if item.source == 'current'}
    if not current_roles:
        return None

    # A semantic label cannot override evidence that the utterance is a
    # question, condition, quotation, new intent, or unresolved statement.
    if current_roles.intersection({'AMBIGUITY', 'MODALITY', 'INTENT'}):
        return None
    if any(item.role == 'ACTION' and item.source == 'current'
           and evidence_is_quoted(utterance, item.text)
           for item in result.semantic_evidence):
        return None
    if result.speech_act in {'question', 'conditional', 'quoted', 'new_request', 'unrelated', 'ambiguous'}:
        return None
    if result.decision == 'CONFIRM':
        if result.speech_act != 'affirmative' or 'ACTION' not in current_roles or 'NEGATION' in current_roles:
            return None
    elif result.decision == 'REJECT':
        if result.speech_act != 'negative' or 'NEGATION' not in current_roles:
            return None
    elif result.decision == 'CANCEL':
        if result.speech_act != 'cancel' or 'ACTION' not in current_roles:
            return None
    return result


def normalize_confirmation(text: str) -> str:
    """Fold Vietnamese accents and punctuation while preserving word boundaries."""
    # Use the shared utterance normalizer first so confirmation and semantic
    # extraction agree on canonical Unicode input.
    value = normalize_utterance(str(text)).casefold()
    value = unicodedata.normalize('NFD', value)
    value = ''.join(char for char in value if unicodedata.category(char) != 'Mn')
    value = value.replace('đ', 'd')
    value = re.sub(r'[,.!?;:…]+', ' ', value)
    value = ' '.join(value.split())
    value = re.sub(r'^(?:(?:hello|xin chao|alo)(?:\s+|$))+', '', value).strip()
    return ' '.join(value.split())


_CONFIRM = re.compile(
    r'(?:(?:da|vang|u|uh|um|toi|minh) ){0,2}'
    r'(?:dung(?: roi)?|xac nhan|ok(?:ay)?|dong y|duoc(?: roi)?)'
    r'(?: (?:hay )?(?:tao(?: ke hoach)?|luu(?: du(?: bi)? trung(?: lich)?)?|xoa|cap nhat|huy)(?: lich)?(?: cho (?:toi|tao|minh))?'
    r'(?: (?:ghi nho|so thich|thoi quen))?(?: di|day)?'
    r'| (?:lich|ghi nho|so thich|thoi quen))?'
    r'(?: (?:a|nhe|nha|di|day|roi)){0,2}'
)
_CANCEL_PREFIX = re.compile(r'^(?:huy|thoi)\b')
_REJECT = {'khong'}

_PENDING_TARGET = (
    r'(?:ban nhap(?: nay)?|ban du thao(?: nay)?|yeu cau (?:dang cho|nay)|'
    r'(?:lich|cong viec|ke hoach) (?:nhap|dang cho)|'
    r'(?:ban nhap|ban du thao|yeu cau) (?:tao |sua |cap nhat |xoa |luu )?'
    r'(?:lich|cong viec|ke hoach|ghi nho)(?: (?:nay|dang cho))?)'
)


def pending_stop_control(text):
    """Return a terminal control only for a concise pending-scoped utterance."""
    if has_explicit_question_or_conditional_form(text):
        return ConfirmationKind.OTHER
    normalized = normalize_confirmation(text)
    if re.fullmatch(rf'(?:(?:hay|vui long) )?(?:huy|bo|thoi)(?: (?:bo di|di|{_PENDING_TARGET}))?(?: (?:nhe|nha|a))?', normalized):
        return ConfirmationKind.CANCEL
    if re.fullmatch(
        rf'(?:khong dong y|tu choi|thoi khong can (?:luu|tao|ghi nho)(?: nua)?'
        rf'|khong can (?:luu|tao|ghi nho) nua'
        rf'|(?:khong|dung) (?:luu|tao|ghi nho))(?: (?:{_PENDING_TARGET}))?(?: nua)?(?: (?:nhe|nha|a))?',
        normalized,
    ):
        return ConfirmationKind.REJECT
    return ConfirmationKind.OTHER


def classify_confirmation(text: str, *, allow_bare_no: bool = True,
                          pending_operation: str | None = None) -> ConfirmationKind:
    """Classify a concise control response; reject negation before affirmatives."""
    if has_explicit_question_or_conditional_form(text):
        return ConfirmationKind.OTHER
    normalized = normalize_confirmation(text)
    if not normalized:
        return ConfirmationKind.OTHER
    stop = pending_stop_control(text)
    if stop != ConfirmationKind.OTHER:
        return stop
    if _CANCEL_PREFIX.match(normalized):
        return ConfirmationKind.OTHER
    if re.search(r'\b(?:nhung|thay vao do|doi sang|chuyen sang|ma hay)\b', normalized):
        return ConfirmationKind.OTHER
    if allow_bare_no and normalized in _REJECT:
        return ConfirmationKind.REJECT
    # Operation-specific wording is meaningful only with one trusted pending
    # action supplied by the caller. Keep the legacy explicit controls in this
    # shared classifier instead of duplicating them in Calendar handlers.
    if pending_operation in {'calendar.update', 'calendar.delete'}:
        action = 'cap nhat|sua' if pending_operation == 'calendar.update' else 'xoa|huy|bo'
        suffix = rf'(?:{action})(?: lich)?(?: di)?'
        if re.fullmatch(rf'(?:dung(?: roi)?|dong y|xac nhan|ok) {suffix}', normalized):
            return ConfirmationKind.CONFIRM
    if pending_operation == 'calendar.delete' and normalized == 'xoa di':
        return ConfirmationKind.CONFIRM
    # Preserve the existing Calendar conflict override as one domain-bound
    # control; the workflow still verifies the actual conflict before mutation.
    if (pending_operation == 'calendar.update'
            and normalized == 'xac nhan cap nhat du trung lich'):
        return ConfirmationKind.CONFIRM
    if _CONFIRM.fullmatch(normalized):
        return ConfirmationKind.CONFIRM
    return ConfirmationKind.OTHER


def confirmation_scope(text: str, *, classified: ConfirmationKind | None = None) -> str | None:
    """Return a domain only when a short control phrase names one unambiguous target."""
    if (classified if classified is not None else classify_confirmation(text)) == ConfirmationKind.OTHER:
        return None
    normalized = normalize_confirmation(text)
    calendar = bool(re.search(r'\b(?:lich|calendar)\b', normalized))
    memory = bool(re.search(r'\b(?:ghi nho|so thich|thoi quen|memory)\b', normalized))
    if calendar == memory:
        return None
    return 'calendar' if calendar else 'memory'


def grounded_pending_control(text: str, evidence: str) -> ConfirmationKind:
    """Validate a native action quote, with whole-utterance safety vetoes.

    This grants no authority: the caller must still bind the current proposal,
    revision and authenticated session. Reuse the explicit control recognizer
    on the grounded action, rather than requiring greetings/context to be commands.
    """
    from app.personal_assistant.semantic_roles import grounded_native_value, _CALENDAR_NEGATION
    from app.personal_assistant.understanding import UnderstandingError
    try:
        quote = grounded_native_value(evidence, text)
    except UnderstandingError:
        return ConfirmationKind.OTHER
    if (has_explicit_question_or_conditional_form(text)
            or evidence_is_quoted(text, quote)):
        return ConfirmationKind.OTHER
    # Reuse the existing contrast and negation safety rules on the full reply;
    # a model may not authorize by quoting only the affirmative part.
    if re.search(r'\b(?:nhung|thay vao do|doi sang|chuyen sang|ma hay)\b', normalize_confirmation(text)):
        return ConfirmationKind.OTHER
    whole = classify_confirmation(text)
    action = classify_confirmation(quote)
    if action == ConfirmationKind.OTHER:
        # A grounded full reply may include a discourse clause before the
        # actual control. Reuse the same recognizer on comma-delimited clauses;
        # competing decisions remain ambiguous, never majority-voted.
        controls = [(part.strip(), classify_confirmation(part.strip()))
                    for part in quote.split(',')]
        controls = [(part, kind) for part, kind in controls if kind != ConfirmationKind.OTHER]
        if len(controls) != 1:
            return ConfirmationKind.OTHER
        quote, action = controls[0]
    start = text.casefold().find(quote.casefold())
    if start < 0 or text.casefold().count(quote.casefold()) != 1:
        return ConfirmationKind.OTHER
    for negative in re.finditer(_CALENDAR_NEGATION, text, re.I):
        if not (start <= negative.start() and negative.end() <= start + len(quote)):
            return ConfirmationKind.OTHER
    if whole != ConfirmationKind.OTHER and whole != action:
        return ConfirmationKind.OTHER
    return action
