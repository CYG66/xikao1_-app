"""A2 general CAD tool platform.

Every adapter below is wired to an existing, tested CAD capability.  The module
does not implement a second geometry kernel and does not claim a capability
that the repository cannot execute.  Registration is deliberately separate
from A1's minimal set so the A1 contract stays stable while A2 adds composable
construction, edit, measurement and native-constraint tools.
"""
from __future__ import annotations

import math
from typing import Any, Callable, Iterable

from ..cad_candidate_state import geometry_evidence_hash
from ..cad_construction import CadConstructionPlan, execute_construction_plan
from ..cad_constraint_solver import (
    ConstructionConstraint,
    ConstraintSolveError,
    available_constraint_backends,
    solve_geometric_constraints,
)
from ..cad_geometric_predicates import measure_geometry, outline_points_with_evidence
from ..incremental_cad import edit_candidate_geometries
from .contracts import utc_now_iso
from .evidence import make_evidence
from .tools import ToolDescriptor

_POINT = {
    "type": "object",
    "properties": {"x": {"type": "number"}, "y": {"type": "number"}},
    "required": ["x", "y"],
    "additionalProperties": False,
}
_IDS = {"type": "array", "items": {"type": "integer"}, "minItems": 1}
_GEOMETRY_RESULT = {
    "type": "object",
    "properties": {
        "geometry_ids": {"type": "array", "items": {"type": "string"}},
        "scene_version": {"type": "string"},
    },
    "required": ["geometry_ids", "scene_version"],
}
_MEASURE_RESULT = {
    "type": "object",
    "properties": {
        "value": {"type": "number"},
        "unit": {"type": "string"},
        "kind": {"type": "string"},
        "certified": {"type": "boolean"},
    },
    "required": ["value", "unit", "kind", "certified"],
}


def _obj(properties: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": properties,
        "required": required or [],
        "additionalProperties": False,
    }


def _segments_schema() -> dict[str, Any]:
    return {
        "type": "array",
        "minItems": 1,
        "maxItems": 100,
        "items": {
            "type": "object",
            "properties": {
                "kind": {"type": "string", "enum": ["line", "arc", "bezier", "spline"]},
                "start": _POINT,
                "end": _POINT,
                "center": _POINT,
                "radius": {"type": "number"},
                "start_angle": {"type": "number"},
                "end_angle": {"type": "number"},
                "clockwise": {"type": "boolean"},
                "control_points": {"type": "array", "items": _POINT},
                "degree": {"type": "integer"},
            },
            "required": ["kind"],
            "additionalProperties": False,
        },
    }


def _step(
    workspace,
    *,
    op: str,
    tool_id: str,
    slug: str,
    object_type: str,
    label: str,
    fields: dict[str, Any],
) -> dict[str, Any]:
    index = len(workspace.operations) + 1
    return {
        "step_id": f"step:{workspace.candidate_id[-8:]}:{slug}:{index}",
        "output_ref": f"ref:{slug}:{index}",
        "semantic": {
            "label": label,
            "object_id": f"obj_{slug}_{index}",
            "object_type": object_type,
        },
        "op": op,
        **fields,
    }


def _run_construction(
    platform,
    context,
    *,
    tool_id: str,
    params: dict[str, Any],
    step: dict[str, Any],
) -> dict[str, Any]:
    workspace = platform._workspace(context)
    plan = CadConstructionPlan.model_validate(
        {
            "schema_version": "cad.construction-plan.v1",
            "units": "mm",
            "project_id": workspace.project_id,
            "steps": [step],
        }
    )
    result = execute_construction_plan(plan)
    before_ids = {
        int(item["id"]) for item in workspace.geometries if str(item.get("id", "")).isdigit()
    }
    operation = {
        "operation_id": f"op:{workspace.candidate_id[-8:]}:{len(workspace.operations) + 1}",
        "tool_id": tool_id,
        "parameters": params,
        "units": "mm",
    }
    workspace.append_construction(result, plan.model_dump(mode="json"), operation)
    appended = [item for item in workspace.geometries if int(item.get("id")) not in before_ids]
    geometry_ids = [str(item.get("id")) for item in appended]
    scene = workspace.scene()
    evidence = make_evidence(
        evidence_type="execution",
        tool_id=tool_id,
        capability=tool_id,
        object_ids=geometry_ids,
        object_roles=["created"] * len(geometry_ids),
        scene=scene,
        property_name=None,
        actual_value=float(len(geometry_ids)),
        unit="count",
        error_bound_mm=0.0,
        semantic="construction_execution",
        payload={
            "operation": operation,
            "geometry_hash": geometry_evidence_hash(workspace.geometries),
            "geometry_ids": geometry_ids,
            "count": len(geometry_ids),
        },
        status="succeeded",
        executed_at=utc_now_iso(),
    )
    return {
        "result": {
            "geometry_ids": geometry_ids,
            "geometries": appended,
            "logical_objects": [
                item for item in workspace.logical_objects
                if set(item.get("geometry_refs") or []) & {int(gid) for gid in geometry_ids}
            ],
            "scene_version": scene.version_id,
        },
        "evidence": evidence,
    }


