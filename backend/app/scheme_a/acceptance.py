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
    DEFAULT_TOLERANCE_MM,
    SceneContext,
)
from .evidence import EvidenceLedger, EvidenceRecord, verify_evidence_binding

# Single authoritative property contract shared by the verifier prompt, the
# model-visible control schema and the deterministic acceptance implementation.
PROPERTY_SPECS: dict[str, dict[str, Any]] = {
    "radius_mm": {"unit": "mm", "tools": ("measure.radius",), "args": "object_id"},
    "diameter_mm": {"unit": "mm", "tools": ("measure.diameter",), "args": "object_id"},
    "length_mm": {"unit": "mm", "tools": ("measure.length",), "args": "object_id"},
    "distance_mm": {"unit": "mm", "tools": ("measure.distance",), "args": "object_id"},
    "center_distance_mm": {"unit": "mm", "tools": ("measure.center_distance",), "args": "pair"},
    "boundary_distance_mm": {"unit": "mm", "tools": ("measure.boundary_distance",), "args": "pair"},
    "angle_deg": {"unit": "deg", "tools": ("measure.angle",), "args": "pair"},
    "width_mm": {"unit": "mm", "tools": ("measure.width_height",), "args": "geometry_id"},
    "height_mm": {"unit": "mm", "tools": ("measure.height",), "args": "geometry_id"},
    "area_mm2": {"unit": "mm2", "tools": ("measure.area",), "args": "object_id"},
    "geometry_count": {"unit": "count", "tools": ("scene.get",), "args": "count"},
    "geometry_exists": {"unit": "count", "tools": ("scene.get",), "args": "exists"},
    "center_x_mm": {"unit": "mm", "tools": ("measure.center",), "args": "center_x"},
    "center_y_mm": {"unit": "mm", "tools": ("measure.center",), "args": "center_y"},
    "start_x_mm": {"unit": "mm", "tools": ("measure.endpoints",), "args": "start_x"},
    "start_y_mm": {"unit": "mm", "tools": ("measure.endpoints",), "args": "start_y"},
    "end_x_mm": {"unit": "mm", "tools": ("measure.endpoints",), "args": "end_x"},
    "end_y_mm": {"unit": "mm", "tools": ("measure.endpoints",), "args": "end_y"},
    "constraint_residual": {"unit": None, "tools": ("constraint.verify",), "args": "constraint"},
}
CANONICAL_PROPERTIES = tuple(PROPERTY_SPECS)

_MEASUREMENT_PROPERTIES = {
    "radius_mm",
    "diameter_mm",
    "length_mm",
    "distance_mm",
    "geometry_count",
    "geometry_exists",
}

# A property name in the canonical set is not by itself proof that the current
# measurement stack can decide it.  The audited contract below records the
# exact object cardinality, admissible object types and the tool argument
# semantics.  Unsupported entries stay named for compatibility but must be
# rejected by acceptance planning instead of silently becoming "verifiable".
PROPERTY_CAPABILITY: dict[str, dict[str, Any]] = {
    "radius_mm": {"min": 1, "max": 1, "types": ("circle", "arc"), "supported": True},
    "diameter_mm": {"min": 1, "max": 1, "types": ("circle", "arc"), "supported": True},
    "length_mm": {"min": 1, "max": 1, "types": ("line", "polyline"), "supported": True},
    # The legacy measure.distance contract is point-to-object, not a two-object
    # distance.  It is not exposed as a certifiable two-object obligation.
    "distance_mm": {"min": 2, "max": 2, "types": None, "supported": False,
                     "reason": "measure.distance is not a certified two-object contract"},
    "center_distance_mm": {
        "min": 2, "max": 2, "types": ("circle", "arc", "line", "polyline"),
        "supported": True,
    },
    "boundary_distance_mm": {
        "min": 2, "max": 2, "types": ("circle", "arc", "line", "polyline"),
        "supported": True,
    },
    # A single-line direction angle is not the same obligation as the acute
    # angle between two lines.  Only the two-line measurement is supported.
    "angle_deg": {"min": 2, "max": 2, "types": ("line", "line"), "supported": True,
                  "parameter": "first_geometry_id+second_geometry_id"},
    "width_mm": {
        "min": 1, "max": 1, "types": ("line", "polyline", "circle", "arc", "ellipse"),
        "supported": True,
    },
    "height_mm": {
        "min": 1, "max": 1, "types": ("line", "polyline", "circle", "arc", "ellipse"),
        "supported": True,
    },
    "area_mm2": {"min": 1, "max": 1, "types": ("circle", "polyline"), "supported": True},
    "geometry_count": {"min": 0, "max": None, "types": None, "supported": True,
                       "parameter": "scene_count_or_selected_count"},
    "geometry_exists": {"min": 1, "max": 1, "types": None, "supported": True,
                        "parameter": "object_presence"},
    "center_x_mm": {
        "min": 1, "max": 1, "types": ("line", "polyline", "circle", "arc"),
        "supported": True, "parameter": "axis=x",
    },
    "center_y_mm": {
        "min": 1, "max": 1, "types": ("line", "polyline", "circle", "arc"),
        "supported": True, "parameter": "axis=y",
    },
    "start_x_mm": {"min": 1, "max": 1, "types": ("line", "polyline"), "supported": True,
                   "parameter": "end=start,axis=x"},
    "start_y_mm": {"min": 1, "max": 1, "types": ("line", "polyline"), "supported": True,
                   "parameter": "end=start,axis=y"},
    "end_x_mm": {"min": 1, "max": 1, "types": ("line", "polyline"), "supported": True,
                 "parameter": "end=end,axis=x"},
    "end_y_mm": {"min": 1, "max": 1, "types": ("line", "polyline"), "supported": True,
                 "parameter": "end=end,axis=y"},
    # constraint_residual needs a bound constraint_id and certified residual
    # payload.  The acceptance planner has no such parameter today.
    "constraint_residual": {"min": 0, "max": None, "types": None, "supported": False,
                            "reason": "constraint_id is not part of the planner contract"},
}


