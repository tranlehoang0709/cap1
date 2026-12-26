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
        # A model label never turns a negative or unreadable utterance into consent.
        if re.search(rf'{_NOT_CONSENT}|\b(?:khong|chua)\b|\bthoi (?:huy|bo)\b', _control_text(utterance)):
            return None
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


def _control_text(text):
    """Fold like normalize_confirmation, but keep look-alike control words apart.

    "đúng" (yes), "đừng" (don't) and "dừng" (stop) all fold to "dung", so the
    accented word decides: only "đúng" stays "dung". Unaccented "dung" proves
    neither and can never authorize a write.
    """
    def mark(match):
        word = match[0]
        folded = ''.join(char for char in unicodedata.normalize('NFD', word)
                         if unicodedata.category(char) != 'Mn').replace('đ', 'd')
        if folded == 'dung':
            if word == folded:
                return 'unaccented'
            return {'đúng': 'dung', 'đừng': 'dont', 'dừng': 'halt'}.get(word, 'lookalike')
        # "bố" (father) and "bộ" (set) are not "bỏ" (drop).
        if folded == 'bo' and word not in (folded, 'bỏ'):
            return 'otherbo'
        # "thời" (time) is not "thôi" (stop); STT also writes "thôi" as the non-word "thơi".
        if folded == 'thoi' and word not in (folded, 'thôi', 'thơi'):
            return 'otherthoi'
        affirmative = {'dong': 'đồng', 'duoc': 'được'}.get(folded)
        return 'lookalike' if affirmative and word not in (folded, affirmative) else word

    return normalize_confirmation(re.sub(r'[^\W\d_]+', mark, normalize_utterance(str(text)).casefold()))


# Any of these makes an utterance unusable as consent.
_NOT_CONSENT = r'\b(?:dont|halt|unaccented|lookalike)\b'
_REFUSED_ACTION = r'(?:xoa|cap nhat|sua|luu|tao|ghi nho)'


_CONFIRM = re.compile(
    r'(?:(?:da|vang|u|uh|um|toi|minh|cu) ){0,2}'
    r'(?:dung(?: roi)?|xac nhan|ok(?:ay)?|dong y|duoc(?: roi)?)'
    r'(?: (?:hay )?(?:tao(?: ke hoach)?|luu(?: du(?: bi)? trung(?: lich)?)?|xoa|cap nhat|huy)(?: lich)?(?: cho (?:toi|tao|minh))?'
    r'(?: (?:ghi nho|so thich|thoi quen))?(?: di|day)?'
    r'| (?:lich|ghi nho|so thich|thoi quen))?'
    r'(?: (?:a|nhe|nha|di|day|do|thoi|roi|luon|o|ok|oke)){0,2}'
)
_CANCEL_PREFIX = re.compile(r'^(?:huy|thoi)\b')
_REJECT = {'khong'}
# "Thôi không cần đâu", "khỏi lưu", "để sau đi": a plain no to whatever is waiting.
_DECLINE = re.compile(
    r'(?:(?:da|thoi|toi|u|uh) ){0,2}(?:khong can(?: (?:nhac|luu))?(?: (?:dau|nua))?|thoi khoi(?: (?:nhac|luu))?|'
    r'khoi(?: (?:nhac|luu|can))?|de sau)(?: (?:nhe|nha|a|di|ban))*')


def is_spoken_decline(text):
    return _DECLINE.fullmatch(normalize_confirmation(text)) is not None

_PENDING_TARGET = (
    r'(?:ban nhap(?: nay)?|ban du thao(?: nay)?|yeu cau (?:dang cho|nay)|'
    r'(?:lich|cong viec|ke hoach) (?:nhap|dang cho)|'
    r'(?:ban nhap|ban du thao|yeu cau) (?:tao |sua |cap nhat |xoa |luu )?'
    r'(?:lich|cong viec|ke hoach|ghi nho)(?: (?:nay|dang cho))?)'
)


# "Mình đổi ý rồi" on its own takes the proposal back; before another control it is only the reason.
_CHANGED_MIND = re.compile(
    r'(?:(?:khong dau|khoan da|thoi|ban|minh|toi|da|u|uh) )*doi y(?: roi)?(?: (?:nhe|nha|a|di|ban))*')


