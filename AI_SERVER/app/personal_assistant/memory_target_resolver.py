"""Ownership-scoped, non-mutating resolver for PA-04 memory targets."""
from __future__ import annotations

import re
import time
import unicodedata
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Awaitable, Callable, Literal, Mapping, Sequence

from .semantic_algorithms import (SimilarityWeights,
                                   hybrid_entity_similarity,
                                   normalized_levenshtein_similarity)


class MemoryTargetStatus(str, Enum):
    EXACT_MATCH = "EXACT_MATCH"
    CANDIDATES = "CANDIDATES"
    AMBIGUOUS = "AMBIGUOUS"
    NOT_FOUND = "NOT_FOUND"
    INVALID = "INVALID"
    MISSING_INFO = "MISSING_INFO"
    FORBIDDEN = "FORBIDDEN"
    CONSENT_REQUIRED = "CONSENT_REQUIRED"
    UNAVAILABLE = "UNAVAILABLE"


@dataclass(frozen=True)
class ResolvedMemoryIdentity:
    memory_id: str
    owner_user_id: str = field(repr=False)
    category: str
    content: str = field(repr=False)
    memory_key: str | None = None
    topic_group: str | None = None
    revision: int | None = None
    version: str | None = None
    consent_to_use: bool = True
    consent_to_store: bool = True


@dataclass(frozen=True)
class MemoryCandidate:
    record: Any
    levenshtein_score: float
    hybrid_score: float
    match_type: str = "fuzzy"
    identity: ResolvedMemoryIdentity | None = None


@dataclass(frozen=True)
class MemoryTargetResult:
    status: MemoryTargetStatus
    record: Any | None = None
    identity: ResolvedMemoryIdentity | None = None
    candidates: tuple[MemoryCandidate, ...] = ()
    reason: str | None = None


_CATEGORY_PREFIXES = {
    "addressing",
    "communication_style",
    "preference",
    "habit",
    "personal_information",
}
_RANK_WEIGHTS = SimilarityWeights(lexical=0.5, edit=0.5, context=0.0, temporal=0.0)
# This is only a lexical suggestion floor; it never authorizes a mutation.
_SUGGESTION_SIMILARITY_FLOOR = 0.5


def _normalize(value: str) -> str:
    value = unicodedata.normalize("NFC", value).casefold()
    return re.sub(r"\s+", " ", value).strip()


def _field(record: Any, *names: str) -> Any:
    if isinstance(record, Mapping):
        for name in names:
            if name in record:
                return record[name]
    else:
        for name in names:
            if hasattr(record, name):
                return getattr(record, name)
    return None


def _record_category(record: Any) -> str | None:
    category = _field(record, "category")
    if isinstance(category, str) and category.casefold() in _CATEGORY_PREFIXES:
        return category.casefold()
    for value in (_field(record, "memory_type", "memory_key", "key"),):
        if isinstance(value, str):
            lowered = value.casefold()
            if lowered in ("profile.name", "profile.residence"):
                return "personal_information"
            prefix = lowered.split(".", 1)[0]
            if prefix in _CATEGORY_PREFIXES:
                return prefix
    return None


def _active(record: Any) -> bool:
    if _field(record, "active") is False:
        return False
    return not any(_field(record, name) for name in ("deleted_at", "consent_revoked_at"))


def _content(record: Any) -> str:
    value = _field(record, "content", "memory_value", "value")
    return value if isinstance(value, str) else ""


