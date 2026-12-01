"""Independent acceptance planning and deterministic obligation checks.

The planner accepts only user/history requirements.  It never reads the
generator's ``ExpectedResult`` as proof.  The verifier requires a bound
measurement evidence record for every obligation and refuses unknown sources,
missing evidence, stale versions and object mismatches.
"""

from __future__ import annotations

import math
import uuid
from typing import Any

from .contracts import (
    AcceptanceObligation,
    AcceptancePlan,
    AcceptanceRequirement,
    MIN_TOLERANCE_MM,
    SceneContext,
)
from .evidence import EvidenceLedger, EvidenceRecord, verify_evidence_binding


class AcceptancePlanner:
    """Build an independent, pending acceptance plan from source requirements."""

    def bind_evidence(
        self,
        *,
        plan: AcceptancePlan,
        scene: SceneContext,
        ledger: EvidenceLedger,
        role: str = "verifier",
    ) -> AcceptancePlan:
        """Attach candidate evidence without deciding pass/fail.

        This is deliberately separate from ``verify``: selection cannot turn a
        missing or stale measurement into a pass.
        """
        if role != "verifier":
            raise PermissionError("only the verifier role may bind acceptance evidence")
        for obligation in plan.obligations:
            wanted_objects = set(obligation.object_ids)
            candidates: list[EvidenceRecord] = []
            for record in ledger.to_records():
                if record.property != obligation.property and not (
                    obligation.property == "geometry_exists" and record.property == "geometry_count"
                ):
                    continue
                if wanted_objects and not wanted_objects.intersection(record.object_ids):
                    continue
                if not verify_evidence_binding(record, scene)["valid"]:
                    continue
                candidates.append(record)
            obligation.evidence_ids = [item.evidence_id for item in candidates]
        return plan

    def build(
        self,
        *,
        task_id: str,
        scene: SceneContext,
        requirements: list[AcceptanceRequirement],
        acceptance_plan_id: str | None = None,
    ) -> AcceptancePlan:
        obligations: list[AcceptanceObligation] = []
        for requirement in requirements:
            object_ids = list(requirement.object_ids)
            for object_id in object_ids:
                if scene.find_object(object_id) is None:
                    raise ValueError(
                        f"acceptance requirement {requirement.requirement_id} references "
                        f"unknown object {object_id}"
                    )
            if requirement.scene_version and requirement.scene_version != scene.version_id:
                raise ValueError(
                    f"acceptance requirement {requirement.requirement_id} targets a stale "
                    f"version {requirement.scene_version}, current is {scene.version_id}"
                )
            obligations.append(
                AcceptanceObligation(
                    **requirement.model_dump(),
                    status="pending" if requirement.source_kind != "unknown" else "unknown",
                    rejection_reasons=(
                        ["unknown requirement source; cannot be verified"]
                        if requirement.source_kind == "unknown"
                        else []
                    ),
                )
            )
        return AcceptancePlan(
            acceptance_plan_id=acceptance_plan_id or f"ap:{uuid.uuid4().hex[:20]}",
            task_id=task_id,
            scene_version=scene.version_id,
            obligations=obligations,
            status="pending",
            constructed_independently=True,
        )