def _install_construction(platform, register: Callable[..., None]) -> None:
    def line(params, context):
        step = _step(
            platform._workspace(context), op="add_line", tool_id="construct.line",
            slug="line", object_type="line", label=str(params.get("label") or "直线"),
            fields={"start": params["start"], "end": params["end"]},
        )
        return _run_construction(platform, context, tool_id="construct.line", params=params, step=step)

    def polyline(params, context):
        step = _step(
            platform._workspace(context), op="add_polyline", tool_id="construct.polyline",
            slug="polyline", object_type="polyline", label=str(params.get("label") or "折线"),
            fields={"vertices": params["vertices"], "closed": bool(params.get("closed", False))},
        )
        return _run_construction(platform, context, tool_id="construct.polyline", params=params, step=step)

    def rectangle(params, context):
        step = _step(
            platform._workspace(context), op="add_rectangle", tool_id="construct.rectangle",
            slug="rectangle", object_type="rectangle", label=str(params.get("label") or "矩形"),
            fields={
                "origin": params["origin"], "width": float(params["width_mm"]),
                "height": float(params["height_mm"]),
                "rotation_deg": float(params.get("rotation_deg", 0.0)),
            },
        )
        return _run_construction(platform, context, tool_id="construct.rectangle", params=params, step=step)

    def centered_rectangle(params, context):
        step = _step(
            platform._workspace(context), op="add_centered_rectangle",
            tool_id="construct.centered_rectangle", slug="centered_rectangle",
            object_type="rectangle", label=str(params.get("label") or "中心矩形"),
            fields={
                "center": params["center"], "width": float(params["width_mm"]),
                "height": float(params["height_mm"]),
                "rotation_deg": float(params.get("rotation_deg", 0.0)),
            },
        )
        return _run_construction(
            platform, context, tool_id="construct.centered_rectangle", params=params, step=step
        )

    def circle(params, context):
        step = _step(
            platform._workspace(context), op="add_circle", tool_id="construct.circle",
            slug="circle", object_type="circle", label=str(params.get("label") or "圆"),
            fields={"center": params["center"], "radius": float(params["radius_mm"])},
        )
        return _run_construction(platform, context, tool_id="construct.circle", params=params, step=step)

    def arc(params, context):
        fields: dict[str, Any] = {
            "center": params["center"], "radius": float(params["radius_mm"]),
            "start_angle": float(params["start_angle_deg"]),
            "end_angle": float(params["end_angle_deg"]),
        }
        if params.get("clockwise") is not None:
            fields["clockwise"] = bool(params["clockwise"])
        step = _step(
            platform._workspace(context), op="add_arc", tool_id="construct.arc",
            slug="arc", object_type="arc", label=str(params.get("label") or "圆弧"),
            fields=fields,
        )
        return _run_construction(platform, context, tool_id="construct.arc", params=params, step=step)

    def ellipse(params, context):
        step = _step(
            platform._workspace(context), op="add_ellipse", tool_id="construct.ellipse",
            slug="ellipse", object_type="ellipse", label=str(params.get("label") or "椭圆"),
            fields={
                "center": params["center"],
                "major_radius": float(params["major_radius_mm"]),
                "minor_radius": float(params["minor_radius_mm"]),
                "rotation_deg": float(params.get("rotation_deg", 0.0)),
                "start_angle": float(params.get("start_angle_deg", 0.0)),
                "end_angle": float(params.get("end_angle_deg", 360.0)),
            },
        )
        return _run_construction(platform, context, tool_id="construct.ellipse", params=params, step=step)

    def bezier(params, context):
        step = _step(
            platform._workspace(context), op="add_bezier", tool_id="construct.bezier",
            slug="bezier", object_type="bezier", label=str(params.get("label") or "贝塞尔曲线"),
            fields={"control_points": params["control_points"]},
        )
        return _run_construction(platform, context, tool_id="construct.bezier", params=params, step=step)

    def spline(params, context):
        step = _step(
            platform._workspace(context), op="add_spline", tool_id="construct.spline",
            slug="spline", object_type="spline", label=str(params.get("label") or "B样条"),
            fields={
                "degree": int(params.get("degree", 3)),
                "control_points": params["control_points"],
                "closed": bool(params.get("closed", False)),
            },
        )
        return _run_construction(platform, context, tool_id="construct.spline", params=params, step=step)

    def composite_path(params, context):
        step = _step(
            platform._workspace(context), op="add_composite_path",
            tool_id="construct.composite_path", slug="composite_path",
            object_type="composite_path", label=str(params.get("label") or "精确复合路径"),
            fields={
                "segments": params["segments"],
                "closed": bool(params.get("closed", False)),
                "continuity": str(params.get("continuity", "C0")),
            },
        )
        return _run_construction(
            platform, context, tool_id="construct.composite_path", params=params, step=step
        )

    def rotational_path(params, context):
        fields: dict[str, Any] = {
            "segments": params["segments"],
            "center": params.get("center") or {"x": 0.0, "y": 0.0},
            "count": int(params["count"]),
            "closed": True,
        }
        if params.get("fit_width_mm") is not None:
            fields["fit_width"] = float(params["fit_width_mm"])
            fields["fit_height"] = float(params["fit_height_mm"])
        step = _step(
            platform._workspace(context), op="add_rotational_path",
            tool_id="construct.rotational_path", slug="rotational_path",
            object_type="rotational_path", label=str(params.get("label") or "旋转阵列路径"),
            fields=fields,
        )
        return _run_construction(
            platform, context, tool_id="construct.rotational_path", params=params, step=step
        )

    register(
        "construct.line", "构造直线", "add one exact line between two points",
        _obj({"start": _POINT, "end": _POINT, "label": {"type": "string"}}, ["start", "end"]),
        _GEOMETRY_RESULT, line, object_types=["line"], side_effects="workspace_only",
    )
    register(
        "construct.polyline", "构造折线", "add an exact vertex polyline",
        _obj({
            "vertices": {"type": "array", "items": _POINT, "minItems": 2, "maxItems": 500},
            "closed": {"type": "boolean"}, "label": {"type": "string"},
        }, ["vertices"]),
        _GEOMETRY_RESULT, polyline, object_types=["polyline"], side_effects="workspace_only",
    )
    register(
        "construct.rectangle", "构造矩形", "add an axis-aligned or rotated rectangle",
        _obj({
            "origin": _POINT, "width_mm": {"type": "number", "exclusiveMinimum": 0},
            "height_mm": {"type": "number", "exclusiveMinimum": 0},
            "rotation_deg": {"type": "number"}, "label": {"type": "string"},
        }, ["origin", "width_mm", "height_mm"]),
        _GEOMETRY_RESULT, rectangle, object_types=["rectangle"], side_effects="workspace_only",
    )
    register(
        "construct.centered_rectangle", "构造中心矩形", "add a rectangle by centre and size",
        _obj({
            "center": _POINT, "width_mm": {"type": "number", "exclusiveMinimum": 0},
            "height_mm": {"type": "number", "exclusiveMinimum": 0},
            "rotation_deg": {"type": "number"}, "label": {"type": "string"},
        }, ["center", "width_mm", "height_mm"]),
        _GEOMETRY_RESULT, centered_rectangle, object_types=["rectangle"], side_effects="workspace_only",
    )
    register(
        "construct.circle", "构造圆", "add an exact circle",
        _obj({
            "center": _POINT, "radius_mm": {"type": "number", "exclusiveMinimum": 0},
            "label": {"type": "string"},
        }, ["center", "radius_mm"]),
        _GEOMETRY_RESULT, circle, object_types=["circle"], side_effects="workspace_only",
    )
    register(
        "construct.arc", "构造圆弧", "add a directed or legacy exact circular arc",
        _obj({
            "center": _POINT, "radius_mm": {"type": "number", "exclusiveMinimum": 0},
            "start_angle_deg": {"type": "number"}, "end_angle_deg": {"type": "number"},
            "clockwise": {"type": "boolean"}, "label": {"type": "string"},
        }, ["center", "radius_mm", "start_angle_deg", "end_angle_deg"]),
        _GEOMETRY_RESULT, arc, object_types=["arc"], side_effects="workspace_only",
    )
    register(
        "construct.ellipse", "构造椭圆", "add an exact parametric ellipse",
        _obj({
            "center": _POINT,
            "major_radius_mm": {"type": "number", "exclusiveMinimum": 0},
            "minor_radius_mm": {"type": "number", "exclusiveMinimum": 0},
            "rotation_deg": {"type": "number"},
            "start_angle_deg": {"type": "number"}, "end_angle_deg": {"type": "number"},
            "label": {"type": "string"},
        }, ["center", "major_radius_mm", "minor_radius_mm"]),
        _GEOMETRY_RESULT, ellipse, object_types=["ellipse"], side_effects="workspace_only",
    )
    register(
        "construct.bezier", "构造贝塞尔曲线", "add a cubic or quadratic Bezier",
        _obj({
            "control_points": {"type": "array", "items": _POINT, "minItems": 3, "maxItems": 4},
            "label": {"type": "string"},
        }, ["control_points"]),
        _GEOMETRY_RESULT, bezier, object_types=["bezier"], side_effects="workspace_only",
    )
    register(
        "construct.spline", "构造B样条", "add a B-spline with explicit control points",
        _obj({
            "degree": {"type": "integer", "minimum": 1, "maximum": 5},
            "control_points": {"type": "array", "items": _POINT, "minItems": 2, "maxItems": 100},
            "closed": {"type": "boolean"}, "label": {"type": "string"},
        }, ["control_points"]),
        _GEOMETRY_RESULT, spline, object_types=["spline"], side_effects="workspace_only",
    )
    register(
        "construct.composite_path", "构造精确复合路径", "add a line/arc/Bezier/spline composite",
        _obj({
            "segments": _segments_schema(), "closed": {"type": "boolean"},
            "continuity": {"type": "string", "enum": ["C0", "C1"]},
            "label": {"type": "string"},
        }, ["segments"]),
        _GEOMETRY_RESULT, composite_path, object_types=["composite_path"], side_effects="workspace_only",
    )
    register(
        "construct.rotational_path", "构造旋转阵列路径", "repeat one exact sector into a closed path",
        _obj({
            "segments": _segments_schema(), "center": _POINT,
            "count": {"type": "integer", "minimum": 2, "maximum": 50},
            "fit_width_mm": {"type": "number"}, "fit_height_mm": {"type": "number"},
            "label": {"type": "string"},
        }, ["segments", "count"]),
        _GEOMETRY_RESULT, rotational_path, object_types=["rotational_path"],
        side_effects="workspace_only",
    )


def _geom_by_id(workspace, geometry_id: int) -> dict[str, Any]:
    for item in workspace.geometries:
        if str(item.get("id")) == str(geometry_id):
            return item
    raise KeyError(f"geometry {geometry_id} is not in the current candidate")