def resolve_memory_target(category: str, target: str,
                          records: Sequence[Any]) -> MemoryTargetResult:
    """Resolve a target among already ownership-verified active records.

    Fuzzy results are suggestions only: ``record`` remains ``None`` so callers
    cannot accidentally use similarity as mutation authorization.
    """
    if not isinstance(category, str) or category.casefold() not in _CATEGORY_PREFIXES:
        return MemoryTargetResult(MemoryTargetStatus.INVALID, reason="INVALID_CATEGORY")
    if not isinstance(target, str) or not _normalize(target):
        return MemoryTargetResult(MemoryTargetStatus.INVALID, reason="EMPTY_TARGET")
    wanted = _normalize(target)
    scoped = [r for r in records if _active(r) and _record_category(r) == category.casefold()
              and _normalize(_content(r))]
    exact = [r for r in scoped if _normalize(_content(r)) == wanted]
    if len(exact) == 1:
        return MemoryTargetResult(MemoryTargetStatus.EXACT_MATCH, record=exact[0])
    if len(exact) > 1:
        return MemoryTargetResult(
            MemoryTargetStatus.AMBIGUOUS,
            candidates=tuple(MemoryCandidate(r, 1.0, 1.0, "exact") for r in exact),
            reason="MULTIPLE_EXACT_MATCHES")

    ranked: list[MemoryCandidate] = []
    for record in scoped:
        content = _content(record)
        edit = normalized_levenshtein_similarity(wanted, content)
        hybrid = hybrid_entity_similarity({"lexical": edit, "edit": edit}, _RANK_WEIGHTS)
        if hybrid is not None and (hybrid >= _SUGGESTION_SIMILARITY_FLOOR
                                   or wanted in _normalize(content)
                                   or _normalize(content) in wanted):
            ranked.append(MemoryCandidate(record, edit, hybrid))
    ranked.sort(key=lambda c: (-c.hybrid_score, -c.levenshtein_score,
                               _normalize(_content(c.record))))
    if not ranked:
        return MemoryTargetResult(MemoryTargetStatus.NOT_FOUND, reason="NO_ACTIVE_MATCH")
    status = MemoryTargetStatus.CANDIDATES if len(ranked) == 1 else MemoryTargetStatus.AMBIGUOUS
    return MemoryTargetResult(status, candidates=tuple(ranked), reason="FUZZY_SUGGESTION")


def _record_id(record: Any) -> str | None:
    raw = _field(record, "id", "memory_id")
    if raw is None:
        return None
    text = str(raw).strip()
    return text or None


def _record_owner(record: Any) -> str | None:
    raw = _field(record, "owner_user_id", "user_id")
    if raw is None:
        return None
    text = str(raw).strip()
    return text or None


def _has_field(record: Any, name: str) -> bool:
    return (name in record) if isinstance(record, Mapping) else hasattr(record, name)


def _record_permitted(record: Any, *, owner_user_id: str,
                      purpose: Literal["management", "personalization", "delete"]) -> bool:
    if _field(record, "deleted_at"):
        return False
    if purpose != "delete" and not _active(record):
        return False
    rec_id = _record_id(record)
    if not rec_id:
        return False
    rec_owner = _record_owner(record)
    if rec_owner is not None and rec_owner != owner_user_id:
        return False
    if purpose != "delete":
        if _has_field(record, "consent_to_store") and _field(record, "consent_to_store") is not True:
            return False
    if purpose == "personalization":
        if _has_field(record, "consent_to_use") and _field(record, "consent_to_use") is not True:
            return False
        if _has_field(record, "sensitivity_reviewed") and _field(record, "sensitivity_reviewed") is not True:
            return False
    return True


def _build_identity(record: Any, *, owner_user_id: str) -> ResolvedMemoryIdentity | None:
    rec_id = _record_id(record)
    cat = _record_category(record)
    content = _content(record)
    if not rec_id or not cat or not _normalize(content):
        return None
    rev_raw = _field(record, "revision")
    revision = int(rev_raw) if isinstance(rev_raw, int) and not isinstance(rev_raw, bool) and rev_raw >= 1 else None
    ver_raw = _field(record, "version", "updated_at")
    version = str(ver_raw) if ver_raw is not None else None
    key_raw = _field(record, "memory_key", "key")
    topic_raw = _field(record, "topic_group")
    return ResolvedMemoryIdentity(
        memory_id=rec_id,
        owner_user_id=_record_owner(record) or owner_user_id,
        category=cat,
        content=content,
        memory_key=str(key_raw) if isinstance(key_raw, str) and key_raw else None,
        topic_group=str(topic_raw) if isinstance(topic_raw, str) and topic_raw else None,
        revision=revision,
        version=version,
        consent_to_use=_field(record, "consent_to_use") is not False,
        consent_to_store=_field(record, "consent_to_store") is not False,
    )


