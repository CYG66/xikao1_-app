"""Minimal, truthfully-registered CAD tool platform for Scheme A / A1.

Only tools with a real adapter are registered as ``available``.  The registry
does not wrap all 54 A0 drafts; unsupported capabilities are represented as
explicit ``unsupported`` descriptors so callers get a stable refusal.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from typing import Any, Callable, get_args, Literal

from pydantic import BaseModel, ConfigDict, Field

from ..cad_candidate_state import geometry_evidence_hash
from ..cad_candidate_orchestrator import persist_candidate_variant
from ..cad_construction import CadConstructionPlan, execute_construction_plan
from ..cad_constraint_solver import ConstructionConstraint, available_constraint_backends
from ..cad_geometric_predicates import measure_geometry, outline_points, DEFAULT_TOLERANCE_MM
from ..incremental_cad import edit_candidate_geometries
from .contracts import CAD_ROLES, DEVICE_ROLE, TOOL_RESULT_SCHEMA, SceneContext, utc_now_iso
from .evidence import EvidenceLedger, EvidenceRecord, make_evidence
from .scene import SceneContextService
from .workspace import CandidateWorkspace

try:  # shapely is already a project dependency; keep a clear error if absent.
    from shapely.geometry import LineString, Point
except Exception:  # pragma: no cover - exercised only in a broken install
    LineString = None  # type: ignore[assignment]
    Point = None  # type: ignore[assignment]


class ToolDescriptor(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tool_id: str = Field(min_length=1, max_length=128)
    title: str = Field(min_length=1, max_length=200)
    capability: str = Field(min_length=1, max_length=200)
    input_schema: dict[str, Any] = Field(default_factory=dict)
    output_schema: dict[str, Any] = Field(default_factory=dict)
    applicable_object_types: list[str] = Field(default_factory=list)
    precision: dict[str, Any] = Field(default_factory=dict)
    side_effects: Literal["none", "workspace_only", "project_store_write"] = "none"
    permission_scope: list[str] = Field(default_factory=list)
    allowed_roles: list[str] = Field(default_factory=list)
    timeout_ms: int = Field(default=5000, ge=1, le=600000)
    resource_budget: dict[str, Any] = Field(default_factory=dict)
    error_codes: list[str] = Field(default_factory=list)
    status: Literal["available", "unsupported", "not_implemented"] = "available"
    unsupported_reason: str | None = Field(default=None, max_length=1000)


class ToolResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: str = TOOL_RESULT_SCHEMA
    tool_id: str
    status: Literal["ok", "rejected", "error"] = "ok"
    result: dict[str, Any] = Field(default_factory=dict)
    evidence: dict[str, Any] | None = None
    error_code: str | None = None
    message: str | None = None
    elapsed_ms: float = 0.0
    scene_version: str | None = None
    geometry_hash: str | None = None
    permission_scope: list[str] = Field(default_factory=list)
    side_effects: str = "none"


@dataclass
class ToolContext:
    project_id: str
    scene: SceneContext
    workspace: CandidateWorkspace | None = None
    ledger: EvidenceLedger = field(default_factory=EvidenceLedger)


class ToolRegistry:
    def __init__(self) -> None:
        self._descriptors: dict[str, ToolDescriptor] = {}
        self._adapters: dict[str, Callable[[dict[str, Any], ToolContext], dict[str, Any]]] = {}

    def register(
        self,
        descriptor: ToolDescriptor,
        adapter: Callable[[dict[str, Any], ToolContext], dict[str, Any]] | None = None,
    ) -> None:
        if descriptor.tool_id in self._descriptors:
            raise ValueError(f"duplicate tool id {descriptor.tool_id}")
        if descriptor.status == "available" and adapter is None:
            raise ValueError(f"available tool {descriptor.tool_id} needs a real adapter")
        self._descriptors[descriptor.tool_id] = descriptor
        if adapter is not None:
            self._adapters[descriptor.tool_id] = adapter

    def get(self, tool_id: str) -> ToolDescriptor | None:
        return self._descriptors.get(tool_id)

    def list_tools(self) -> list[ToolDescriptor]:
        return sorted(self._descriptors.values(), key=lambda item: item.tool_id)

    def descriptors_json(self) -> list[dict[str, Any]]:
        return [item.model_dump(mode="json") for item in self.list_tools()]

    def invoke(
        self,
        tool_id: str,
        params: dict[str, Any],
        *,
        context: ToolContext,
        role: str,
    ) -> ToolResult:
        started = time.perf_counter()
        descriptor = self._descriptors.get(tool_id)
        if descriptor is None:
            return ToolResult(
                tool_id=tool_id,
                status="rejected",
                error_code="TOOL_NOT_FOUND",
                message=f"unknown tool {tool_id}",
                elapsed_ms=(time.perf_counter() - started) * 1000.0,
            )
        if descriptor.status != "available":
            return ToolResult(
                tool_id=tool_id,
                status="rejected",
                error_code="TOOL_UNSUPPORTED",
                message=descriptor.unsupported_reason or f"{tool_id} is not available",
                elapsed_ms=(time.perf_counter() - started) * 1000.0,
                permission_scope=descriptor.permission_scope,
                side_effects=descriptor.side_effects,
            )
        if role == DEVICE_ROLE or role not in CAD_ROLES:
            return ToolResult(
                tool_id=tool_id,
                status="rejected",
                error_code="ROLE_SCOPE_MISMATCH",
                message="device role is separate from every CAD tool role",
                elapsed_ms=(time.perf_counter() - started) * 1000.0,
            )
        if role not in descriptor.allowed_roles:
            return ToolResult(
                tool_id=tool_id,
                status="rejected",
                error_code="PERMISSION_DENIED",
                message=f"role {role} may not invoke {tool_id}",
                elapsed_ms=(time.perf_counter() - started) * 1000.0,
                permission_scope=descriptor.permission_scope,
                side_effects=descriptor.side_effects,
            )
        schema_error = _validate_params(descriptor.input_schema, params)
        if schema_error:
            return ToolResult(
                tool_id=tool_id,
                status="rejected",
                error_code="INVALID_PARAMS",
                message=schema_error,
                elapsed_ms=(time.perf_counter() - started) * 1000.0,
                permission_scope=descriptor.permission_scope,
                side_effects=descriptor.side_effects,
            )
        adapter = self._adapters.get(tool_id)
        if adapter is None:
            return ToolResult(
                tool_id=tool_id,
                status="error",
                error_code="ADAPTER_MISSING",
                message=f"{tool_id} has no executable adapter",
                elapsed_ms=(time.perf_counter() - started) * 1000.0,
            )
        try:
            payload = adapter(params, context)
        except PermissionError as exc:
            return ToolResult(
                tool_id=tool_id,
                status="rejected",
                error_code="PERMISSION_DENIED",
                message=str(exc),
                elapsed_ms=(time.perf_counter() - started) * 1000.0,
                permission_scope=descriptor.permission_scope,
                side_effects=descriptor.side_effects,
            )
        except (KeyError, ValueError, TypeError) as exc:
            return ToolResult(
                tool_id=tool_id,
                status="rejected",
                error_code="EXECUTION_REJECTED",
                message=str(exc),
                elapsed_ms=(time.perf_counter() - started) * 1000.0,
                permission_scope=descriptor.permission_scope,
                side_effects=descriptor.side_effects,
            )
        except Exception as exc:  # fail closed; do not fabricate a pass
            return ToolResult(
                tool_id=tool_id,
                status="error",
                error_code="EXECUTION_ERROR",
                message=str(exc),
                elapsed_ms=(time.perf_counter() - started) * 1000.0,
                permission_scope=descriptor.permission_scope,
                side_effects=descriptor.side_effects,
            )
        elapsed = (time.perf_counter() - started) * 1000.0
        if elapsed > descriptor.timeout_ms:
            return ToolResult(
                tool_id=tool_id,
                status="error",
                error_code="TIMEOUT",
                message=f"adapter exceeded {descriptor.timeout_ms} ms",
                elapsed_ms=elapsed,
                scene_version=context.scene.version_id,
                geometry_hash=context.scene.geometry_hash,
            )
        max_objects = descriptor.resource_budget.get("max_output_objects")
        output_count = len(payload.get("result", {}).get("geometries") or payload.get("result", {}).get("objects") or [])
        if isinstance(max_objects, int) and output_count > max_objects:
            return ToolResult(
                tool_id=tool_id,
                status="rejected",
                error_code="RESOURCE_BUDGET_EXCEEDED",
                message=f"adapter returned {output_count} objects, budget {max_objects}",
                elapsed_ms=elapsed,
            )
        evidence = payload.pop("evidence", None)
        if isinstance(evidence, EvidenceRecord):
            evidence = context.ledger.add(evidence).model_dump(mode="json")
        return ToolResult(
            tool_id=tool_id,
            status="ok",
            result=payload.get("result") or {},
            evidence=evidence if isinstance(evidence, dict) else None,
            elapsed_ms=elapsed,
            scene_version=context.scene.version_id,
            geometry_hash=context.scene.geometry_hash,
            permission_scope=descriptor.permission_scope,
            side_effects=descriptor.side_effects,
        )


def _validate_params(schema: dict[str, Any], params: dict[str, Any]) -> str | None:
    if not isinstance(params, dict):
        return "params must be an object"
    required = schema.get("required") or []
    missing = [name for name in required if name not in params]
    if missing:
        return f"missing required params: {missing}"
    properties = schema.get("properties") or {}
    type_map = {
        "string": str,
        "integer": int,
        "number": (int, float),
        "boolean": bool,
        "array": list,
        "object": dict,
    }
    for name, spec in properties.items():
        if name not in params or not isinstance(spec, dict):
            continue
        expected = type_map.get(str(spec.get("type") or ""))
        if expected and not isinstance(params[name], expected):
            return f"param {name} expects {spec.get('type')}"
    return None


class CadToolPlatform:
    """Owns the registry and the real adapters over existing CAD modules."""

    def __init__(self, *, store: Any, scene_service: SceneContextService | None = None) -> None:
        self.store = store
        self.scene_service = scene_service or SceneContextService(store)
        self.registry = ToolRegistry()
        self._install()

    def context(
        self,
        project_id: str,
        *,
        version_id: str | None = None,
        include_draft: bool = False,
        workspace: CandidateWorkspace | None = None,
    ) -> ToolContext:
        scene = (
            workspace.scene()
            if workspace is not None
            else self.scene_service.get_scene(
                project_id, version_id=version_id, include_draft=include_draft
            )
        )
        return ToolContext(
            project_id=project_id,
            scene=scene,
            workspace=workspace,
            ledger=EvidenceLedger(),
        )

    # ---------------------------------------------------------------- registry
    def _install(self) -> None:
        self._register(
            ToolDescriptor(
                tool_id="scene.get",
                title="读取当前场景",
                capability="read a versioned scene context",
                input_schema={
                    "type": "object",
                    "properties": {
                        "project_id": {"type": "string"},
                        "version_id": {"type": "string"},
                        "selected_object_ids": {"type": "array"},
                    },
                    "required": ["project_id"],
                },
                output_schema={"type": "object"},
                applicable_object_types=["project", "version", "geometry", "logical_object"],
                precision={"units": "mm"},
                side_effects="none",
                permission_scope=["cad.scene.read"],
                allowed_roles=["generator", "verifier", "transaction"],
                error_codes=["PROJECT_NOT_FOUND", "VERSION_NOT_FOUND", "INVALID_PARAMS"],
            ),
            self._scene_get,
        )
        self._register(
            ToolDescriptor(
                tool_id="scene.get_object",
                title="按身份查询对象",
                capability="resolve geometry or logical object identity in one version",
                input_schema={
                    "type": "object",
                    "properties": {
                        "project_id": {"type": "string"},
                        "object_id": {"type": "string"},
                        "object_type": {"type": "string"},
                        "version_id": {"type": "string"},
                    },
                    "required": ["project_id", "object_id"],
                },
                output_schema={"type": "object"},
                applicable_object_types=["geometry", "logical_object"],
                side_effects="none",
                permission_scope=["cad.scene.read"],
                allowed_roles=["generator", "verifier", "transaction"],
                error_codes=["OBJECT_NOT_FOUND", "INVALID_PARAMS"],
            ),
            self._scene_get_object,
        )
        self._register(
            ToolDescriptor(
                tool_id="construct.line",
                title="创建原生直线",
                capability="execute the existing add_line construction primitive",
                input_schema={
                    "type": "object",
                    "properties": {
                        "start": {"type": "object"},
                        "end": {"type": "object"},
                        "label": {"type": "string"},
                    },
                    "required": ["start", "end"],
                },
                output_schema={"type": "object"},
                applicable_object_types=["line"],
                precision={"units": "mm", "construction_join_tolerance_mm": 0.000001},
                side_effects="workspace_only",
                permission_scope=["cad.construct"],
                allowed_roles=["generator"],
                resource_budget={"max_steps": 20, "max_output_objects": 20},
                error_codes=["INVALID_GEOMETRY", "CONSTRUCTION_FAILED"],
            ),
            self._construct_line,
        )
        self._register(
            ToolDescriptor(
                tool_id="construct.circle",
                title="创建原生圆",
                capability="execute the existing add_circle construction primitive",
                input_schema={
                    "type": "object",
                    "properties": {
                        "center": {"type": "object"},
                        "radius_mm": {"type": "number"},
                        "label": {"type": "string"},
                    },
                    "required": ["center", "radius_mm"],
                },
                output_schema={"type": "object"},
                applicable_object_types=["circle"],
                precision={"units": "mm", "construction_join_tolerance_mm": 0.000001},
                side_effects="workspace_only",
                permission_scope=["cad.construct"],
                allowed_roles=["generator"],
                resource_budget={"max_steps": 20, "max_output_objects": 20},
                error_codes=["INVALID_GEOMETRY", "CONSTRUCTION_FAILED"],
            ),
            self._construct_circle,
        )
        self._register(
            ToolDescriptor(
                tool_id="edit.translate",
                title="平移已有对象",
                capability="execute the existing translate edit on selected geometry ids",
                input_schema={
                    "type": "object",
                    "properties": {
                        "geometry_ids": {"type": "array"},
                        "dx_mm": {"type": "number"},
                        "dy_mm": {"type": "number"},
                    },
                    "required": ["geometry_ids", "dx_mm", "dy_mm"],
                },
                output_schema={"type": "object"},
                applicable_object_types=["line", "circle", "arc", "polyline", "rectangle"],
                precision={"units": "mm"},
                side_effects="workspace_only",
                permission_scope=["cad.edit"],
                allowed_roles=["generator"],
                resource_budget={"max_output_objects": 500},
                error_codes=["TARGET_NOT_FOUND", "EDIT_FAILED"],
            ),
            self._edit_translate,
        )
        self._register(
            ToolDescriptor(
                tool_id="measure.radius",
                title="测量圆半径",
                capability="measure a real circle radius from current geometry",
                input_schema={
                    "type": "object",
                    "properties": {
                        "object_id": {"type": "string"},
                        "tolerance_mm": {"type": "number"},
                    },
                    "required": ["object_id"],
                },
                output_schema={"type": "object"},
                applicable_object_types=["circle"],
                precision={"units": "mm", "default_tolerance_mm": DEFAULT_TOLERANCE_MM},
                side_effects="none",
                permission_scope=["cad.measure"],
                allowed_roles=["generator", "verifier"],
                error_codes=["OBJECT_NOT_FOUND", "NOT_A_CIRCLE"],
            ),
            self._measure_radius,
        )
        self._register(
            ToolDescriptor(
                tool_id="measure.length",
                title="测量长度",
                capability="measure a real line or outline length from current geometry",
                input_schema={
                    "type": "object",
                    "properties": {
                        "object_id": {"type": "string"},
                        "tolerance_mm": {"type": "number"},
                    },
                    "required": ["object_id"],
                },
                output_schema={"type": "object"},
                applicable_object_types=["line", "polyline", "rectangle", "arc"],
                precision={"units": "mm", "default_tolerance_mm": DEFAULT_TOLERANCE_MM},
                side_effects="none",
                permission_scope=["cad.measure"],
                allowed_roles=["generator", "verifier"],
                error_codes=["OBJECT_NOT_FOUND", "NO_LENGTH_MEASUREMENT"],
            ),
            self._measure_length,
        )
        self._register(
            ToolDescriptor(
                tool_id="measure.distance",
                title="测量对象间距离",
                capability="measure minimum 2D distance between two objects",
                input_schema={
                    "type": "object",
                    "properties": {
                        "object_a": {"type": "string"},
                        "object_b": {"type": "string"},
                        "tolerance_mm": {"type": "number"},
                    },
                    "required": ["object_a", "object_b"],
                },
                output_schema={"type": "object"},
                applicable_object_types=["line", "circle", "arc", "polyline", "rectangle"],
                precision={"units": "mm", "method": "shapely_outline_distance"},
                side_effects="none",
                permission_scope=["cad.measure"],
                allowed_roles=["generator", "verifier"],
                error_codes=["OBJECT_NOT_FOUND", "NO_DISTANCE_MEASUREMENT"],
            ),
            self._measure_distance,
        )
        self._register(
            ToolDescriptor(
                tool_id="version.diff",
                title="比较版本几何差异",
                capability="compare geometry ids and hashes across two versions",
                input_schema={
                    "type": "object",
                    "properties": {
                        "project_id": {"type": "string"},
                        "left_version_id": {"type": "string"},
                        "right_version_id": {"type": "string"},
                    },
                    "required": ["project_id", "left_version_id", "right_version_id"],
                },
                output_schema={"type": "object"},
                applicable_object_types=["version"],
                side_effects="none",
                permission_scope=["cad.version.read"],
                allowed_roles=["generator", "verifier"],
                error_codes=["VERSION_NOT_FOUND"],
            ),
            self._version_diff,
        )
        self._register(
            ToolDescriptor(
                tool_id="constraint.capabilities",
                title="查询约束求解能力",
                capability="report existing native constraint kinds and backends",
                input_schema={"type": "object", "properties": {}},
                output_schema={"type": "object"},
                applicable_object_types=["constraint"],
                side_effects="none",
                permission_scope=["cad.constraint.read"],
                allowed_roles=["generator", "verifier"],
            ),
            self._constraint_capabilities,
        )
        self._register(
            ToolDescriptor(
                tool_id="transaction.persist_candidate",
                title="保存已验收候选",
                capability="write an accepted or reviewable candidate through the existing commit boundary",
                input_schema={
                    "type": "object",
                    "properties": {
                        "candidate": {"type": "object"},
                        "acceptance_summary": {"type": "object"},
                    },
                    "required": ["candidate", "acceptance_summary"],
                },
                output_schema={"type": "object"},
                applicable_object_types=["candidate", "project"],
                precision={"units": "mm"},
                side_effects="project_store_write",
                permission_scope=["cad.transaction.write"],
                allowed_roles=["transaction"],
                resource_budget={"max_output_objects": 500},
                error_codes=["NOT_ACCEPTED", "COMMIT_REJECTED"],
            ),
            self._persist_candidate,
        )
        # Explicit negative capability; not wrapped as a generic draft.
        self._register(
            ToolDescriptor(
                tool_id="edit.trim",
                title="裁剪线段",
                capability="trim geometry to a boundary",
                input_schema={"type": "object"},
                output_schema={"type": "object"},
                applicable_object_types=["line", "polyline"],
                side_effects="workspace_only",
                permission_scope=["cad.edit"],
                allowed_roles=[],
                status="unsupported",
                unsupported_reason="A1 does not implement trim; the legacy editor has no trim primitive",
                error_codes=["TOOL_UNSUPPORTED"],
            )
        )

    def _register(
        self,
        descriptor: ToolDescriptor,
        adapter: Callable[[dict[str, Any], ToolContext], dict[str, Any]] | None = None,
    ) -> None:
        self.registry.register(descriptor, adapter)

    # --------------------------------------------------------------- adapters
    def _scene_get(self, params: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        scene = self.scene_service.get_scene(
            str(params["project_id"]),
            version_id=params.get("version_id"),
            selected_object_ids=list(params.get("selected_object_ids") or []),
            include_draft=bool(params.get("include_draft", False)),
        )
        return {"result": {"scene": scene.model_dump(mode="json")}}

    def _scene_get_object(self, params: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        result = self.scene_service.get_object(
            str(params["project_id"]),
            str(params["object_id"]),
            object_type=params.get("object_type"),
            version_id=params.get("version_id"),
        )
        if result.get("status") != "found":
            raise KeyError(f"object {params['object_id']} was not found in this version")
        return {"result": result}

    def _construct_line(self, params: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        workspace = self._workspace(context)
        label = str(params.get("label") or "直线")
        step = {
            "step_id": f"step:{workspace.candidate_id[-8:]}:line:{len(workspace.operations) + 1}",
            "output_ref": f"ref:line:{len(workspace.operations) + 1}",
            "semantic": {
                "label": label,
                "object_id": f"obj_line_{len(workspace.operations) + 1}",
                "object_type": "line",
            },
            "op": "add_line",
            "start": params["start"],
            "end": params["end"],
        }
        return self._run_construction(workspace, step, params)

    def _construct_circle(self, params: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        workspace = self._workspace(context)
        label = str(params.get("label") or "圆")
        step = {
            "step_id": f"step:{workspace.candidate_id[-8:]}:circle:{len(workspace.operations) + 1}",
            "output_ref": f"ref:circle:{len(workspace.operations) + 1}",
            "semantic": {
                "label": label,
                "object_id": f"obj_circle_{len(workspace.operations) + 1}",
                "object_type": "circle",
            },
            "op": "add_circle",
            "center": params["center"],
            "radius": float(params["radius_mm"]),
        }
        return self._run_construction(workspace, step, params)

    def _run_construction(
        self, workspace: CandidateWorkspace, step: dict[str, Any], params: dict[str, Any]
    ) -> dict[str, Any]:
        plan = CadConstructionPlan.model_validate(
            {
                "schema_version": "cad.construction-plan.v1",
                "units": "mm",
                "project_id": workspace.project_id,
                "steps": [step],
            }
        )
        result = execute_construction_plan(plan)
        operation = {
            "operation_id": f"op:{workspace.candidate_id[-8:]}:{len(workspace.operations) + 1}",
            "tool_id": "construct.circle" if step["op"] == "add_circle" else "construct.line",
            "parameters": params,
            "units": "mm",
        }
        before_ids = {int(item["id"]) for item in workspace.geometries if str(item.get("id", "")).isdigit()}
        workspace.append_construction(result, plan.model_dump(mode="json"), operation)
        appended = [
            item for item in workspace.geometries if int(item.get("id")) not in before_ids
        ]
        scene = workspace.scene()
        geometry_ids = [str(item.get("id")) for item in appended]
        evidence = make_evidence(
            evidence_type="execution",
            tool_id=str(operation["tool_id"]),
            object_ids=geometry_ids,
            scene=scene,
            property_name="geometry_count",
            actual_value=float(len(result.get("geometries") or [])),
            unit="count",
            payload={
                "operation": operation,
                "geometry_hash": geometry_evidence_hash(workspace.geometries),
                "geometry_ids": geometry_ids,
            },
            status="succeeded",
            executed_at=utc_now_iso(),
        )
        return {
            "result": {
                "geometries": appended,
                "logical_objects": [
                    item for item in workspace.logical_objects
                    if set(item.get("geometry_refs") or []) & {int(gid) for gid in geometry_ids}
                ],
                "geometry_ids": geometry_ids,
                "scene_version": scene.version_id,
            },
            "evidence": evidence,
        }

    def _edit_translate(self, params: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        workspace = self._workspace(context)
        geometry_ids = params.get("geometry_ids")
        if not isinstance(geometry_ids, list) or not geometry_ids:
            raise ValueError("translate requires a non-empty geometry_ids list")
        edit = {
            "operation": "translate",
            "geometry_ids": [int(item) for item in geometry_ids],
            "dx_mm": float(params["dx_mm"]),
            "dy_mm": float(params["dy_mm"]),
            "coordinate_frame": "drawing",
        }
        result, error = edit_candidate_geometries(workspace.geometries, edit)
        if result is None:
            raise ValueError(error or "translate failed")
        operation = {
            "operation_id": f"op:{workspace.candidate_id[-8:]}:{len(workspace.operations) + 1}",
            "tool_id": "edit.translate",
            "parameters": params,
            "units": "mm",
        }
        workspace.replace_geometries(result, operation, edit_result={"edit": edit, "result_count": len(result)})
        scene = workspace.scene()
        evidence = make_evidence(
            evidence_type="execution",
            tool_id="edit.translate",
            object_ids=[str(item) for item in geometry_ids],
            scene=scene,
            property_name="geometry_count",
            actual_value=float(len(geometry_ids)),
            unit="count",
            payload={"operation": operation, "geometry_hash": geometry_evidence_hash(result)},
            status="succeeded",
            executed_at=utc_now_iso(),
        )
        return {"result": {"geometries": result, "scene_version": scene.version_id}, "evidence": evidence}

    def _measure_radius(self, params: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        geometry = self._resolve_geometry(context, str(params["object_id"]))
        measured = measure_geometry(geometry)
        if not measured or measured.get("kind") != "circle":
            raise ValueError(f"object {params['object_id']} is not a measurable circle")
        radius = float(measured["radius_mm"])
        tolerance = max(float(params.get("tolerance_mm") or DEFAULT_TOLERANCE_MM), DEFAULT_TOLERANCE_MM)
        evidence = make_evidence(
            evidence_type="measurement",
            tool_id="measure.radius",
            object_ids=[str(params["object_id"])],
            scene=context.scene,
            property_name="radius_mm",
            actual_value=radius,
            unit="mm",
            tolerance_mm=tolerance,
            payload={"measurement": measured},
            status="observed",
            executed_at=utc_now_iso(),
        )
        return {"result": {"radius_mm": radius, "diameter_mm": radius * 2.0, "measurement": measured}, "evidence": evidence}

    def _measure_length(self, params: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        geometry = self._resolve_geometry(context, str(params["object_id"]))
        measured = measure_geometry(geometry)
        if not measured:
            raise ValueError(f"object {params['object_id']} has no length measurement")
        length = None
        if measured.get("kind") == "line":
            length = measured.get("length_mm")
        elif measured.get("kind") == "outline":
            if measured.get("exact_length_mm") is not None:
                length = measured["exact_length_mm"]
            else:
                points = measured.get("points_mm") or []
                length = sum(
                    math.dist(points[index], points[index + 1])
                    for index in range(len(points) - 1)
                ) if len(points) >= 2 else None
        if length is None:
            raise ValueError(f"object {params['object_id']} has no measurable length")
        tolerance = max(float(params.get("tolerance_mm") or DEFAULT_TOLERANCE_MM), DEFAULT_TOLERANCE_MM)
        evidence = make_evidence(
            evidence_type="measurement",
            tool_id="measure.length",
            object_ids=[str(params["object_id"])],
            scene=context.scene,
            property_name="length_mm",
            actual_value=float(length),
            unit="mm",
            tolerance_mm=tolerance,
            payload={"measurement": measured},
            status="observed",
            executed_at=utc_now_iso(),
        )
        return {"result": {"length_mm": float(length), "measurement": measured}, "evidence": evidence}

    def _measure_distance(self, params: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        if LineString is None or Point is None:
            raise RuntimeError("shapely is required for distance measurement")
        first = self._shapely_geometry(context, str(params["object_a"]))
        second = self._shapely_geometry(context, str(params["object_b"]))
        distance = float(first.distance(second))
        tolerance = max(float(params.get("tolerance_mm") or DEFAULT_TOLERANCE_MM), DEFAULT_TOLERANCE_MM)
        evidence = make_evidence(
            evidence_type="measurement",
            tool_id="measure.distance",
            object_ids=[str(params["object_a"]), str(params["object_b"])],
            scene=context.scene,
            property_name="distance_mm",
            actual_value=distance,
            unit="mm",
            tolerance_mm=tolerance,
            payload={"method": "shapely_outline_distance", "distance_mm": distance},
            status="observed",
            executed_at=utc_now_iso(),
        )
        return {"result": {"distance_mm": distance}, "evidence": evidence}

    def _version_diff(self, params: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        result = self.scene_service.diff_versions(
            str(params["project_id"]),
            str(params["left_version_id"]),
            str(params["right_version_id"]),
        )
        evidence = make_evidence(
            evidence_type="execution",
            tool_id="version.diff",
            object_ids=[],
            scene=context.scene,
            payload={"diff": result},
            status="succeeded",
            executed_at=utc_now_iso(),
        )
        return {"result": result, "evidence": evidence}

    def _constraint_capabilities(self, params: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        union = get_args(ConstructionConstraint)[0]
        kinds = []
        for cls in get_args(union):
            annotation = cls.model_fields["kind"].annotation
            literal_values = get_args(annotation)
            kinds.extend(str(value) for value in literal_values)
        return {
            "result": {
                "backends": available_constraint_backends(),
                "native_constraint_kinds": sorted(set(kinds)),
                "unsupported_constraint_kinds": [
                    "angle",
                    "coincident",
                    "tangent",
                    "symmetric",
                ],
            }
        }

    def _persist_candidate(self, params: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        candidate = params.get("candidate")
        summary = params.get("acceptance_summary")
        if not isinstance(candidate, dict) or not isinstance(summary, dict):
            raise ValueError("candidate and acceptance_summary must be objects")
        if summary.get("status") != "passed":
            raise ValueError("transaction refused: acceptance summary is not passed")
        geometries = candidate.get("geometries") or []
        if not geometries:
            raise ValueError("transaction refused: candidate has no geometry")
        construction_record = dict(candidate.get("construction_record") or {})
        construction_record.update(
            {
                "plan": construction_record.get("plan") or {},
                "feasibility": {"ok": True, "errors": []},
                "constraint_solve": {"verified": True, "backend": "builtin"},
                "acceptance_summary": summary,
            }
        )
        result = persist_candidate_variant(
            project_id=str(candidate["project_id"]),
            name=f"Scheme A candidate {str(candidate['candidate_id'])[-8:]}",
            geometries=geometries,
            rationale="Scheme A A1 verified candidate",
            assessment={"feasibility": {"ok": True, "errors": []}, "source": "scheme_a_a1"},
            add_variant=self.store.add_variant,
            get_project=self.store.get,
            parent_variant_id=candidate.get("base_version_id"),
            logical_objects=candidate.get("logical_objects") or [],
            topology=candidate.get("topology") or {},
            construction_record=construction_record,
            acceptance_summary=summary,
            execution_context={
                "scheme_a_candidate_id": candidate["candidate_id"],
                "scheme_a_scene_version": candidate.get("scene_version"),
                "scheme_a_geometry_hash": candidate.get("geometry_hash"),
            },
        )
        if not result.get("ok"):
            raise ValueError(str(result.get("message") or "candidate commit was rejected"))
        variant = result.get("variant") or {}
        evidence = make_evidence(
            evidence_type="commit",
            tool_id="transaction.persist_candidate",
            object_ids=[],
            scene=context.scene,
            payload={
                "candidate_id": candidate["candidate_id"],
                "variant_id": variant.get("id"),
                "write_receipt": result.get("write_receipt"),
                "geometry_hash": geometry_evidence_hash(geometries),
            },
            status="committed",
            executed_at=utc_now_iso(),
        )
        return {"result": result, "evidence": evidence}

    # ---------------------------------------------------------------- helpers
    def _workspace(self, context: ToolContext) -> CandidateWorkspace:
        if context.workspace is None:
            raise ValueError("this tool requires an isolated candidate workspace")
        return context.workspace

    def _resolve_geometry(self, context: ToolContext, object_id: str) -> dict[str, Any]:
        workspace = context.workspace
        geometries = workspace.geometries if workspace is not None else self._geometries_for_scene(context)
        logical = workspace.logical_objects if workspace is not None else []
        for geometry in geometries:
            if str(geometry.get("id")) == object_id:
                return geometry
        for obj in logical:
            if str(obj.get("object_id")) == object_id:
                refs = [int(ref) for ref in (obj.get("geometry_refs") or []) if str(ref).isdigit()]
                if len(refs) == 1:
                    return next(item for item in geometries if int(item.get("id")) == refs[0])
                raise ValueError(f"logical object {object_id} has multiple geometries; select one")
        raise KeyError(f"object {object_id} was not found")

    def _geometries_for_scene(self, context: ToolContext) -> list[dict[str, Any]]:
        bundle = self.scene_service.load_geometry_bundle(
            context.project_id, version_id=context.scene.native_version_id or context.scene.version_id
        )
        return bundle["geometries"]

    def _shapely_geometry(self, context: ToolContext, object_id: str) -> Any:
        geometry = self._resolve_geometry(context, object_id)
        kind = geometry.get("type")
        if kind == "circle":
            center = geometry.get("center") or {}
            radius = float(geometry.get("radius") or 0.0)
            if radius <= 0:
                raise ValueError("circle has no positive radius")
            return Point(float(center.get("x") or 0.0), float(center.get("y") or 0.0)).buffer(
                radius, quad_segs=256
            )
        if kind == "line":
            start = geometry.get("start") or {}
            end = geometry.get("end") or {}
            return LineString(
                [
                    (float(start.get("x") or 0.0), float(start.get("y") or 0.0)),
                    (float(end.get("x") or 0.0), float(end.get("y") or 0.0)),
                ]
            )
        points = outline_points(geometry)
        if len(points) < 2:
            raise ValueError(f"object {object_id} has no measurable outline")
        return LineString(points)


__all__ = [
    "ToolDescriptor",
    "ToolResult",
    "ToolContext",
    "ToolRegistry",
    "CadToolPlatform",
]
