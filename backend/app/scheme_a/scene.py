"""Read-only scene authority over the existing CreativeProjectStore.

No second drawing database is introduced.  The service derives a versioned
snapshot from an existing project variant (or from an empty draft workspace)
and never mutates the store.
"""

from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from typing import Any

from ..cad_candidate_state import candidate_is_accepted, candidate_is_reviewable_draft, geometry_evidence_hash
from .contracts import SceneContext, SceneObjectRef


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def _revision(
    project_id: str,
    version_id: str,
    geometry_hash: str,
    updated_at: str,
    candidate_revision: int = 0,
) -> str:
    return hashlib.sha256(
        _canonical(
            {
                "project_id": project_id,
                "version_id": version_id,
                "geometry_hash": geometry_hash,
                "updated_at": updated_at,
                "candidate_revision": int(candidate_revision),
            }
        ).encode("utf-8")
    ).hexdigest()[:24]


class SceneContextService:
    """Derive a SceneContext from existing project state."""

    def __init__(self, store: Any):
        self.store = store

    # ------------------------------------------------------------------ read
    def get_scene(
        self,
        project_id: str,
        *,
        version_id: str | None = None,
        candidate_id: str | None = None,
        selected_object_ids: list[str] | None = None,
        include_draft: bool = False,
    ) -> SceneContext:
        project = self._require_project(project_id)
        if version_id == "workspace-draft" and not candidate_id:
            return self._empty_scene(
                project,
                selected_object_ids=selected_object_ids or [],
                version_hint="workspace-draft",
            )
        variant = self._resolve_variant(
            project,
            version_id=version_id,
            candidate_id=candidate_id,
            include_draft=include_draft,
        )
        if variant is None:
            return self._empty_scene(
                project,
                selected_object_ids=selected_object_ids or [],
                version_hint=version_id or "workspace-draft",
            )
        geometries = [deepcopy(item) for item in (variant.get("geometries") or []) if isinstance(item, dict)]
        logical_objects = [deepcopy(item) for item in (variant.get("logical_objects") or []) if isinstance(item, dict)]
        geometry_hash = geometry_evidence_hash(geometries)
        native_version = str(variant.get("id") or "")
        stored_candidate = self._candidate_id(variant)
        if candidate_id:
            version = str(candidate_id)
        elif version_id and version_id == stored_candidate:
            version = str(version_id)
        else:
            version = native_version
        state = "unknown"
        if candidate_is_accepted(variant):
            state = "accepted"
        elif candidate_is_reviewable_draft(variant):
            state = "draft"
        objects = self._build_objects(geometries, logical_objects)
        construction = variant.get("construction_record") or {}
        source_mapping = self._source_mapping(variant, construction)
        constraints = self._active_constraints(project, construction)
        requirements = self._effective_requirements(project, variant)
        return SceneContext(
            project_id=project_id,
            version_id=version,
            candidate_id=candidate_id or stored_candidate or version,
            candidate_revision=self._candidate_revision(variant),
            native_version_id=native_version,
            scene_revision=_revision(
                project_id,
                version,
                geometry_hash,
                str(project.get("updated_at") or ""),
                self._candidate_revision(variant),
            ),
            geometry_hash=geometry_hash,
            logical_object_ids=[str(item.get("object_id")) for item in logical_objects if item.get("object_id")],
            native_geometry_ids=[int(item["id"]) for item in geometries if str(item.get("id", "")).isdigit()],
            source_mapping=source_mapping,
            selected_object_ids=list(selected_object_ids or []),
            active_constraints=constraints,
            effective_requirements=requirements,
            candidate_state=state,
            authority_chain=self._authority_chain(geometries, logical_objects, construction),
            objects=objects,
        )

    def get_object(
        self,
        project_id: str,
        object_id: str,
        *,
        object_type: str | None = None,
        version_id: str | None = None,
    ) -> dict[str, Any]:
        scene = self.get_scene(project_id, version_id=version_id, include_draft=True)
        target = object_id.strip()
        for obj in scene.objects:
            if obj.object_id == target:
                if object_type and obj.object_type != object_type:
                    continue
                return {
                    "status": "found",
                    "scene_version": scene.version_id,
                    "geometry_hash": scene.geometry_hash,
                    "object": obj.model_dump(mode="json"),
                }
        return {
            "status": "not_found",
            "scene_version": scene.version_id,
            "object_id": target,
        }

    def query_selection(
        self,
        project_id: str,
        selected_object_ids: list[str],
        *,
        version_id: str | None = None,
    ) -> list[SceneObjectRef]:
        scene = self.get_scene(
            project_id,
            version_id=version_id,
            selected_object_ids=selected_object_ids,
            include_draft=True,
        )
        wanted = set(selected_object_ids)
        return [item for item in scene.objects if item.object_id in wanted]

    def load_geometry_bundle(
        self,
        project_id: str,
        *,
        version_id: str | None = None,
        candidate_id: str | None = None,
    ) -> dict[str, Any]:
        """Return raw geometry for execution adapters.

        This is intentionally a separate method: a SceneContext is a contract,
        not a transport for mutable geometry.
        """
        project = self._require_project(project_id)
        if version_id == "workspace-draft" and not candidate_id:
            return {
                "project_id": project_id,
                "version_id": "workspace-draft",
                "geometries": [],
                "logical_objects": [],
                "topology": {"schema_version": "cad.topology.v1", "shared_geometries": [], "relations": []},
                "construction_record": {},
            }
        variant = self._resolve_variant(
            project, version_id=version_id, candidate_id=candidate_id, include_draft=True
        )
        if variant is None:
            return {
                "project_id": project_id,
                "version_id": "workspace-draft",
                "geometries": [],
                "logical_objects": [],
                "topology": {"schema_version": "cad.topology.v1", "shared_geometries": [], "relations": []},
                "construction_record": {},
            }
        return {
            "project_id": project_id,
            "version_id": str(variant.get("id") or ""),
            "geometries": deepcopy(variant.get("geometries") or []),
            "logical_objects": deepcopy(variant.get("logical_objects") or []),
            "topology": deepcopy(variant.get("topology") or {}),
            "construction_record": deepcopy(variant.get("construction_record") or {}),
        }

    def diff_versions(
        self,
        project_id: str,
        left_version_id: str,
        right_version_id: str,
    ) -> dict[str, Any]:
        left = self.get_scene(project_id, version_id=left_version_id, include_draft=True)
        right = self.get_scene(project_id, version_id=right_version_id, include_draft=True)
        left_ids = set(left.native_geometry_ids)
        right_ids = set(right.native_geometry_ids)
        left_bundle = self.load_geometry_bundle(project_id, version_id=left_version_id)
        right_bundle = self.load_geometry_bundle(project_id, version_id=right_version_id)
        return {
            "project_id": project_id,
            "left_version": left_version_id,
            "right_version": right_version_id,
            "same_geometry_hash": left.geometry_hash == right.geometry_hash,
            "left_geometry_hash": left.geometry_hash,
            "right_geometry_hash": right.geometry_hash,
            "added_geometry_ids": sorted(right_ids - left_ids),
            "removed_geometry_ids": sorted(left_ids - right_ids),
            "shared_geometry_ids": sorted(left_ids & right_ids),
            "left_geometries": len(left_bundle["geometries"]),
            "right_geometries": len(right_bundle["geometries"]),
            "left_logical_objects": list(left.logical_object_ids),
            "right_logical_objects": list(right.logical_object_ids),
        }

    # -------------------------------------------------------------- internal
    def _require_project(self, project_id: str) -> dict[str, Any]:
        project = self.store.get(project_id)
        if not isinstance(project, dict) or project.get("deleted_at"):
            raise KeyError(f"unknown or deleted project: {project_id}")
        return project

    def _resolve_variant(
        self,
        project: dict[str, Any],
        *,
        version_id: str | None,
        candidate_id: str | None,
        include_draft: bool,
    ) -> dict[str, Any] | None:
        variants = [item for item in (project.get("variants") or []) if isinstance(item, dict)]
        target = version_id or candidate_id
        if target:
            for variant in variants:
                stored_candidate = self._candidate_id(variant)
                if str(variant.get("id")) == str(target) or (
                    stored_candidate and str(stored_candidate) == str(target)
                ):
                    if not include_draft and not candidate_is_accepted(variant):
                        raise PermissionError(
                            "draft candidate requires include_draft=True and cannot be "
                            "used as an accepted scene baseline"
                        )
                    return variant
            raise KeyError(f"unknown version/candidate: {target}")
        preferred = (
            project.get("design_base_variant_id")
            or project.get("selected_variant_id")
        )
        if preferred:
            for variant in variants:
                if str(variant.get("id")) == str(preferred):
                    if not include_draft and not candidate_is_accepted(variant):
                        return None
                    return variant
        if include_draft:
            return variants[-1] if variants else None
        accepted = [item for item in variants if candidate_is_accepted(item)]
        return accepted[-1] if accepted else None

    def _candidate_id(self, variant: dict[str, Any]) -> str | None:
        context = variant.get("execution_context")
        if isinstance(context, dict):
            value = context.get("scheme_a_candidate_id")
            if value:
                return str(value)
        value = variant.get("scheme_a_candidate_id")
        return str(value) if value else None

    def _candidate_revision(self, variant: dict[str, Any]) -> int:
        context = variant.get("execution_context")
        if isinstance(context, dict):
            value = context.get("scheme_a_candidate_revision")
            if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
                return value
        return 0

    def context_from_bundle(
        self,
        *,
        project_id: str,
        version_id: str,
        geometries: list[dict[str, Any]],
        logical_objects: list[dict[str, Any]] | None = None,
        candidate_id: str | None = None,
        candidate_revision: int = 0,
        native_version_id: str | None = None,
        candidate_state: str = "draft",
        selected_object_ids: list[str] | None = None,
        active_constraints: list[dict[str, Any]] | None = None,
        effective_requirements: dict[str, Any] | None = None,
        source_mapping: dict[str, Any] | None = None,
        construction_record: dict[str, Any] | None = None,
    ) -> SceneContext:
        """Build a scene for an isolated in-memory candidate.

        The candidate uses its own version id, but still points at the native
        version it was derived from.  This keeps pre-commit evidence stable
        without inventing a second persisted drawing model.
        """
        logical_objects = logical_objects or []
        construction_record = construction_record or {}
        geometry_hash = geometry_evidence_hash(geometries)
        objects = self._build_objects(geometries, logical_objects)
        return SceneContext(
            project_id=project_id,
            version_id=version_id,
            candidate_id=candidate_id or version_id,
            candidate_revision=candidate_revision,
            native_version_id=native_version_id,
            scene_revision=_revision(
                project_id, version_id, geometry_hash, version_id, candidate_revision
            ),
            geometry_hash=geometry_hash,
            logical_object_ids=[
                str(item.get("object_id")) for item in logical_objects if item.get("object_id")
            ],
            native_geometry_ids=[
                int(item["id"]) for item in geometries if str(item.get("id", "")).isdigit()
            ],
            source_mapping=source_mapping or self._source_mapping({}, construction_record),
            selected_object_ids=list(selected_object_ids or []),
            active_constraints=list(active_constraints or []),
            effective_requirements=effective_requirements or {},
            candidate_state=candidate_state,
            authority_chain=self._authority_chain(geometries, logical_objects, construction_record),
            objects=objects,
        )

    def _empty_scene(
        self,
        project: dict[str, Any],
        *,
        selected_object_ids: list[str],
        version_hint: str,
    ) -> SceneContext:
        empty_hash = geometry_evidence_hash([])
        return SceneContext(
            project_id=str(project.get("id")),
            version_id=version_hint,
            candidate_id=None,
            scene_revision=_revision(
                str(project.get("id")),
                version_hint,
                empty_hash,
                str(project.get("updated_at") or ""),
            ),
            geometry_hash=empty_hash,
            selected_object_ids=selected_object_ids,
            effective_requirements=deepcopy(project.get("requirements") or {}),
            candidate_state="empty",
            authority_chain=[
                {"level": "raw_geometry", "authority": "native_geometry", "ids": []},
                {"level": "logical_object", "authority": "logical_object", "ids": []},
                {"level": "exact_member", "authority": "source_mapping", "ids": []},
                {"level": "derived_preview", "authority": "preview_only", "ids": []},
            ],
        )

    def _build_objects(
        self,
        geometries: list[dict[str, Any]],
        logical_objects: list[dict[str, Any]],
    ) -> list[SceneObjectRef]:
        by_geometry: dict[int, dict[str, Any]] = {}
        for obj in logical_objects:
            refs = [int(ref) for ref in (obj.get("geometry_refs") or []) if str(ref).isdigit()]
            for ref in refs:
                by_geometry[ref] = obj
        result: list[SceneObjectRef] = []
        for geometry in geometries:
            gid = geometry.get("id")
            if not str(gid).isdigit():
                continue
            logical = by_geometry.get(int(gid))
            result.append(
                SceneObjectRef(
                    object_id=str(gid),
                    object_type="geometry",
                    geometry_type=str(geometry.get("type") or ""),
                    native_geometry_ids=[int(gid)],
                    logical_object_id=str(logical.get("object_id")) if logical else None,
                    authority="native_geometry",
                    metadata={"layer_id": geometry.get("layer_id")},
                )
            )
        for obj in logical_objects:
            refs = [int(ref) for ref in (obj.get("geometry_refs") or []) if str(ref).isdigit()]
            result.append(
                SceneObjectRef(
                    object_id=str(obj.get("object_id")),
                    object_type="logical_object",
                    geometry_type=str(obj.get("object_type") or ""),
                    native_geometry_ids=refs,
                    logical_object_id=str(obj.get("object_id")),
                    authority="logical_object",
                    metadata={
                        "label": obj.get("label"),
                        "bounds": deepcopy(obj.get("bounds")),
                        "parent_object_id": obj.get("parent_object_id"),
                    },
                )
            )
        return result

    def _source_mapping(self, variant: dict[str, Any], construction: dict[str, Any]) -> dict[str, Any]:
        symbols = construction.get("version_symbols") or variant.get("reference_mapping") or {}
        if isinstance(symbols, dict) and symbols.get("status") == "bound":
            return deepcopy(symbols)
        table = construction.get("symbol_table")
        if isinstance(table, dict) and table:
            return {
                "status": "unbound",
                "reason": "symbol_table_present_without_version_binding",
                "symbol_table": deepcopy(table),
            }
        return {"status": "unknown", "reason": "no_source_mapping_in_version"}

    def _active_constraints(self, project: dict[str, Any], construction: dict[str, Any]) -> list[dict[str, Any]]:
        plan = construction.get("plan") or {}
        constraints = plan.get("constraints") if isinstance(plan, dict) else None
        if isinstance(constraints, list):
            return [deepcopy(item) for item in constraints if isinstance(item, dict)]
        project_constraints = project.get("constraints") or {}
        if isinstance(project_constraints, dict):
            active = project_constraints.get("active") or project_constraints.get("constraints")
            if isinstance(active, list):
                return [deepcopy(item) for item in active if isinstance(item, dict)]
        return []

    def _effective_requirements(self, project: dict[str, Any], variant: dict[str, Any]) -> dict[str, Any]:
        construction = variant.get("construction_record") or {}
        ledger = construction.get("requirement_ledger") if isinstance(construction, dict) else None
        return {
            "project": deepcopy(project.get("requirements") or {}),
            "version": deepcopy(ledger) if isinstance(ledger, dict) else {},
            "acceptance_status": (variant.get("acceptance_summary") or {}).get("status"),
        }

    def _authority_chain(
        self,
        geometries: list[dict[str, Any]],
        logical_objects: list[dict[str, Any]],
        construction: dict[str, Any],
    ) -> list[dict[str, Any]]:
        geometry_ids = [item.get("id") for item in geometries]
        logical_ids = [item.get("object_id") for item in logical_objects if item.get("object_id")]
        table = construction.get("symbol_table") or {}
        exact_ids = sorted(
            {
                int(ref)
                for refs in table.values()
                if isinstance(refs, list)
                for ref in refs
                if str(ref).isdigit()
            }
        ) if isinstance(table, dict) else []
        return [
            {
                "level": "raw_geometry",
                "authority": "native_geometry",
                "ids": geometry_ids,
                "note": "unique authority for coordinates; previews are derived",
            },
            {
                "level": "logical_object",
                "authority": "logical_object",
                "ids": logical_ids,
                "note": "identity/grouping layer; references, not a second geometry store",
            },
            {
                "level": "exact_member",
                "authority": "source_mapping",
                "ids": exact_ids,
                "note": "version-bound symbol mapping; empty when unbound",
            },
            {
                "level": "derived_preview",
                "authority": "preview_only",
                "ids": [],
                "note": "never accepted as measurement or authority",
            },
        ]


__all__ = ["SceneContextService"]