@dataclass(frozen=True)
class _SessionMemorySelection:
    owner_user_id: str
    device_id: str
    session_id: str
    candidates: tuple[ResolvedMemoryIdentity, ...]
    created_at: float
    last_resolved: ResolvedMemoryIdentity | None = None


class MemorySelectionStore:
    """Session-isolated in-memory store for PA-04 disambiguation and prior reference."""

    def __init__(self, *, ttl_seconds: float = 300.0, clock: Callable[[], float] = time.monotonic):
        self._ttl = ttl_seconds
        self._clock = clock
        self._entries: dict[tuple[str, str, str], _SessionMemorySelection] = {}

    def _key(self, owner_user_id: str, device_id: str, session_id: str) -> tuple[str, str, str]:
        return (owner_user_id, device_id, session_id)

    def _cleanup(self) -> None:
        now = self._clock()
        for key, entry in list(self._entries.items()):
            if now - entry.created_at > self._ttl:
                self._entries.pop(key, None)

    def remember_candidates(self, owner_user_id: str, device_id: str, session_id: str,
                            candidates: Sequence[ResolvedMemoryIdentity]) -> None:
        self._cleanup()
        self._entries[self._key(owner_user_id, device_id, session_id)] = _SessionMemorySelection(
            owner_user_id=owner_user_id, device_id=device_id, session_id=session_id,
            candidates=tuple(candidates), created_at=self._clock(),
        )

    def remember_resolved(self, owner_user_id: str, device_id: str, session_id: str,
                          identity: ResolvedMemoryIdentity) -> None:
        self._cleanup()
        self._entries[self._key(owner_user_id, device_id, session_id)] = _SessionMemorySelection(
            owner_user_id=owner_user_id, device_id=device_id, session_id=session_id,
            candidates=(), created_at=self._clock(), last_resolved=identity,
        )

    def get(self, owner_user_id: str, device_id: str, session_id: str) -> _SessionMemorySelection | None:
        self._cleanup()
        return self._entries.get(self._key(owner_user_id, device_id, session_id))

    def clear(self, owner_user_id: str, device_id: str, session_id: str) -> None:
        self._entries.pop(self._key(owner_user_id, device_id, session_id), None)

    def invalidate_memory(self, owner_user_id: str, device_id: str, session_id: str, memory_id: str) -> None:
        key = self._key(owner_user_id, device_id, session_id)
        entry = self._entries.get(key)
        if entry is None:
            return
        remaining = tuple(c for c in entry.candidates if c.memory_id != memory_id)
        last = None if (entry.last_resolved and entry.last_resolved.memory_id == memory_id) else entry.last_resolved
        if not remaining and last is None:
            self._entries.pop(key, None)
        else:
            self._entries[key] = _SessionMemorySelection(
                owner_user_id=entry.owner_user_id, device_id=entry.device_id,
                session_id=entry.session_id, candidates=remaining,
                created_at=entry.created_at, last_resolved=last,
            )


