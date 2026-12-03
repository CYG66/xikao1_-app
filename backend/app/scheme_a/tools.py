"""Minimal, truthfully-registered CAD tool platform for Scheme A / A1.

Only tools with a real adapter are registered as ``available``.  The registry
does not wrap all 54 A0 drafts; unsupported capabilities are represented as
explicit ``unsupported`` descriptors so callers get a stable refusal.
"""

from __future__ import annotations

import hashlib
import hmac
import math
import secrets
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
from .contracts import CAD_ROLES, DEVICE_ROLE, TOOL_RESULT_SCHEMA, AcceptancePlan, SceneContext, utc_now_iso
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
    role: str | None = None
    authorization: str | None = None
    acceptance_plan: AcceptancePlan | None = None


class ToolRegistry:
    def __init__(
        self,
        authorizer: Callable[[ToolContext, str], bool] | None = None,
    ) -> None:
        self._descriptors: dict[str, ToolDescriptor] = {}
        self._adapters: dict[str, Callable[[dict[str, Any], ToolContext], dict[str, Any]]] = {}
        self._authorizer = authorizer

    def set_authorizer(self, authorizer: Callable[[ToolContext, str], bool]) -> None:
        self._authorizer = authorizer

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

    def _restore(self, context: ToolContext, snapshot: dict[str, Any] | None) -> None:
        if context.workspace is not None and snapshot is not None:
            context.workspace.restore(snapshot)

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
        if self._authorizer is None or not self._authorizer(context, role):
            return ToolResult(
                tool_id=tool_id,
                status="rejected",
                error_code="ROLE_NOT_AUTHORIZED",
                message="tool role was not issued by the trusted scheduling context",
                elapsed_ms=(time.perf_counter() - started) * 1000.0,
                permission_scope=descriptor.permission_scope,
                side_effects=descriptor.side_effects,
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
        if context.project_id != context.scene.project_id:
            return ToolResult(
                tool_id=tool_id,
                status="rejected",
                error_code="ROLE_NOT_AUTHORIZED",
                message="tool context project and scene project do not agree",
                elapsed_ms=(time.perf_counter() - started) * 1000.0,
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
        workspace_snapshot = context.workspace.snapshot() if context.workspace is not None else None
        try:
            payload = adapter(params, context)
        except PermissionError as exc:
            self._restore(context, workspace_snapshot)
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
            self._restore(context, workspace_snapshot)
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
            self._restore(context, workspace_snapshot)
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
            self._restore(context, workspace_snapshot)
            return ToolResult(
                tool_id=tool_id,
                status="error",
                error_code="TIMEOUT",
                message=(
                    f"adapter exceeded {descriptor.timeout_ms} ms; "
                    "workspace mutation rolled back; hard interruption is not available"
                ),
                elapsed_ms=elapsed,
                scene_version=context.scene.version_id,
                geometry_hash=context.scene.geometry_hash,
            )
        max_objects = descriptor.resource_budget.get("max_output_objects")
        output_count = len(payload.get("result", {}).get("geometries") or payload.get("result", {}).get("objects") or [])
        if isinstance(max_objects, int) and output_count > max_objects:
            self._restore(context, workspace_snapshot)
            return ToolResult(
                tool_id=tool_id,
                status="rejected",
                error_code="RESOURCE_BUDGET_EXCEEDED",
                message=f"adapter returned {output_count} objects, budget {max_objects}",
                elapsed_ms=elapsed,
            )
        output_error = _validate_output(descriptor.output_schema, payload.get("result") or {})
        if output_error:
            self._restore(context, workspace_snapshot)
            return ToolResult(
                tool_id=tool_id,
                status="error",
                error_code="INVALID_OUTPUT",
                message=output_error,
                elapsed_ms=elapsed,
            )
        evidence = payload.pop("evidence", None)
        if evidence is not None and not isinstance(evidence, EvidenceRecord):
            self._restore(context, workspace_snapshot)
            return ToolResult(
                tool_id=tool_id,
                status="error",
                error_code="INVALID_OUTPUT",
                message="tool evidence must be an EvidenceRecord issued by the adapter",
                elapsed_ms=elapsed,
            )
        if isinstance(evidence, EvidenceRecord):
            evidence = context.ledger.issue(evidence).model_dump(mode="json")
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
    return _validate_schema_value(schema, params, "params", reject_unknown=True)


def _validate_schema_value(
    spec: dict[str, Any],
    value: Any,
    name: str,
    *,
    reject_unknown: bool,
) -> str | None:
    expected_type = str(spec.get("type") or "")
    if expected_type == "object":
        if not isinstance(value, dict):
            return f"{name} expects object"
        properties = spec.get("properties") or {}
        required = spec.get("required") or []
        missing = [item for item in required if item not in value]
        if missing:
            return f"{name} missing required fields: {missing}"
        if reject_unknown and properties:
            unknown = sorted(set(value) - set(properties))
            if unknown:
                return f"{name} has unknown fields: {unknown}"
        for key, child in value.items():
            child_spec = properties.get(key)
            if not isinstance(child_spec, dict):
                continue
            error = _validate_schema_value(
                child_spec, child, f"{name}.{key}", reject_unknown=reject_unknown
            )
            if error:
                return error
        return None
    if expected_type == "array":
        if not isinstance(value, list):
            return f"{name} expects array"
        if "minItems" in spec and len(value) < int(spec["minItems"]):
            return f"{name} needs at least {spec['minItems']} items"
        if "maxItems" in spec and len(value) > int(spec["maxItems"]):
            return f"{name} exceeds {spec['maxItems']} items"
        item_spec = spec.get("items")
        if isinstance(item_spec, dict):
            for index, item in enumerate(value):
                error = _validate_schema_value(
                    item_spec, item, f"{name}[{index}]", reject_unknown=reject_unknown
                )
                if error:
                    return error
        return None
    if expected_type == "string":
        if not isinstance(value, str):
            return f"{name} expects string"
        if "minLength" in spec and len(value) < int(spec["minLength"]):
            return f"{name} is too short"
        pattern = spec.get("pattern")
        if pattern:
            import re

            if re.fullmatch(str(pattern), value) is None:
                return f"{name} does not match {pattern}"
        return None
    if expected_type == "boolean":
        if not isinstance(value, bool):
            return f"{name} expects boolean"
        return None
    if expected_type == "integer":
        if isinstance(value, bool) or not isinstance(value, int):
            return f"{name} expects integer"
    elif expected_type == "number":
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return f"{name} expects number"
        if not math.isfinite(float(value)):
            return f"{name} must be finite"
    elif expected_type:
        return f"{name} has unsupported schema type {expected_type}"
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in spec and float(value) < float(spec["minimum"]):
            return f"{name} is below minimum {spec['minimum']}"
        if "maximum" in spec and float(value) > float(spec["maximum"]):
            return f"{name} exceeds maximum {spec['maximum']}"
    return None


def _validate_output(schema: dict[str, Any], result: dict[str, Any]) -> str | None:
    if not isinstance(result, dict):
        return "tool result must be an object"
    return _validate_schema_value(schema, result, "result", reject_unknown=False)


class CadToolPlatform:
    """Owns the registry and the real adapters over existing CAD modules."""

    def __init__(self, *, store: Any, scene_service: SceneContextService | None = None) -> None:
        self.store = store
        self.scene_service = scene_service or SceneContextService(store)
        self._role_secret = secrets.token_bytes(32)
        self.registry = ToolRegistry(authorizer=self._authorize_role)
        self._install()
        from .a2_tools import install_a2_tools
        install_a2_tools(self)

    def _role_payload(self, context: ToolContext, role: str) -> str:
        return "|".join(
            [
                role,
                context.project_id,
                context.scene.version_id,
                context.scene.scene_revision,
                context.scene.geometry_hash,
                str(context.scene.candidate_revision),
            ]
        )

    def _authorize_role(self, context: ToolContext, role: str) -> bool:
        if context.role != role or not context.authorization:
            return False
        expected = hmac.new(
            self._role_secret,
            self._role_payload(context, role).encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        return hmac.compare_digest(expected, context.authorization)

    def issue_context(
        self,
        project_id: str,
        *,
        role: str,
        workspace: CandidateWorkspace | None = None,
        ledger: EvidenceLedger | None = None,
        acceptance_plan: AcceptancePlan | None = None,
        version_id: str | None = None,
        include_draft: bool = False,
    ) -> ToolContext:
        if workspace is not None and workspace.project_id != project_id:
            raise PermissionError("workspace belongs to a different project")
        scene = (
            workspace.scene()
            if workspace is not None
            else self.scene_service.get_scene(
                project_id, version_id=version_id, include_draft=include_draft
            )
        )
        context = ToolContext(
            project_id=project_id,
            scene=scene,
            workspace=workspace,
            ledger=ledger if ledger is not None else EvidenceLedger(),
            role=role,
            acceptance_plan=acceptance_plan,
        )
        context.authorization = hmac.new(
            self._role_secret,
            self._role_payload(context, role).encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        return context

    def context(
        self,
        project_id: str,
        *,
        version_id: str | None = None,
        include_draft: bool = False,
        workspace: CandidateWorkspace | None = None,
        ledger: EvidenceLedger | None = None,
        role: str = "generator",
        acceptance_plan: AcceptancePlan | None = None,
    ) -> ToolContext:
        return self.issue_context(
            project_id,
            role=role,
            workspace=workspace,
            ledger=ledger,
            acceptance_plan=acceptance_plan,
            version_id=version_id,
            include_draft=include_draft,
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
                        "selected_object_ids": {
                            "type": "array",
                            "items": {"type": "string", "minLength": 1},
                        },
                        "include_draft": {"type": "boolean"},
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
                        "start": {
                            "type": "object",
                            "properties": {
                                "x": {"type": "number"},
                                "y": {"type": "number"},
                            },
                            "required": ["x", "y"],
                        },
                        "end": {
                            "type": "object",
                            "properties": {
                                "x": {"type": "number"},
                                "y": {"type": "number"},
                            },
                            "required": ["x", "y"],
                        },
                        "label": {"type": "string", "maxLength": 200},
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
                        "center": {
                            "type": "object",
                            "properties": {
                                "x": {"type": "number"},
                                "y": {"type": "number"},
                            },
                            "required": ["x", "y"],
                        },
                        "radius_mm": {"type": "number", "minimum": 0.000001},
                        "label": {"type": "string", "maxLength": 200},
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
                        "geometry_ids": {
                            "type": "array",
                            "items": {"type": "integer", "minimum": 1},
                            "minItems": 1,
                        },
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
                        "object_id": {"type": "string", "pattern": "[A-Za-z0-9_.:-]+"},
                        "tolerance_mm": {"type": "number", "minimum": 0.0},
                    },
                    "required": ["object_id"],
                },
                output_schema={
                    "type": "object",
                    "properties": {"radius_mm": {"type": "number"}},
                    "required": ["radius_mm"],
                },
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
                        "object_id": {"type": "string", "pattern": "[A-Za-z0-9_.:-]+"},
                        "tolerance_mm": {"type": "number", "minimum": 0.0},
                    },
                    "required": ["object_id"],
                },
                output_schema={
                    "type": "object",
                    "properties": {"length_mm": {"type": "number"}},
                    "required": ["length_mm"],
                },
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
                capability="measure exact minimum 2D distance between two supported objects",
                input_schema={
                    "type": "object",
                    "properties": {
                        "object_a": {"type": "string", "pattern": "[A-Za-z0-9_.:-]+"},
                        "object_b": {"type": "string", "pattern": "[A-Za-z0-9_.:-]+"},
                        "tolerance_mm": {"type": "number", "minimum": 0.0},
                    },
                    "required": ["object_a", "object_b"],
                },
                output_schema={
                    "type": "object",
                    "properties": {
                        "distance_mm": {"type": "number"},
                        "semantic": {"type": "string"},
                        "certified": {"type": "boolean"},
                    },
                    "required": ["distance_mm", "semantic", "certified"],
                },
                applicable_object_types=["line", "circle"],
                precision={"units": "mm", "method": "analytic_or_exact_vertices"},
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
                        "candidate_id": {"type": "string", "pattern": "[A-Za-z0-9_.:-]+"},
                        "acceptance_plan_id": {"type": "string", "pattern": "[A-Za-z0-9_.:-]+"},
                        "expected_geometry_hash": {"type": "string", "minLength": 16},
                        "expected_scene_revision": {"type": "string", "minLength": 8},
                        "expected_candidate_revision": {"type": "integer", "minimum": 0},
                        "expected_head_variant_id": {"type": "string"},
                    },
                    "required": [
                        "candidate_id",
                        "acceptance_plan_id",
                        "expected_geometry_hash",
                        "expected_scene_revision",
                        "expected_candidate_revision",
                    ],
                },
                output_schema={
                    "type": "object",
                    "properties": {"variant": {"type": "object"}},
                    "required": ["variant"],
                },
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
    def _scene_scope_version(self, context: ToolContext, requested: str | None) -> str:
        """Allow only the current candidate or its base version."""
        current = context.scene.version_id
        base = context.scene.native_version_id
        allowed = {item for item in (current, base) if item}
        version = str(requested) if requested else current
        if version not in allowed:
            raise PermissionError(
                "scene query cannot cross the current candidate/base version scope"
            )
        return version

    def _scene_get(self, params: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        project_id = str(params["project_id"])
        if project_id != context.project_id:
            raise PermissionError("scene query cannot cross the current project scope")
        version_id = self._scene_scope_version(context, params.get("version_id"))
        selected = list(
            dict.fromkeys(str(item) for item in (params.get("selected_object_ids") or []))
        )
        if version_id == context.scene.version_id:
            # Never re-resolve a candidate version from the persisted store: the
            # live candidate exists only in the server-owned workspace.  Using
            # store lookup here would silently return the empty/base scene.
            scene = context.scene
        else:
            scene = self.scene_service.get_scene(
                project_id,
                version_id=version_id,
                selected_object_ids=selected,
                include_draft=bool(params.get("include_draft", False)),
            )
        native_ids = [str(item) for item in scene.native_geometry_ids]
        logical_ids = [str(item) for item in scene.logical_object_ids]
        known_ids = set(native_ids) | set(logical_ids)
        missing = [item for item in selected if item not in known_ids]
        if missing:
            raise KeyError("selected object is not present in this scene: " + ", ".join(missing))

        # A selected query counts exactly the selected identities.  An unscoped
        # query counts native geometries only; scene.objects also carries logical
        # object refs and must never be used as a physical geometry count.
        if selected:
            counted_ids = list(selected)
            semantic = "authoritative_selected_identity_count"
        else:
            counted_ids = list(native_ids)
            semantic = "authoritative_scene_native_geometry_count"

        evidence = make_evidence(
            evidence_type="measurement",
            tool_id="scene.get",
            capability="scene.get",
            object_ids=selected,
            object_roles=["counted"] * len(selected),
            scene=scene,
            property_name="geometry_count",
            actual_value=float(len(counted_ids)),
            unit="count",
            error_bound_mm=0.0,
            semantic=semantic,
            payload={
                "version_id": scene.version_id,
                "scene_revision": scene.scene_revision,
                "geometry_hash": scene.geometry_hash,
                "counted_ids": counted_ids,
                "selected_object_ids": selected,
                "native_geometry_ids": native_ids,
                "logical_object_ids": logical_ids,
            },
            status="observed",
            executed_at=utc_now_iso(),
        )
        return {
            "result": {
                "scene": scene.model_dump(mode="json"),
                "counts": {
                    "native_geometry_count": len(native_ids),
                    "logical_object_count": len(logical_ids),
                    "selected_count": len(selected),
                    "counted_count": len(counted_ids),
                    "count_scope": "selected" if selected else "scene_native_geometry",
                },
                "counted_object_ids": counted_ids,
            },
            "evidence": evidence,
        }

    def _scene_get_object(self, params: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        project_id = str(params["project_id"])
        if project_id != context.project_id:
            raise PermissionError("object query cannot cross the current project scope")
        version_id = self._scene_scope_version(context, params.get("version_id"))
        result = self.scene_service.get_object(
            project_id,
            str(params["object_id"]),
            object_type=params.get("object_type"),
            version_id=version_id,
        )
        if result.get("status") != "found":
            raise KeyError(f"object {params['object_id']} was not found in this version")
        scene = self.scene_service.get_scene(project_id, version_id=version_id)
        evidence = make_evidence(
            evidence_type="measurement",
            tool_id="scene.get_object",
            capability="scene.get_object",
            object_ids=[str(params["object_id"])],
            object_roles=["target"],
            scene=scene,
            property_name="geometry_exists",
            actual_value=1.0,
            unit="count",
            error_bound_mm=0.0,
            semantic="authoritative_object_existence",
            payload={"object_id": str(params["object_id"]), "object_type": params.get("object_type")},
            status="observed",
            executed_at=utc_now_iso(),
        )
        return {"result": result, "evidence": evidence}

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
            capability=str(operation["tool_id"]),
            object_ids=geometry_ids,
            object_roles=["created"] * len(geometry_ids),
            scene=scene,
            property_name=None,
            actual_value=None,
            unit="count",
            error_bound_mm=None,
            semantic="construction_execution",
            payload={
                "operation": operation,
                "geometry_hash": geometry_evidence_hash(workspace.geometries),
                "geometry_ids": geometry_ids,
                "reported_geometry_count": len(result.get("geometries") or []),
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
        if not math.isfinite(radius) or radius <= 0:
            raise ValueError("circle radius is not a finite positive value")
        tolerance = self._requested_tolerance(params)
        evidence = make_evidence(
            evidence_type="measurement",
            tool_id="measure.radius",
            capability="measure.radius",
            object_ids=[str(params["object_id"])],
            object_roles=["target"],
            scene=context.scene,
            property_name="radius_mm",
            actual_value=radius,
            unit="mm",
            tolerance_mm=tolerance,
            error_bound_mm=1e-9,
            semantic="circle_radius",
            payload={"measurement": measured, "certified": True},
            status="observed",
            executed_at=utc_now_iso(),
        )
        return {
            "result": {
                "radius_mm": radius,
                "diameter_mm": radius * 2.0,
                "measurement": measured,
                "certified": True,
                "error_bound_mm": 1e-9,
            },
            "evidence": evidence,
        }

    def _measure_length(self, params: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        geometry = self._resolve_geometry(context, str(params["object_id"]))
        measured = measure_geometry(geometry)
        if not measured:
            raise ValueError(f"object {params['object_id']} has no length measurement")
        length = None
        error = None
        semantic = ""
        certified = False
        if measured.get("kind") == "line":
            length = measured.get("length_mm")
            error = 1e-9
            semantic = "line_segment_length"
            certified = True
        elif measured.get("kind") == "arc":
            sweep = abs(float(measured.get("sweep_deg") or 0.0))
            length = math.radians(sweep) * float(measured["radius_mm"])
            error = 1e-9
            semantic = "arc_length"
            certified = True
        elif measured.get("kind") == "outline":
            if measured.get("exact_length_mm") is not None:
                length = measured["exact_length_mm"]
                error = 0.0
                semantic = "exact_composite_length"
                certified = True
            else:
                precision = measured.get("precision") or {}
                points = measured.get("points_mm") or []
                if precision.get("certified") is True and len(points) >= 2:
                    length = sum(
                        math.dist(points[index], points[index + 1])
                        for index in range(len(points) - 1)
                    )
                    error = float(precision.get("length_error_bound_mm") or 0.0)
                    semantic = "exact_vertex_polyline_length"
                    certified = True
        if length is None or not certified:
            raise ValueError(
                f"object {params['object_id']} length is not certifiable for this geometry"
            )
        if not math.isfinite(float(length)) or float(length) < 0:
            raise ValueError("measured length is not a finite non-negative value")
        tolerance = self._requested_tolerance(params)
        evidence = make_evidence(
            evidence_type="measurement",
            tool_id="measure.length",
            capability="measure.length",
            object_ids=[str(params["object_id"])],
            object_roles=["target"],
            scene=context.scene,
            property_name="length_mm",
            actual_value=float(length),
            unit="mm",
            tolerance_mm=tolerance,
            error_bound_mm=float(error),
            semantic=semantic,
            payload={"measurement": measured, "certified": True, "error_bound_mm": error},
            status="observed",
            executed_at=utc_now_iso(),
        )
        return {
            "result": {
                "length_mm": float(length),
                "measurement": measured,
                "certified": True,
                "error_bound_mm": float(error),
                "semantic": semantic,
            },
            "evidence": evidence,
        }

    def _measure_distance(self, params: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        first_id = str(params["object_a"])
        second_id = str(params["object_b"])
        first = self._resolve_geometry(context, first_id)
        second = self._resolve_geometry(context, second_id)
        distance, semantic, error = self._exact_distance(first, second)
        if distance is None:
            raise ValueError(
                "distance is not certifiable for the requested geometry pair; "
                "use a supported exact pair or treat it as unsupported"
            )
        if not math.isfinite(float(distance)):
            raise ValueError("measured distance is not finite")
        tolerance = self._requested_tolerance(params)
        evidence = make_evidence(
            evidence_type="measurement",
            tool_id="measure.distance",
            capability="measure.distance",
            object_ids=[first_id, second_id],
            object_roles=["object_a", "object_b"],
            scene=context.scene,
            property_name="distance_mm",
            actual_value=distance,
            unit="mm",
            tolerance_mm=tolerance,
            error_bound_mm=float(error),
            semantic=semantic,
            payload={
                "semantic": semantic,
                "distance_mm": distance,
                "certified": True,
                "error_bound_mm": error,
            },
            status="observed",
            executed_at=utc_now_iso(),
        )
        return {
            "result": {
                "distance_mm": distance,
                "semantic": semantic,
                "certified": True,
                "error_bound_mm": float(error),
            },
            "evidence": evidence,
        }

    def _requested_tolerance(self, params: dict[str, Any]) -> float:
        if "tolerance_mm" not in params:
            return DEFAULT_TOLERANCE_MM
        value = float(params["tolerance_mm"])
        if not math.isfinite(value) or value < 0:
            raise ValueError("tolerance_mm must be finite and non-negative")
        return value

    def _exact_distance(
        self, first: dict[str, Any], second: dict[str, Any]
    ) -> tuple[float | None, str, float]:
        a = str(first.get("type") or "")
        b = str(second.get("type") or "")
        if a not in {"circle", "line"} or b not in {"circle", "line"}:
            return None, "unsupported_geometry_pair", 0.0
        for geometry in (first, second):
            kind = str(geometry.get("type") or "")
            if kind == "circle":
                center = geometry.get("center") or {}
                radius = geometry.get("radius")
                if not isinstance(center, dict) or not isinstance(radius, (int, float)):
                    return None, "invalid_circle_geometry", 0.0
                if not math.isfinite(float(radius)) or float(radius) <= 0:
                    return None, "invalid_circle_geometry", 0.0
                if not all(
                    isinstance(center.get(axis), (int, float))
                    and math.isfinite(float(center[axis]))
                    for axis in ("x", "y")
                ):
                    return None, "invalid_circle_geometry", 0.0
            elif kind == "line":
                for key in ("start", "end"):
                    point = geometry.get(key) or {}
                    if not isinstance(point, dict) or not all(
                        isinstance(point.get(axis), (int, float))
                        and math.isfinite(float(point[axis]))
                        for axis in ("x", "y")
                    ):
                        return None, "invalid_line_geometry", 0.0
        if a == "circle" and b == "circle":
            c1 = first.get("center") or {}
            c2 = second.get("center") or {}
            center_distance = math.dist(
                (float(c1.get("x") or 0.0), float(c1.get("y") or 0.0)),
                (float(c2.get("x") or 0.0), float(c2.get("y") or 0.0)),
            )
            net = center_distance - float(first.get("radius") or 0.0) - float(second.get("radius") or 0.0)
            return net, "circle_boundary_net_distance", 1e-9
        if {a, b} == {"circle", "line"}:
            circle = first if a == "circle" else second
            line = second if a == "circle" else first
            center = circle.get("center") or {}
            start = line.get("start") or {}
            end = line.get("end") or {}
            base = self._point_segment_distance(
                (float(center.get("x") or 0.0), float(center.get("y") or 0.0)),
                (float(start.get("x") or 0.0), float(start.get("y") or 0.0)),
                (float(end.get("x") or 0.0), float(end.get("y") or 0.0)),
            )
            return base - float(circle.get("radius") or 0.0), "circle_boundary_to_line_net_distance", 1e-9
        if a == "line" and b == "line":
            if LineString is None:
                return None, "shapely_unavailable", 0.0
            start = first.get("start") or {}
            end = first.get("end") or {}
            other_start = second.get("start") or {}
            other_end = second.get("end") or {}
            distance = float(
                LineString(
                    [
                        (float(start.get("x") or 0.0), float(start.get("y") or 0.0)),
                        (float(end.get("x") or 0.0), float(end.get("y") or 0.0)),
                    ]
                ).distance(
                    LineString(
                        [
                            (float(other_start.get("x") or 0.0), float(other_start.get("y") or 0.0)),
                            (float(other_end.get("x") or 0.0), float(other_end.get("y") or 0.0)),
                        ]
                    )
                )
            )
            return distance, "line_segment_min_distance", 1e-9
        return None, "unsupported_geometry_pair", 0.0

    def _point_segment_distance(
        self,
        point: tuple[float, float],
        start: tuple[float, float],
        end: tuple[float, float],
    ) -> float:
        sx, sy = start
        ex, ey = end
        px, py = point
        dx, dy = ex - sx, ey - sy
        if dx == 0.0 and dy == 0.0:
            return math.dist(point, start)
        t = ((px - sx) * dx + (py - sy) * dy) / (dx * dx + dy * dy)
        t = max(0.0, min(1.0, t))
        return math.hypot(px - (sx + t * dx), py - (sy + t * dy))

    def _version_diff(self, params: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        project_id = str(params["project_id"])
        if project_id != context.project_id:
            raise PermissionError("version diff cannot cross the current project scope")
        result = self.scene_service.diff_versions(
            project_id,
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
        workspace = context.workspace
        if workspace is None:
            raise PermissionError("transaction requires a server-owned candidate workspace")
        plan = context.acceptance_plan
        if plan is None:
            raise PermissionError("transaction requires the verified acceptance plan")
        if plan.project_id != workspace.project_id or plan.project_id != context.project_id:
            raise PermissionError("acceptance plan project does not match the server workspace")
        if plan.candidate_id != workspace.candidate_id:
            raise PermissionError("acceptance plan candidate does not match the server workspace")
        if str(params.get("candidate_id")) != workspace.candidate_id:
            raise ValueError("transaction candidate id does not match the server workspace")
        if str(params.get("acceptance_plan_id")) != plan.acceptance_plan_id:
            raise ValueError("transaction acceptance plan id does not match the verified plan")
        scene = workspace.scene()
        if plan.scene_version != scene.version_id:
            raise ValueError("acceptance plan version does not match the server workspace")
        if plan.scene_revision != scene.scene_revision:
            raise ValueError("acceptance plan scene revision does not match the server workspace")
        if plan.geometry_hash != scene.geometry_hash:
            raise ValueError("acceptance plan geometry hash does not match the server workspace")
        if plan.candidate_revision != scene.candidate_revision:
            raise ValueError("acceptance plan candidate revision does not match the server workspace")
        if str(params.get("expected_geometry_hash")) != scene.geometry_hash:
            raise ValueError("transaction geometry hash does not match the server workspace")
        if str(params.get("expected_scene_revision")) != scene.scene_revision:
            raise ValueError("transaction scene revision does not match the server workspace")
        expected_revision = params.get("expected_candidate_revision")
        if (
            not isinstance(expected_revision, int)
            or isinstance(expected_revision, bool)
            or expected_revision != scene.candidate_revision
        ):
            raise ValueError("transaction candidate revision does not match the server workspace")
        expected_head = params.get("expected_head_variant_id")
        if expected_head is not None and not isinstance(expected_head, str):
            raise ValueError("transaction expected head variant id must be a string")
        enforce_head = isinstance(expected_head, str)

        from .acceptance import AcceptanceVerifier

        summary = AcceptanceVerifier().acceptance_summary(
            plan=plan, scene=scene, ledger=context.ledger
        )
        if summary.get("status") != "passed":
            raise ValueError("transaction refused: server-side acceptance is not passed")
        candidate = workspace.artifact(
            ledger=context.ledger, acceptance_plan=plan, status="verified"
        )
        geometries = list(candidate.geometries)
        if not geometries:
            raise ValueError("transaction refused: candidate has no geometry")
        if geometry_evidence_hash(geometries) != candidate.geometry_hash:
            raise ValueError("transaction refused: candidate geometry hash is not stable")
        construction_record = dict(candidate.construction_record)
        assertions = construction_record.get("assertions")
        if not isinstance(assertions, dict) or assertions.get("ok") is not True:
            raise ValueError(
                "transaction refused: construction assertions are not verified; "
                "feasibility is not fabricated"
            )
        feasibility = construction_record.get("feasibility")
        if not isinstance(feasibility, dict) or feasibility.get("ok") is not True:
            raise ValueError(
                "transaction refused: feasibility is not a verified server result"
            )
        constraint_solve = construction_record.get("constraint_solve")
        if (
            not isinstance(constraint_solve, dict)
            or constraint_solve.get("verified") is not True
        ):
            raise ValueError(
                "transaction refused: constraint solve is not a verified server result"
            )
        construction_record["acceptance_summary"] = summary
        result = persist_candidate_variant(
            project_id=candidate.project_id,
            name=f"Scheme A candidate {candidate.candidate_id[-8:]}",
            geometries=geometries,
            rationale="Scheme A A1 verified candidate",
            assessment={
                "feasibility": feasibility,
                "constraint_solve": constraint_solve,
                "source": "scheme_a_a1",
            },
            add_variant=self.store.add_variant,
            get_project=self.store.get,
            parent_variant_id=candidate.base_version_id,
            logical_objects=candidate.logical_objects,
            topology=candidate.topology,
            construction_record=construction_record,
            acceptance_summary=summary,
            execution_context={
                "scheme_a_candidate_id": candidate.candidate_id,
                "scheme_a_candidate_revision": candidate.candidate_revision,
                "scheme_a_scene_version": candidate.scene_version,
                "scheme_a_scene_revision": summary.get("scene_revision"),
                "scheme_a_geometry_hash": candidate.geometry_hash,
                "scheme_a_acceptance_plan_id": plan.acceptance_plan_id,
                "scheme_a_acceptance_sha256": hashlib.sha256(
                    str(sorted(summary.items())).encode("utf-8")
                ).hexdigest(),
            },
            expected_head_variant_id=expected_head,
            enforce_parent_head=enforce_head,
        )
        if not result.get("ok"):
            raise ValueError(str(result.get("message") or "candidate commit was rejected"))
        if result.get("persisted") is not True:
            raise RuntimeError("candidate store did not confirm a durable write")
        variant = result.get("variant") or {}
        if geometry_evidence_hash(variant.get("geometries") or []) != candidate.geometry_hash:
            raise RuntimeError("committed variant geometry does not match the verified candidate")
        evidence = make_evidence(
            evidence_type="commit",
            tool_id="transaction.persist_candidate",
            object_ids=[],
            scene=context.scene,
            capability="transaction.persist_candidate",
            payload={
                "candidate_id": candidate.candidate_id,
                "candidate_revision": candidate.candidate_revision,
                "acceptance_plan_id": plan.acceptance_plan_id,
                "variant_id": variant.get("id"),
                "write_receipt": result.get("write_receipt"),
                "geometry_hash": candidate.geometry_hash,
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
