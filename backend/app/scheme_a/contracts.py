"""Versioned data contracts for Scheme A / A1.

Design invariants
-----------------
* These models are *interfaces*, not a second drawing authority.  Geometry,
  logical objects and versions remain owned by ``CreativeProjectStore`` and the
  existing construction/measurement modules.
* Every contract has an explicit ``schema_version``.  Unknown versions are
  rejected rather than silently upgraded.
* A task contract can describe CAD work only.  It cannot authorize a physical
  device action.  Device authorization is a separate, explicitly signed concern.
* A candidate is an isolated proposal.  Nothing here persists a candidate; the
  transaction role and the existing commit boundary do that.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

SCENE_SCHEMA = "cad.scene-context.v1"
TASK_SCHEMA = "cad.task-contract.v1"
OPERATION_SCHEMA = "cad.operation.v1"
ACCEPTANCE_PLAN_SCHEMA = "cad.acceptance-plan.v1"
EVIDENCE_SCHEMA = "cad.evidence.v1"
CANDIDATE_SCHEMA = "cad.candidate-artifact.v1"
TOOL_RESULT_SCHEMA = "cad.tool-result.v1"

DEFAULT_TOLERANCE_MM = 0.5
# Kept as an import-compatible alias.  It is a default precision, not a floor:
# an explicit stricter user tolerance must never be widened.
MIN_TOLERANCE_MM = DEFAULT_TOLERANCE_MM
SUPPORTED_UNITS = {"mm"}

SubtaskKind = Literal[
    "create",
    "edit",
    "query",
    "measure",
    "clarify",
    "unsupported",
]

TaskState = Literal[
    "planned",
    "ready",
    "running",
    "blocked",
    "unsupported",
    "done",
    "failed",
]

ObligationStatus = Literal[
    "pending",
    "verified",
    "failed",
    "unverified",
    "unknown",
    "stale",
]

CAD_ROLES = {"generator", "verifier", "transaction"}
DEVICE_ROLE = "device"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _no_device_tool(tool_id: str) -> None:
    lowered = tool_id.strip().lower()
    if lowered.startswith(("device.", "robot.", "rover.", "motion.")):
        raise ValueError(
            "CAD task contracts cannot contain physical device tools; "
            "device execution requires a separate authorization boundary"
        )


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)


class SceneObjectRef(_StrictModel):
    """One queryable identity in the authority chain."""

    object_id: str = Field(min_length=1, max_length=128)
    object_type: Literal["geometry", "logical_object", "selection"] = "geometry"
    geometry_type: str | None = Field(default=None, max_length=64)
    native_geometry_ids: list[int] = Field(default_factory=list)
    logical_object_id: str | None = Field(default=None, max_length=128)
    authority: Literal[
        "native_geometry",
        "logical_object",
        "exact_member",
        "derived_preview",
        "selection",
    ] = "native_geometry"
    metadata: dict[str, Any] = Field(default_factory=dict)


class SceneContext(_StrictModel):
    """Read-only, version-bound view of one project version.

    ``candidate_id`` is empty for the base workspace before the first commit.
    A draft candidate is never returned as an accepted scene unless the caller
    explicitly asks for it and supplies the candidate id.
    """

    schema_version: Literal["cad.scene-context.v1"] = SCENE_SCHEMA
    project_id: str = Field(min_length=1, max_length=128)
    version_id: str = Field(min_length=1, max_length=128)
    candidate_id: str | None = Field(default=None, max_length=128)
    candidate_revision: int = Field(default=0, ge=0)
    native_version_id: str | None = Field(default=None, max_length=128)
    scene_revision: str = Field(min_length=8, max_length=128)
    geometry_hash: str = Field(min_length=16, max_length=128)
    logical_object_ids: list[str] = Field(default_factory=list)
    native_geometry_ids: list[int] = Field(default_factory=list)
    source_mapping: dict[str, Any] = Field(default_factory=dict)
    selected_object_ids: list[str] = Field(default_factory=list)
    active_constraints: list[dict[str, Any]] = Field(default_factory=list)
    effective_requirements: dict[str, Any] = Field(default_factory=dict)
    coordinate_system: dict[str, Any] = Field(
        default_factory=lambda: {
            "name": "drawing_xy",
            "origin": "drawing_origin",
            "x_axis": "right",
            "y_axis": "up",
            "z_axis": "out_of_plane",
        }
    )
    units: Literal["mm"] = "mm"
    candidate_state: Literal["accepted", "draft", "empty", "unknown"] = "unknown"
    authority_chain: list[dict[str, Any]] = Field(default_factory=list)
    objects: list[SceneObjectRef] = Field(default_factory=list)

    @field_validator("units")
    @classmethod
    def _units_must_be_mm(cls, value: str) -> str:
        if value not in SUPPORTED_UNITS:
            raise ValueError("A1 scene authority is millimetre based; units must be 'mm'")
        return value

    def object_ids_by_type(self, object_type: str) -> list[str]:
        return [item.object_id for item in self.objects if item.object_type == object_type]

    def find_object(self, object_id: str) -> SceneObjectRef | None:
        return next((item for item in self.objects if item.object_id == object_id), None)


class TaskScope(_StrictModel):
    project_id: str = Field(min_length=1, max_length=128)
    version_id: str | None = Field(default=None, max_length=128)
    object_ids: list[str] = Field(default_factory=list)
    layer_ids: list[int] = Field(default_factory=list)
    region: dict[str, Any] | None = None


class ExpectedResult(_StrictModel):
    """What the generator expects, not proof that it happened."""

    summary: str = Field(min_length=1, max_length=500)
    geometry_types: list[str] = Field(default_factory=list)
    expected_count: int | None = Field(default=None, ge=0)
    units: Literal["mm"] = "mm"
    attributes: dict[str, Any] = Field(default_factory=dict)


class OperationSpec(_StrictModel):
    """A deterministic CAD operation request.

    Contract-level fields make the change reviewable before execution.  The
    actual geometry semantics remain in the existing construction/edit modules.
    """

    schema_version: Literal["cad.operation.v1"] = OPERATION_SCHEMA
    operation_id: str = Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$")
    tool_id: str = Field(min_length=1, max_length=128)
    parameters: dict[str, Any] = Field(default_factory=dict)
    units: Literal["mm"] = "mm"
    input_refs: list[str] = Field(default_factory=list)
    output_ref: str | None = Field(default=None, max_length=128)
    depends_on: list[str] = Field(default_factory=list)
    preconditions: list[str] = Field(default_factory=list)
    expected_change_scope: list[str] = Field(default_factory=list)
    protected_object_ids: list[str] = Field(default_factory=list)

    @field_validator("tool_id")
    @classmethod
    def _reject_device_tool(cls, value: str) -> str:
        _no_device_tool(value)
        return value

    @model_validator(mode="after")
    def _dependency_self_check(self) -> "OperationSpec":
        if self.operation_id in self.depends_on:
            raise ValueError("an operation cannot depend on itself")
        return self


class Subtask(_StrictModel):
    subtask_id: str = Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$")
    kind: SubtaskKind
    source_text: str = Field(min_length=1, max_length=4000)
    scope: TaskScope
    target_object_ids: list[str] = Field(default_factory=list)
    depends_on: list[str] = Field(default_factory=list)
    expected: ExpectedResult
    evidence_required: list[str] = Field(default_factory=list)
    state: TaskState = "planned"
    operations: list[OperationSpec] = Field(default_factory=list)
    acceptance_plan_id: str | None = Field(default=None, max_length=128)
    unsupported_reason: str | None = Field(default=None, max_length=1000)
    clarification_question: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def _kind_requirements(self) -> "Subtask":
        if self.kind == "create" and not any(
            op.tool_id.startswith("construct.") for op in self.operations
        ):
            raise ValueError("a create subtask needs at least one construct.* operation")
        if self.kind == "edit" and not any(
            op.tool_id.startswith("edit.") for op in self.operations
        ):
            raise ValueError("an edit subtask needs at least one edit.* operation")
        if self.kind == "measure" and not any(
            op.tool_id.startswith("measure.") for op in self.operations
        ):
            raise ValueError("a measure subtask needs at least one measure.* operation")
        if self.kind == "unsupported" and not self.unsupported_reason:
            raise ValueError("an unsupported subtask must state why it is unsupported")
        if self.kind == "clarify" and not self.clarification_question:
            raise ValueError("a clarify subtask must ask a concrete question")
        if self.kind in {"create", "edit"} and not self.operations:
            raise ValueError("create/edit subtasks require operations")
        return self


class TaskContract(_StrictModel):
    """Versioned task envelope.

    A single string is never enough to describe the task: the contract carries
    one or more subtasks with independent source text and dependencies.
    """

    schema_version: Literal["cad.task-contract.v1"] = TASK_SCHEMA
    task_id: str = Field(min_length=1, max_length=128)
    source_text: str = Field(min_length=1, max_length=4000)
    source_turns: list[str] = Field(default_factory=list)
    project_id: str = Field(min_length=1, max_length=128)
    scene_version: str | None = Field(default=None, max_length=128)
    subtasks: list[Subtask] = Field(min_length=1)
    status: TaskState = "planned"
    device_authorization: bool = False
    allow_partial_delivery: bool = False
    effective_requirements: dict[str, Any] = Field(default_factory=dict)
    created_at: str = Field(default_factory=utc_now_iso)

    @field_validator("device_authorization")
    @classmethod
    def _never_authorize_device(cls, value: bool) -> bool:
        if value:
            raise ValueError(
                "a CAD task contract cannot authorize physical device execution; "
                "use a separate device authorization"
            )
        return value

    @model_validator(mode="after")
    def _graph_and_scope_check(self) -> "TaskContract":
        ids = [item.subtask_id for item in self.subtasks]
        if len(ids) != len(set(ids)):
            raise ValueError("subtask ids must be unique within a task contract")
        known = set(ids)
        for item in self.subtasks:
            missing = [dep for dep in item.depends_on if dep not in known]
            if missing:
                raise ValueError(f"subtask {item.subtask_id} depends on unknown {missing}")
            if item.scope.project_id != self.project_id:
                raise ValueError("subtask scope project_id must match the task project_id")
        # Deterministic cycle check (Kahn).
        graph = {item.subtask_id: list(item.depends_on) for item in self.subtasks}
        ready = [node for node, deps in graph.items() if not deps]
        visited: list[str] = []
        while ready:
            node = ready.pop(0)
            visited.append(node)
            for other, deps in graph.items():
                if node in deps:
                    deps.remove(node)
                    if not deps and other not in visited and other not in ready:
                        ready.append(other)
        if len(visited) != len(graph):
            raise ValueError("subtask dependency graph must be acyclic")
        return self

    @property
    def is_mixed(self) -> bool:
        kinds = {item.kind for item in self.subtasks}
        return "create" in kinds and "edit" in kinds

    def topo_order(self) -> list[Subtask]:
        by_id = {item.subtask_id: item for item in self.subtasks}
        ordered: list[Subtask] = []
        remaining = set(by_id)
        while remaining:
            progress = False
            for subtask in self.subtasks:
                task_id = subtask.subtask_id
                if task_id not in remaining:
                    continue
                if all(dep not in remaining for dep in subtask.depends_on):
                    ordered.append(subtask)
                    remaining.remove(task_id)
                    progress = True
            if not progress:
                raise ValueError("subtask dependency graph is not acyclic")
        return ordered


class AcceptanceRequirement(_StrictModel):
    """Independent acceptance input, not a generator completion claim.

    ``source_kind`` separates the user's wording from later history so an
    obligation can always be traced back.  ``unknown`` requirements exist to be
    refused, never to be silently marked as passed.
    """

    requirement_id: str = Field(min_length=1, max_length=128)
    source_text: str = Field(min_length=1, max_length=4000)
    source_kind: Literal["user", "history", "unknown"] = "user"
    object_ids: list[str] = Field(default_factory=list)
    property: Literal[
        "radius_mm",
        "diameter_mm",
        "length_mm",
        "distance_mm",
        "center_distance_mm",
        "boundary_distance_mm",
        "angle_deg",
        "width_mm",
        "height_mm",
        "area_mm2",
        "geometry_count",
        "geometry_exists",
        "center_x_mm",
        "center_y_mm",
        "start_x_mm",
        "start_y_mm",
        "end_x_mm",
        "end_y_mm",
        "constraint_residual",
    ]
    expected_value: float | None = None
    unit: Literal["mm", "count", "deg", "mm2"] = "mm"
    tolerance_mm: float = Field(default=DEFAULT_TOLERANCE_MM, ge=0.0)
    capability: str = Field(min_length=1, max_length=128)
    scene_version: str | None = Field(default=None, max_length=128)
    constraint_id: str | None = Field(default=None, max_length=128)

    @model_validator(mode="after")
    def _expected_matches_property(self) -> "AcceptanceRequirement":
        if self.property == "geometry_count":
            if self.expected_value is None or self.expected_value < 0:
                raise ValueError("geometry_count needs a non-negative expected value")
            if self.unit != "count":
                raise ValueError("geometry_count must use unit='count'")
        elif self.property == "geometry_exists":
            if self.unit != "count":
                raise ValueError("geometry_exists must use unit='count'")
        elif self.property == "area_mm2":
            if self.expected_value is None or self.expected_value < 0:
                raise ValueError("area_mm2 needs a non-negative expected value")
            if self.unit != "mm2":
                raise ValueError("area_mm2 must use unit='mm2'")
        elif self.property == "angle_deg":
            if self.expected_value is None or self.expected_value < 0:
                raise ValueError("angle_deg needs a non-negative expected value")
            if self.unit != "deg":
                raise ValueError("angle_deg must use unit='deg'")
        elif self.property == "constraint_residual":
            if self.expected_value is None or self.expected_value < 0:
                raise ValueError("constraint_residual needs a non-negative expected value")
            if self.unit not in {"mm", "deg"}:
                raise ValueError("constraint_residual must use unit='mm' or 'deg'")
            if not self.constraint_id:
                raise ValueError("constraint_residual requires constraint_id")
        elif self.property in {
            "center_x_mm", "center_y_mm",
            "start_x_mm", "start_y_mm", "end_x_mm", "end_y_mm",
        }:
            if self.expected_value is None:
                raise ValueError(f"{self.property} needs an expected value")
            if self.unit != "mm":
                raise ValueError(f"{self.property} must use unit='mm'")
        else:
            if self.expected_value is None or self.expected_value < 0:
                raise ValueError(f"{self.property} needs a non-negative expected value")
            if self.unit != "mm":
                raise ValueError(f"{self.property} must use unit='mm'")
        if self.tolerance_mm < 0:
            raise ValueError("tolerance_mm must be non-negative")
        return self


class AcceptanceObligation(AcceptanceRequirement):
    status: ObligationStatus = "pending"
    actual_value: float | None = None
    evidence_ids: list[str] = Field(default_factory=list)
    rejection_reasons: list[str] = Field(default_factory=list)
    verified_by: str | None = Field(default=None, max_length=64)

    @model_validator(mode="after")
    def _passed_needs_evidence(self) -> "AcceptanceObligation":
        if self.status == "verified" and not self.evidence_ids:
            raise ValueError("a verified obligation must reference at least one evidence item")
        return self


class AcceptancePlan(_StrictModel):
    schema_version: Literal["cad.acceptance-plan.v1"] = ACCEPTANCE_PLAN_SCHEMA
    acceptance_plan_id: str = Field(min_length=1, max_length=128)
    task_id: str = Field(min_length=1, max_length=128)
    project_id: str = Field(min_length=1, max_length=128)
    candidate_id: str | None = Field(default=None, max_length=128)
    scene_version: str = Field(min_length=1, max_length=128)
    scene_revision: str = Field(min_length=8, max_length=128)
    geometry_hash: str = Field(min_length=16, max_length=128)
    candidate_revision: int = Field(ge=0)
    obligations: list[AcceptanceObligation] = Field(default_factory=list)
    status: Literal["pending", "verified", "blocked", "stale"] = "pending"
    constructed_independently: bool = True

    @model_validator(mode="after")
    def _no_duplicate_requirements(self) -> "AcceptancePlan":
        ids = [item.requirement_id for item in self.obligations]
        if len(ids) != len(set(ids)):
            raise ValueError("requirement ids must be unique within an acceptance plan")
        return self

    def obligation(self, requirement_id: str) -> AcceptanceObligation | None:
        return next(
            (item for item in self.obligations if item.requirement_id == requirement_id),
            None,
        )

    def blockers(self) -> list[str]:
        blockers: list[str] = []
        for item in self.obligations:
            if item.status != "verified":
                blockers.append(f"{item.requirement_id}:{item.status}")
        return blockers

    def assert_deliverable(
        self,
        current_scene_version: str,
        *,
        current_project_id: str | None = None,
        current_candidate_id: str | None = None,
        current_scene_revision: str | None = None,
        current_geometry_hash: str | None = None,
        current_candidate_revision: int | None = None,
    ) -> dict[str, Any]:
        """Only an independently verified, identity-current plan can pass.

        Version equality is not enough: a candidate may change its revision or
        geometry while keeping the same candidate id.  Project, candidate,
        revision and geometry hash are all part of the delivery authorization.
        """
        if self.scene_version != current_scene_version:
            return {
                "allowed": False,
                "status": "stale",
                "reasons": [
                    f"acceptance scene {self.scene_version} != current {current_scene_version}"
                ],
            }
        if self.project_id != current_project_id:
            return {
                "allowed": False,
                "status": "stale",
                "reasons": ["acceptance project does not match the current project"],
            }
        if self.candidate_id != current_candidate_id:
            return {
                "allowed": False,
                "status": "stale",
                "reasons": ["acceptance candidate does not match the current candidate"],
            }
        if current_scene_revision is None:
            return {
                "allowed": False,
                "status": "stale",
                "reasons": ["current scene revision was not supplied for binding"],
            }
        if self.scene_revision != current_scene_revision:
            return {
                "allowed": False,
                "status": "stale",
                "reasons": ["acceptance scene revision changed after verification"],
            }
        if current_geometry_hash is None:
            return {
                "allowed": False,
                "status": "stale",
                "reasons": ["current geometry hash was not supplied for binding"],
            }
        if self.geometry_hash != current_geometry_hash:
            return {
                "allowed": False,
                "status": "stale",
                "reasons": ["acceptance geometry hash changed after verification"],
            }
        if current_candidate_revision is None:
            return {
                "allowed": False,
                "status": "stale",
                "reasons": ["current candidate revision was not supplied for binding"],
            }
        if self.candidate_revision != current_candidate_revision:
            return {
                "allowed": False,
                "status": "stale",
                "reasons": ["candidate revision changed after verification"],
            }
        if self.status != "verified":
            return {
                "allowed": False,
                "status": self.status if self.status == "stale" else "blocked",
                "reasons": [f"acceptance plan status is {self.status}"],
            }
        blockers = self.blockers()
        if blockers:
            return {"allowed": False, "status": "blocked", "reasons": blockers}
        if not self.obligations:
            return {
                "allowed": False,
                "status": "blocked",
                "reasons": ["acceptance plan has no obligations"],
            }
        return {"allowed": True, "status": "verified", "reasons": []}


__all__ = [
    "SCENE_SCHEMA",
    "TASK_SCHEMA",
    "OPERATION_SCHEMA",
    "ACCEPTANCE_PLAN_SCHEMA",
    "EVIDENCE_SCHEMA",
    "CANDIDATE_SCHEMA",
    "TOOL_RESULT_SCHEMA",
    "MIN_TOLERANCE_MM",
    "CAD_ROLES",
    "DEVICE_ROLE",
    "SceneObjectRef",
    "SceneContext",
    "TaskScope",
    "ExpectedResult",
    "OperationSpec",
    "Subtask",
    "TaskContract",
    "AcceptanceRequirement",
    "AcceptanceObligation",
    "AcceptancePlan",
    "SubtaskKind",
    "TaskState",
    "ObligationStatus",
    "utc_now_iso",
]
