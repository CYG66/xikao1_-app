"""Failure classification and routing for independent acceptance.

Only class D (candidate geometry contradicted by trusted measurement evidence)
may ask the generator to modify geometry.  Protocol, extraction and measurement
errors are corrected on the same trusted candidate and the same revision/hash.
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
    elif unsupported and not failed:
        failure_type = "F"
        detail = "one or more obligations require an unsupported property or binding"
    elif "PROTECTED_OBJECT" in joined or "PROTECTED" in joined:
        # A protected object was changed.  This is trusted evidence about the
        # candidate itself, not an acceptance-protocol defect.
        failure_type = "D"
        detail = "a protected object was modified by the candidate"
    elif any(token in joined for token in _PROTOCOL_CODES) or status == "plan_rejected":
        failure_type = "A"
        detail = "the acceptance protocol or binding was rejected"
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
        evidenced = [
            item for item in failed
            if item.get("evidence_ids")
            or item.get("actual_value") is not None
            or item.get("deviation") is not None
        ]
        failure_type = "D" if evidenced else "C"
        detail = (
            "trusted measurements contradict the candidate geometry"
            if failure_type == "D"
            else "failed obligations lack trusted measurement evidence"
        )
    else:
        failure_type = "A"
        detail = "unclassified acceptance failure is treated as a protocol error"
    route = dict(FAILURE_MATRIX[failure_type])
    return {
        "schema": "cad.a5-failure-routing.v1",
        "failure_type": failure_type,
        **route,
        "routing": route["route"],
        "detail": detail,
        "status": status,
        "diagnostic_codes": list(dict.fromkeys(codes)),
    }


__all__ = ["FAILURE_MATRIX", "classify_acceptance_failure"]
