"""Isolated candidate workspace.

Nothing in this module writes to the project store.  A workspace starts from a
version snapshot, applies real construction/edit operations in memory, and can
produce a candidate artifact for independent verification and an explicit
transaction commit.
"""

from __future__ import annotations

import uuid
from copy import deepcopy
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from ..cad_candidate_state import geometry_evidence_hash
from .contracts import (
    CANDIDATE_SCHEMA,
    AcceptancePlan,
    SceneContext,
)
from .evidence import EvidenceLedger
from .scene import SceneContextService


class CandidateArtifact(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: str = CANDIDATE_SCHEMA
    candidate_id: str = Field(min_length=1, max_length=128)
    project_id: str = Field(min_length=1, max_length=128)
    base_version_id: str | None = Field(default=None, max_length=128)
    base_geometry_hash: str = Field(min_length=16, max_length=128)
    scene_version: str = Field(min_length=1, max_length=128)
    candidate_revision: int = Field(default=0, ge=0)
    geometry_hash: str = Field(min_length=16, max_length=128)
    geometries: list[dict[str, Any]] = Field(default_factory=list)
    logical_objects: list[dict[str, Any]] = Field(default_factory=list)
    topology: dict[str, Any] = Field(default_factory=dict)
    construction_record: dict[str, Any] = Field(default_factory=dict)
    operations: list[dict[str, Any]] = Field(default_factory=list)
    evidence: list[dict[str, Any]] = Field(default_factory=list)
    acceptance_plan: dict[str, Any] | None = None
    status: str = "draft"

    def scene(self, service: SceneContextService) -> SceneContext:
        return service.context_from_bundle(
            project_id=self.project_id,
            version_id=self.scene_version,
            candidate_id=self.candidate_id,
            candidate_revision=self.candidate_revision,
            native_version_id=self.base_version_id,
            geometries=self.geometries,
            logical_objects=self.logical_objects,
            candidate_state="draft",
            construction_record=self.construction_record,
            effective_requirements={"candidate": self.candidate_id},
        )

    def to_json(self) -> dict[str, Any]:
        return self.model_dump(mode="json")


class CandidateWorkspace:
    def __init__(
        self,
        *,
        service: SceneContextService,
        project_id: str,
        base_scene: SceneContext,
        candidate_id: str | None = None,
    ) -> None:
        self.service = service
        self.project_id = project_id
        self.base_scene = base_scene
        self.candidate_id = candidate_id or f"cand:{uuid.uuid4().hex[:24]}"
        self.version_id = self.candidate_id
        bundle = service.load_geometry_bundle(
            project_id,
            version_id=base_scene.native_version_id or base_scene.version_id,
        )
        self.base_version_id = base_scene.version_id
        self.base_geometry_hash = base_scene.geometry_hash
        self.geometries: list[dict[str, Any]] = deepcopy(bundle.get("geometries") or [])
        self.logical_objects: list[dict[str, Any]] = deepcopy(bundle.get("logical_objects") or [])
        self.topology: dict[str, Any] = deepcopy(
            bundle.get("topology")
            or {"schema_version": "cad.topology.v1", "shared_geometries": [], "relations": []}
        )
        self.construction_record: dict[str, Any] = deepcopy(bundle.get("construction_record") or {})
        self.operations: list[dict[str, Any]] = []
        self.revision = 0

    # --------------------------------------------------------------- mutation
    def append_construction(self, result: dict[str, Any], plan: dict[str, Any], operation: dict[str, Any]) -> None:
        existing_ids = {int(item["id"]) for item in self.geometries if str(item.get("id", "")).isdigit()}
        next_id = max(existing_ids, default=0) + 1
        remap: dict[int, int] = {}
        stored_geometries: list[dict[str, Any]] = []
        for geometry in result.get("geometries") or []:
            if not isinstance(geometry, dict):
                continue
            item = deepcopy(geometry)
            gid = item.get("id")
            if str(gid).isdigit() and int(gid) in existing_ids:
                remap[int(gid)] = next_id
                item["id"] = next_id
                next_id += 1
            elif str(gid).isdigit():
                existing_ids.add(int(gid))
            stored_geometries.append(item)
        stored_objects: list[dict[str, Any]] = []
        existing_objects = {str(item.get("object_id")) for item in self.logical_objects}
        for obj in result.get("logical_objects") or []:
            if not isinstance(obj, dict):
                continue
            item = deepcopy(obj)
            if str(item.get("object_id")) in existing_objects:
                raise ValueError(f"construction returned duplicate logical object {item.get('object_id')}")
            item["geometry_refs"] = [
                remap.get(int(ref), int(ref))
                for ref in (item.get("geometry_refs") or [])
                if str(ref).isdigit()
            ]
            stored_objects.append(item)
        self.geometries.extend(stored_geometries)
        self.logical_objects.extend(stored_objects)
        topology = result.get("topology")
        if isinstance(topology, dict):
            self.topology = deepcopy(topology)
        stored_result = {
            **deepcopy(result),
            "geometries": deepcopy(stored_geometries),
            "logical_objects": deepcopy(stored_objects),
        }
        self.construction_record = {
            **self.construction_record,
            "schema": "cad.construction-record.v1",
            "parser": "scheme_a_a1",
            "confidence": 1.0,
            "plan": deepcopy(plan),
            "assertions": deepcopy(result.get("assertions") or {}),
            "feasibility": deepcopy(result.get("feasibility") or {"status": "unverified"}),
            "constraint_solve": deepcopy(
                result.get("constraint_solve") or {"status": "not_applicable"}
            ),
            "geometry_hash": geometry_evidence_hash(self.geometries),
            "result": stored_result,
            "last_operation": deepcopy(operation),
        }
        self.operations.append(deepcopy(operation))
        self.revision += 1

    def replace_geometries(
        self,
        geometries: list[dict[str, Any]],
        operation: dict[str, Any],
        *,
        edit_result: dict[str, Any] | None = None,
    ) -> None:
        ids = [item.get("id") for item in geometries]
        if len(ids) != len(set(ids)):
            raise ValueError("edit produced duplicate geometry ids")
        self.geometries = deepcopy(geometries)
        self.operations.append(deepcopy(operation))
        history = self.construction_record.get("edits")
        if not isinstance(history, list):
            history = []
        history.append(deepcopy(edit_result or operation))
        self.construction_record = {
            **self.construction_record,
            "edits": history,
            "geometry_hash": geometry_evidence_hash(self.geometries),
        }
        self.revision += 1

    # ------------------------------------------------------------- rollback
    def snapshot(self) -> dict[str, Any]:
        return {
            "geometries": deepcopy(self.geometries),
            "logical_objects": deepcopy(self.logical_objects),
            "topology": deepcopy(self.topology),
            "construction_record": deepcopy(self.construction_record),
            "operations": deepcopy(self.operations),
            "revision": self.revision,
        }

    def restore(self, snapshot: dict[str, Any]) -> None:
        self.geometries = deepcopy(snapshot["geometries"])
        self.logical_objects = deepcopy(snapshot["logical_objects"])
        self.topology = deepcopy(snapshot["topology"])
        self.construction_record = deepcopy(snapshot["construction_record"])
        self.operations = deepcopy(snapshot["operations"])
        self.revision = int(snapshot["revision"])

    # ------------------------------------------------------------------ view
    def scene(self) -> SceneContext:
        return self.service.context_from_bundle(
            project_id=self.project_id,
            version_id=self.version_id,
            candidate_id=self.candidate_id,
            candidate_revision=self.revision,
            native_version_id=self.base_scene.native_version_id or self.base_scene.version_id,
            geometries=self.geometries,
            logical_objects=self.logical_objects,
            candidate_state="draft",
            construction_record=self.construction_record,
            active_constraints=self.base_scene.active_constraints,
            effective_requirements=self.base_scene.effective_requirements,
            source_mapping=self._source_mapping(),
        )

    def _source_mapping(self) -> dict[str, Any]:
        mapping = self.construction_record.get("version_symbols")
        if isinstance(mapping, dict) and mapping.get("status") == "bound":
            return deepcopy(mapping)
        return {"status": "unknown", "reason": "candidate_not_yet_committed"}

    def artifact(
        self,
        *,
        ledger: EvidenceLedger,
        acceptance_plan: AcceptancePlan | None = None,
        status: str = "draft",
    ) -> CandidateArtifact:
        scene = self.scene()
        return CandidateArtifact(
            candidate_id=self.candidate_id,
            project_id=self.project_id,
            base_version_id=(
                self.base_scene.native_version_id
                if self.base_scene.candidate_state != "empty"
                else None
            ),
            base_geometry_hash=self.base_geometry_hash,
            scene_version=self.version_id,
            candidate_revision=self.revision,
            geometry_hash=geometry_evidence_hash(self.geometries),
            geometries=deepcopy(self.geometries),
            logical_objects=deepcopy(self.logical_objects),
            topology=deepcopy(self.topology),
            construction_record=deepcopy(self.construction_record),
            operations=deepcopy(self.operations),
            evidence=ledger.to_list(),
            acceptance_plan=acceptance_plan.model_dump(mode="json") if acceptance_plan else None,
            status=status,
        )


__all__ = ["CandidateArtifact", "CandidateWorkspace"]
