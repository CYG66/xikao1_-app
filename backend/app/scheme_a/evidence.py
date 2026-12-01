"""Execution evidence bound to tool, object, version and geometry hash.

Evidence is produced by the tool adapter that actually executed.  A model or a
test double cannot create a measurement record without a real measurement
payload, and acceptance never trusts a bare "passed" string.
"""

from __future__ import annotations

import hashlib
import json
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
    object_ids: list[str] = Field(default_factory=list)
    scene_version: str = Field(min_length=1, max_length=128)
    geometry_hash: str = Field(min_length=16, max_length=128)
    property: str | None = Field(default=None, max_length=64)
    actual_value: float | None = None
    unit: Literal["mm", "count"] = "mm"
    tolerance_mm: float = Field(default=0.5, ge=0.0)
    status: Literal["observed", "succeeded", "failed", "committed"] = "observed"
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
    tool_id: str,
    object_ids: list[str],
    scene_version: str,
    geometry_hash: str,
    property_name: str | None,
    actual_value: float | None,
    unit: str,
    tolerance_mm: float,
    payload: dict[str, Any],
    status: str,
    error: str | None,
) -> dict[str, Any]:
    return {
        "tool_id": tool_id,
        "object_ids": list(object_ids),
        "scene_version": scene_version,
        "geometry_hash": geometry_hash,
        "property": property_name,
        "actual_value": actual_value,
        "unit": unit,
        "tolerance_mm": tolerance_mm,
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
    unit: Literal["mm", "count"] = "mm",
    tolerance_mm: float = 0.5,
    payload: dict[str, Any] | None = None,
    status: Literal["observed", "succeeded", "failed", "committed"] = "observed",
    error: str | None = None,
    executed_at: str,
    tool_version: str = "a1",
) -> EvidenceRecord:
    body = _base_payload(
        tool_id=tool_id,
        object_ids=object_ids,
        scene_version=scene.version_id,
        geometry_hash=scene.geometry_hash,
        property_name=property_name,
        actual_value=actual_value,
        unit=unit,
        tolerance_mm=tolerance_mm,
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
        object_ids=list(object_ids),
        scene_version=scene.version_id,
        geometry_hash=scene.geometry_hash,
        property=property_name,
        actual_value=actual_value,
        unit=unit,
        tolerance_mm=tolerance_mm,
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
    for object_id in record.object_ids:
        if scene.find_object(object_id) is None:
            reasons.append(f"object {object_id} is not in the current scene")
    body = _base_payload(
        tool_id=record.tool_id,
        object_ids=record.object_ids,
        scene_version=record.scene_version,
        geometry_hash=record.geometry_hash,
        property_name=record.property,
        actual_value=record.actual_value,
        unit=record.unit,
        tolerance_mm=record.tolerance_mm,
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
    """In-memory evidence ledger for one candidate lifecycle."""

    def __init__(self) -> None:
        self._records: dict[str, EvidenceRecord] = {}

    def add(self, record: EvidenceRecord) -> EvidenceRecord:
        if record.evidence_id in self._records:
            return self._records[record.evidence_id]
        self._records[record.evidence_id] = record
        return record

    def get(self, evidence_id: str) -> EvidenceRecord | None:
        return self._records.get(evidence_id)

    def by_tool(self, tool_id: str) -> list[EvidenceRecord]:
        return [item for item in self._records.values() if item.tool_id == tool_id]

    def by_object(self, object_id: str) -> list[EvidenceRecord]:
        return [item for item in self._records.values() if object_id in item.object_ids]

    def to_list(self) -> list[dict[str, Any]]:
        return [item.model_dump(mode="json") for item in self._records.values()]

    def to_records(self) -> list[EvidenceRecord]:
        return list(self._records.values())

    def __len__(self) -> int:
        return len(self._records)


__all__ = [
    "EvidenceRecord",
    "EvidenceLedger",
    "make_evidence",
    "verify_evidence_binding",
]