def pending_stop_control(text):
    """Return a terminal control only for a concise pending-scoped utterance."""
    if has_explicit_question_or_conditional_form(text):
        return ConfirmationKind.OTHER
    normalized = _control_text(text)
    if re.fullmatch(rf'(?:(?:hay|vui long) )?(?:(?:toi|minh) )?(?:khong (?=thoi ))?(?:thoi )?(?:huy|bo|thoi)(?: (?:bo di|di|{_PENDING_TARGET}))?(?: (?:nhe|nha|a))?', normalized):
        return ConfirmationKind.CANCEL
    if re.fullmatch(
        rf'(?:khong dong y|tu choi|(?:thoi )?khong can (?:luu|tao|ghi nho)(?: nua)?'
        rf'|(?:khong|dont|unaccented) (?:luu|tao|ghi nho))(?: (?:{_PENDING_TARGET}))?(?: nua)?(?: (?:nhe|nha|a))?',
        normalized,
    ):
        return ConfirmationKind.REJECT
    # "Không đâu bạn đừng lưu", "mình đổi ý rồi": the same no behind a lead-in.
    lead = r'(?:(?:khong dau|khoan da|thoi|ban|minh|toi|da|u|uh) )*'
    end = r'(?: (?:nhe|nha|a|di|ban))*'
    if re.fullmatch(rf'{lead}dont (?:luu|tao|dat|ghi nho|nhac)(?: (?:nua|dau|lai|ban))*{end}', normalized):
        return ConfirmationKind.REJECT
    # 'Không lưu đâu, hủy đi': the refusal and the cancel in one breath.
    if re.fullmatch(rf'{lead}(?:khong|dont) {_REFUSED_ACTION}(?: (?:dau|nua))*(?: (?:thoi )?(?:huy|bo)(?: di)?)?{end}', normalized):
        return ConfirmationKind.REJECT
    if _CHANGED_MIND.fullmatch(normalized):
        return ConfirmationKind.CANCEL
    tail = (rf'(?: (?:(?:lich|su kien|cong viec|ke hoach|ghi nho|nhac(?: nho)?)(?: (?:nay|do|ay))?'
            rf'|{_PENDING_TARGET}))?(?: (?:nua|di|nhe|nha|a))*')
    # "Don't <act>", and a delete refusal that still names its calendar target.
    if re.fullmatch(rf'(?:thoi )?(?:khong|dont) {_REFUSED_ACTION}{tail}', normalized) or (
            re.fullmatch(r'(?:(?:toi|minh|thoi) )?(?:khong|dont|chua)(?: (?:muon|can|nen|duoc|hay))*'
                         r' (?:xoa|huy|bo) (?:lich|su kien) .+', normalized)
            and not re.search(r'\b(?:ma|nhung|thay vao|doi|chuyen|sang)\b', normalized)):
        return ConfirmationKind.REJECT
    # A bare "don't"/"stop", or consent retracted in the same breath.
    if re.fullmatch(r'(?:thoi )?(?:dont|halt(?: lai)?)(?: (?:nua|di|nhe|nha|a))*', normalized) or re.fullmatch(
            rf'(?:(?:da|vang) )?(?:dung|dong y|xac nhan|ok|duoc)(?: roi)?(?: (?:nhung|ma|a))*'
            rf' (?:thoi (?:huy|bo)|halt(?: lai)?|(?:dont|khong) {_REFUSED_ACTION}){tail}', normalized):
        return ConfirmationKind.CANCEL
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
    if allow_bare_no and _DECLINE.fullmatch(normalized):
        return ConfirmationKind.REJECT
    if _CANCEL_PREFIX.match(normalized) or re.search(rf'{_NOT_CONSENT}|\botherbo\b(?: di)?$', _control_text(text)):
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


# Unambiguous free-form consent: enough to back a model's label, never to act alone.
_STATED_CONSENT = r'(?:(?:da|vang|u|uh|um) )?cu lam (?:nhu )?(?:vay|the)(?: (?:di|nhe|nha|a))*'


def user_supports_native_decision(kind: str, text: str, pending_operation: str | None = None) -> bool:
    """Whether the user's own words back a model's confirm/reject/cancel label.

    Shared by native and non-native model paths. The label is never evidence.
    Consent needs the shared classifier's CONFIRM or an explicit consent phrase. Withdrawal needs its REJECT/CANCEL, or a stated refusal or cancel
    verb that is not itself negated ("đừng hủy" withdraws nothing).
    """
    if kind not in ('confirm', 'confirm_conflict', 'reject', 'cancel'):
        return True
    decision = classify_confirmation(text, pending_operation=pending_operation)
    if kind in ('confirm', 'confirm_conflict'):
        return decision == ConfirmationKind.CONFIRM or (
            decision == ConfirmationKind.OTHER and not has_explicit_question_or_conditional_form(text)
            and re.fullmatch(_STATED_CONSENT, _control_text(text)) is not None)
    if decision in (ConfirmationKind.REJECT, ConfirmationKind.CANCEL):
        return True
    if has_explicit_question_or_conditional_form(text):
        return False
    spoken = _control_text(text)
    refusal = rf'\b(?:khong dong y|tu choi|huy|bo)\b|\bkhong (?:muon|can) {_REFUSED_ACTION}\b'
    return bool(re.search(refusal, spoken)) and not re.search(
        r'\b(?:dont|halt|unaccented|khong|chua)(?: \w+){0,2} (?:huy|bo|tu choi)\b', spoken)


# Words with which a user can open a different request.
_NEW_REQUEST = (r'(?:tao|them|dat|sua|doi|cap nhat|xoa|huy|bo|xem|doc|liet ke|tim|kiem tra|nhac|lap|len|'
                r'ghi nho|luu|chuyen|danh dau|bao cao|tong ket|lich|su kien|cong viec|ke hoach|so thich|'
                r'thoi quen|deadline|(?:toi|minh) (?:thich|ghet|ten|song|hoc|lam|thuong|muon|can))')


def user_states_new_request(text: str) -> bool:
    """Whether the user's own words can back a model's "new request" label."""
    if re.search(rf'\b(?:dont|halt|unaccented|khong|chua)(?: \w+){{0,2}} {_NEW_REQUEST}\b', _control_text(text)):
        return False
    return re.search(rf'\b{_NEW_REQUEST}\b', normalize_confirmation(text)) is not None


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
        controls = [(part, kind) for part, kind in controls
                    if kind != ConfirmationKind.OTHER and not _CHANGED_MIND.fullmatch(_control_text(part))]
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