async def resolve_memory_identity(
    *,
    owner_user_id: str,
    device_id: str,
    session_id: str,
    fetch_records: Callable[[], Awaitable[Sequence[Any]]],
    operation: Any | None = None,
    target: str | None = None,
    category: str | None = None,
    consent_granted: bool | None = True,
    purpose: Literal["management", "personalization", "delete"] = "management",
    selection_store: MemorySelectionStore | None = None,
    use_prior_context: bool = False,
) -> MemoryTargetResult:
    """Resolve a PA-04 memory identity from structured semantic data (read-only).

    Shared contract for Prompt 14 (UPDATE), Prompt 15 (DELETE), and Prompt 16 (Personalization).
    Never mutates records, never invents memory IDs, and fails closed on consent/ownership errors.
    """
    if not owner_user_id or not session_id:
        return MemoryTargetResult(MemoryTargetStatus.FORBIDDEN, reason="MISSING_SESSION_AUTH")
    if purpose != "delete" and consent_granted is not True:
        return MemoryTargetResult(MemoryTargetStatus.CONSENT_REQUIRED, reason="CONSENT_NOT_GRANTED")

    resolved_target = target
    resolved_category = category
    if operation is not None:
        entities = getattr(operation, "entities", None)
        if entities is not None:
            if not resolved_target:
                resolved_target = getattr(entities, "target_query", None) or getattr(entities, "content", None)
            if not resolved_category:
                resolved_category = getattr(entities, "category", None)

    prior_identity: ResolvedMemoryIdentity | None = None
    if not resolved_target and use_prior_context and selection_store is not None:
        entry = selection_store.get(owner_user_id, device_id, session_id)
        if entry is not None and entry.last_resolved is not None:
            prior_identity = entry.last_resolved

    if resolved_category is not None:
        if not isinstance(resolved_category, str) or resolved_category.casefold() not in _CATEGORY_PREFIXES:
            return MemoryTargetResult(MemoryTargetStatus.INVALID, reason="INVALID_CATEGORY")
        resolved_category = resolved_category.casefold()

    if prior_identity is None and (not isinstance(resolved_target, str) or not _normalize(resolved_target)):
        return MemoryTargetResult(MemoryTargetStatus.MISSING_INFO, reason="MISSING_MEMORY_TARGET")

    try:
        raw_records = await fetch_records()
    except PermissionError:
        return MemoryTargetResult(MemoryTargetStatus.FORBIDDEN, reason="BACKEND_FORBIDDEN")
    except Exception as exc:
        status_code = getattr(exc, "status_code", None)
        code = str(getattr(exc, "code", "") or "").lower()
        if "consent" in code:
            return MemoryTargetResult(MemoryTargetStatus.CONSENT_REQUIRED, reason="BACKEND_CONSENT_REQUIRED")
        if status_code in (401, 403):
            return MemoryTargetResult(MemoryTargetStatus.FORBIDDEN, reason="BACKEND_FORBIDDEN")
        return MemoryTargetResult(MemoryTargetStatus.UNAVAILABLE, reason="BACKEND_UNAVAILABLE")

    permitted: list[tuple[Any, ResolvedMemoryIdentity]] = []
    for rec in raw_records:
        if not _record_permitted(rec, owner_user_id=owner_user_id, purpose=purpose):
            continue
        ident = _build_identity(rec, owner_user_id=owner_user_id)
        if ident is None:
            continue
        if resolved_category is not None and ident.category != resolved_category:
            continue
        permitted.append((rec, ident))

    if prior_identity is not None:
        matched_prior = [(r, i) for r, i in permitted if i.memory_id == prior_identity.memory_id]
        if len(matched_prior) == 1:
            rec, ident = matched_prior[0]
            if selection_store is not None:
                selection_store.remember_resolved(owner_user_id, device_id, session_id, ident)
            return MemoryTargetResult(MemoryTargetStatus.EXACT_MATCH, record=rec, identity=ident)
        return MemoryTargetResult(MemoryTargetStatus.NOT_FOUND, reason="PRIOR_RECORD_UNAVAILABLE")

    wanted = _normalize(resolved_target or "")
    exact = [(r, i) for r, i in permitted if _normalize(i.content) == wanted]
    if len(exact) == 1:
        rec, ident = exact[0]
        if selection_store is not None:
            selection_store.remember_resolved(owner_user_id, device_id, session_id, ident)
        return MemoryTargetResult(MemoryTargetStatus.EXACT_MATCH, record=rec, identity=ident)
    if len(exact) > 1:
        cands = tuple(MemoryCandidate(r, 1.0, 1.0, "exact", identity=i) for r, i in exact)
        if selection_store is not None:
            selection_store.remember_candidates(owner_user_id, device_id, session_id, [c.identity for c in cands if c.identity])
        return MemoryTargetResult(MemoryTargetStatus.AMBIGUOUS, candidates=cands, reason="MULTIPLE_EXACT_MATCHES")

    ranked: list[MemoryCandidate] = []
    for rec, ident in permitted:
        edit = normalized_levenshtein_similarity(wanted, ident.content)
        hybrid = hybrid_entity_similarity({"lexical": edit, "edit": edit}, _RANK_WEIGHTS)
        norm_content = _normalize(ident.content)
        if hybrid is not None and (hybrid >= _SUGGESTION_SIMILARITY_FLOOR
                                   or wanted in norm_content
                                   or norm_content in wanted):
            ranked.append(MemoryCandidate(rec, edit, hybrid, "fuzzy", identity=ident))
    ranked.sort(key=lambda c: (-c.hybrid_score, -c.levenshtein_score, _normalize(_content(c.record))))
    if not ranked:
        return MemoryTargetResult(MemoryTargetStatus.NOT_FOUND, reason="NO_ACTIVE_MATCH")
    if selection_store is not None:
        selection_store.remember_candidates(owner_user_id, device_id, session_id, [c.identity for c in ranked if c.identity])
    status = MemoryTargetStatus.CANDIDATES if len(ranked) == 1 else MemoryTargetStatus.AMBIGUOUS
    return MemoryTargetResult(status, candidates=tuple(ranked), reason="FUZZY_SUGGESTION")


