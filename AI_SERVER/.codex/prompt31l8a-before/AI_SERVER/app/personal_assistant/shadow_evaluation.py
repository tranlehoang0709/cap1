"""Non-enforcing shadow calculations requiring explicit empirical inputs."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping

from app.personal_assistant.semantic_algorithms import (
    choose_risk_sensitive_action,
    normalized_entropy,
    shannon_entropy,
)
from app.personal_assistant.research_telemetry import record_research_event


@dataclass(frozen=True)
class ShadowEvaluationInput:
    request_id: str
    actual_decision: str
    probabilities: Mapping[str, float] | None
    probability_source: str | None
    calibration_status: str | None
    allowed_actions: tuple[str, ...]
    loss_matrix: Mapping[str, Mapping[str, float]] | None
    hard_constraints_pass: bool


@dataclass(frozen=True)
class ShadowEvaluationResult:
    status: str
    missing_inputs: tuple[str, ...] = ()
    entropy: float | None = None
    normalized_entropy: float | None = None
    expected_losses: Mapping[str, float] | None = None
    shadow_decision: str | None = None
    actual_decision: str | None = None


def evaluate_shadow(data: ShadowEvaluationInput) -> ShadowEvaluationResult:
    """Evaluate only supplied distributions/losses; never changes actual action."""
    missing = tuple(name for name, value in (
        ("probabilities", data.probabilities),
        ("probability_source", data.probability_source),
        ("calibration_status", data.calibration_status),
        ("loss_matrix", data.loss_matrix),
    ) if value is None or value == "")
    if missing:
        result = ShadowEvaluationResult("SKIPPED", missing,
                                        actual_decision=data.actual_decision)
        record_research_event("shadow_evaluation", request_id=data.request_id,
                              fields={"status": result.status, "missing": missing,
                                      "actual_decision": data.actual_decision})
        return result
    assert data.probabilities is not None and data.loss_matrix is not None
    if data.calibration_status.lower() not in {"calibrated", "empirically_calibrated"}:
        result = ShadowEvaluationResult("SKIPPED", ("calibration_not_verified",),
                                        actual_decision=data.actual_decision)
        record_research_event("shadow_evaluation", request_id=data.request_id,
                              fields={"status": result.status, "missing": result.missing_inputs,
                                      "probability_source": data.probability_source,
                                      "actual_decision": data.actual_decision})
        return result
    if set(data.allowed_actions) != set(data.loss_matrix):
        result = ShadowEvaluationResult("SKIPPED", ("allowed_actions_loss_matrix_mismatch",),
                                        actual_decision=data.actual_decision)
        record_research_event("shadow_evaluation", request_id=data.request_id,
                              fields={"status": result.status, "missing": result.missing_inputs,
                                      "actual_decision": data.actual_decision})
        return result
    try:
        values = tuple(data.probabilities.values())
        entropy = shannon_entropy(values)
        norm_entropy = normalized_entropy(values)
        evaluation = choose_risk_sensitive_action(
            data.probabilities, data.loss_matrix,
            hard_constraints_pass=data.hard_constraints_pass)
        losses = {action: sum(data.probabilities[outcome] * matrix[outcome]
                              for outcome in data.probabilities)
                  for action, matrix in data.loss_matrix.items()}
        result = ShadowEvaluationResult("EVALUATED", entropy=entropy,
            normalized_entropy=norm_entropy, expected_losses=losses,
            shadow_decision=evaluation.action, actual_decision=data.actual_decision)
        record_research_event("shadow_evaluation", request_id=data.request_id,
            fields={"status": result.status, "probability_source": data.probability_source,
                    "calibration_status": data.calibration_status,
                    "entropy": entropy, "normalized_entropy": norm_entropy,
                    "expected_losses": losses, "shadow_decision": evaluation.action,
                    "actual_decision": data.actual_decision})
        return result
    except (ValueError, KeyError, TypeError):
        result = ShadowEvaluationResult("SKIPPED", ("invalid_empirical_inputs",),
                                        actual_decision=data.actual_decision)
        record_research_event("shadow_evaluation", request_id=data.request_id,
                              fields={"status": result.status, "missing": result.missing_inputs,
                                      "actual_decision": data.actual_decision})
        return result
