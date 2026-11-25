import math

import pytest

from app.personal_assistant.semantic_algorithms import (
    SimilarityWeights,
    hybrid_entity_similarity,
    levenshtein_distance,
    normalized_entropy,
    normalized_levenshtein_similarity,
    shannon_entropy,
    top_two_margin,
    choose_risk_sensitive_action,
)


def test_levenshtein_and_unicode_equivalence():
    assert levenshtein_distance("kitten", "sitting") == 3
    assert normalized_levenshtein_similarity("café", "cafe\u0301") == 1.0
    assert normalized_levenshtein_similarity("", "") == 1.0


def test_hybrid_similarity_renormalizes_missing_signals():
    weights = SimilarityWeights(0.4, 0.3, 0.2, 0.1)
    assert hybrid_entity_similarity({"lexical": 1.0, "edit": 0.5}, weights) == pytest.approx(11 / 14)
    assert hybrid_entity_similarity({"context": None}, weights) is None
    with pytest.raises(ValueError):
        SimilarityWeights(0.5, 0.5, 0.5, 0.0)


def test_entropy_boundaries_and_margin():
    assert shannon_entropy([1.0]) == 0.0
    assert normalized_entropy([1.0]) == 0.0
    assert shannon_entropy([0.5, 0.5]) == pytest.approx(math.log(2))
    assert normalized_entropy([0.5, 0.5]) == pytest.approx(1.0)
    assert top_two_margin([0.8, 0.2]) == pytest.approx(0.6)
    with pytest.raises(ValueError):
        shannon_entropy([0.2, 0.2])


def test_risk_policy_requires_explicit_loss_and_hard_constraints():
    actions = ("EXECUTE", "CLARIFY", "CONFIRM", "REJECT")
    losses = {a: {"yes": (0 if a == "EXECUTE" else 1),
                  "no": (10 if a == "EXECUTE" else 0)} for a in actions}
    result = choose_risk_sensitive_action({"yes": 0.9, "no": 0.1}, losses,
                                          hard_constraints_pass=True)
    assert result.action == "CLARIFY"
    assert choose_risk_sensitive_action({"yes": 0.9, "no": 0.1}, losses,
                                        hard_constraints_pass=False).action == "REJECT"