def property_supported(property_name: str) -> tuple[bool, str | None]:
    capability = PROPERTY_CAPABILITY.get(property_name)
    if capability is None:
        return False, "property has no audited object/measurement contract"
    if capability.get("supported") is not True:
        return False, str(capability.get("reason") or "property is not certifiable")
    return True, None


def validate_property_binding(
    *,
    property_name: str,
    object_ids: list[str],
    scene: SceneContext,
    expected_value: float | None,
) -> str | None:
    """Return an error code when the property/object binding is invalid."""
    supported, reason = property_supported(property_name)
    if not supported:
        return f"PROPERTY_UNSUPPORTED: {reason}"
    capability = PROPERTY_CAPABILITY[property_name]
    minimum = int(capability["min"])
    maximum = capability["max"]
    if len(object_ids) < minimum or (maximum is not None and len(object_ids) > maximum):
        if minimum == maximum:
            return f"OBJECT_CARDINALITY_MISMATCH: {property_name} needs exactly {minimum} object(s)"
        return f"OBJECT_CARDINALITY_MISMATCH: {property_name} needs {minimum}..{maximum} objects"
    if len(set(object_ids)) != len(object_ids):
        return "OBJECT_IDENTITY_DUPLICATED: object_ids must identify distinct objects"
    types = capability.get("types")
    if types:
        actual_types = []
        for object_id in object_ids:
            item = scene.find_object(object_id)
            if item is None:
                return f"OBJECT_NOT_IN_SCENE: {object_id}"
            actual_types.append(str(item.geometry_type or ""))
        allowed_types = set(types)
        if any(item not in allowed_types for item in actual_types):
            return (
                f"OBJECT_TYPE_MISMATCH: {property_name} needs one of {sorted(allowed_types)}, "
                f"got {actual_types}"
            )
        if property_name == "angle_deg" and sorted(actual_types) != ["line", "line"]:
            return (
                f"OBJECT_TYPE_MISMATCH: {property_name} needs two line objects, "
                f"got {actual_types}"
            )
    if property_name == "geometry_exists" and expected_value is not None and float(expected_value) <= 0:
        return "GEOMETRY_EXISTS_EXPECTED_INVALID: expected value must be at least 1"
    return None


def _required_objects(obligation: AcceptanceObligation) -> list[str]:
    """Return the exact object set/order required by the mathematical property."""
    return list(obligation.object_ids)


def _objects_match(obligation: AcceptanceObligation, record: EvidenceRecord) -> bool:
    required = _required_objects(obligation)
    actual = list(record.object_ids)
    capability = PROPERTY_CAPABILITY.get(obligation.property)
    if capability is not None:
        if len(required) < int(capability["min"]):
            return False
        if capability["max"] is not None and len(required) > int(capability["max"]):
            return False
    if obligation.property == "distance_mm":
        # Distance is symmetric, but the two-object set must be complete.
        return len(required) == 2 and sorted(required) == sorted(actual)
    if obligation.property in {"radius_mm", "diameter_mm", "length_mm"}:
        return len(required) == 1 and actual == required
    if obligation.property == "geometry_count":
        # Whole-scene evidence carries no object ids; a selected-scope count
        # carries exactly the selected identities.  The two scopes never
        # substitute for each other.
        return sorted(actual) == sorted(required)
    if obligation.property == "geometry_exists":
        if required:
            return sorted(required) == sorted(actual)
        return actual == []
    return sorted(required) == sorted(actual)