async def select_memory_candidate(
    *,
    owner_user_id: str,
    device_id: str,
    session_id: str,
    index: int,
    selection_store: MemorySelectionStore,
    fetch_records: Callable[[], Awaitable[Sequence[Any]]],
    consent_granted: bool | None = True,
    purpose: Literal["management", "personalization", "delete"] = "management",
) -> MemoryTargetResult:
    """Resolve a 1-based user candidate choice and re-verify ownership/active state from Backend."""
    if not owner_user_id or not session_id:
        return MemoryTargetResult(MemoryTargetStatus.FORBIDDEN, reason="MISSING_SESSION_AUTH")
    if purpose != "delete" and consent_granted is not True:
        return MemoryTargetResult(MemoryTargetStatus.CONSENT_REQUIRED, reason="CONSENT_NOT_GRANTED")
    entry = selection_store.get(owner_user_id, device_id, session_id)
    if entry is None or not entry.candidates:
        return MemoryTargetResult(MemoryTargetStatus.NOT_FOUND, reason="NO_PENDING_SELECTION")
    if index < 1 or index > len(entry.candidates):
        return MemoryTargetResult(MemoryTargetStatus.INVALID, reason="INVALID_SELECTION_INDEX")
    chosen = entry.candidates[index - 1]
    try:
        raw_records = await fetch_records()
    except PermissionError:
        return MemoryTargetResult(MemoryTargetStatus.FORBIDDEN, reason="BACKEND_FORBIDDEN")
    except Exception as exc:
        status_code = getattr(exc, "status_code", None)
        if status_code in (401, 403):
            return MemoryTargetResult(MemoryTargetStatus.FORBIDDEN, reason="BACKEND_FORBIDDEN")
        return MemoryTargetResult(MemoryTargetStatus.UNAVAILABLE, reason="BACKEND_UNAVAILABLE")

    for rec in raw_records:
        if _record_id(rec) != chosen.memory_id:
            continue
        if not _record_permitted(rec, owner_user_id=owner_user_id, purpose=purpose):
            return MemoryTargetResult(MemoryTargetStatus.NOT_FOUND, reason="SELECTED_RECORD_NO_LONGER_VALID")
        ident = _build_identity(rec, owner_user_id=owner_user_id)
        if ident is not None:
            selection_store.remember_resolved(owner_user_id, device_id, session_id, ident)
            return MemoryTargetResult(MemoryTargetStatus.EXACT_MATCH, record=rec, identity=ident)
    return MemoryTargetResult(MemoryTargetStatus.NOT_FOUND, reason="SELECTED_RECORD_NOT_FOUND")


