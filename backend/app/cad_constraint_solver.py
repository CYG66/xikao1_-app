"""Deterministic geometric-constraint solving for construction candidates.

The module is an adapter boundary: construction code depends on this API, not
on a specific native solver.  The built-in backend handles the small, explicit
constraint set used by the current PoC.  PlaneGCS and SolveSpace availability
is reported truthfully so a future native adapter can replace the backend
without changing the construction plan schema.
"""

from __future__ import annotations

import importlib.util
import json
import math
import os
import shutil
import subprocess
import sys
from copy import deepcopy
from pathlib import Path
from typing import Annotated, Any, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .arc_semantics import arc_spec_from_mapping, rotate_arc_spec
from .cad_constraint_graph import (
    ConstraintGraph,
    ConstraintGraphEdge,
    build_constraint_graph,
)
from .exact_composite import exact_bounds, exact_points, refresh_exact_geometry


class ConstraintSolveError(ValueError):
    def __init__(self, code: str, message: str, *, constraint_id: str | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.constraint_id = constraint_id
        self.category = ('solver_failed' if code.startswith('constraint_backend_')
                         else 'constraint_unsatisfied' if code == 'constraint_residual_exceeded' else code)


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _BinaryConstraint(_StrictModel):
    constraint_id: str = Field(min_length=1, max_length=64)
    target_ref: str = Field(min_length=1, max_length=128)
    reference_ref: str = Field(min_length=1, max_length=128)
    tolerance: float = Field(default=0.001, gt=0.0, le=1000.0)

    @model_validator(mode="after")
    def distinct_references(self) -> "_BinaryConstraint":
        if self.target_ref == self.reference_ref:
            raise ValueError("target_ref and reference_ref must differ")
        return self


class ConcentricConstraint(_BinaryConstraint):
    kind: Literal["concentric"]


class ParallelConstraint(_BinaryConstraint):
    kind: Literal["parallel"]
    angle_tolerance_deg: float = Field(default=0.01, gt=0.0, le=45.0)


class PerpendicularConstraint(_BinaryConstraint):
    kind: Literal["perpendicular"]
    angle_tolerance_deg: float = Field(default=0.01, gt=0.0, le=45.0)


class EqualRadiusConstraint(_BinaryConstraint):
    kind: Literal["equal_radius"]


class EqualSizeConstraint(_BinaryConstraint):
    kind: Literal["equal_size"]


class CenterDistanceConstraint(_BinaryConstraint):
    kind: Literal["center_distance"]
    distance: float = Field(ge=0.0, le=100000.0)


ConstructionConstraint = Annotated[
    Union[
        ConcentricConstraint,
        ParallelConstraint,
        PerpendicularConstraint,
        EqualRadiusConstraint,
        EqualSizeConstraint,
        CenterDistanceConstraint,
    ],
    Field(discriminator="kind"),
]


def available_constraint_backends() -> dict[str, dict[str, Any]]:
    """Report native solver availability and its actual adapter transport."""
    solvespace = shutil.which("solvespace") or shutil.which("SolveSpace")
    py_slvs = importlib.util.find_spec("slvs") is not None
    py_planegcs = importlib.util.find_spec("planegcs") is not None
    solvespace_python = os.getenv("XLINE_SOLVESPACE_PYTHON", "").strip()
    planegcs_python = os.getenv("XLINE_PLANEGCS_PYTHON", "").strip()
    return {
        "builtin": {"available": True, "executable": None, "transport": "in_process"},
        "solvespace": {
            "available": bool(py_slvs or (solvespace_python and Path(solvespace_python).is_file())),
            "executable": solvespace_python or (sys.executable if py_slvs else solvespace),
            "transport": "isolated_python_worker",
            "package": "slvs",
        },
        "planegcs": {
            "available": bool(py_planegcs or (planegcs_python and Path(planegcs_python).is_file())),
            "executable": planegcs_python or (sys.executable if py_planegcs else None),
            "transport": "isolated_python_worker",
            "package": "planegcs",
        },
    }


def solve_geometric_constraints(
    geometries: list[dict[str, Any]],
    symbol_table: dict[str, list[int]],
    constraints: list[ConstructionConstraint],
    *,
    unit_scale: float,
    backend: Literal["auto", "builtin", "solvespace", "planegcs"] = "auto",
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Solve constraints and verify residuals on an isolated geometry copy."""
    capabilities = available_constraint_backends()
    requested = backend
    auto_preference = os.getenv("XLINE_CONSTRAINT_BACKEND_AUTO", "builtin").strip().lower()
    if auto_preference not in {"builtin", "solvespace", "planegcs"}:
        auto_preference = "builtin"
    selected = auto_preference if backend == "auto" else backend
    if selected != "builtin" and not capabilities[selected]["available"]:
        raise ConstraintSolveError(
            "constraint_backend_unavailable",
            f"约束求解后端 {selected} 当前不可用",
        )

    solved = deepcopy(geometries)
    native_report: dict[str, Any] | None = None
    fallback_ids: list[str] = []
    graph_mode = selected == "planegcs" and _constraint_graph_enabled()
    if selected == "solvespace" and _constraint_graph_enabled():
        raise ConstraintSolveError(
            "constraint_graph_backend_unsupported",
            "统一约束图整草图求解当前只支持 PlaneGCS；未将 SolveSpace 静默降级为逐对求解",
        )
    constraint_graph = (
        _build_constraint_graph(solved, symbol_table, constraints)
        if graph_mode else None
    )
    if selected == "builtin":
        for constraint in constraints:
            target = _single_geometry(solved, symbol_table, constraint.target_ref, constraint.constraint_id)
            reference = _single_geometry(
                solved, symbol_table, constraint.reference_ref, constraint.constraint_id,
            )
            _apply_constraint(target, reference, constraint, unit_scale)
    else:
        # Generic equal-size is a CAD-IR bounds operation, not a primitive
        # exposed by either native sketch solver. Keep that operation explicit
        # and report the hybrid fallback instead of pretending it was native.
        for constraint in constraints:
            if isinstance(constraint, EqualSizeConstraint):
                fallback_ids.append(constraint.constraint_id)
        before_native = deepcopy(solved)
        if graph_mode:
            native_result = _run_native_graph_solver(
                selected,
                solved,
                constraint_graph,
                unit_scale=unit_scale,
                executable=str(capabilities[selected]["executable"]),
            )
        else:
            native_result = _run_native_solver(
                selected,
                solved,
                symbol_table,
                constraints,
                unit_scale=unit_scale,
                executable=str(capabilities[selected]["executable"]),
            )
        solved = native_result["geometries"]
        _verify_native_scope(before_native, solved, symbol_table, constraints)
        native_report = {
            key: value for key, value in native_result.items() if key != "geometries"
        }
        native_report["mode"] = "constraint_graph" if graph_mode else "pairwise"

    reports: list[dict[str, Any]] = []
    for constraint in constraints:
        target = _single_geometry(solved, symbol_table, constraint.target_ref, constraint.constraint_id)
        reference = _single_geometry(
            solved, symbol_table, constraint.reference_ref, constraint.constraint_id,
        )
        residual, metric = _constraint_residual(target, reference, constraint, unit_scale)
        tolerance = (
            constraint.angle_tolerance_deg
            if isinstance(constraint, (ParallelConstraint, PerpendicularConstraint))
            else constraint.tolerance * unit_scale
        )
        verified = math.isfinite(residual) and residual <= tolerance
        reports.append({
            "constraint_id": constraint.constraint_id,
            "kind": constraint.kind,
            "target_ref": constraint.target_ref,
            "reference_ref": constraint.reference_ref,
            "verified": verified,
            "residual": round(residual, 9),
            "tolerance": round(tolerance, 9),
            "metric": metric,
        })
    failures = [item for item in reports if not item['verified']]
    residual_failed_ids = [item['constraint_id'] for item in failures]
    if failures:
        error = ConstraintSolveError(
            'constraint_residual_exceeded',
            '最终几何未同时满足约束：' + ', '.join(residual_failed_ids),
            constraint_id=failures[0]['constraint_id'],
        )
        # Sequential failure is not proof of mathematical infeasibility.
        error.category = 'constraint_unsatisfied'
        error.reports = deepcopy(reports)
        error.failed_constraints = deepcopy(failures)
        error.residual_failed_constraint_ids = residual_failed_ids
        raise error
    return solved, {
        "schema": "cad.constraint-solve.v1",
        "requested_backend": requested,
        "backend": selected,
        "external_backends": capabilities,
        "verified": all(item["verified"] for item in reports),
        "constraint_count": len(reports),
        "constraints": reports,
        "native_result": native_report,
        "constraint_graph": (
            constraint_graph.summary() if constraint_graph is not None
            else {"enabled": False}
        ),
        "residual_failed_constraint_ids": [],
        "builtin_fallback_constraint_ids": fallback_ids,
        "geometry_is_authoritative": True,
    }


def _constraint_graph_enabled() -> bool:
    """Feature flag for whole-sketch solving.  Off preserves pairwise transport."""
    return os.getenv("XLINE_CONSTRAINT_GRAPH", "off").strip().lower() in {
        "1", "true", "on", "yes",
    }


def _build_constraint_graph(
    geometries: list[dict[str, Any]],
    symbol_table: dict[str, list[int]],
    constraints: list[ConstructionConstraint],
) -> ConstraintGraph:
    edges: list[ConstraintGraphEdge] = []
    for constraint in constraints:
        target = _single_geometry(
            geometries, symbol_table, constraint.target_ref, constraint.constraint_id,
        )
        reference = _single_geometry(
            geometries, symbol_table, constraint.reference_ref, constraint.constraint_id,
        )
        edges.append(ConstraintGraphEdge(
            constraint_id=constraint.constraint_id,
            kind=constraint.kind,
            target_ref=constraint.target_ref,
            reference_ref=constraint.reference_ref,
            target_geometry_id=int(target["id"]),
            reference_geometry_id=int(reference["id"]),
            constraint=constraint,
        ))
    return build_constraint_graph(
        [int(geometry["id"]) for geometry in geometries], edges,
    )


def _run_native_graph_solver(
    backend: Literal["solvespace", "planegcs"],
    geometries: list[dict[str, Any]],
    graph: ConstraintGraph | None,
    *,
    unit_scale: float,
    executable: str,
) -> dict[str, Any]:
    if graph is None:
        raise ConstraintSolveError(
            "constraint_graph_invalid_request", "缺少统一约束图请求",
        )
    components: list[dict[str, Any]] = []
    expected_constraint_ids: list[str] = []
    expected_components: dict[str, set[str]] = {}
    for component in graph.components:
        edges = [{
            "constraint_id": edge.constraint_id,
            "target_geometry_id": int(edge.target_geometry_id),
            "reference_geometry_id": int(edge.reference_geometry_id),
            "constraint": edge.constraint.model_dump(mode="json"),
        } for edge in component.edges]
        expected_constraint_ids.extend(edge["constraint_id"] for edge in edges)
        expected_components[component.component_id] = {
            edge["constraint_id"] for edge in edges
        }
        components.append({
            **component.summary(),
            "edges": edges,
        })
    payload = {
        "schema": "cad.native-constraint-request.v1",
        "mode": "constraint_graph",
        "backend": backend,
        "geometries": geometries,
        "components": components,
        "unit_scale": unit_scale,
    }
    result = _invoke_native_worker(
        backend, payload, expected_geometry_count=len(geometries),
        executable=executable,
    )
    if result.get("schema") != "cad.native-constraint-result.v1":
        raise ConstraintSolveError(
            "constraint_backend_invalid_response",
            f"约束求解后端 {backend} 返回了错误的 schema",
        )
    if result.get("backend") != backend:
        raise ConstraintSolveError(
            "constraint_backend_invalid_response",
            f"约束求解后端 {backend} 返回了错误的来源身份",
        )
    if result.get("mode") != "constraint_graph":
        raise ConstraintSolveError(
            "constraint_backend_invalid_response",
            f"约束求解后端 {backend} 未按统一约束图模式返回",
        )

    def invalid(detail: str) -> None:
        raise ConstraintSolveError(
            "constraint_backend_invalid_response",
            f"约束求解后端 {backend} 响应协议不完整：{detail}",
        )

    output = result.get("geometries")
    if not isinstance(output, list) or len(output) != len(geometries):
        invalid("图元集合长度不匹配")
    expected_geometry_ids = [int(item.get("id", -1)) for item in geometries]
    returned_geometry_ids: list[int] = []
    for expected, actual in zip(geometries, output):
        if not isinstance(actual, dict):
            invalid("图元记录不是字典")
        try:
            actual_id = int(actual.get("id"))
        except (TypeError, ValueError):
            invalid("图元缺少可解析的身份")
        returned_geometry_ids.append(actual_id)
        if actual_id != int(expected.get("id", -1)):
            invalid(f"图元身份或顺序异常：{actual_id}")
        for key in ("type", "source_step_id", "logical_object_id", "assembly_id"):
            if key in expected and actual.get(key) != expected.get(key):
                invalid(f"图元 {actual_id} 的 {key} 身份异常")
        expected_exact = expected.get("exact_composite")
        if isinstance(expected_exact, dict):
            actual_exact = actual.get("exact_composite")
            if (
                not isinstance(actual_exact, dict)
                or actual_exact.get("source_step_id")
                != expected_exact.get("source_step_id")
            ):
                invalid(f"图元 {actual_id} 的精确复合来源身份异常")
    if returned_geometry_ids != expected_geometry_ids:
        invalid("图元集合缺失、重复或未知")

    reports = result.get("components")
    if not isinstance(reports, list) or len(reports) != len(graph.components):
        invalid("未返回全部约束图连通分量")
    seen_components: set[str] = set()
    returned_constraint_ids: list[str] = []
    for report in reports:
        if not isinstance(report, dict):
            invalid("分量记录不是字典")
        component_id = report.get("component_id")
        if not isinstance(component_id, str) or component_id not in expected_components:
            invalid(f"未知或缺失的分量 ID：{component_id!r}")
        if component_id in seen_components:
            invalid(f"重复的分量 ID：{component_id}")
        seen_components.add(component_id)
        constraints = report.get("constraints")
        if not isinstance(constraints, list):
            invalid(f"分量 {component_id} 的约束记录不是列表")
        for item in constraints:
            if not isinstance(item, dict):
                invalid(f"分量 {component_id} 的约束记录不是字典")
            constraint_id = item.get("constraint_id")
            if not isinstance(constraint_id, str):
                invalid(f"分量 {component_id} 的约束缺少 ID")
            if constraint_id not in expected_components[component_id]:
                invalid(
                    f"约束 {constraint_id} 归属到错误分量 {component_id}"
                )
            if constraint_id in returned_constraint_ids:
                invalid(f"重复的约束 ID：{constraint_id}")
            returned_constraint_ids.append(constraint_id)
    if seen_components != set(expected_components):
        invalid("分量集合缺失或未知")
    if (
        len(returned_constraint_ids) != len(expected_constraint_ids)
        or sorted(returned_constraint_ids) != sorted(expected_constraint_ids)
    ):
        invalid("约束集合缺失、重复或未知")

    flat_reports = result.get("constraints")
    if not isinstance(flat_reports, list):
        invalid("顶层约束记录不是列表")
    flat_ids: list[str] = []
    for item in flat_reports:
        if not isinstance(item, dict):
            invalid("顶层约束记录不是字典")
        constraint_id = item.get("constraint_id")
        if not isinstance(constraint_id, str):
            invalid("顶层约束缺少 ID")
        flat_ids.append(constraint_id)
    if (
        len(flat_ids) != len(expected_constraint_ids)
        or len(flat_ids) != len(set(flat_ids))
        or sorted(flat_ids) != sorted(expected_constraint_ids)
    ):
        invalid("顶层约束集合缺失、重复或未知")
    return result


def _run_native_solver(
    backend: Literal["solvespace", "planegcs"],
    geometries: list[dict[str, Any]],
    symbol_table: dict[str, list[int]],
    constraints: list[ConstructionConstraint],
    *,
    unit_scale: float,
    executable: str,
) -> dict[str, Any]:
    payload = {
        "schema": "cad.native-constraint-request.v1",
        "backend": backend,
        "geometries": geometries,
        "symbol_table": symbol_table,
        "constraints": [item.model_dump(mode="json") for item in constraints],
        "unit_scale": unit_scale,
    }
    return _invoke_native_worker(
        backend, payload, expected_geometry_count=len(geometries),
        executable=executable,
    )


def _invoke_native_worker(
    backend: Literal["solvespace", "planegcs"],
    payload: dict[str, Any],
    *,
    expected_geometry_count: int,
    executable: str,
) -> dict[str, Any]:
    timeout_seconds = float(os.getenv("XLINE_NATIVE_SOLVER_TIMEOUT_SECONDS", "8"))
    timeout_seconds = min(60.0, max(0.5, timeout_seconds))
    try:
        completed = subprocess.run(
            [executable, "-m", "app.native_constraint_worker"],
            input=json.dumps(payload, ensure_ascii=False),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            cwd=str(Path(__file__).resolve().parents[1]),
            timeout=timeout_seconds,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise ConstraintSolveError(
            "constraint_backend_timeout",
            f"约束求解后端 {backend} 超过 {timeout_seconds:g} 秒未返回",
        ) from exc
    except OSError as exc:
        raise ConstraintSolveError(
            "constraint_backend_start_failed",
            f"无法启动约束求解后端 {backend}：{exc}",
        ) from exc
    try:
        result = json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        detail = completed.stderr.strip()[-500:]
        raise ConstraintSolveError(
            "constraint_backend_invalid_response",
            f"约束求解后端 {backend} 返回了无效结果：{detail or '非 JSON 输出'}",
        ) from exc
    if not isinstance(result, dict):
        raise ConstraintSolveError(
            "constraint_backend_invalid_response",
            f"约束求解后端 {backend} 返回的结果不是 JSON 对象",
        )
    if completed.returncode != 0 or result.get("schema") != "cad.native-constraint-result.v1":
        message = str(result.get("message") or completed.stderr.strip() or "原生求解失败")
        raise ConstraintSolveError(
            "constraint_backend_failed",
            f"约束求解后端 {backend} 失败：{message}",
        )
    output = result.get("geometries")
    if not isinstance(output, list) or len(output) != expected_geometry_count:
        raise ConstraintSolveError(
            "constraint_backend_invalid_response",
            f"约束求解后端 {backend} 未返回完整图元集合",
        )
    return result


def _verify_native_scope(
    before: list[dict[str, Any]],
    after: list[dict[str, Any]],
    symbol_table: dict[str, list[int]],
    constraints: list[ConstructionConstraint],
) -> None:
    target_ids = {
        int(geometry_id)
        for constraint in constraints
        for geometry_id in symbol_table.get(constraint.target_ref, [])
    }
    before_by_id = {int(item.get("id", -1)): item for item in before}
    after_by_id = {int(item.get("id", -1)): item for item in after}
    if set(before_by_id) != set(after_by_id):
        raise ConstraintSolveError(
            "constraint_backend_scope_violation", "原生求解器改变了图元集合",
        )
    for geometry_id, source in before_by_id.items():
        if geometry_id not in target_ids and after_by_id[geometry_id] != source:
            raise ConstraintSolveError(
                "constraint_backend_scope_violation",
                f"原生求解器越界修改了非目标图元 {geometry_id}",
            )


def _single_geometry(
    geometries: list[dict[str, Any]], refs: dict[str, list[int]],
    output_ref: str, constraint_id: str,
) -> dict[str, Any]:
    ids = refs.get(output_ref)
    if not ids:
        raise ConstraintSolveError(
            "constraint_unknown_reference",
            f"约束引用不存在：{output_ref}",
            constraint_id=constraint_id,
        )
    if len(ids) != 1:
        raise ConstraintSolveError(
            "constraint_requires_single_geometry",
            f"约束引用 {output_ref} 包含 {len(ids)} 个图元，当前约束要求单图元",
            constraint_id=constraint_id,
        )
    geometry_id = int(ids[0])
    for geometry in geometries:
        if int(geometry.get("id", -1)) == geometry_id:
            return geometry
    raise ConstraintSolveError(
        "constraint_geometry_missing",
        f"约束引用 {output_ref} 对应图元不存在",
        constraint_id=constraint_id,
    )


def _apply_constraint(
    target: dict[str, Any], reference: dict[str, Any],
    constraint: ConstructionConstraint, unit_scale: float,
) -> None:
    if isinstance(constraint, ConcentricConstraint):
        tx, ty = _center(target)
        rx, ry = _center(reference)
        _translate(target, rx - tx, ry - ty)
        return
    if isinstance(constraint, (ParallelConstraint, PerpendicularConstraint)):
        target_angle = _direction_angle(target)
        reference_angle = _direction_angle(reference)
        desired = reference_angle + (math.pi / 2 if isinstance(constraint, PerpendicularConstraint) else 0.0)
        _rotate(target, _normalize_signed_angle(desired - target_angle))
        return
    if isinstance(constraint, EqualRadiusConstraint):
        if target.get("type") not in {"circle", "arc"} or reference.get("type") not in {"circle", "arc"}:
            raise ConstraintSolveError(
                "constraint_geometry_type_unsupported",
                "等半径约束只支持圆或圆弧",
                constraint_id=constraint.constraint_id,
            )
        target["radius"] = float(reference["radius"])
        return
    if isinstance(constraint, EqualSizeConstraint):
        tw, th = _size(target)
        rw, rh = _size(reference)
        if tw <= 0 or th <= 0:
            raise ConstraintSolveError(
                "constraint_degenerate_geometry",
                "目标图元尺寸为零，无法应用等尺寸约束",
                constraint_id=constraint.constraint_id,
            )
        _scale(target, rw / tw, rh / th)
        return
    if isinstance(constraint, CenterDistanceConstraint):
        tx, ty = _center(target)
        rx, ry = _center(reference)
        dx, dy = tx - rx, ty - ry
        length = math.hypot(dx, dy)
        ux, uy = ((1.0, 0.0) if length <= 1e-12 else (dx / length, dy / length))
        distance = constraint.distance * unit_scale
        _translate(target, rx + ux * distance - tx, ry + uy * distance - ty)
        return
    raise ConstraintSolveError(
        "constraint_kind_unsupported", f"不支持约束 {constraint.kind}",
        constraint_id=constraint.constraint_id,
    )


def _constraint_residual(
    target: dict[str, Any], reference: dict[str, Any],
    constraint: ConstructionConstraint, unit_scale: float,
) -> tuple[float, str]:
    if isinstance(constraint, ConcentricConstraint):
        tx, ty = _center(target); rx, ry = _center(reference)
        return math.hypot(tx - rx, ty - ry), "distance_mm"
    if isinstance(constraint, (ParallelConstraint, PerpendicularConstraint)):
        delta = abs(math.degrees(_normalize_signed_angle(
            _direction_angle(target) - _direction_angle(reference)
        )))
        delta = min(delta, abs(180.0 - delta))
        expected = 90.0 if isinstance(constraint, PerpendicularConstraint) else 0.0
        return abs(delta - expected), "angle_deg"
    if isinstance(constraint, EqualRadiusConstraint):
        return abs(float(target["radius"]) - float(reference["radius"])), "radius_delta_mm"
    if isinstance(constraint, EqualSizeConstraint):
        tw, th = _size(target); rw, rh = _size(reference)
        return max(abs(tw - rw), abs(th - rh)), "bounds_delta_mm"
    if isinstance(constraint, CenterDistanceConstraint):
        tx, ty = _center(target); rx, ry = _center(reference)
        return abs(math.hypot(tx - rx, ty - ry) - constraint.distance * unit_scale), "distance_delta_mm"
    return math.inf, "unsupported"


def _points(geometry: dict[str, Any]) -> list[dict[str, Any]]:
    values: list[dict[str, Any]] = []
    for key in ("start", "end", "center"):
        if isinstance(geometry.get(key), dict):
            values.append(geometry[key])
    for key in ("vertices", "control_points"):
        if isinstance(geometry.get(key), list):
            values.extend(item for item in geometry[key] if isinstance(item, dict))
    exact = geometry.get("exact_composite")
    if isinstance(exact, dict):
        values.extend(exact_points(exact))
    return values


def _center(geometry: dict[str, Any]) -> tuple[float, float]:
    exact = geometry.get("exact_composite")
    if isinstance(exact, dict):
        bounds = exact_bounds(exact)
        return ((bounds["min_x"] + bounds["max_x"]) / 2.0,
                (bounds["min_y"] + bounds["max_y"]) / 2.0)
    if isinstance(geometry.get("center"), dict):
        center = geometry["center"]
        return float(center["x"]), float(center["y"])
    points = _points(geometry)
    if not points:
        raise ConstraintSolveError("constraint_geometry_type_unsupported", "图元没有可求中心的坐标")
    xs = [float(item["x"]) for item in points]
    ys = [float(item["y"]) for item in points]
    return (min(xs) + max(xs)) / 2.0, (min(ys) + max(ys)) / 2.0


def _size(geometry: dict[str, Any]) -> tuple[float, float]:
    exact = geometry.get("exact_composite")
    if isinstance(exact, dict):
        bounds = exact_bounds(exact)
        return bounds["width_mm"], bounds["height_mm"]
    if geometry.get("type") in {"circle", "arc"}:
        diameter = 2.0 * float(geometry["radius"])
        return diameter, diameter
    points = _points(geometry)
    xs = [float(item["x"]) for item in points]
    ys = [float(item["y"]) for item in points]
    return max(xs) - min(xs), max(ys) - min(ys)


def _direction_angle(geometry: dict[str, Any]) -> float:
    exact = geometry.get("exact_composite")
    if isinstance(exact, dict):
        from .exact_composite import _tangent
        for segment in exact.get("segments") or []:
            if segment.get("kind") == "line":
                start, end = segment["start"], segment["end"]
                return math.atan2(
                    float(end["y"]) - float(start["y"]),
                    float(end["x"]) - float(start["x"]),
                )
            if segment.get("kind") in {"bezier", "spline", "arc"}:
                dx, dy = _tangent(segment, 0.0)
                return math.atan2(dy, dx)
        raise ConstraintSolveError(
            "constraint_geometry_type_unsupported", "精确复合图元没有可求方向的实际成员",
        )
    if geometry.get("type") == "line":
        start, end = geometry["start"], geometry["end"]
    elif geometry.get("type") == "polyline" and len(geometry.get("vertices") or []) >= 2:
        start, end = geometry["vertices"][0], geometry["vertices"][1]
    elif geometry.get("type") == "ellipse" and isinstance(geometry.get("major_axis"), dict):
        axis = geometry["major_axis"]
        return math.atan2(float(axis["y"]), float(axis["x"]))
    else:
        raise ConstraintSolveError(
            "constraint_geometry_type_unsupported", "平行/垂直约束需要线性方向图元",
        )
    return math.atan2(float(end["y"]) - float(start["y"]), float(end["x"]) - float(start["x"]))


def _translate(geometry: dict[str, Any], dx: float, dy: float) -> None:
    for point in _points(geometry):
        point["x"] = float(point["x"]) + dx
        point["y"] = float(point["y"]) + dy
    refresh_exact_geometry(geometry)


def _rotate(geometry: dict[str, Any], angle: float) -> None:
    cx, cy = _center(geometry)
    cos_a, sin_a = math.cos(angle), math.sin(angle)
    for point in _points(geometry):
        x, y = float(point["x"]) - cx, float(point["y"]) - cy
        point["x"] = cx + x * cos_a - y * sin_a
        point["y"] = cy + x * sin_a + y * cos_a
    if geometry.get("type") == "ellipse" and isinstance(geometry.get("major_axis"), dict):
        axis = geometry["major_axis"]
        x, y = float(axis["x"]), float(axis["y"])
        axis["x"] = x * cos_a - y * sin_a
        axis["y"] = x * sin_a + y * cos_a
    if geometry.get("type") == "arc":
        degrees = math.degrees(angle)
        for start_key, end_key in (("start_angle", "end_angle"), ("startAngle", "endAngle")):
            if start_key not in geometry or end_key not in geometry:
                continue
            if start_key == "start_angle":
                spec = arc_spec_from_mapping(
                    geometry,
                    strict=isinstance(geometry.get("clockwise"), bool),
                    source="constraint.rotate",
                )
            else:
                spec = arc_spec_from_mapping(
                    {"start_angle": geometry[start_key],
                     "end_angle": geometry[end_key],
                     "clockwise": geometry.get("clockwise")},
                    strict=isinstance(geometry.get("clockwise"), bool),
                    source="constraint.rotate",
                )
            geometry[start_key], geometry[end_key] = rotate_arc_spec(spec, degrees)
            break
    exact = geometry.get("exact_composite")
    if isinstance(exact, dict):
        for segment in exact.get("segments") or []:
            if segment.get("kind") != "arc":
                continue
            spec = arc_spec_from_mapping(segment, strict=True, source="constraint.rotate.exact")
            start, end = rotate_arc_spec(spec, math.degrees(angle))
            segment["start_angle"] = start
            segment["end_angle"] = end
            refreshed = arc_spec_from_mapping(segment, strict=True, source="constraint.rotate.exact")
            segment["sweep_deg"] = float(refreshed.sweep_deg)
            segment["clockwise"] = bool(refreshed.clockwise)
            segment["full_circle"] = bool(refreshed.full_circle)
        refresh_exact_geometry(geometry)


def _scale(geometry: dict[str, Any], sx: float, sy: float) -> None:
    exact = geometry.get("exact_composite")
    if isinstance(exact, dict) and any(
        segment.get("kind") in {"arc", "bezier", "spline"}
        for segment in exact.get("segments") or []
    ) and not math.isclose(sx, sy, rel_tol=1e-12, abs_tol=1e-12):
        raise ConstraintSolveError(
            "constraint_geometry_type_unsupported",
            "精确复合曲线不支持非等比缩放约束",
        )
    cx, cy = _center(geometry)
    if geometry.get("type") in {"circle", "arc"}:
        if abs(sx - sy) > 1e-9:
            raise ConstraintSolveError(
                "constraint_geometry_type_unsupported", "圆形等尺寸约束要求等比例缩放",
            )
        geometry["radius"] = float(geometry["radius"]) * sx
        return
    for point in _points(geometry):
        point["x"] = cx + (float(point["x"]) - cx) * sx
        point["y"] = cy + (float(point["y"]) - cy) * sy
    if isinstance(exact, dict):
        for segment in exact.get("segments") or []:
            if segment.get("kind") == "arc":
                segment["radius"] = float(segment["radius"]) * sx
        refresh_exact_geometry(geometry)


def _normalize_signed_angle(value: float) -> float:
    return (value + math.pi) % (2.0 * math.pi) - math.pi
