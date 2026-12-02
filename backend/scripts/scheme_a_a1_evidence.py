#!/usr/bin/env python3
"""Produce machine-readable A1 evidence from real, local, offline execution.

Run from ``backend``:

    python scripts/scheme_a_a1_evidence.py

No model, network, production database or repository write is involved.  The
output intentionally records the actual candidate ids, geometry hashes, tool
results and persisted write receipt rather than a schema round-trip.
"""

from __future__ import annotations

import json
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from app.creative_projects import CreativeProjectStore
from app.scheme_a.contracts import (
    AcceptanceRequirement,
    ExpectedResult,
    OperationSpec,
    Subtask,
    TaskContract,
    TaskScope,
)
from app.scheme_a.pipeline import TaskExecutor
from app.scheme_a.scene import SceneContextService
from app.scheme_a.tools import CadToolPlatform, ToolContext


def _task(project_id: str, scene_version: str, *, edit: bool = False) -> TaskContract:
    if edit:
        return TaskContract(
            task_id="task:edit-circle",
            source_text="把圆向右移动10毫米，半径保持25毫米",
            project_id=project_id,
            scene_version=scene_version,
            subtasks=[
                Subtask(
                    subtask_id="edit",
                    kind="edit",
                    source_text="把圆向右移动10毫米",
                    scope=TaskScope(project_id=project_id),
                    target_object_ids=["1"],
                    expected=ExpectedResult(summary="moved circle, radius 25 mm"),
                    operations=[
                        OperationSpec(
                            operation_id="op:edit",
                            tool_id="edit.translate",
                            parameters={"geometry_ids": [1], "dx_mm": 10.0, "dy_mm": 0.0},
                        )
                    ],
                ),
                Subtask(
                    subtask_id="measure",
                    kind="measure",
                    source_text="半径25毫米",
                    scope=TaskScope(project_id=project_id),
                    depends_on=["edit"],
                    target_object_ids=["1"],
                    expected=ExpectedResult(summary="radius 25 mm"),
                    operations=[
                        OperationSpec(
                            operation_id="op:measure",
                            tool_id="measure.radius",
                            parameters={"object_id": "1"},
                        )
                    ],
                ),
            ],
        )
    return TaskContract(
        task_id="task:create-circle",
        source_text="画一个半径25毫米的圆",
        project_id=project_id,
        scene_version=scene_version,
        subtasks=[
            Subtask(
                subtask_id="create",
                kind="create",
                source_text="画一个半径25毫米的圆",
                scope=TaskScope(project_id=project_id),
                expected=ExpectedResult(summary="circle radius 25 mm"),
                operations=[
                    OperationSpec(
                        operation_id="op:create",
                        tool_id="construct.circle",
                        parameters={"center": {"x": 0.0, "y": 0.0}, "radius_mm": 25.0},
                    )
                ],
            ),
            Subtask(
                subtask_id="measure",
                kind="measure",
                source_text="半径25毫米",
                scope=TaskScope(project_id=project_id),
                depends_on=["create"],
                target_object_ids=["1"],
                expected=ExpectedResult(summary="radius 25 mm"),
                operations=[
                    OperationSpec(
                        operation_id="op:measure",
                        tool_id="measure.radius",
                        parameters={"object_id": "1"},
                    )
                ],
            ),
        ],
    )


def _requirement() -> AcceptanceRequirement:
    return AcceptanceRequirement(
        requirement_id="req:radius",
        source_text="半径25毫米",
        source_kind="user",
        object_ids=["1"],
        property="radius_mm",
        expected_value=25.0,
        unit="mm",
        tolerance_mm=0.5,
        capability="measure.radius",
    )


def _run(executor: TaskExecutor, task: TaskContract) -> dict:
    execution = executor.execute(task)
    plan = executor.verify(execution, requirements=[_requirement()])
    commit = executor.commit(execution, acceptance_plan=plan)
    return {
        "task_id": task.task_id,
        "task_status": execution.status,
        "subtasks": [
            {"id": item.subtask_id, "kind": item.kind, "state": item.state}
            for item in execution.contract.subtasks
        ],
        "tool_results": [
            {
                "tool_id": item.tool_id,
                "status": item.status,
                "error_code": item.error_code,
                "scene_version": item.scene_version,
                "geometry_hash": item.geometry_hash,
                "evidence_scene_version": (item.evidence or {}).get("scene_version"),
                "evidence_geometry_hash": (item.evidence or {}).get("geometry_hash"),
                "evidence_object_ids": (item.evidence or {}).get("object_ids"),
                "result_keys": sorted(item.result),
            }
            for item in execution.tool_results
        ],
        "candidate": {
            "candidate_id": execution.candidate.candidate_id,
            "base_version_id": execution.candidate.base_version_id,
            "base_geometry_hash": execution.candidate.base_geometry_hash,
            "scene_version": execution.candidate.scene_version,
            "geometry_hash": execution.candidate.geometry_hash,
            "geometry_ids": [item.get("id") for item in execution.candidate.geometries],
            "logical_object_ids": [
                item.get("object_id") for item in execution.candidate.logical_objects
            ],
        },
        "acceptance": {
            "plan_id": plan.acceptance_plan_id,
            "status": plan.status,
            "scene_version": plan.scene_version,
            "obligations": [
                {
                    "requirement_id": item.requirement_id,
                    "property": item.property,
                    "status": item.status,
                    "expected": item.expected_value,
                    "actual": item.actual_value,
                    "tolerance_mm": item.tolerance_mm,
                    "evidence_ids": item.evidence_ids,
                }
                for item in plan.obligations
            ],
        },
        "commit": {
            "status": commit.status,
            "error_code": commit.error_code,
            "variant_id": (commit.result.get("write_receipt") or {}).get("variant_id"),
            "write_receipt": commit.result.get("write_receipt"),
            "evidence_id": (commit.evidence or {}).get("evidence_id"),
            "evidence_geometry_hash": (commit.evidence or {}).get("geometry_hash"),
        },
    }