def _object_hash(item: dict[str, Any]) -> str:
    import json
    from hashlib import sha256
    return sha256(json.dumps(item, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()


def _resolve_ref(ref: Any, symbol_table: dict[str, Any]) -> int:
    values = symbol_table.get(str(ref)) if isinstance(symbol_table, dict) else None
    if isinstance(values, list) and len(values) == 1:
        return int(values[0])
    if isinstance(values, int) and not isinstance(values, bool):
        return values
    if str(ref).lstrip("-").isdigit():
        return int(ref)
    raise ValueError(f"constraint reference {ref!r} is not a geometry id or single-entry symbol")


def _install_edits(platform, register: Callable[..., None]) -> None:
    def apply_edit(params, context, operation: str, tool_id: str, extra: dict[str, Any] | None = None):
        workspace = platform._workspace(context)
        raw_ids = params.get("geometry_ids") or []
        if not raw_ids:
            raise ValueError(f"{tool_id} requires a non-empty geometry_ids list")
        ids = [int(value) for value in raw_ids]
        if len(ids) != len(set(ids)):
            raise ValueError("geometry_ids must not contain duplicates")
        for geometry_id in ids:
            _geom_by_id(workspace, geometry_id)
        before = {int(item["id"]): _object_hash(item) for item in workspace.geometries}
        edit: dict[str, Any] = {
            "operation": operation,
            "geometry_ids": ids,
            "coordinate_frame": "drawing",
        }
        if extra:
            edit.update(extra)
        result, error = edit_candidate_geometries(workspace.geometries, edit)
        if result is None:
            raise ValueError(error or f"{tool_id} failed")
        after = {int(item["id"]): _object_hash(item) for item in result}
        added = sorted(set(after) - set(before))
        removed = sorted(set(before) - set(after))
        modified = sorted(
            geometry_id for geometry_id in set(before) & set(after)
            if before[geometry_id] != after[geometry_id]
        )
        preserved = sorted(
            geometry_id for geometry_id in set(before) & set(after)
            if geometry_id not in set(ids) and before[geometry_id] == after[geometry_id]
        )
        source_map = []
        identity = edit.get("execution_identity") or {}
        for member in identity.get("members") or []:
            if isinstance(member, dict):
                source_map.append({
                    "source_geometry_id": member.get("source_geometry_id"),
                    "geometry_id": member.get("geometry_id"),
                    "operation": member.get("operation"),
                })
        if not source_map:
            for item in result:
                source_id = item.get("_cad_source_id")
                if source_id is not None:
                    source_map.append({
                        "source_geometry_id": source_id,
                        "geometry_id": item.get("id"),
                        "operation": operation,
                    })
        operation_record = {
            "operation_id": f"op:{workspace.candidate_id[-8:]}:{len(workspace.operations) + 1}",
            "tool_id": tool_id,
            "parameters": params,
            "units": "mm",
            "identity_changes": {
                "added": added, "removed": removed, "modified": modified,
                "preserved": preserved, "source_map": source_map,
            },
            "precision": {
                "scope": "existing edit executor; no new geometry kernel",
                "native_exact_for": ["line", "circle", "arc", "exact_composite"],
            },
        }
        workspace.replace_geometries(
            result, operation_record,
            edit_result={"edit": edit, "result_count": len(result)},
        )
        scene = workspace.scene()
        evidence = make_evidence(
            evidence_type="execution",
            tool_id=tool_id,
            capability=tool_id,
            object_ids=[str(item) for item in sorted(set(ids) | set(added))],
            object_roles=[
                "source" if item in ids else "created" for item in sorted(set(ids) | set(added))
            ],
            scene=scene,
            property_name=None,
            actual_value=float(len(result)),
            unit="count",
            error_bound_mm=0.0,
            semantic="edit_execution_with_identity_map",
            payload={
                "operation": operation_record,
                "geometry_hash": geometry_evidence_hash(result),
                "added": added, "removed": removed, "modified": modified,
                "preserved": preserved, "source_map": source_map,
            },
            status="succeeded",
            executed_at=utc_now_iso(),
        )
        return {
            "result": {
                "geometry_ids": [str(item.get("id")) for item in result],
                "geometries": result,
                "scene_version": scene.version_id,
                "identity_changes": {
                    "added": added, "removed": removed, "modified": modified,
                    "preserved": preserved, "source_map": source_map,
                },
            },
            "evidence": evidence,
        }

    def translate(params, context):
        return apply_edit(
            params, context, "translate", "edit.translate",
            {"dx_mm": float(params["dx_mm"]), "dy_mm": float(params["dy_mm"])},
        )

    def rotate(params, context):
        return apply_edit(
            params, context, "rotate", "edit.rotate",
            {"angle_degrees": float(params["angle_degrees"])},
        )

    def scale(params, context):
        return apply_edit(
            params, context, "scale", "edit.scale", {"factor": float(params["factor"])}
        )

    def duplicate(params, context):
        direction = str(params["direction"])
        mapping = {"left": "左", "right": "右", "up": "上", "down": "下"}
        if direction not in mapping:
            raise ValueError("direction must be left, right, up or down")
        return apply_edit(
            params, context, "duplicate", "edit.duplicate",
            {
                "direction": mapping[direction],
                "distance_mm": float(params["distance_mm"]),
                "placement": str(params.get("placement", "offset")),
            },
        )

    def mirror(params, context):
        return apply_edit(
            params, context, "mirror", "edit.mirror",
            {
                "mirror_axis": "vertical" if params["axis"] == "vertical" else "horizontal",
                "mirror_coordinate_mm": (
                    float(params["coordinate_mm"]) if params.get("coordinate_mm") is not None else None
                ),
                "keep_source": bool(params.get("keep_source", True)),
            },
        )

    def delete(params, context):
        return apply_edit(params, context, "delete", "edit.delete")

    def array(params, context):
        mode = str(params["mode"])
        extra: dict[str, Any] = {"array_mode": mode}
        if mode == "rectangular":
            extra.update({
                "rows": int(params["rows"]), "columns": int(params["columns"]),
                "row_spacing_mm": float(params["row_spacing_mm"]),
                "column_spacing_mm": float(params["column_spacing_mm"]),
            })
        else:
            extra["count"] = int(params["count"])
            if params.get("angle_degrees") is not None:
                extra["angle_degrees"] = float(params["angle_degrees"])
        return apply_edit(params, context, "array", "edit.array", extra)

    register(
        "edit.translate", "平移对象", "translate selected geometries in the drawing frame",
        _obj({"geometry_ids": _IDS, "dx_mm": {"type": "number"}, "dy_mm": {"type": "number"}},
             ["geometry_ids", "dx_mm", "dy_mm"]),
        _GEOMETRY_RESULT, translate, object_types=["line", "polyline", "circle", "arc", "ellipse"],
        side_effects="workspace_only",
    )
    register(
        "edit.rotate", "旋转对象", "rotate selected geometries about their combined centre",
        _obj({"geometry_ids": _IDS, "angle_degrees": {"type": "number"}},
             ["geometry_ids", "angle_degrees"]),
        _GEOMETRY_RESULT, rotate, object_types=["line", "polyline", "circle", "arc", "ellipse"],
        side_effects="workspace_only",
    )
    register(
        "edit.scale", "等比缩放对象", "uniformly scale selected geometries",
        _obj({"geometry_ids": _IDS, "factor": {"type": "number", "exclusiveMinimum": 0}},
             ["geometry_ids", "factor"]),
        _GEOMETRY_RESULT, scale, object_types=["line", "polyline", "circle", "arc", "ellipse"],
        side_effects="workspace_only",
    )
    register(
        "edit.duplicate", "复制对象", "copy selected geometries by a directed offset",
        _obj({
            "geometry_ids": _IDS, "direction": {"type": "string", "enum": ["left", "right", "up", "down"]},
            "distance_mm": {"type": "number", "exclusiveMinimum": 0},
            "placement": {"type": "string", "enum": ["offset", "gap"]},
        }, ["geometry_ids", "direction", "distance_mm"]),
        _GEOMETRY_RESULT, duplicate, object_types=["line", "polyline", "circle", "arc", "ellipse"],
        side_effects="workspace_only",
    )
    register(
        "edit.mirror", "镜像对象", "mirror selected geometries about a drawing axis",
        _obj({
            "geometry_ids": _IDS, "axis": {"type": "string", "enum": ["vertical", "horizontal"]},
            "coordinate_mm": {"type": "number"}, "keep_source": {"type": "boolean"},
        }, ["geometry_ids", "axis"]),
        _GEOMETRY_RESULT, mirror, object_types=["line", "polyline", "circle", "arc", "ellipse"],
        side_effects="workspace_only",
    )
    register(
        "edit.delete", "删除对象", "delete selected geometries while preserving the rest",
        _obj({"geometry_ids": _IDS}, ["geometry_ids"]),
        _GEOMETRY_RESULT, delete, object_types=["line", "polyline", "circle", "arc", "ellipse"],
        side_effects="workspace_only",
    )
    register(
        "edit.array", "阵列对象", "rectangular or polar array of selected geometries",
        _obj({
            "geometry_ids": _IDS, "mode": {"type": "string", "enum": ["rectangular", "polar"]},
            "rows": {"type": "integer", "minimum": 1}, "columns": {"type": "integer", "minimum": 1},
            "row_spacing_mm": {"type": "number", "exclusiveMinimum": 0},
            "column_spacing_mm": {"type": "number", "exclusiveMinimum": 0},
            "count": {"type": "integer", "minimum": 2, "maximum": 50},
            "angle_degrees": {"type": "number"},
        }, ["geometry_ids", "mode"]),
        _GEOMETRY_RESULT, array, object_types=["line", "polyline", "circle", "arc", "ellipse"],
        side_effects="workspace_only",
    )


def _center(measured: dict[str, Any]) -> tuple[float, float] | None:
    center = measured.get("center_mm")
    if isinstance(center, list) and len(center) == 2:
        return float(center[0]), float(center[1])
    if measured.get("kind") == "line":
        start, end = measured["start_mm"], measured["end_mm"]
        return (float(start[0]) + float(end[0])) / 2.0, (float(start[1]) + float(end[1])) / 2.0
    return None


def _install_measures(platform, register: Callable[..., None]) -> None:
    def measured_for(workspace, geometry_id: int) -> tuple[dict[str, Any], dict[str, Any]]:
        item = _geom_by_id(workspace, geometry_id)
        measured = measure_geometry(item)
        if measured is None:
            raise ValueError(f"geometry {geometry_id} has no authoritative measurement")
        return item, measured

    def evidence(
        tool_id, context, workspace, values, *, unit, semantic, certified, payload,
        error_bound=0.0,
    ):
        value = float(values[0]) if isinstance(values, tuple) else float(values)
        return make_evidence(
            evidence_type="measurement",
            tool_id=tool_id,
            capability=tool_id,
            object_ids=[str(item) for item in payload.get("object_ids", [])],
            object_roles=payload.get("object_roles") or ["measured"] * len(payload.get("object_ids", [])),
            scene=workspace.scene(),
            property_name=payload.get("property", tool_id),
            actual_value=value,
            unit=unit,
            error_bound_mm=error_bound if certified else None,
            semantic=semantic,
            payload=payload,
            status="observed" if certified else "unverified",
            executed_at=utc_now_iso(),
        )

    def precision_of(measured: dict[str, Any]) -> tuple[bool, float, dict[str, Any]]:
        """Return whether the source coordinates are exact and their bound."""
        precision = measured.get("precision")
        if not isinstance(precision, dict):
            # Primitive circle/arc/line coordinates are stored, not sampled.
            return True, 0.0, {"method": "exact_primitive", "certified": True}
        certified = (
            precision.get("certified") is True
            or precision.get("bounds_method") == "exact_member_extents"
        )
        bound = precision.get("position_error_bound_mm")
        if bound is None:
            bound = precision.get("max_chord_error_mm")
        return certified, float(bound or 0.0), precision

    def center(params, context):
        workspace = platform._workspace(context)
        geometry_id = int(params["geometry_id"])
        _, measured = measured_for(workspace, geometry_id)
        point = _center(measured)
        if point is None:
            raise ValueError(f"geometry {geometry_id} has no centre")
        certified, bound, precision = precision_of(measured)
        axis = params.get("axis")
        if axis in {"x", "y"}:
            index = 0 if axis == "x" else 1
            prop = f"center_{axis}_mm"
            payload = {
                "object_ids": [geometry_id], "property": prop,
                "center_mm": list(point), "acceptance_scope": "scalar_component",
                "precision": precision,
            }
            return {
                "result": {"value": float(point[index]), "unit": "mm",
                           "kind": f"center_{axis}", "certified": certified,
                           "center_mm": list(point), "acceptance_property": prop},
                "evidence": evidence(
                    "measure.center", context, workspace, point[index], unit="mm",
                    semantic=f"authoritative_geometry_center_{axis}", certified=certified,
                    payload=payload, error_bound=bound,
                ),
            }
        payload = {
            "object_ids": [geometry_id], "property": "center_mm",
            "center_mm": list(point), "acceptance_scope": "query_only",
            "precision": precision,
        }
        return {
            "result": {"value": point[0], "unit": "mm", "kind": "point",
                       "certified": certified, "center_mm": list(point),
                       "acceptance_scope": "query_only"},
            # The value is deliberately diagnostic: X alone must never certify
            # a two-dimensional point.  Use axis='x'/'y' for scalar obligations.
            "evidence": evidence(
                "measure.center", context, workspace, point[0], unit="mm",
                semantic="authoritative_geometry_center_query_only",
                certified=False, payload=payload,
            ),
        }

    def endpoints(params, context):
        workspace = platform._workspace(context)
        geometry_id = int(params["geometry_id"])
        _, measured = measured_for(workspace, geometry_id)
        if measured["kind"] == "line":
            start, end = measured["start_mm"], measured["end_mm"]
        elif measured["kind"] == "outline":
            points = measured["points_mm"]
            start, end = points[0], points[-1]
        else:
            raise ValueError("endpoints are defined only for lines and open outlines")
        certified, bound, precision = precision_of(measured)
        end_name = params.get("end")
        axis = params.get("axis")
        if end_name in {"start", "end"} and axis in {"x", "y"}:
            point = start if end_name == "start" else end
            index = 0 if axis == "x" else 1
            prop = f"{end_name}_{axis}_mm"
            payload = {
                "object_ids": [geometry_id], "property": prop,
                "start_mm": start, "end_mm": end,
                "acceptance_scope": "scalar_component", "precision": precision,
            }
            return {
                "result": {"value": float(point[index]), "unit": "mm",
                           "kind": f"{end_name}_point_{axis}", "certified": certified,
                           "start_mm": start, "end_mm": end,
                           "acceptance_property": prop},
                "evidence": evidence(
                    "measure.endpoints", context, workspace, point[index], unit="mm",
                    semantic=f"authoritative_{end_name}_endpoint_{axis}",
                    certified=certified, payload=payload, error_bound=bound,
                ),
            }
        payload = {"object_ids": [geometry_id], "property": "endpoints",
                   "start_mm": start, "end_mm": end,
                   "acceptance_scope": "query_only", "precision": precision}
        return {
            "result": {"value": float(len([start, end])), "unit": "count", "kind": "points",
                       "certified": certified, "start_mm": start, "end_mm": end,
                       "acceptance_scope": "query_only"},
            # Count is not a position.  Callers needing acceptance must bind one
            # endpoint/axis scalar at a time.
            "evidence": evidence(
                "measure.endpoints", context, workspace, 2.0, unit="count",
                semantic="authoritative_line_endpoints_query_only",
                certified=False, payload=payload,
            ),
        }

    def diameter(params, context):
        workspace = platform._workspace(context)
        geometry_id = int(params["geometry_id"])
        _, measured = measured_for(workspace, geometry_id)
        if measured["kind"] not in {"circle", "arc"}:
            raise ValueError("diameter is defined only for circles and arcs")
        value = float(measured["diameter_mm"])
        return {
            "result": {"value": value, "unit": "mm", "kind": "diameter", "certified": True},
            "evidence": evidence(
                "measure.diameter", context, workspace, value, unit="mm",
                semantic="authoritative_diameter", certified=True,
                payload={"object_ids": [geometry_id], "property": "diameter_mm"},
            ),
        }

    def width_height(params, context):
        workspace = platform._workspace(context)
        geometry_id = int(params["geometry_id"])
        _, measured = measured_for(workspace, geometry_id)
        bounds = measured.get("bounds")
        if not isinstance(bounds, dict):
            raise ValueError("geometry has no bounds")
        certified, bound, precision = precision_of(measured)
        width = float(bounds["max_x"]) - float(bounds["min_x"])
        height = float(bounds["max_y"]) - float(bounds["min_y"])
        payload = {"object_ids": [geometry_id], "property": "width_mm",
                   "width_mm": width, "height_mm": height,
                   "acceptance_scope": "width_only" if certified else "query_only",
                   "precision": precision}
        return {
            "result": {"value": width, "unit": "mm", "kind": "size", "certified": certified,
                       "width_mm": width, "height_mm": height,
                       "acceptance_property": "width_mm" if certified else None},
            "evidence": evidence(
                "measure.width_height", context, workspace, width, unit="mm",
                semantic="authoritative_axis_aligned_extent" if certified else "unverified_axis_aligned_extent",
                certified=certified, payload=payload, error_bound=bound,
            ),
        }

    def height(params, context):
        workspace = platform._workspace(context)
        geometry_id = int(params["geometry_id"])
        _, measured = measured_for(workspace, geometry_id)
        bounds = measured.get("bounds")
        if not isinstance(bounds, dict):
            raise ValueError("geometry has no bounds")
        certified, bound, precision = precision_of(measured)
        height = float(bounds["max_y"]) - float(bounds["min_y"])
        payload = {"object_ids": [geometry_id], "property": "height_mm",
                   "acceptance_scope": "scalar" if certified else "query_only",
                   "precision": precision}
        return {
            "result": {"value": height, "unit": "mm", "kind": "height", "certified": certified},
            "evidence": evidence(
                "measure.height", context, workspace, height, unit="mm",
                semantic="authoritative_axis_aligned_height" if certified else "unverified_axis_aligned_height",
                certified=certified, payload=payload, error_bound=bound,
            ),
        }

    def angle(params, context):
        workspace = platform._workspace(context)
        first_id, second_id = int(params["first_geometry_id"]), int(params["second_geometry_id"])
        _, first = measured_for(workspace, first_id)
        _, second = measured_for(workspace, second_id)
        if first["kind"] != "line" or second["kind"] != "line":
            raise ValueError("angle is currently certified only between two lines")
        v1 = (first["end_mm"][0] - first["start_mm"][0], first["end_mm"][1] - first["start_mm"][1])
        v2 = (second["end_mm"][0] - second["start_mm"][0], second["end_mm"][1] - second["start_mm"][1])
        dot = v1[0] * v2[0] + v1[1] * v2[1]
        n1, n2 = math.hypot(*v1), math.hypot(*v2)
        if n1 == 0 or n2 == 0:
            raise ValueError("zero-length line has no angle")
        acute = math.degrees(math.acos(max(-1.0, min(1.0, abs(dot) / (n1 * n2)))))
        directed = math.degrees(math.atan2(v1[0] * v2[1] - v1[1] * v2[0], dot))
        payload = {"object_ids": [first_id, second_id], "property": "angle_deg",
                   "acute_angle_deg": acute, "directed_angle_deg": directed}
        return {
            "result": {"value": acute, "unit": "deg", "kind": "angle", "certified": True,
                       "acute_angle_deg": acute, "directed_angle_deg": directed},
            "evidence": evidence(
                "measure.angle", context, workspace, acute, unit="deg",
                semantic="authoritative_line_angle", certified=True, payload=payload,
                error_bound=1e-9,
            ),
        }

    def center_distance(params, context):
        workspace = platform._workspace(context)
        first_id, second_id = int(params["first_geometry_id"]), int(params["second_geometry_id"])
        _, first = measured_for(workspace, first_id)
        _, second = measured_for(workspace, second_id)
        first_center, second_center = _center(first), _center(second)
        if first_center is None or second_center is None:
            raise ValueError("both objects need an authoritative centre")
        distance = math.dist(first_center, second_center)
        return {
            "result": {"value": distance, "unit": "mm", "kind": "center_distance",
                       "certified": True, "first_center_mm": list(first_center),
                       "second_center_mm": list(second_center)},
            "evidence": evidence(
                "measure.center_distance", context, workspace, distance, unit="mm",
                semantic="authoritative_center_to_center_distance", certified=True,
                payload={"object_ids": [first_id, second_id], "property": "center_distance_mm",
                         "distance_semantics": "center_to_center"},
                error_bound=1e-9,
            ),
        }

    def boundary_distance(params, context):
        workspace = platform._workspace(context)
        first_id, second_id = int(params["first_geometry_id"]), int(params["second_geometry_id"])
        first = _geom_by_id(workspace, first_id)
        second = _geom_by_id(workspace, second_id)
        value, method, bound, certified, signed = _boundary_distance(platform, first, second)
        filled = (
            max(0.0, float(signed))
            if str(first.get("type")) == "circle" and str(second.get("type")) == "circle"
            else None
        )
        payload = {"object_ids": [first_id, second_id], "property": "boundary_distance_mm",
                   "method": method, "error_bound_mm": bound, "certified": certified,
                   "distance_semantics": "non_negative_minimum_boundary_distance",
                   "signed_external_net_mm": signed,
                   "filled_region_distance_mm": filled}
        return {
            "result": {"value": value, "unit": "mm", "kind": "boundary_distance",
                       "certified": certified, "method": method,
                       "error_bound_mm": bound,
                       "distance_semantics": "non_negative_minimum_boundary_distance",
                       "signed_external_net_mm": signed,
                       "filled_region_distance_mm": filled},
            "evidence": evidence(
                "measure.boundary_distance", context, workspace, value, unit="mm",
                semantic="authoritative_boundary_distance" if certified else "unverified_boundary_distance",
                certified=certified, payload=payload,
                error_bound=bound if certified else 0.0,
            ),
        }

    def area(params, context):
        workspace = platform._workspace(context)
        geometry_id = int(params["geometry_id"])
        item = _geom_by_id(workspace, geometry_id)
        value, method, certified, bound = _area(item)
        return {
            "result": {"value": value, "unit": "mm2", "kind": "area",
                       "certified": certified, "method": method,
                       "error_bound_mm2": bound},
            "evidence": evidence(
                "measure.area", context, workspace, value, unit="mm2",
                semantic="authoritative_area" if certified else "unverified_area",
                certified=certified,
                payload={"object_ids": [geometry_id], "property": "area_mm2",
                         "method": method, "error_bound_mm2": bound,
                         "acceptance_scope": "area" if certified else "query_only"},
                error_bound=bound,
            ),
        }

    def closure(params, context):
        workspace = platform._workspace(context)
        geometry_id = int(params["geometry_id"])
        item = _geom_by_id(workspace, geometry_id)
        _, measured = measured_for(workspace, geometry_id)
        points, point_evidence = outline_points_with_evidence(item, keep_terminal_duplicate=True)
        if len(points) < 2:
            raise ValueError("closure needs at least two points")
        certified = point_evidence.get("certified") is True
        bound = float(point_evidence.get("position_error_bound_mm") or 0.0)
        method = point_evidence.get("method") or "exact_vertices"
        if measured.get("exact_closure_gap_mm") is not None:
            gap = float(measured["exact_closure_gap_mm"])
            certified, bound, method = True, 0.0, "exact_composite_closure"
        else:
            gap = math.dist(points[-1], points[0])
        closed = bool(item.get("closed")) and gap <= float(params.get("tolerance_mm", 1e-6))
        return {
            "result": {"value": gap, "unit": "mm", "kind": "closure",
                       "certified": certified, "closed": closed,
                       "endpoint_gap_mm": gap, "method": method,
                       "error_bound_mm": bound},
            "evidence": evidence(
                "measure.closure", context, workspace, gap, unit="mm",
                semantic="authoritative_closure_gap" if certified else "unverified_closure_gap",
                certified=certified,
                payload={"object_ids": [geometry_id], "property": "closure",
                         "closed": closed, "endpoint_gap_mm": gap,
                         "method": method, "point_authority": point_evidence,
                         "acceptance_scope": "closure" if certified else "query_only"},
                error_bound=bound,
            ),
        }

    register(
        "measure.center", "测量圆心或对象中心",
        "authoritative centre; axis='x'/'y' emits an acceptance-ready scalar, "
        "the full point is query-only",
        _obj({"geometry_id": {"type": "integer"},
              "axis": {"type": "string", "enum": ["x", "y"]}}, ["geometry_id"]),
        _MEASURE_RESULT, center, object_types=["circle", "arc", "line", "polyline"],
    )
    register(
        "measure.endpoints", "测量线段端点",
        "authoritative endpoints; end+axis emits an acceptance-ready scalar, "
        "the endpoint count is query-only",
        _obj({"geometry_id": {"type": "integer"},
              "end": {"type": "string", "enum": ["start", "end"]},
              "axis": {"type": "string", "enum": ["x", "y"]}}, ["geometry_id"]),
        _MEASURE_RESULT, endpoints, object_types=["line", "polyline"],
    )
    register(
        "measure.diameter", "测量直径", "authoritative diameter of a circle or arc",
        _obj({"geometry_id": {"type": "integer"}}, ["geometry_id"]),
        _MEASURE_RESULT, diameter, object_types=["circle", "arc"],
    )
    register(
        "measure.width_height", "测量宽高", "axis-aligned extents from authoritative geometry",
        _obj({"geometry_id": {"type": "integer"}}, ["geometry_id"]),
        _MEASURE_RESULT, width_height,
        object_types=["line", "polyline", "circle", "arc", "ellipse"],
    )
    register(
        "measure.height", "测量高度", "axis-aligned height from authoritative geometry",
        _obj({"geometry_id": {"type": "integer"}}, ["geometry_id"]),
        _MEASURE_RESULT, height,
        object_types=["line", "polyline", "circle", "arc", "ellipse"],
    )
    register(
        "measure.angle", "测量两线夹角", "acute and directed angle between two lines",
        _obj({"first_geometry_id": {"type": "integer"}, "second_geometry_id": {"type": "integer"}},
             ["first_geometry_id", "second_geometry_id"]),
        _MEASURE_RESULT, angle, object_types=["line"],
        precision={
            "grading": "phase4", "unit": "deg", "absolute_tolerance_deg": 0.5,
            "unverified_marking": True,
        },
    )
    register(
        "measure.center_distance", "测量圆心距", "distance between two authoritative centres",
        _obj({"first_geometry_id": {"type": "integer"}, "second_geometry_id": {"type": "integer"}},
             ["first_geometry_id", "second_geometry_id"]),
        _MEASURE_RESULT, center_distance,
        object_types=["circle", "arc", "line", "polyline"],
    )
    register(
        "measure.boundary_distance", "测量边界最小距离", "minimum boundary distance, exact only for certified pairs",
        _obj({"first_geometry_id": {"type": "integer"}, "second_geometry_id": {"type": "integer"}},
             ["first_geometry_id", "second_geometry_id"]),
        _MEASURE_RESULT, boundary_distance,
        object_types=["circle", "arc", "line", "polyline"],
    )
    register(
        "measure.area", "测量面积", "exact circle/exact-composite area or exact-vertex outline area",
        _obj({"geometry_id": {"type": "integer"}}, ["geometry_id"]),
        _MEASURE_RESULT, area, object_types=["circle", "polyline"],
        precision={
            "grading": "phase4", "unit": "mm2", "absolute_tolerance_mm2": 0.5,
            "unverified_marking": True,
        },
    )
    register(
        "measure.closure", "测量闭合间隙", "endpoint gap and closed state of an outline",
        _obj({"geometry_id": {"type": "integer"}, "tolerance_mm": {"type": "number"}},
             ["geometry_id"]),
        _MEASURE_RESULT, closure, object_types=["polyline"],
    )


def _boundary_distance(platform, first: dict[str, Any], second: dict[str, Any]):
    """Return the non-negative minimum boundary distance.

    The signed external net distance is returned separately as diagnostics.
    It is never used as the boundary-distance value: negative values mean
    overlap/containment, not a negative separation.
    """
    a = str(first.get("type") or "")
    b = str(second.get("type") or "")
    if a == "circle" and b == "circle":
        c1, c2 = first.get("center") or {}, second.get("center") or {}
        r1, r2 = float(first.get("radius") or 0.0), float(second.get("radius") or 0.0)
        d = math.dist(
            (float(c1.get("x") or 0.0), float(c1.get("y") or 0.0)),
            (float(c2.get("x") or 0.0), float(c2.get("y") or 0.0)),
        )
        signed = d - r1 - r2
        value = max(0.0, signed, abs(r1 - r2) - d)
        return value, "circle_boundary_min_distance", 1e-9, True, signed
    if {a, b} == {"circle", "line"}:
        circle = first if a == "circle" else second
        line = second if a == "circle" else first
        center = circle.get("center") or {}
        radius = float(circle.get("radius") or 0.0)
        start = line.get("start") or {}
        end = line.get("end") or {}
        point = (float(center.get("x") or 0.0), float(center.get("y") or 0.0))
        s = (float(start.get("x") or 0.0), float(start.get("y") or 0.0))
        e = (float(end.get("x") or 0.0), float(end.get("y") or 0.0))
        nearest = platform._point_segment_distance(point, s, e)
        farthest = max(math.dist(point, s), math.dist(point, e))
        signed = nearest - radius
        if nearest <= radius <= farthest:
            value = 0.0  # the segment crosses or touches the circle boundary
        elif radius < nearest:
            value = nearest - radius
        else:
            value = radius - farthest
        return value, "line_circle_boundary_min_distance", 1e-9, True, signed
    exact = platform._exact_distance(first, second)
    if exact is not None:
        digits, method = exact[0], exact[1]
        if digits is not None and method in {"line_segment_min_distance"}:
            # Line-line boundary separation is kept as the existing diagnostic
            # path; R01 only certifies circle pairs and line-circle pairs.
            return float(digits), "display_boundary_diagnostic", None, False, float(digits)
    # Shapely boundary distance is a diagnostic lower bound on the display
    # representation; it is never marked certified.
    try:
        from shapely.geometry import LineString, Point
        def shape(item):
            measured = measure_geometry(item)
            if measured is None:
                raise ValueError("unsupported geometry")
            if measured["kind"] in {"circle", "arc"}:
                center = measured["center_mm"]
                return Point(center[0], center[1]).buffer(measured["radius_mm"])
            points = [tuple(point) for point in measured.get("points_mm") or []]
            if measured["kind"] == "line":
                points = [tuple(measured["start_mm"]), tuple(measured["end_mm"])]
            return LineString(points)
        value = shape(first).distance(shape(second))
        return float(value), "display_boundary_diagnostic", None, False, None
    except Exception as exc:
        raise ValueError(f"boundary distance is unsupported for this pair: {exc}") from exc


def _area(item: dict[str, Any]) -> tuple[float, str, bool, float]:
    measured = measure_geometry(item)
    if measured is None:
        raise ValueError("geometry has no area measurement")
    precision = measured.get("precision") if isinstance(measured.get("precision"), dict) else {}
    if measured["kind"] == "circle":
        return math.pi * float(measured["radius_mm"]) ** 2, "exact_circle_area", True, 0.0
    exact_area = measured.get("exact_area_mm2")
    if exact_area is not None:
        return float(exact_area), "exact_composite_area", True, 0.0
    if measured["kind"] == "outline" and measured.get("closed"):
        points = [tuple(point) for point in measured["points_mm"]]
        signed = 0.0
        for index, point in enumerate(points):
            nxt = points[(index + 1) % len(points)]
            signed += point[0] * nxt[1] - nxt[0] * point[1]
        value = abs(signed) / 2.0
        certified = precision.get("certified") is True
        bound = float(precision.get("area_error_bound_mm2") or 0.0)
        if certified and bound == 0.0:
            return value, "exact_vertex_shoelace", True, 0.0
        # Sampled curve points are not an exact polygon.  Keep the value as a
        # diagnostic but never certify it as an exact area.
        return value, "sampled_shoelace_diagnostic", False, bound
    raise ValueError("area is certified only for closed exact outlines and circles")


def _solve_execution(report: dict[str, Any]) -> dict[str, Any]:
    """Describe the path that actually ran, not just the requested backend."""
    native = report.get("native_result") or {}
    graph = report.get("constraint_graph") or {}
    actual_mode = native.get("mode") or ("constraint_graph" if graph.get("enabled") else "pairwise")
    return {
        "requested_backend": report.get("requested_backend"),
        "backend": report.get("backend"),
        "graph_mode": actual_mode,
        "solve_path": (
            "whole_sketch_constraint_graph"
            if actual_mode == "constraint_graph" else "pairwise_transport"
        ),
        "component_count": graph.get("component_count", 1 if actual_mode != "constraint_graph" else 0),
        "components": graph.get("components") or [],
        "builtin_fallback_constraint_ids": list(
            report.get("builtin_fallback_constraint_ids") or []
        ),
        "native_residuals": [
            {
                "constraint_id": item.get("constraint_id"),
                "kind": item.get("kind"),
                "residual": item.get("residual"),
                "tolerance": item.get("tolerance"),
                "unit": item.get("unit") or ("deg" if item.get("metric") == "angle_error_deg" else "mm"),
            }
            for item in report.get("constraints") or []
        ],
        "all_verified": bool(report.get("verified")),
    }


def _install_constraints(platform, register: Callable[..., None]) -> None:
    def capabilities(params, context):
        return {"result": platform._constraint_capabilities(params, context)["result"]}

    def solve(params, context):
        workspace = platform._workspace(context)
        symbol_table = params.get("symbol_table") or {}
        if not isinstance(symbol_table, dict) or not symbol_table:
            raise ValueError("constraint.solve requires a symbol_table mapping refs to geometry ids")
        constraints = list(params.get("constraints") or [])
        if not constraints:
            raise ValueError("constraint.solve requires at least one constraint")
        for ref, ids in symbol_table.items():
            if not isinstance(ids, list) or not ids:
                raise ValueError(f"symbol {ref} must map to a non-empty geometry id list")
            for geometry_id in ids:
                _geom_by_id(workspace, int(geometry_id))
        # ConstructionConstraint is a discriminated union; use the project's
        # existing validator through pydantic's TypeAdapter.
        from pydantic import TypeAdapter
        adapter = TypeAdapter(ConstructionConstraint)
        parsed = [adapter.validate_python(item) for item in constraints]
        try:
            solved, report = solve_geometric_constraints(
                workspace.geometries,
                {str(ref): [int(value) for value in ids] for ref, ids in symbol_table.items()},
                parsed,
                unit_scale=float(params.get("unit_scale", 1.0)),
                backend=str(params.get("backend", "auto")),
            )
        except ConstraintSolveError as exc:
            raise ValueError(f"{exc.code}: {exc.message}") from exc
        operation = {
            "operation_id": f"op:{workspace.candidate_id[-8:]}:{len(workspace.operations) + 1}",
            "tool_id": "constraint.solve",
            "parameters": params,
            "units": "mm",
            "backend": report.get("backend"),
        }
        workspace.replace_geometries(
            solved, operation,
            edit_result={"constraint_solve": report, "result_count": len(solved)},
        )
        affected = sorted({
            int(value) for ids in symbol_table.values() for value in ids
        })
        execution = _solve_execution(report)
        evidence = make_evidence(
            evidence_type="execution",
            tool_id="constraint.solve",
            capability="constraint.solve",
            object_ids=[str(item) for item in affected],
            object_roles=["solved"] * len(affected),
            scene=workspace.scene(),
            property_name="constraint_residuals",
            actual_value=float(report["constraint_count"]),
            unit="count",
            error_bound_mm=0.0,
            semantic="native_constraint_solve_with_residuals",
            payload={"solve_report": report, "execution": execution,
                     "geometry_hash": geometry_evidence_hash(solved)},
            status="succeeded",
            executed_at=utc_now_iso(),
        )
        return {
            "result": {
                "geometry_ids": [str(item.get("id")) for item in solved],
                "geometries": solved,
                "scene_version": workspace.scene().version_id,
                "solve_report": report,
                "execution": execution,
                "constraints": report.get("constraints") or [],
            },
            "evidence": evidence,
        }

    def verify(params, context):
        workspace = platform._workspace(context)
        constraints = list(params.get("constraints") or [])
        if not constraints:
            raise ValueError("constraint.verify requires at least one constraint")
        requested_id = params.get("constraint_id")
        reports = []
        raw_symbols = params.get("symbol_table") or {}
        from pydantic import TypeAdapter
        adapter = TypeAdapter(ConstructionConstraint)
        for item in constraints:
            constraint = adapter.validate_python(item)
            target_id = _resolve_ref(constraint.target_ref, raw_symbols)
            reference_id = _resolve_ref(constraint.reference_ref, raw_symbols)
            target = _geom_by_id(workspace, target_id)
            reference = _geom_by_id(workspace, reference_id)
            residual, metric = _residual(target, reference, constraint)
            tolerance = (
                constraint.angle_tolerance_deg
                if constraint.kind in {"parallel", "perpendicular"}
                else constraint.tolerance
            )
            unit = "deg" if metric == "angle_error_deg" else "mm"
            reports.append({
                "constraint_id": constraint.constraint_id,
                "kind": constraint.kind,
                "target_ref": constraint.target_ref,
                "reference_ref": constraint.reference_ref,
                "target_object_id": str(target_id),
                "reference_object_id": str(reference_id),
                "target_parameter": _constraint_target_parameter(constraint),
                "verified": math.isfinite(residual) and residual <= tolerance,
                "residual": residual,
                "tolerance": tolerance,
                "unit": unit,
                "metric": metric,
            })
        if requested_id is not None:
            selected = [item for item in reports if item["constraint_id"] == requested_id]
            if len(selected) != 1:
                raise ValueError(
                    "constraint.verify constraint_id must identify exactly one supplied constraint"
                )
            report = selected[0]
            reports = [report]
        all_verified = all(item["verified"] for item in reports)
        affected = sorted({
            _resolve_ref(value, raw_symbols)
            for item in constraints
            for value in (item.get("target_ref"), item.get("reference_ref"))
        })
        if requested_id is not None:
            report = reports[0]
            unit = report["unit"]
            value = float(report["residual"])
            payload = {
                "constraints": reports, "all_verified": all_verified,
                "constraint_id": report["constraint_id"], "kind": report["kind"],
                "target_ref": report["target_ref"], "reference_ref": report["reference_ref"],
                "target_object_id": report["target_object_id"],
                "reference_object_id": report["reference_object_id"],
                "target_parameter": report["target_parameter"],
                "residual": value, "tolerance": report["tolerance"],
                "unit": unit, "certified": bool(math.isfinite(value)),
                "acceptance_scope": "single_constraint",
            }
            evidence_record = make_evidence(
                evidence_type="measurement",
                tool_id="constraint.verify",
                capability="constraint.verify",
                object_ids=[report["target_object_id"], report["reference_object_id"]],
                object_roles=["target", "reference"],
                scene=workspace.scene(),
                property_name="constraint_residual",
                actual_value=value,
                unit=unit,
                error_bound_mm=1e-9,
                semantic="independent_single_constraint_residual_check",
                payload=payload,
                status="observed" if math.isfinite(value) else "unverified",
                executed_at=utc_now_iso(),
            )
            return {
                "result": {"value": value, "unit": unit, "kind": "constraint_residual",
                           "certified": bool(math.isfinite(value) and report["verified"]),
                           "constraints": reports, "all_verified": all_verified},
                "evidence": evidence_record,
            }
        evidence_record = make_evidence(
            evidence_type="measurement",
            tool_id="constraint.verify",
            capability="constraint.verify",
            object_ids=[str(item) for item in affected],
            object_roles=["measured"] * len(affected),
            scene=workspace.scene(),
            property_name="constraint_count",
            actual_value=float(len(reports)),
            unit="count",
            error_bound_mm=0.0,
            semantic="independent_constraint_residual_summary",
            payload={"constraints": reports, "all_verified": all_verified,
                     "acceptance_scope": "summary_only"},
            status="observed" if all_verified else "unverified",
            executed_at=utc_now_iso(),
        )
        return {
            "result": {"value": float(len(reports)), "unit": "count",
                       "kind": "constraint_residuals", "certified": all_verified,
                       "constraints": reports, "all_verified": all_verified},
            "evidence": evidence_record,
        }

    register(
        "constraint.capabilities", "查询约束能力", "report native constraint kinds and backends",
        _obj({}), _obj({"native_constraint_kinds": {"type": "array"},
                        "unsupported_constraint_kinds": {"type": "array"},
                        "backends": {"type": "object"}},
                       ["native_constraint_kinds", "unsupported_constraint_kinds", "backends"]),
        capabilities, object_types=["constraint"],
    )
    register(
        "constraint.solve", "执行原生约束求解", "execute the existing native constraint solver",
        _obj({
            "constraints": {"type": "array", "items": {"type": "object"}, "minItems": 1},
            "symbol_table": {"type": "object"},
            "backend": {"type": "string", "enum": ["auto", "builtin", "solvespace", "planegcs"]},
            "unit_scale": {"type": "number", "exclusiveMinimum": 0},
        }, ["constraints", "symbol_table"]),
        _GEOMETRY_RESULT, solve, object_types=["constraint"], side_effects="workspace_only",
    )
    register(
        "constraint.verify", "独立验证约束残差", "independently evaluate residuals without solving",
        _obj({"constraints": {"type": "array", "items": {"type": "object"}, "minItems": 1},
              "symbol_table": {"type": "object"},
              "constraint_id": {"type": "string"}},
             ["constraints"]),
        _MEASURE_RESULT, verify, object_types=["constraint"],
    )


def _constraint_target_parameter(constraint) -> dict[str, Any]:
    """Expose the exact normalized target parameter used by the residual."""
    if constraint.kind == "center_distance":
        return {"distance_mm": float(constraint.distance), "unit": "mm"}
    if constraint.kind == "parallel":
        return {"angle_deg": 0.0, "unit": "deg"}
    if constraint.kind == "perpendicular":
        return {"angle_deg": 90.0, "unit": "deg"}
    if constraint.kind == "equal_radius":
        return {"radius_equal": True, "unit": "mm"}
    if constraint.kind == "equal_size":
        return {"width_equal": True, "height_equal": True, "unit": "mm"}
    if constraint.kind == "concentric":
        return {"center_distance_mm": 0.0, "unit": "mm"}
    return {"kind": constraint.kind}


def _residual(target: dict[str, Any], reference: dict[str, Any], constraint) -> tuple[float, str]:
    """Independent residual evaluation for the six supported constraint kinds."""
    first, second = measure_geometry(target), measure_geometry(reference)
    if first is None or second is None:
        return math.inf, "unsupported_geometry"
    if constraint.kind == "concentric":
        a, b = _center(first), _center(second)
        return (math.inf if a is None or b is None else math.dist(a, b)), "center_distance_mm"
    if constraint.kind == "center_distance":
        a, b = _center(first), _center(second)
        return (math.inf if a is None or b is None else abs(math.dist(a, b) - constraint.distance)), "absolute_distance_error_mm"
    if constraint.kind in {"parallel", "perpendicular"}:
        if first["kind"] != "line" or second["kind"] != "line":
            return math.inf, "unsupported_geometry"
        v1 = (first["end_mm"][0] - first["start_mm"][0], first["end_mm"][1] - first["start_mm"][1])
        v2 = (second["end_mm"][0] - second["start_mm"][0], second["end_mm"][1] - second["start_mm"][1])
        angle = math.degrees(math.acos(max(-1.0, min(1.0,
            abs(v1[0] * v2[0] + v1[1] * v2[1]) / (math.hypot(*v1) * math.hypot(*v2))
        ))))
        target_angle = 0.0 if constraint.kind == "parallel" else 90.0
        return abs(angle - target_angle), "angle_error_deg"
    if constraint.kind == "equal_radius":
        if first["kind"] not in {"circle", "arc"} or second["kind"] not in {"circle", "arc"}:
            return math.inf, "unsupported_geometry"
        return abs(float(first["radius_mm"]) - float(second["radius_mm"])), "radius_error_mm"
    if constraint.kind == "equal_size":
        a, b = first.get("bounds"), second.get("bounds")
        if not a or not b:
            return math.inf, "unsupported_geometry"
        return max(
            abs((a["max_x"] - a["min_x"]) - (b["max_x"] - b["min_x"])),
            abs((a["max_y"] - a["min_y"]) - (b["max_y"] - b["min_y"])),
        ), "size_error_mm"
    return math.inf, "unsupported_constraint"


def install_a2_tools(platform) -> None:
    """Register every A2 tool that has a real adapter."""

    def register(
        tool_id: str,
        title: str,
        capability: str,
        input_schema: dict[str, Any],
        output_schema: dict[str, Any],
        adapter: Callable[[dict[str, Any], Any], dict[str, Any]],
        *,
        object_types: list[str] | None = None,
        side_effects: str = "none",
        precision: dict[str, Any] | None = None,
    ) -> None:
        if platform.registry.get(tool_id) is not None:
            if tool_id != "edit.translate":
                # A1 already registered this exact capability.  Do not replace
                # the accepted descriptor or its adapter.
                return
            platform.registry._descriptors.pop(tool_id, None)
            platform.registry._adapters.pop(tool_id, None)
        if precision is None:
            family = tool_id.split(".", 1)[0]
            precision = {
                "construct": {
                    "representation": "native_exact",
                    "authoritative_source": "stored_endpoints_or_control_points",
                    "display_sampling_authoritative": False,
                    "tolerance_mm": 0.0,
                },
                "edit": {
                    "identity": "source_map",
                    "mapping": "one_to_one_or_declared_duplicate",
                    "tolerance_mm": 0.0,
                },
                "measure": {
                    "grading": "phase4",
                    "unit": "mm",
                    "absolute_tolerance_mm": 0.5,
                    "unverified_marking": True,
                },
                "constraint": {
                    "grading": "residual",
                    "residual_tolerance": 0.001,
                    "backend": "explicit_request_only",
                },
            }[family]
        descriptor = ToolDescriptor(
            tool_id=tool_id,
            title=title,
            capability=capability,
            input_schema=input_schema,
            output_schema=output_schema,
            applicable_object_types=object_types or [],
            precision=precision,
            side_effects=side_effects,
            permission_scope=["cad.read"] if side_effects == "none" else ["cad.write"],
            allowed_roles=["generator", "verifier"],
            timeout_ms=60000,
            resource_budget={"max_output_objects": 5000},
            error_codes=["EXECUTION_REJECTED", "EXECUTION_ERROR"],
        )
        platform.registry.register(descriptor, adapter)

    _install_construction(platform, register)
    _install_edits(platform, register)
    _install_measures(platform, register)
    _install_constraints(platform, register)


__all__ = ["install_a2_tools"]
