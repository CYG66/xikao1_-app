"""Failure classification and routing for independent acceptance.

Only class D (candidate geometry contradicted by trusted, candidate-bound
evidence) may ask the generator to modify geometry.  Protocol, extraction and
measurement errors are corrected on the same trusted candidate and the same
revision/hash.  Free-text keywords and unbound values are never evidence.
"""
from __future__ import annotations

from typing import Any

FAILURE_MATRIX = {
    "A": {
        "name": "acceptance_protocol_error",
        "regenerate_geometry": False,
        "route": "retry_acceptance_same_candidate",
    },
    "B": {
        "name": "obligation_extraction_incomplete",
        "regenerate_geometry": False,
        "route": "retry_acceptance_same_candidate",
    },
    "C": {
        "name": "measurement_call_error",
        "regenerate_geometry": False,
        "route": "retry_acceptance_same_candidate",
    },
    "D": {
        "name": "candidate_geometry_failed_trusted_evidence",
        "regenerate_geometry": True,
        "route": "targeted_geometry_repair",
    },
    "E": {
        "name": "user_intent_ambiguous",
        "regenerate_geometry": False,
        "route": "stop_for_clarification",
    },
    "F": {
        "name": "capability_unsupported",
        "regenerate_geometry": False,
        "route": "stop_unsupported",
    },
    "G": {
        "name": "budget_or_safety_gate",
        "regenerate_geometry": False,
        "route": "stop_budget_or_safety",
    },
}

_PROTOCOL_CODES = (
    "PLAN_", "SOURCE_", "TOLERANCE_", "UNIT_", "EXPECTED_",
    "DUPLICATE_", "OBJECT_", "PROPERTY_", "ROLE_", "CONSTRAINT_",
    "CANDIDATE_", "SCENE_", "EVIDENCE_", "SCHEMA_",
)
_MEASUREMENT_CODES = (
    "MEASURE_", "TOOL_", "EVIDENCE_MISSING", "NO_EVIDENCE",
)
_TRUSTED_KINDS = frozenset({"measurement", "authoritative_object_diff"})


def _codes(result: dict[str, Any]) -> list[str]:
    values: list[str] = []
    for item in result.get("diagnostics") or []:
        if isinstance(item, dict):
            values.append(str(item.get("code") or item.get("error_code") or ""))
            values.append(str(item.get("message") or ""))
        else:
            values.append(str(item))
    for item in result.get("unsupported_obligations") or []:
        if isinstance(item, dict):
            values.append(str(item.get("error_code") or item.get("reason") or ""))
    for item in result.get("unresolved_failures") or []:
        if isinstance(item, dict):
            values.append(str(item.get("error_code") or item.get("code") or ""))
    values.append(str(result.get("reason") or ""))
    return [item for item in values if item]


def _evidence_is_bound(evidence: Any, result: dict[str, Any]) -> bool:
    """Evidence must be typed and bound to this exact candidate state."""
    if not isinstance(evidence, dict):
        return False
    if evidence.get("kind") not in _TRUSTED_KINDS:
        return False
    revision = result.get("candidate_revision")
    geometry_hash = result.get("geometry_hash")
    if revision is None or not geometry_hash:
        return False
    if str(evidence.get("candidate_revision")) != str(revision):
        return False
    if str(evidence.get("geometry_hash")) != str(geometry_hash):
        return False
    if evidence.get("kind") == "measurement":
        return bool(evidence.get("evidence_id")) and evidence.get("actual_value") is not None
    if evidence.get("kind") == "authoritative_object_diff":
        return bool(evidence.get("changed_object_ids"))
    return False


def _trusted_failure(result: dict[str, Any], failed: list[dict[str, Any]]) -> bool:
    for evidence in result.get("failure_evidence") or []:
        if _evidence_is_bound(evidence, result):
            return True
    for item in failed:
        for evidence in item.get("failure_evidence") or []:
            if _evidence_is_bound(evidence, result):
                return True
        # Legacy untyped evidence is deliberately not trusted.
    return False


def classify_acceptance_failure(
    result: dict[str, Any],
    *,
    coverage_status: str | None = None,
    measurement_attempts: int = 0,
    measurements_executed: int = 0,
) -> dict[str, Any]:
    """Return a deterministic A-G classification and routing decision."""
    status = str(result.get("status") or "")
    codes = _codes(result)
    joined = " ".join(codes).upper()
    unsupported = list(result.get("unsupported_obligations") or [])
    failed = list(result.get("failed_obligations") or [])
    coverage = coverage_status
    if coverage is None:
        coverage = str(result.get("coverage_status") or "")

    if status in {"budget_exhausted", "budget_exceeded"} or "BUDGET" in joined or "SAFETY" in joined:
        failure_type = "G"
        detail = "budget or safety gate stopped acceptance"
    elif status in {"needs_clarification", "ambiguous"} or "CLARIF" in joined or "AMBIGU" in joined:
        failure_type = "E"
        detail = "the request needs user clarification"
    elif any(token in joined for token in _PROTOCOL_CODES) or status == "plan_rejected":
        failure_type = "A"
        detail = "the acceptance protocol or binding was rejected"
    elif unsupported and not failed:
        failure_type = "F"
        detail = "one or more obligations require an unsupported property or binding"
    elif any(
        _evidence_is_bound(evidence, result)
        for evidence in (result.get("failure_evidence") or [])
    ):
        failure_type = "D"
        detail = "a trusted candidate-bound object diff contradicts the candidate"
    elif measurement_attempts > measurements_executed or any(
        token in joined for token in _MEASUREMENT_CODES
    ):
        failure_type = "C"
        detail = "a measurement call failed or produced no trusted evidence"
    elif coverage in {"", "not_reviewed", "partial", "incomplete"}:
        failure_type = "B"
        detail = "complete request coverage was not established"
    elif not result.get("full_task_verified") and not failed:
        failure_type = "B"
        detail = "complete request coverage was not established"
    elif failed:
        evidenced = _trusted_failure(result, failed)
        failure_type = "D" if evidenced else "C"
        detail = (
            "trusted candidate-bound measurements or object diff contradict the geometry"
            if failure_type == "D"
            else "failed obligations lack trusted candidate-bound evidence"
        )
    elif _trusted_failure(result, failed):
        failure_type = "D"
        detail = "trusted candidate-bound object diff contradicts the candidate"
    else:
        failure_type = "A"
        detail = "unclassified acceptance failure is treated as a protocol error"
    route = dict(FAILURE_MATRIX[failure_type])
    return {
        "schema": "cad.a5-failure-routing.v2",
        "failure_type": failure_type,
        **route,
        "routing": route["route"],
        "detail": detail,
        "status": status,
        "diagnostic_codes": list(dict.fromkeys(codes)),
    }


__all__ = ["FAILURE_MATRIX", "classify_acceptance_failure"]