class AcceptanceVerifier:
    """Deterministic verifier.  Only the verifier role may write obligation status."""

    def verify(
        self,
        *,
        plan: AcceptancePlan,
        scene: SceneContext,
        ledger: EvidenceLedger,
        role: str = "verifier",
    ) -> AcceptancePlan:
        if role != "verifier":
            raise PermissionError("only the verifier role may write acceptance status")
        if plan.scene_version != scene.version_id:
            for obligation in plan.obligations:
                if obligation.status == "pending":
                    obligation.status = "stale"
                    obligation.rejection_reasons = [
                        f"acceptance plan scene {plan.scene_version} != current {scene.version_id}"
                    ]
            plan.status = "stale"
            return plan

        for obligation in plan.obligations:
            if obligation.status not in {"pending", "unknown"}:
                continue
            if obligation.source_kind == "unknown":
                obligation.status = "unknown"
                obligation.rejection_reasons = [
                    "unknown requirement source; cannot be verified"
                ]
                continue
            usable: list[EvidenceRecord] = []
            reasons: list[str] = []
            for evidence_id in obligation.evidence_ids:
                record = ledger.get(evidence_id)
                if record is None:
                    reasons.append(f"evidence {evidence_id} not found")
                    continue
                binding = verify_evidence_binding(record, scene)
                if not binding["valid"]:
                    reasons.extend(binding["reasons"])
                    continue
                usable.append(record)
            if not usable:
                obligation.status = "unverified"
                obligation.rejection_reasons = reasons or [
                    "no measurement evidence is attached to this obligation"
                ]
                continue
            record = self._select_evidence(obligation, usable)
            if record is None:
                obligation.status = "unverified"
                obligation.rejection_reasons = reasons + [
                    f"no evidence for capability {obligation.capability}"
                ]
                continue
            actual = self._actual_value(obligation, record, scene)
            if actual is None:
                obligation.status = "unverified"
                obligation.rejection_reasons = reasons + ["evidence has no measurable value"]
                continue
            obligation.actual_value = float(actual)
            tolerance = max(float(obligation.tolerance_mm), MIN_TOLERANCE_MM)
            expected = obligation.expected_value
            if expected is None:
                obligation.status = "unverified"
                obligation.rejection_reasons = reasons + ["requirement has no expected value"]
                continue
            if obligation.property == "geometry_exists":
                passed = bool(actual >= 1.0) == bool(expected >= 1.0)
            else:
                passed = math.isclose(
                    float(actual), float(expected), abs_tol=tolerance + 1e-9
                )
            obligation.verified_by = "verifier"
            if passed:
                obligation.status = "verified"
                obligation.rejection_reasons = []
            else:
                obligation.status = "failed"
                obligation.rejection_reasons = reasons + [
                    f"measured {actual} differs from expected {expected} beyond {tolerance} mm"
                ]

        statuses = [item.status for item in plan.obligations]
        if all(item == "verified" for item in statuses):
            plan.status = "verified"
        elif any(item in {"failed", "stale"} for item in statuses):
            plan.status = "blocked" if "stale" not in statuses else "stale"
        else:
            plan.status = "pending"
        return plan

    def _select_evidence(
        self, obligation: AcceptanceObligation, records: list[EvidenceRecord]
    ) -> EvidenceRecord | None:
        for record in records:
            if record.status not in {"observed", "succeeded"}:
                continue
            if record.property == obligation.property:
                return record
            if obligation.property == "geometry_exists" and record.property == "geometry_count":
                return record
            if obligation.property == "geometry_count" and record.property == "geometry_count":
                return record
            if obligation.property in {"radius_mm", "diameter_mm"} and record.property in {
                "radius_mm",
                "diameter_mm",
            }:
                return record
        return None

    def _actual_value(
        self, obligation: AcceptanceObligation, record: EvidenceRecord, scene: SceneContext
    ) -> float | None:
        if obligation.property == "geometry_exists":
            return 1.0 if all(scene.find_object(item) is not None for item in obligation.object_ids) else 0.0
        if obligation.property == "geometry_count":
            if obligation.object_ids:
                return float(
                    len(
                        [
                            item
                            for item in scene.native_geometry_ids
                            if str(item) in set(obligation.object_ids)
                        ]
                    )
                )
            payload_count = record.payload.get("count")
            if isinstance(payload_count, (int, float)):
                return float(payload_count)
        if record.actual_value is None:
            return None
        value = float(record.actual_value)
        if obligation.property == "diameter_mm" and record.property == "radius_mm":
            return value * 2.0
        if obligation.property == "radius_mm" and record.property == "diameter_mm":
            return value / 2.0
        return value

    def acceptance_summary(
        self,
        *,
        plan: AcceptancePlan,
        scene: SceneContext,
        ledger: EvidenceLedger,
    ) -> dict[str, Any]:
        """Convert a verified plan into the existing store acceptance envelope."""
        decision = plan.assert_deliverable(scene.version_id)
        if not decision["allowed"]:
            return {
                "status": "blocked",
                "review_required": True,
                "acceptance_plan_id": plan.acceptance_plan_id,
                "scene_version": plan.scene_version,
                "reasons": decision["reasons"],
                "evidence": [],
            }
        evidence: list[dict[str, Any]] = []
        for obligation in plan.obligations:
            for evidence_id in obligation.evidence_ids:
                record = ledger.get(evidence_id)
                if record is None:
                    continue
                evidence.append(
                    {
                        "evidence_id": record.evidence_id,
                        "tool_id": record.tool_id,
                        "object_ids": list(record.object_ids),
                        "scene_version": record.scene_version,
                        "geometry_hash": record.geometry_hash,
                        "property": obligation.property,
                        "expected": obligation.expected_value,
                        "actual": obligation.actual_value,
                        "tolerance_mm": obligation.tolerance_mm,
                        "status": "passed",
                        "source": "verifier",
                    }
                )
        return {
            "status": "passed",
            "review_required": False,
            "acceptance_plan_id": plan.acceptance_plan_id,
            "requirement_coverage": "structured_contract_only",
            "scene_version": plan.scene_version,
            "geometry_hash": scene.geometry_hash,
            "evidence": evidence,
        }


__all__ = ["AcceptancePlanner", "AcceptanceVerifier"]