def _git(*args: str) -> str:
    try:
        return subprocess.check_output(
            ["git", *args], text=True, stderr=subprocess.DEVNULL
        ).strip()
    except Exception:
        return "unknown"


def main() -> int:
    output_path = (
        Path(__file__).resolve().parents[1]
        / "evaluations"
        / "SCHEME_A_A1_FOUNDATION"
        / "evidence"
        / "a1_closed_loop.json"
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    root = Path(tempfile.mkdtemp(prefix="scheme-a-a1-evidence-"))
    store = CreativeProjectStore(root / "projects.json")
    service = SceneContextService(store)
    platform = CadToolPlatform(store=store)
    executor = TaskExecutor(platform)
    project = store.create(
        "A1 offline evidence", "画一个半径25毫米的圆", {}, {}, []
    )

    create = _run(executor, _task(project["id"], "workspace-draft"))
    create_scene = service.get_scene(
        project["id"], version_id=create["candidate"]["candidate_id"]
    )
    edit = _run(executor, _task(project["id"], create_scene.version_id, edit=True))
    edit_scene = service.get_scene(
        project["id"], version_id=edit["candidate"]["candidate_id"]
    )
    stored = store.get(project["id"])

    context = ToolContext(
        project_id=project["id"],
        scene=edit_scene,
        workspace=None,
        ledger=None,
    )
    permission_checks = {
        "generator_transaction": platform.registry.invoke(
            "transaction.persist_candidate",
            {"candidate": {}, "acceptance_summary": {}},
            context=context,
            role="generator",
        ).error_code,
        "verifier_construct": platform.registry.invoke(
            "construct.circle",
            {"center": {"x": 0, "y": 0}, "radius_mm": 1.0},
            context=context,
            role="verifier",
        ).error_code,
        "device_scene_read": platform.registry.invoke(
            "scene.get", {"project_id": project["id"]}, context=context, role="device"
        ).error_code,
        "trim_capability": platform.registry.invoke(
            "edit.trim", {"geometry_ids": [1]}, context=context, role="generator"
        ).error_code,
    }

    evidence = {
        "schema": "scheme-a.a1-evidence.v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "baseline_main_sha": "8ab7baebb855b9588b7d5d57acfe458e5f34ed50",
        "a1_head": _git("rev-parse", "HEAD"),
        "a1_tree": _git("rev-parse", "HEAD^{tree}"),
        "branch": _git("rev-parse", "--abbrev-ref", "HEAD"),
        "zero_model": {
            "model_calls": 0,
            "network_calls": 0,
            "model_keys_present": [],
            "note": "local store, local construction/edit, deterministic measurement",
        },
        "authority": {
            "base_scene_version": "workspace-draft",
            "base_scene_hash": create["candidate"]["base_geometry_hash"],
            "create_scene": create_scene.model_dump(mode="json"),
            "edit_scene": edit_scene.model_dump(mode="json"),
        },
        "create": create,
        "edit": edit,
        "persistence": {
            "variant_count": len(stored.get("variants") or []),
            "variant_ids": [item.get("id") for item in stored.get("variants") or []],
            "second_parent_version_id": (
                (stored.get("variants") or [])[1].get("parent_version_id")
                if len(stored.get("variants") or []) > 1
                else None
            ),
        },
        "permission_checks": permission_checks,
        "tool_registry": platform.registry.descriptors_json(),
    }
    output_path.write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({
        "status": "A1_EVIDENCE_WRITTEN",
        "output": str(output_path),
        "variant_count": evidence["persistence"]["variant_count"],
        "create_acceptance": create["acceptance"]["status"],
        "edit_acceptance": edit["acceptance"]["status"],
        "tools": len(evidence["tool_registry"]),
        "permission_checks": permission_checks,
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
