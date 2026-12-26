"""Ownership-scoped, non-mutating resolver for PA-04 memory targets."""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from enum import Enum
from typing import Any, Mapping, Sequence

from .semantic_algorithms import (SimilarityWeights,
                                   hybrid_entity_similarity,
                                   normalized_levenshtein_similarity)


class MemoryTargetStatus(str, Enum):
    EXACT_MATCH = "EXACT_MATCH"
    CANDIDATES = "CANDIDATES"
    AMBIGUOUS = "AMBIGUOUS"
    NOT_FOUND = "NOT_FOUND"
    INVALID = "INVALID"


@dataclass(frozen=True)
class MemoryCandidate:
    record: Any
    levenshtein_score: float
    hybrid_score: float
    match_type: str = "fuzzy"


@dataclass(frozen=True)
class MemoryTargetResult:
    status: MemoryTargetStatus
    record: Any | None = None
    candidates: tuple[MemoryCandidate, ...] = ()
    reason: str | None = None


_CATEGORY_PREFIXES = {"preference", "habit"}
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
            prefix = value.split(".", 1)[0].casefold()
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