def _roles_match(obligation: AcceptanceObligation, record: EvidenceRecord) -> bool:
    roles = list(record.object_roles)
    if not roles or set(roles) == {"measured"}:
        # Legacy measurement evidence carries no semantic role, but its exact
        # object set and cardinality are still checked by _objects_match.
        return True
    if obligation.property in {"radius_mm", "diameter_mm", "length_mm"}:
        return list(record.object_roles) == ["target"]
    if obligation.property == "distance_mm":
        return sorted(record.object_roles) == ["object_a", "object_b"]
    if obligation.property in {
        "center_distance_mm", "boundary_distance_mm", "angle_deg",
    }:
        return sorted(record.object_roles) == ["object_a", "object_b"]
    if obligation.property in {
        "width_mm", "height_mm", "area_mm2", "center_x_mm", "center_y_mm",
        "start_x_mm", "start_y_mm", "end_x_mm", "end_y_mm", "geometry_exists",
    }:
        return list(record.object_roles) == ["target"]
    return True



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
            candidates: list[EvidenceRecord] = []
            for record in ledger.to_records():
                if record.evidence_type != "measurement":
                    continue
                if record.property != obligation.property:
                    continue
                if record.unit != obligation.unit:
                    continue
                if record.capability != obligation.capability:
                    continue
                if record.tool_id != obligation.capability:
                    continue
                if record.status not in {"observed", "succeeded"}:
                    continue
                if record.tool_version != "a1":
                    continue
                if record.error_bound_mm is None:
                    continue
                if float(record.error_bound_mm) > float(obligation.tolerance_mm) + 1e-12:
                    continue
                if not _objects_match(obligation, record):
                    continue
                if not _roles_match(obligation, record):
                    continue
                if not verify_evidence_binding(record, scene)["valid"]:
                    continue
                candidates.append(record)
            required = list(obligation.object_ids)
            if len(candidates) > 1 and required:
                exact = [
                    item for item in candidates
                    if sorted(item.object_ids) == sorted(required)
                ]
                if exact:
                    candidates = exact
            obligation.evidence_ids = list(
                dict.fromkeys(item.evidence_id for item in candidates)
            )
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
            project_id=scene.project_id,
            candidate_id=scene.candidate_id,
            scene_version=scene.version_id,
            scene_revision=scene.scene_revision,
            geometry_hash=scene.geometry_hash,
            candidate_revision=scene.candidate_revision,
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
        if not plan.constructed_independently:
            for obligation in plan.obligations:
                obligation.status = "stale"
                obligation.rejection_reasons = [
                    "acceptance plan was not constructed independently"
                ]
            plan.status = "stale"
            return plan
        if plan.project_id != scene.project_id:
            for obligation in plan.obligations:
                obligation.status = "stale"
                obligation.rejection_reasons = [
                    "acceptance plan project does not match the current project"
                ]
            plan.status = "stale"
            return plan
        if plan.candidate_id != scene.candidate_id:
            for obligation in plan.obligations:
                obligation.status = "stale"
                obligation.rejection_reasons = [
                    "acceptance plan candidate does not match the current candidate"
                ]
            plan.status = "stale"
            return plan
        if plan.scene_version != scene.version_id:
            for obligation in plan.obligations:
                obligation.status = "stale"
                obligation.rejection_reasons = [
                    f"acceptance plan scene {plan.scene_version} != current {scene.version_id}"
                ]
            plan.status = "stale"
            return plan
        if plan.scene_revision != scene.scene_revision:
            for obligation in plan.obligations:
                obligation.status = "stale"
                obligation.rejection_reasons = [
                    "acceptance plan scene revision changed after verification"
                ]
            plan.status = "stale"
            return plan
        if plan.geometry_hash != scene.geometry_hash:
            for obligation in plan.obligations:
                obligation.status = "stale"
                obligation.rejection_reasons = [
                    "acceptance plan geometry hash changed after verification"
                ]
            plan.status = "stale"
            return plan
        if plan.candidate_revision != scene.candidate_revision:
            for obligation in plan.obligations:
                obligation.status = "stale"
                obligation.rejection_reasons = [
                    "acceptance plan candidate revision changed after verification"
                ]
            plan.status = "stale"
            return plan

        for obligation in plan.obligations:
            # Re-evaluate every time.  A prior mutable "verified" status is not
            # evidence and must not survive a new verification pass.
            if obligation.source_kind == "unknown":
                obligation.status = "unknown"
                obligation.actual_value = None
                obligation.verified_by = None
                obligation.rejection_reasons = [
                    "unknown requirement source; cannot be verified"
                ]
                continue
            obligation.status = "pending"
            obligation.actual_value = None
            obligation.verified_by = None
            obligation.rejection_reasons = []
            usable: list[EvidenceRecord] = []
            reasons: list[str] = []
            for evidence_id in dict.fromkeys(obligation.evidence_ids):
                record = ledger.get(evidence_id)
                if record is None:
                    reasons.append(f"evidence {evidence_id} not found or unattested")
                    continue
                rejection = self._record_rejection(
                    obligation=obligation, record=record, scene=scene, ledger=ledger
                )
                if rejection:
                    reasons.extend(rejection)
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
                    f"no unique evidence for capability {obligation.capability}"
                ]
                continue
            actual = self._actual_value(obligation, record)
            if actual is None:
                obligation.status = "unverified"
                obligation.rejection_reasons = reasons + ["evidence has no measurable value"]
                continue
            obligation.actual_value = float(actual)
            tolerance = float(obligation.tolerance_mm)
            expected = obligation.expected_value
            if expected is None:
                obligation.status = "unverified"
                obligation.rejection_reasons = reasons + ["requirement has no expected value"]
                continue
            if obligation.property == "geometry_exists":
                passed = bool(actual >= 1.0) == bool(expected >= 1.0)
            else:
                # ``error_bound_mm`` is the historical field name.  Its numeric
                # value is expressed in the evidence/obligation unit (mm, deg,
                # mm2 or count); it is never silently treated as millimetres.
                bound = float(record.error_bound_mm or 0.0)
                margin = abs(float(actual) - float(expected)) + bound
                if bound > tolerance + 1e-12:
                    # The evidence cannot decide this obligation at the
                    # requested tolerance.  That is insufficient evidence, not
                    # a demonstrated failure.
                    obligation.status = "unverified"
                    obligation.rejection_reasons = reasons + [
                        f"measurement error bound {bound} {obligation.unit} exceeds "
                        f"tolerance {tolerance} {obligation.unit}"
                    ]
                    continue
                passed = margin <= tolerance + 1e-12
            obligation.verified_by = "verifier"
            if passed:
                obligation.status = "verified"
                obligation.rejection_reasons = []
            else:
                obligation.status = "failed"
                obligation.rejection_reasons = reasons + [
                    f"measured {actual} differs from expected {expected} beyond {tolerance} "
                    f"{obligation.unit} including its error bound"
                ]

        statuses = [item.status for item in plan.obligations]
        if all(item == "verified" for item in statuses):
            plan.status = "verified"
        elif any(item in {"failed", "stale"} for item in statuses):
            plan.status = "blocked" if "stale" not in statuses else "stale"
        else:
            plan.status = "pending"
        return plan

    def _record_rejection(
        self,
        *,
        obligation: AcceptanceObligation,
        record: EvidenceRecord,
        scene: SceneContext,
        ledger: EvidenceLedger,
    ) -> list[str]:
        """Return every reason this record cannot prove this obligation."""
        reasons: list[str] = []
        if not ledger.is_trusted(record.evidence_id):
            reasons.append("evidence record is not attested by the trusted ledger")
            return reasons
        binding = verify_evidence_binding(record, scene)
        if not binding["valid"]:
            reasons.extend(binding["reasons"])
            return reasons
        if record.evidence_type != "measurement":
            reasons.append("measurement obligation requires measurement evidence")
        if record.capability != obligation.capability:
            reasons.append("evidence capability does not match the obligation")
        if record.tool_id != obligation.capability:
            reasons.append("evidence tool does not match the obligation capability")
        if record.tool_version != "a1":
            reasons.append("evidence tool version is not the A1 measurement implementation")
        if record.property != obligation.property:
            reasons.append("evidence property does not match the obligation")
        if record.unit != obligation.unit:
            reasons.append("evidence unit does not match the obligation")
        if obligation.constraint_id:
            payload = record.payload if isinstance(record.payload, dict) else {}
            if payload.get("constraint_id") != obligation.constraint_id:
                reasons.append("evidence is not bound to the requested constraint_id")
            if obligation.property == "constraint_residual":
                if payload.get("certified") is not True:
                    reasons.append("constraint residual evidence is not independently certified")
                if payload.get("residual") is None:
                    reasons.append("constraint residual evidence has no actual residual")
        if record.status not in {"observed", "succeeded"}:
            reasons.append(f"evidence status {record.status} is not usable")
        if record.error_bound_mm is None:
            reasons.append("measurement evidence has no certified error bound")
        elif float(record.error_bound_mm) > float(obligation.tolerance_mm) + 1e-12:
            reasons.append("measurement error bound exceeds the acceptance tolerance")
        if not _objects_match(obligation, record):
            reasons.append("evidence objects do not exactly match the obligation")
        if not _roles_match(obligation, record):
            reasons.append("evidence object roles do not match the obligation")
        return reasons

    def _select_evidence(
        self, obligation: AcceptanceObligation, records: list[EvidenceRecord]
    ) -> EvidenceRecord | None:
        exact = [
            record
            for record in records
            if record.property == obligation.property
            and record.capability == obligation.capability
            and _objects_match(obligation, record)
        ]
        if not exact:
            return None
        values = {(record.property, record.actual_value, record.tool_id) for record in exact}
        if len(values) > 1:
            return None
        return sorted(exact, key=lambda item: item.evidence_id)[0]

    def _actual_value(
        self, obligation: AcceptanceObligation, record: EvidenceRecord
    ) -> float | None:
        if record.actual_value is None:
            return None
        return float(record.actual_value)

    def acceptance_summary(
        self,
        *,
        plan: AcceptancePlan,
        scene: SceneContext,
        ledger: EvidenceLedger,
    ) -> dict[str, Any]:
        """Convert a verified plan into the existing store acceptance envelope.

        The plan is re-verified from the trusted ledger here; a caller-supplied
        ``passed`` flag or an earlier mutable status is never accepted as proof.
        """
        self.verify(plan=plan, scene=scene, ledger=ledger)
        decision = plan.assert_deliverable(
            scene.version_id,
            current_project_id=scene.project_id,
            current_candidate_id=scene.candidate_id,
            current_scene_revision=scene.scene_revision,
            current_geometry_hash=scene.geometry_hash,
            current_candidate_revision=scene.candidate_revision,
        )
        if not decision["allowed"]:
            return {
                "status": "blocked",
                "review_required": True,
                "acceptance_plan_id": plan.acceptance_plan_id,
                "scene_version": plan.scene_version,
                "scene_revision": plan.scene_revision,
                "geometry_hash": plan.geometry_hash,
                "candidate_revision": plan.candidate_revision,
                "reasons": decision["reasons"],
                "evidence": [],
            }
        evidence: list[dict[str, Any]] = []
        emitted: set[str] = set()
        for obligation in plan.obligations:
            if obligation.status != "verified":
                continue
            for evidence_id in dict.fromkeys(obligation.evidence_ids):
                record = ledger.get(evidence_id)
                if record is None or evidence_id in emitted:
                    continue
                # Re-check at serialization time.  A verified obligation is not
                # permission to serialize every id that was ever attached.
                if self._record_rejection(
                    obligation=obligation, record=record, scene=scene, ledger=ledger
                ):
                    continue
                if float(record.actual_value or 0.0) != float(obligation.actual_value or 0.0):
                    continue
                emitted.add(evidence_id)
                evidence.append(
                    {
                        "evidence_id": record.evidence_id,
                        "evidence_type": record.evidence_type,
                        "tool_id": record.tool_id,
                        "tool_version": record.tool_version,
                        "capability": record.capability,
                        "object_ids": list(record.object_ids),
                        "object_roles": list(record.object_roles),
                        "scene_version": record.scene_version,
                        "scene_revision": record.scene_revision,
                        "candidate_revision": record.candidate_revision,
                        "geometry_hash": record.geometry_hash,
                        "property": record.property,
                        "expected": obligation.expected_value,
                        "actual": obligation.actual_value,
                        "unit": obligation.unit,
                        "tolerance_mm": obligation.tolerance_mm,
                        "error_bound_mm": record.error_bound_mm,
                        "error_bound_unit": record.unit,
                        "constraint_id": obligation.constraint_id,
                        "semantic": record.semantic,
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
            "scene_revision": plan.scene_revision,
            "geometry_hash": plan.geometry_hash,
            "candidate_revision": plan.candidate_revision,
            "evidence": evidence,
        }


__all__ = ["AcceptancePlanner", "AcceptanceVerifier"]
