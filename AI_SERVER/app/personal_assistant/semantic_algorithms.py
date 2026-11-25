"""Deterministic research utilities for candidate ranking and decisions.

These helpers do not authorize mutations. Callers must enforce ownership,
confirmation, and business constraints independently.
"""
from __future__ import annotations

import math
import unicodedata
from dataclasses import dataclass
from typing import Mapping, Sequence


def _normalized(value: str) -> str:
    # Canonical Unicode equivalence while preserving Vietnamese diacritics.
    return unicodedata.normalize("NFC", value).casefold()


def levenshtein_distance(left: str, right: str) -> int:
    """Levenshtein edit distance, O(m*n) time and O(min(m,n)) memory."""
    a, b = _normalized(left), _normalized(right)
    if len(a) < len(b):
        a, b = b, a
    if not b:
        return len(a)
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        current = [i]
        for j, cb in enumerate(b, 1):
            current.append(min(current[-1] + 1, previous[j] + 1,
                               previous[j - 1] + (ca != cb)))
        previous = current
    return previous[-1]


def normalized_levenshtein_similarity(left: str, right: str) -> float:
    """1-D/max(|a|,|b|); two empty strings have similarity 1."""
    a, b = _normalized(left), _normalized(right)
    width = max(len(a), len(b))
    return 1.0 if width == 0 else 1.0 - levenshtein_distance(a, b) / width


@dataclass(frozen=True)
class SimilarityWeights:
    lexical: float
    edit: float
    context: float
    temporal: float

    def __post_init__(self) -> None:
        values = (self.lexical, self.edit, self.context, self.temporal)
        if any(not math.isfinite(v) or v < 0 or v > 1 for v in values):
            raise ValueError("similarity weights must be finite in [0,1]")
        if not math.isclose(sum(values), 1.0, rel_tol=0.0, abs_tol=1e-9):
            raise ValueError("similarity weights must sum to 1")


def hybrid_entity_similarity(features: Mapping[str, float | None],
                             weights: SimilarityWeights) -> float | None:
    """Weighted available signals, renormalized over present features only.

    Missing features are excluded and remaining weights renormalized. Returns
    None when no positively weighted signal is available. Ranking only; never
    sufficient evidence for selecting a mutation target.
    """
    weighted = (("lexical", weights.lexical), ("edit", weights.edit),
                ("context", weights.context), ("temporal", weights.temporal))
    present = []
    for name, weight in weighted:
        value = features.get(name)
        if value is None or weight == 0:
            continue
        if not math.isfinite(value) or not 0 <= value <= 1:
            raise ValueError(f"{name} similarity must be finite in [0,1]")
        present.append((value, weight))
    total = sum(weight for _, weight in present)
    return None if total == 0 else sum(value * weight for value, weight in present) / total


def shannon_entropy(probabilities: Sequence[float]) -> float:
    """H(P)=-sum(p ln p); probabilities must be a normalized distribution."""
    if not probabilities:
        raise ValueError("probability distribution must not be empty")
    if any(not math.isfinite(p) or p < 0 or p > 1 for p in probabilities):
        raise ValueError("probabilities must be finite in [0,1]")
    if not math.isclose(sum(probabilities), 1.0, rel_tol=0.0, abs_tol=1e-9):
        raise ValueError("probabilities must sum to 1")
    return -sum(p * math.log(p) for p in probabilities if p > 0)


def normalized_entropy(probabilities: Sequence[float]) -> float:
    """H(P)/ln(n); defined as 0 for a single-candidate distribution."""
    entropy = shannon_entropy(probabilities)
    return 0.0 if len(probabilities) == 1 else entropy / math.log(len(probabilities))


def top_two_margin(probabilities: Sequence[float]) -> float:
    shannon_entropy(probabilities)  # validates distribution
    ordered = sorted(probabilities, reverse=True)
    return ordered[0] - (ordered[1] if len(ordered) > 1 else 0.0)


@dataclass(frozen=True)
class Decision:
    action: str
    expected_loss: float


def choose_risk_sensitive_action(probabilities: Mapping[str, float],
                                 loss_matrix: Mapping[str, Mapping[str, float]],
                                 *, hard_constraints_pass: bool) -> Decision:
    """Choose argmin_a sum_y p(y)L(a,y), after mandatory hard constraints.

    Probabilities and losses must be supplied by a calibrated, documented
    source. This utility has no default thresholds or production policy.
    """
    if not hard_constraints_pass:
        return Decision("REJECT", 0.0)
    shannon_entropy(tuple(probabilities.values()))
    outcomes = set(probabilities)
    candidates = {"EXECUTE", "CLARIFY", "CONFIRM", "REJECT"}
    if set(loss_matrix) != candidates:
        raise ValueError("loss matrix must define all supported actions")
    risks = {}
    for action, losses in loss_matrix.items():
        if set(losses) != outcomes:
            raise ValueError("each action must define loss for every outcome")
        if any(not math.isfinite(v) for v in losses.values()):
            raise ValueError("loss values must be finite")
        risks[action] = sum(probabilities[y] * losses[y] for y in outcomes)
    action = min(sorted(risks), key=risks.get)
    return Decision(action, risks[action])
