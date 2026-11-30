"""Produce machine-readable B4 evidence through the production entry points.

Run with the project Python (3.11) plus ``XLINE_PLANEGCS_PYTHON`` pointing at a
Python 3.12 interpreter that has ``planegcs==0.9.6`` installed.  The production
worker is still a separate subprocess; nothing here imports planegcs in-process.
"""

from __future__ import annotations

import json
import os
import platform
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(BACKEND_ROOT))

os.environ["XLINE_CONSTRAINT_GRAPH"] = "on"

from app.cad_constraint_solver import (  # noqa: E402
    CenterDistanceConstraint,
    ConcentricConstraint,
    ConstraintSolveError,
    available_constraint_backends,
    solve_geometric_constraints,
)
from app.cad_construction import execute_construction_plan  # noqa: E402


def _semantic(label: str) -> dict:
    return {"label": label, "object_type": "test_object"}


def _circle(step_id: str, x: float, radius: float = 1) -> dict:
    return {
        "op": "add_circle",
        "step_id": step_id,
        "output_ref": step_id.upper(),
        "semantic": _semantic(step_id),
        "center": {"x": x, "y": 0},
        "radius": radius,
    }


def _chain_case() -> dict:
    result = execute_construction_plan({
        "schema_version": "cad.construction-plan.v1",
        "units": "mm",
        "constraint_backend": "planegcs",
        "steps": [_circle("a", 0), _circle("b", 10), _circle("c", 40)],
        "constraints": [
            {"kind": "center_distance", "constraint_id": "ab",
             "target_ref": "A", "reference_ref": "B", "distance": 5},
            {"kind": "center_distance", "constraint_id": "bc",
             "target_ref": "B", "reference_ref": "C", "distance": 20},
        ],
    })
    report = result["constraint_solve"]
    return {
        "centers": [item["center"] for item in result["geometries"]],
        "geometry_ids": [item["id"] for item in result["geometries"]],
        "residuals": [item["residual"] for item in report["constraints"]],
        "verified": report["verified"],
        "native_mode": report["native_result"]["mode"],
        "constraint_graph": report["constraint_graph"],
        "residual_failed_constraint_ids": report["residual_failed_constraint_ids"],
        "model_calls": 0,
    }


def _exact_composite_case() -> dict:
    result = execute_construction_plan({
        "schema_version": "cad.construction-plan.v1",
        "units": "m",
        "constraint_backend": "planegcs",
        "steps": [
            {
                "op": "add_composite_path", "step_id": "path", "output_ref": "path",
                "semantic": _semantic("精确轮廓"), "closed": False,
                "segments": [{
                    "kind": "line", "start": {"x": 0, "y": 0},
                    "end": {"x": 1, "y": 0},
                }],
            },
            {
                "op": "add_line", "step_id": "ref", "output_ref": "ref",
                "semantic": _semantic("参考线"),
                "start": {"x": 5, "y": 0}, "end": {"x": 6, "y": 0},
            },
        ],
        "constraints": [{
            "kind": "center_distance", "constraint_id": "distance",
            "target_ref": "path", "reference_ref": "ref", "distance": 0.01,
        }],
    })
    geometry = result["geometries"][0]
    exact = geometry["exact_composite"]
    report = result["constraint_solve"]
    return {
        "exact_segment": exact["segments"][0],
        "preview_first_vertex": geometry["vertices"][0],
        "source_step_id": exact.get("source_step_id"),
        "residuals": [item["residual"] for item in report["constraints"]],
        "verified": report["verified"],
        "model_calls": 0,
    }


def _equal_size_case() -> dict:
    result = execute_construction_plan({
        "schema_version": "cad.construction-plan.v1",
        "units": "mm",
        "constraint_backend": "planegcs",
        "steps": [
            {
                "op": "add_rectangle", "step_id": "ref", "output_ref": "ref",
                "semantic": _semantic("参考矩形"), "origin": {"x": 0, "y": 0},
                "width": 8, "height": 4,
            },
            {
                "op": "add_rectangle", "step_id": "target", "output_ref": "target",
                "semantic": _semantic("目标矩形"), "origin": {"x": 20, "y": 0},
                "width": 2, "height": 1,
            },
        ],
        "constraints": [{
            "kind": "equal_size", "constraint_id": "same-size",
            "target_ref": "target", "reference_ref": "ref",
        }],
    })
    report = result["constraint_solve"]
    return {
        "verified": report["verified"],
        "builtin_fallback_constraint_ids": report["builtin_fallback_constraint_ids"],
        "native_constraint_status": report["native_result"]["constraints"][0]["status"],
        "model_calls": 0,
    }


def _residual_rejection_case() -> dict:
    try:
        solve_geometric_constraints(
            [
                {"id": 1, "type": "circle", "center": {"x": 0, "y": 0}, "radius": 1},
                {"id": 2, "type": "circle", "center": {"x": 10, "y": 0}, "radius": 1},
            ],
            {"A": [1], "B": [2]},
            [
                ConcentricConstraint(
                    kind="concentric", constraint_id="same",
                    target_ref="B", reference_ref="A",
                ),
                CenterDistanceConstraint(
                    kind="center_distance", constraint_id="apart",
                    target_ref="B", reference_ref="A", distance=10,
                ),
            ],
            unit_scale=1,
            backend="planegcs",
        )
    except ConstraintSolveError as exc:
        return {
            "rejected": True,
            "code": exc.code,
            "category": exc.category,
            "residual_failed_constraint_ids": getattr(
                exc, "residual_failed_constraint_ids", None,
            ),
            "has_conflicting_constraint_ids": hasattr(
                exc, "conflicting_constraint_ids",
            ),
            "model_calls": 0,
        }
    return {"rejected": False, "model_calls": 0}


def main() -> int:
    capabilities = available_constraint_backends()
    if not capabilities["planegcs"]["available"]:
        raise SystemExit(
            "PlanGCS is unavailable; set XLINE_PLANEGCS_PYTHON to a Python 3.12 "
            "interpreter with planegcs==0.9.6"
        )
    evidence = {
        "schema": "cad.b4-evidence.v1",
        "environment": {
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "planegcs_executable": capabilities["planegcs"]["executable"],
            "flag": os.environ.get("XLINE_CONSTRAINT_GRAPH"),
        },
        "cases": {
            "chain": _chain_case(),
            "exact_composite": _exact_composite_case(),
            "equal_size": _equal_size_case(),
            "residual_rejection": _residual_rejection_case(),
        },
        "model_calls": 0,
        "model_cost_usd": 0,
    }
    json.dump(evidence, sys.stdout, ensure_ascii=False, indent=2)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
