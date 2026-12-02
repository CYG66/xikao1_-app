"""Execution evidence bound to tool, object, version and geometry hash.

Evidence is produced by the tool adapter that actually executed.  A model or a
test double cannot create a measurement record without a real measurement
payload, and acceptance never trusts a bare "passed" string.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .contracts import EVIDENCE_SCHEMA, SceneContext


def _digest(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str).encode("utf-8")
    ).hexdigest()


class EvidenceRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["cad.evidence.v1"] = EVIDENCE_SCHEMA
    evidence_id: str = Field(min_length=16, max_length=128)
    evidence_type: Literal["execution", "measurement", "commit"]
    tool_id: str = Field(min_length=1, max_length=128)
    tool_version: str = Field(default="a1", max_length=64)
    capability: str = Field(default="", max_length=200)
    object_ids: list[str] = Field(default_factory=list)
    object_roles: list[str] = Field(default_factory=list)
    scene_version: str = Field(min_length=1, max_length=128)
    scene_revision: str = Field(min_length=8, max_length=128)
    candidate_revision: int = Field(ge=0)
    geometry_hash: str = Field(min_length=16, max_length=128)
    property: str | None = Field(default=None, max_length=64)
    actual_value: float | None = None
    unit: Literal["mm", "count", "deg", "mm2"] = "mm"
    tolerance_mm: float = Field(default=0.5, ge=0.0)
    error_bound_mm: float | None = Field(default=None, ge=0.0)
    semantic: str = Field(default="", max_length=200)
    status: Literal["observed", "succeeded", "failed", "committed", "unverified"] = "observed"
    payload: dict[str, Any] = Field(default_factory=dict)
    payload_digest: str = Field(min_length=16, max_length=128)
    executed_at: str = Field(min_length=1, max_length=64)
    error: str | None = Field(default=None, max_length=2000)

    @field_validator("payload_digest")
    @classmethod
    def _digest_shape(cls, value: str) -> str:
        if len(value) != 64:
            raise ValueError("payload_digest must be a sha256 hex digest")
        return value


def _base_payload(
    *,
    evidence_type: str,
    tool_id: str,
    tool_version: str,
    executed_at: str,
    capability: str = "",
    object_ids: list[str],
    object_roles: list[str] | None = None,
    scene_version: str,
    scene_revision: str,
    candidate_revision: int,
    geometry_hash: str,
    property_name: str | None,
    actual_value: float | None,
    unit: str,
    tolerance_mm: float,
    error_bound_mm: float | None = None,
    semantic: str = "",
    payload: dict[str, Any],
    status: str,
    error: str | None,
) -> dict[str, Any]:
    return {
        "evidence_type": evidence_type,
        "tool_id": tool_id,
        "tool_version": tool_version,
        "executed_at": executed_at,
        "capability": capability,
        "object_ids": list(object_ids),
        "object_roles": list(object_roles or []),
        "scene_version": scene_version,
        "scene_revision": scene_revision,
        "candidate_revision": candidate_revision,
        "geometry_hash": geometry_hash,
        "property": property_name,
        "actual_value": actual_value,
        "unit": unit,
        "tolerance_mm": tolerance_mm,
        "error_bound_mm": error_bound_mm,
        "semantic": semantic,
        "payload": payload,
        "status": status,
        "error": error,
    }


def make_evidence(
    *,
    evidence_type: Literal["execution", "measurement", "commit"],
    tool_id: str,
    object_ids: list[str],
    scene: SceneContext,
    property_name: str | None = None,
    actual_value: float | None = None,
    unit: Literal["mm", "count", "deg", "mm2"] = "mm",
    tolerance_mm: float = 0.5,
    payload: dict[str, Any] | None = None,
    status: Literal["observed", "succeeded", "failed", "committed", "unverified"] = "observed",
    error: str | None = None,
    executed_at: str,
    tool_version: str = "a1",
    capability: str = "",
    object_roles: list[str] | None = None,
    error_bound_mm: float | None = None,
    semantic: str = "",
) -> EvidenceRecord:
    body = _base_payload(
        evidence_type=evidence_type,
        tool_id=tool_id,
        tool_version=tool_version,
        executed_at=executed_at,
        capability=capability,
        object_ids=object_ids,
        object_roles=object_roles,
        scene_version=scene.version_id,
        scene_revision=scene.scene_revision,
        candidate_revision=scene.candidate_revision,
        geometry_hash=scene.geometry_hash,
        property_name=property_name,
        actual_value=actual_value,
        unit=unit,
        tolerance_mm=tolerance_mm,
        error_bound_mm=error_bound_mm,
        semantic=semantic,
        payload=payload or {},
        status=status,
        error=error,
    )
    digest = _digest(body)
    evidence_id = f"ev:{digest[:32]}"
    return EvidenceRecord(
        evidence_id=evidence_id,
        evidence_type=evidence_type,
        tool_id=tool_id,
        tool_version=tool_version,
        capability=capability,
        object_ids=list(object_ids),
        object_roles=list(object_roles or []),
        scene_version=scene.version_id,
        scene_revision=scene.scene_revision,
        candidate_revision=scene.candidate_revision,
        geometry_hash=scene.geometry_hash,
        property=property_name,
        actual_value=actual_value,
        unit=unit,
        tolerance_mm=tolerance_mm,
        error_bound_mm=error_bound_mm,
        semantic=semantic,
        status=status,
        payload=payload or {},
        payload_digest=digest,
        executed_at=executed_at,
        error=error,
    )


def verify_evidence_binding(record: EvidenceRecord, scene: SceneContext) -> dict[str, Any]:
    """Check that evidence still refers to this exact version and objects."""
    reasons: list[str] = []
    if record.scene_version != scene.version_id:
        reasons.append(f"scene_version {record.scene_version} != {scene.version_id}")
    if record.geometry_hash != scene.geometry_hash:
        reasons.append("geometry_hash does not match the current scene")
    if record.scene_revision != scene.scene_revision:
        reasons.append("scene_revision does not match the current scene revision")
    if record.candidate_revision != scene.candidate_revision:
        reasons.append("candidate_revision does not match the current candidate revision")
    for object_id in record.object_ids:
        if scene.find_object(object_id) is None:
            reasons.append(f"object {object_id} is not in the current scene")
    body = _base_payload(
        evidence_type=record.evidence_type,
        tool_id=record.tool_id,
        tool_version=record.tool_version,
        executed_at=record.executed_at,
        capability=record.capability,
        object_ids=record.object_ids,
        object_roles=record.object_roles,
        scene_version=record.scene_version,
        scene_revision=record.scene_revision,
        candidate_revision=record.candidate_revision,
        geometry_hash=record.geometry_hash,
        property_name=record.property,
        actual_value=record.actual_value,
        unit=record.unit,
        tolerance_mm=record.tolerance_mm,
        error_bound_mm=record.error_bound_mm,
        semantic=record.semantic,
        payload=record.payload,
        status=record.status,
        error=record.error,
    )
    if _digest(body) != record.payload_digest:
        reasons.append("payload digest does not match evidence body")
    return {
        "valid": not reasons,
        "evidence_id": record.evidence_id,
        "reasons": reasons,
    }


class EvidenceLedger:
    """In-memory evidence ledger for one candidate lifecycle.

    Only records issued by this ledger are trusted.  ``add`` remains available
    for defensive storage, but such records are explicitly unattested and are
    never returned by ``get``/``to_records``.  The digest alone proves content
    consistency, not execution provenance, so an HMAC attestation issued inside
    the tool boundary is required for acceptance.
    """

    def __init__(self) -> None:
        self._records: dict[str, EvidenceRecord] = {}
        self._attestations: dict[str, str] = {}
        self._secret = secrets.token_bytes(32)

    def _attest(self, record: EvidenceRecord) -> str:
        body = _digest(record.model_dump(mode="json"))
        return hmac.new(self._secret, body.encode("utf-8"), hashlib.sha256).hexdigest()

    def issue(self, record: EvidenceRecord) -> EvidenceRecord:
        """Record evidence produced inside the trusted tool boundary."""
        existing = self._records.get(record.evidence_id)
        if existing is not None:
            if existing.model_dump(mode="json") != record.model_dump(mode="json"):
                raise ValueError(
                    f"evidence id collision with different content: {record.evidence_id}"
                )
            # Idempotent re-issue of the exact same record is allowed.
            if self.is_trusted(record.evidence_id):
                return existing
        self._records[record.evidence_id] = record
        self._attestations[record.evidence_id] = self._attest(record)
        return record

    def add(self, record: EvidenceRecord) -> EvidenceRecord:
        """Store an unattested record; acceptance will not trust it."""
        self._records.setdefault(record.evidence_id, record)
        return self._records[record.evidence_id]

    def get(self, evidence_id: str) -> EvidenceRecord | None:
        record = self._records.get(evidence_id)
        if record is None:
            return None
        attestation = self._attestations.get(evidence_id)
        if not attestation or not hmac.compare_digest(attestation, self._attest(record)):
            return None
        return record

    def is_trusted(self, evidence_id: str) -> bool:
        return self.get(evidence_id) is not None

    def by_tool(self, tool_id: str) -> list[EvidenceRecord]:
        return [item for item in self.to_records() if item.tool_id == tool_id]

    def by_object(self, object_id: str) -> list[EvidenceRecord]:
        return [item for item in self.to_records() if object_id in item.object_ids]

    def to_list(self) -> list[dict[str, Any]]:
        return [item.model_dump(mode="json") for item in self.to_records()]

    def to_records(self) -> list[EvidenceRecord]:
        return [
            record
            for evidence_id, record in self._records.items()
            if self.is_trusted(evidence_id)
        ]

    def __len__(self) -> int:
        return len(self.to_records())


__all__ = [
    "EvidenceRecord",
    "EvidenceLedger",
    "make_evidence",
    "verify_evidence_binding",
]
