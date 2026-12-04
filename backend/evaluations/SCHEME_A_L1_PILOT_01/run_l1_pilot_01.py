"""L1-PILOT-01 fixed-case runner.

The same production entry point is used for offline rehearsal and the
conditionally authorised live batch.  Cases differ only in frozen data and
their offline rehearsal scripts; no case-specific generator or CAD handler is
introduced.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import pathlib
import shutil
import sys
import time
from typing import Any

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.creative_projects import CreativeProjectStore
from app.scheme_a.a3_generator import GENERATOR_SYSTEM_PROMPT
from app.scheme_a.a4_verifier import VERIFIER_SYSTEM_PROMPT
from app.scheme_a.a5_orchestrator import (
    DualAgentBudget,
    DualAgentOrchestrator,
    DualAgentRequest,
)
from app.scheme_a.acceptance import CANONICAL_PROPERTIES, PROPERTY_SPECS
from app.scheme_a.agent_control import provider_function_name
from app.scheme_a.contracts import (
    AcceptanceRequirement,
    ExpectedResult,
    OperationSpec,
    Subtask,
    TaskContract,
    TaskScope,
)
from app.scheme_a.execution_trace import ExecutionTrace
from app.scheme_a.live_provider import (
    GENERATOR_PROMPT_SHA_ENV,
    GENERATOR_TOOLS_SHA_ENV,
    LIVE_SEND_ENV,
    MESSAGE_BUILDER_ENV,
    MESSAGE_BUILDER_VERSION,
    VERIFIER_PROMPT_SHA_ENV,
    VERIFIER_TOOLS_SHA_ENV,
    LivePilotPolicy,
    LiveUsageLedger,
    canonical_hash,
)
from app.scheme_a.live_runtime import LiveModelAdapter, tool_provider_payload
from app.scheme_a.pipeline import TaskExecutor
from app.scheme_a.scene import SceneContextService
from app.scheme_a.tools import CadToolPlatform

CASES_PATH = HERE / "cases" / "l1_cases.json"
MANIFEST_PATH = HERE / "authorization_manifest_l1.json"
MODEL = "deepseek-flash"
INPUT_PRICE = 0.30
OUTPUT_PRICE = 1.20
REQUEST_LIMIT = 20
INPUT_TOKENS = 300000
OUTPUT_TOKENS = 40000
MAX_TOTAL_TOKENS = 340000
INITIAL_GENERATION_REQUESTS = 8
INITIAL_VERIFICATION_REQUESTS = 8
REPAIR_REQUESTS = 4
MAX_OUTPUT_TOKENS_PER_REQUEST = 2000
COST_USD = 0.30
WALL_SECONDS = 300
MAX_REPAIRS = 2
BATCH_REQUEST_LIMIT = 60
BATCH_INPUT_TOKENS = 900000
BATCH_OUTPUT_TOKENS = 120000
BATCH_TOTAL_TOKENS = 1020000
BATCH_COST_USD = 0.90
CODE_FILES = (
    "app/scheme_a/a3_generator.py",
    "app/scheme_a/a4_verifier.py",
    "app/scheme_a/a5_orchestrator.py",
    "app/scheme_a/agent_control.py",
    "app/scheme_a/live_runtime.py",
    "app/scheme_a/live_provider.py",
    "app/scheme_a/acceptance.py",
    "app/scheme_a/tools.py",
    "evaluations/SCHEME_A_L1_PILOT_01/cases/l1_cases.json",
    "evaluations/SCHEME_A_L1_PILOT_01/run_l1_pilot_01.py",
)


class Blocked(RuntimeError):
    pass


def code_sha256() -> str:
    digest = hashlib.sha256()
    for relative in CODE_FILES:
        path = ROOT / relative
        digest.update(relative.encode("utf-8"))
        digest.update(path.read_bytes())
    return digest.hexdigest()


def load_cases() -> list[dict[str, Any]]:
    payload = json.loads(CASES_PATH.read_text(encoding="utf-8"))
    if payload.get("schema") != "cad.l1-frozen-development-cases.v1":
        raise Blocked("cases_schema_mismatch")
    if payload.get("batch_id") != "L1-PILOT-01" or payload.get("frozen") is not True:
        raise Blocked("cases_not_frozen")
    cases = payload.get("cases") or []
    if [item.get("case_id") for item in cases] != ["C01", "C02", "C03"]:
        raise Blocked("case_order_or_set_mismatch")
    return cases


def load_manifest(*, offline: bool) -> dict:
    if not MANIFEST_PATH.exists():
        raise Blocked("manifest_missing")
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    if manifest.get("schema") != "cad.l1-pilot-authorization-manifest.v1":
        raise Blocked("manifest_schema_mismatch")
    if manifest.get("model") != {"candidate_model": MODEL, "thinking": "disabled"}:
        raise Blocked("manifest_model_mismatch")
    if manifest.get("batch_id") != "L1-PILOT-01":
        raise Blocked("manifest_batch_mismatch")
    budget = manifest.get("budget") or {}
    expected = {
        "request_limit": BATCH_REQUEST_LIMIT,
        "input_tokens": BATCH_INPUT_TOKENS,
        "output_tokens": BATCH_OUTPUT_TOKENS,
        "max_total_tokens": BATCH_TOTAL_TOKENS,
        "cost_usd": BATCH_COST_USD,
        "max_cases": 3,
    }
    for key, value in expected.items():
        if budget.get(key) != value:
            raise Blocked(f"manifest_budget_mismatch:{key}")
    per_case = manifest.get("per_case") or {}
    expected_case = {
        "request_limit": REQUEST_LIMIT,
        "input_tokens": INPUT_TOKENS,
        "output_tokens": OUTPUT_TOKENS,
        "max_total_tokens": MAX_TOTAL_TOKENS,
        "cost_usd": COST_USD,
        "wall_seconds": WALL_SECONDS,
        "max_repairs": MAX_REPAIRS,
        "initial_generation_requests": INITIAL_GENERATION_REQUESTS,
        "initial_verification_requests": INITIAL_VERIFICATION_REQUESTS,
        "repair_requests": REPAIR_REQUESTS,
        "max_output_tokens_per_request": MAX_OUTPUT_TOKENS_PER_REQUEST,
        "automatic_retries": 0,
        "runs_per_case": 1,
    }
    for key, value in expected_case.items():
        if per_case.get(key) != value:
            raise Blocked(f"manifest_case_budget_mismatch:{key}")
    if manifest.get("price") != {
        "status": "OFFICIAL_VERIFIED",
        "input_usd_per_mtok": INPUT_PRICE,
        "output_usd_per_mtok": OUTPUT_PRICE,
    }:
        raise Blocked("manifest_price_mismatch")
    if manifest.get("history_retained") != {
        "real_requests": 34,
        "tokens": 261323,
        "confirmed_cost_usd": 0.0840516,
        "unknown_risk_usd": 0.0144711,
    }:
        raise Blocked("manifest_history_mismatch")
    if not offline:
        if manifest.get("status") != "AUTH_MANIFEST_READY":
            raise Blocked("manifest_not_ready")
        if manifest.get("code_sha256") != code_sha256():
            raise Blocked("manifest_code_sha_mismatch")
        if manifest.get("price", {}).get("status") != "OFFICIAL_VERIFIED":
            raise Blocked("price_not_verified")
        if not os.environ.get("DEEPSEEK_API_KEY"):
            raise Blocked("provider_credential_missing")
    return manifest


def _usage(role: str, index: int) -> dict:
    return {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120}


def _native(calls: list[tuple[str, dict]], prefix: str, usage_index: int = 0) -> dict:
    return {
        "choices": [{
            "message": {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": f"{prefix}-{index}",
                        "type": "function",
                        "function": {
                            "name": name,
                            "arguments": json.dumps(args, ensure_ascii=False),
                        },
                    }
                    for index, (name, args) in enumerate(calls)
                ],
            },
            "finish_reason": "tool_calls",
        }],
        "usage": {"prompt_tokens": 100 + usage_index, "completion_tokens": 20,
                  "total_tokens": 120 + usage_index},
        "model": MODEL,
    }


class ScriptedTransport:
    def __init__(self, generator: list[dict], verifier: list[dict]):
        self.payloads: list[dict] = []
        self.counts = {"generator": 0, "verifier": 0}
        self.scripts = {"generator": list(generator), "verifier": list(verifier)}

    def open(self, payload):
        self.payloads.append(payload)
        system = str(payload["messages"][0].get("content") or "")
        role = "generator" if system == GENERATOR_SYSTEM_PROMPT else "verifier"
        index = self.counts[role]
        self.counts[role] += 1
        if index >= len(self.scripts[role]):
            raise AssertionError(f"unscripted {role} turn {index}")
        return object(), self.scripts[role][index]

    @staticmethod
    def unpack(result):
        return result

    @staticmethod
    def read_body(response, connection, deadline):
        return json.dumps(response, ensure_ascii=False)

    @staticmethod
    def close(connection, response):
        return None


def _plan_call(calls: list[tuple[str, dict]], task_id: str = "task",
               operation: str = "create", source_text: str = "",
               quantity: int = 1, target: list[str] | None = None,
               scope: str | None = None) -> dict:
    return {
        "tasks": [{
            "task_id": task_id,
            "calls": [
                {"tool_id": provider_function_name(tool_id), "arguments": args}
                for tool_id, args in calls
            ],
            "contract": {
                "operation": operation,
                "source_text": source_text,
                "quantity": quantity,
                "scope": scope or ("objects" if target else "scene"),
                "target_object_ids": list(target or []),
            },
        }],
    }


def _obligation(rid, prop, expected, unit, objects, source):
    return {
        "requirement_id": rid, "property": prop, "source": "user",
        "source_text": source, "expected_value": expected, "unit": unit,
        "tolerance": 0.000001, "object_ids": list(objects),
    }


def _measurement(rid, tool_id, args):
    return {"requirement_id": rid, "tool_id": provider_function_name(tool_id),
            "arguments": args}


def _verifier_script(obligations, measurements, units):
    return [
        _native([("agent__acceptance_plan", {"obligations": obligations})], "v1"),
        _native([("agent__measure", {"measurements": measurements})], "v2"),
        _native([("agent__coverage_review", {"units": units, "uncovered": []})], "v3"),
        _native([("agent__finish", {})], "v4"),
    ]


def _C01_scripts(case: dict):
    text = case["user_text"]
    s1 = "在空白草图中创建一条从原点 (0,0) 到 (100,0) 的水平直线"
    s2 = "长度 100 mm"
    s3 = "只创建这一条直线，不要添加其他对象"
    calls = [("construct.line", {"start": {"x": 0.0, "y": 0.0},
                                 "end": {"x": 100.0, "y": 0.0}})]
    generator = [
        _native([("agent__execute_plan", _plan_call(calls, "line", source_text=s1))], "g1"),
        _native([("agent__output_candidate", {"task_kind": "modify"})], "g2"),
    ]
    obligations = [
        _obligation("r-start-x", "start_x_mm", 0.0, "mm", ["1"], s1),
        _obligation("r-start-y", "start_y_mm", 0.0, "mm", ["1"], s1),
        _obligation("r-end-x", "end_x_mm", 100.0, "mm", ["1"], s1),
        _obligation("r-end-y", "end_y_mm", 0.0, "mm", ["1"], s1),
        _obligation("r-length", "length_mm", 100.0, "mm", ["1"], s2),
        _obligation("r-count", "geometry_count", 1.0, "count", [], s3),
    ]
    measurements = [
        _measurement("r-start-x", "measure.endpoints", {"geometry_id": 1, "end": "start", "axis": "x"}),
        _measurement("r-start-y", "measure.endpoints", {"geometry_id": 1, "end": "start", "axis": "y"}),
        _measurement("r-end-x", "measure.endpoints", {"geometry_id": 1, "end": "end", "axis": "x"}),
        _measurement("r-end-y", "measure.endpoints", {"geometry_id": 1, "end": "end", "axis": "y"}),
        _measurement("r-length", "measure.length", {"object_id": "1"}),
        _measurement("r-count", "scene.get", {}),
    ]
    units = [
        {"unit_id": "u1", "source": "user", "source_text": s1,
         "obligation_ids": ["r-start-x", "r-start-y", "r-end-x", "r-end-y"], "status": "covered"},
        {"unit_id": "u2", "source": "user", "source_text": s2,
         "obligation_ids": ["r-length"], "status": "covered"},
        {"unit_id": "u3", "source": "user", "source_text": s3,
         "obligation_ids": ["r-count"], "status": "covered"},
    ]
    return generator, _verifier_script(obligations, measurements, units)


def _C02_scripts(case: dict):
    text = case["user_text"]
    s1 = "第一个圆的圆心为(0,0)，半径5 mm"
    s2 = "第二个圆的圆心为(40,0)，半径8 mm"
    s3 = "仅创建这两个圆，不添加其他对象"
    calls = [
        ("construct.circle", {"center": {"x": 0.0, "y": 0.0}, "radius_mm": 5.0}),
        ("construct.circle", {"center": {"x": 40.0, "y": 0.0}, "radius_mm": 8.0}),
    ]
    tasks = [
        _plan_call([calls[0]], "circle-1", source_text=s1, scope="objects")["tasks"][0],
        _plan_call([calls[1]], "circle-2", source_text=s2, scope="objects")["tasks"][0],
    ]
    generator = [
        _native([("agent__execute_plan", {"tasks": [tasks[0]]})], "g1"),
        _native([("agent__execute_plan", {"tasks": [tasks[1]]})], "g2"),
        _native([("agent__output_candidate", {"task_kind": "modify"})], "g3"),
    ]
    obligations = [
        _obligation("r-c1-x", "center_x_mm", 0.0, "mm", ["1"], s1),
        _obligation("r-c1-y", "center_y_mm", 0.0, "mm", ["1"], s1),
        _obligation("r-c1-r", "radius_mm", 5.0, "mm", ["1"], s1),
        _obligation("r-c2-x", "center_x_mm", 40.0, "mm", ["2"], s2),
        _obligation("r-c2-y", "center_y_mm", 0.0, "mm", ["2"], s2),
        _obligation("r-c2-r", "radius_mm", 8.0, "mm", ["2"], s2),
        _obligation("r-distance", "center_distance_mm", 40.0, "mm", ["1", "2"], s2),
        _obligation("r-count", "geometry_count", 2.0, "count", [], s3),
    ]
    measurements = [
        _measurement("r-c1-x", "measure.center", {"geometry_id": 1, "axis": "x"}),
        _measurement("r-c1-y", "measure.center", {"geometry_id": 1, "axis": "y"}),
        _measurement("r-c1-r", "measure.radius", {"object_id": "1"}),
        _measurement("r-c2-x", "measure.center", {"geometry_id": 2, "axis": "x"}),
        _measurement("r-c2-y", "measure.center", {"geometry_id": 2, "axis": "y"}),
        _measurement("r-c2-r", "measure.radius", {"object_id": "2"}),
        _measurement("r-distance", "measure.center_distance",
                     {"first_geometry_id": 1, "second_geometry_id": 2}),
        _measurement("r-count", "scene.get", {}),
    ]
    units = [
        {"unit_id": "u0", "source": "user", "source_text": "在空白草图中创建两个圆",
         "obligation_ids": ["r-c1-r", "r-c2-r", "r-count"], "status": "covered"},
        {"unit_id": "u1", "source": "user", "source_text": s1,
         "obligation_ids": ["r-c1-x", "r-c1-y", "r-c1-r"], "status": "covered"},
        {"unit_id": "u2", "source": "user", "source_text": s2,
         "obligation_ids": ["r-c2-x", "r-c2-y", "r-c2-r", "r-distance"], "status": "covered"},
        {"unit_id": "u3", "source": "user", "source_text": s3,
         "obligation_ids": ["r-count"], "status": "covered"},
    ]
    return generator, _verifier_script(obligations, measurements, units)


def _C03_scripts(case: dict):
    text = case["user_text"]
    s1 = "将当前选中的圆向右平移5毫米"
    s2 = "半径保持不变"
    s3 = "其他对象不得修改或新增"
    calls = [("edit.translate", {"geometry_ids": [1], "dx_mm": 5.0, "dy_mm": 0.0})]
    generator = [
        _native([("agent__execute_plan", _plan_call(
            calls, "translate-selected", operation="modify", source_text=s1,
            target=["obj_circle_1"],
        ))], "g1"),
        _native([("agent__output_candidate", {"task_kind": "modify"})], "g2"),
    ]
    # A correction turn that preserves the already-correct geometry.  It is
    # only used when acceptance asks for a bounded repair; the frozen case and
    # the independent evaluation stay unchanged.
    generator += [
        _native([("agent__execute_plan", _plan_call(
            [("edit.translate", {"geometry_ids": [1], "dx_mm": 0.0, "dy_mm": 0.0})],
            "translate-selected", operation="modify", source_text=s1,
            target=["obj_circle_1"],
        ))], "g3"),
        _native([("agent__output_candidate", {"task_kind": "modify"})], "g4"),
    ]
    obligations = [
        _obligation("r-moved-x", "center_x_mm", 5.0, "mm", ["1"], s1),
        _obligation("r-moved-y", "center_y_mm", 0.0, "mm", ["1"], s1),
        _obligation("r-moved-r", "radius_mm", 5.0, "mm", ["1"], s2),
        _obligation("r-keep-x", "center_x_mm", 20.0, "mm", ["2"], s3),
        _obligation("r-keep-y", "center_y_mm", 0.0, "mm", ["2"], s3),
        _obligation("r-keep-r", "radius_mm", 5.0, "mm", ["2"], s3),
        _obligation("r-count", "geometry_count", 2.0, "count", [], s3),
    ]
    measurements = [
        _measurement("r-moved-x", "measure.center", {"geometry_id": 1, "axis": "x"}),
        _measurement("r-moved-y", "measure.center", {"geometry_id": 1, "axis": "y"}),
        _measurement("r-moved-r", "measure.radius", {"object_id": "1"}),
        _measurement("r-keep-x", "measure.center", {"geometry_id": 2, "axis": "x"}),
        _measurement("r-keep-y", "measure.center", {"geometry_id": 2, "axis": "y"}),
        _measurement("r-keep-r", "measure.radius", {"object_id": "2"}),
        _measurement("r-count", "scene.get", {}),
    ]
    units = [
        {"unit_id": "u1", "source": "user", "source_text": s1,
         "obligation_ids": ["r-moved-x", "r-moved-y"], "status": "covered"},
        {"unit_id": "u2", "source": "user", "source_text": s2,
         "obligation_ids": ["r-moved-r"], "status": "covered"},
        {"unit_id": "u3", "source": "user", "source_text": s3,
         "obligation_ids": ["r-keep-x", "r-keep-y", "r-keep-r", "r-count"], "status": "covered"},
    ]
    verifier = _verifier_script(obligations, measurements, units)
    return generator, verifier + verifier


def scripts_for(case: dict):
    return {
        "C01": _C01_scripts,
        "C02": _C02_scripts,
        "C03": _C03_scripts,
    }[case["case_id"]](case)


def _seed_two_circles(project_id: str, platform: CadToolPlatform,
                      service: SceneContextService) -> str:
    task = TaskContract(
        task_id="seed:two-circles", source_text="初始化两个独立圆",
        project_id=project_id, scene_version="workspace-draft",
        subtasks=[
            Subtask(
                subtask_id="c1", kind="create", source_text="圆心(0,0)，半径5",
                scope=TaskScope(project_id=project_id),
                expected=ExpectedResult(summary="circle one"),
                operations=[OperationSpec(
                    operation_id="op:c1", tool_id="construct.circle",
                    parameters={"center": {"x": 0.0, "y": 0.0}, "radius_mm": 5.0},
                )],
            ),
            Subtask(
                subtask_id="c2", kind="create", source_text="圆心(20,0)，半径5",
                scope=TaskScope(project_id=project_id), depends_on=["c1"],
                expected=ExpectedResult(summary="circle two"),
                operations=[OperationSpec(
                    operation_id="op:c2", tool_id="construct.circle",
                    parameters={"center": {"x": 20.0, "y": 0.0}, "radius_mm": 5.0},
                )],
            ),
            Subtask(
                subtask_id="m1", kind="measure", source_text="圆一半径5",
                scope=TaskScope(project_id=project_id), depends_on=["c2"],
                target_object_ids=["1"], expected=ExpectedResult(summary="radius one"),
                operations=[OperationSpec(
                    operation_id="op:m1", tool_id="measure.radius",
                    parameters={"object_id": "1"},
                )],
            ),
            Subtask(
                subtask_id="m2", kind="measure", source_text="圆二半径5",
                scope=TaskScope(project_id=project_id), depends_on=["m1"],
                target_object_ids=["2"], expected=ExpectedResult(summary="radius two"),
                operations=[OperationSpec(
                    operation_id="op:m2", tool_id="measure.radius",
                    parameters={"object_id": "2"},
                )],
            ),
            Subtask(
                subtask_id="md", kind="measure", source_text="圆心距20",
                scope=TaskScope(project_id=project_id), depends_on=["m2"],
                target_object_ids=["1", "2"], expected=ExpectedResult(summary="distance"),
                operations=[OperationSpec(
                    operation_id="op:md", tool_id="measure.center_distance",
                    parameters={"first_geometry_id": 1, "second_geometry_id": 2},
                )],
            ),
        ],
    )
    executor = TaskExecutor(platform)
    execution = executor.execute(task)
    if execution.status != "done":
        raise Blocked("initial_scene_execution_failed")
    plan = executor.verify(execution, requirements=[
        AcceptanceRequirement(
            requirement_id="seed:r1", source_text="半径5", source_kind="user",
            object_ids=["1"], property="radius_mm", expected_value=5.0,
            unit="mm", tolerance_mm=0.001, capability="measure.radius",
        ),
        AcceptanceRequirement(
            requirement_id="seed:r2", source_text="半径5", source_kind="user",
            object_ids=["2"], property="radius_mm", expected_value=5.0,
            unit="mm", tolerance_mm=0.001, capability="measure.radius",
        ),
        AcceptanceRequirement(
            requirement_id="seed:d", source_text="圆心距20", source_kind="user",
            object_ids=["1", "2"], property="center_distance_mm",
            expected_value=20.0, unit="mm", tolerance_mm=0.001,
            capability="measure.center_distance",
        ),
    ])
    if plan.status != "verified":
        raise Blocked(
            "initial_scene_acceptance_failed:"
            + json.dumps({
                "status": plan.status,
                "message": getattr(plan, "message", None),
                "obligations": [
                    item.model_dump(mode="json") for item in plan.obligations
                ],
            }, ensure_ascii=False, default=str)
        )
    commit = executor.commit(execution, acceptance_plan=plan)
    if commit.status != "ok":
        raise Blocked("initial_scene_commit_failed")
    return execution.candidate.candidate_id


def _external_eval(case_id: str, variant: dict) -> dict:
    geometries = list(variant.get("geometries") or [])
    checks: dict[str, bool] = {}

    def circle(item):
        center = item.get("center") or {}
        return (
            item.get("type") == "circle"
            and abs(float(center.get("x")) - 0.0) >= 0
            and float(item.get("radius", item.get("radius_mm")))
        )

    if case_id == "C01":
        checks["count"] = len(geometries) == 1
        item = geometries[0] if geometries else {}
        start = item.get("start") or {}
        end = item.get("end") or {}
        checks["type"] = item.get("type") == "line"
        checks["start"] = (
            abs(float(start.get("x", 1e9))) <= 1e-6
            and abs(float(start.get("y", 1e9))) <= 1e-6
        )
        checks["end"] = (
            abs(float(end.get("x", 1e9)) - 100.0) <= 1e-6
            and abs(float(end.get("y", 1e9))) <= 1e-6
        )
    else:
        expected = (
            [(0.0, 0.0, 5.0), (40.0, 0.0, 8.0)] if case_id == "C02"
            else [(5.0, 0.0, 5.0), (20.0, 0.0, 5.0)]
        )
        checks["count"] = len(geometries) == 2
        for index, (x, y, radius) in enumerate(expected, start=1):
            item = geometries[index - 1] if len(geometries) >= index else {}
            center = item.get("center") or {}
            checks[f"entity_{index}.type"] = item.get("type") == "circle"
            checks[f"entity_{index}.center"] = (
                abs(float(center.get("x", 1e9)) - x) <= 1e-6
                and abs(float(center.get("y", 1e9)) - y) <= 1e-6
            )
            checks[f"entity_{index}.radius"] = (
                abs(float(item.get("radius", item.get("radius_mm", -1))) - radius) <= 1e-6
            )
        if case_id == "C02" and len(geometries) == 2:
            a = geometries[0].get("center") or {}
            b = geometries[1].get("center") or {}
            checks["center_distance"] = abs(
                math.hypot(float(a.get("x", 0)) - float(b.get("x", 0)),
                           float(a.get("y", 0)) - float(b.get("y", 0))) - 40.0
            ) <= 1e-6
        if case_id == "C03":
            checks["identity_1"] = "1" in [str(item.get("id")) for item in geometries]
            checks["identity_2"] = "2" in [str(item.get("id")) for item in geometries]
    return {"status": "passed" if all(checks.values()) else "failed", "checks": checks}


def _policy(platform: CadToolPlatform, case: dict) -> LivePilotPolicy:
    case_id = case["case_id"]
    _, _, generator_tools = tool_provider_payload(platform, "generator", structured=True)
    _, _, verifier_tools = tool_provider_payload(platform, "verifier")
    env = os.environ.copy()
    env.update({
        LIVE_SEND_ENV: "1",
        "SCHEME_A_LIVE_RUN_ID": f"SCHEME-A-L1-{case_id}",
        "SCHEME_A_LIVE_MODEL": MODEL,
        "SCHEME_A_LIVE_CODE_VERSION": f"code-sha256:{code_sha256()}",
        "SCHEME_A_LIVE_PROMPT_SHA256": f"{case_id}={canonical_hash(case['user_text'])}",
        GENERATOR_PROMPT_SHA_ENV: canonical_hash(GENERATOR_SYSTEM_PROMPT),
        VERIFIER_PROMPT_SHA_ENV: canonical_hash(VERIFIER_SYSTEM_PROMPT),
        GENERATOR_TOOLS_SHA_ENV: generator_tools,
        VERIFIER_TOOLS_SHA_ENV: verifier_tools,
        MESSAGE_BUILDER_ENV: MESSAGE_BUILDER_VERSION,
        "SCHEME_A_LIVE_CASE_IDS": case_id,
        "SCHEME_A_LIVE_REQUEST_LIMIT": str(REQUEST_LIMIT),
        "SCHEME_A_LIVE_INPUT_TOKENS": str(INPUT_TOKENS),
        "SCHEME_A_LIVE_OUTPUT_TOKENS": str(OUTPUT_TOKENS),
        "SCHEME_A_LIVE_COST_USD": str(COST_USD),
        "SCHEME_A_LIVE_WALL_SECONDS": str(WALL_SECONDS),
        "SCHEME_A_LIVE_INPUT_USD_PER_MTOK": str(INPUT_PRICE),
        "SCHEME_A_LIVE_OUTPUT_USD_PER_MTOK": str(OUTPUT_PRICE),
    })
    return LivePilotPolicy.from_env(env)


def run_case(case: dict, *, offline: bool) -> dict:
    case_id = case["case_id"]
    suffix = "rehearsal" if offline else "live"
    workspace_dir = HERE / f"l1_{case_id.lower()}_{suffix}_workspace"
    if workspace_dir.exists():
        shutil.rmtree(workspace_dir, ignore_errors=True)
    workspace_dir.mkdir(parents=True, exist_ok=True)
    store = CreativeProjectStore(workspace_dir / "projects.json")
    project = store.create(case_id, case["user_text"], {}, {}, [])
    service = SceneContextService(store)
    platform = CadToolPlatform(store=store, scene_service=service)
    version_id = None
    seed = None
    if case["initial_scene"] == "two_circles":
        candidate_id = _seed_two_circles(project["id"], platform, service)
        seed = service.get_scene(project["id"], version_id=candidate_id).model_dump()
        # The formal A5 request targets the committed native head, not the
        # transient candidate id used while seeding.
        version_id = seed.get("native_version_id") or candidate_id
    policy = _policy(platform, case)
    ledger = LiveUsageLedger(policy, workspace_dir / "live-ledger.jsonl")
    trace = ExecutionTrace(
        workspace_dir / "live-trace.jsonl", run_id=f"SCHEME-A-L1-{case_id}",
        case_id=case_id,
    )
    generator_script, verifier_script = scripts_for(case)
    transport = ScriptedTransport(generator_script, verifier_script) if offline else None
    generator = LiveModelAdapter(
        role="generator", policy=policy, ledger=ledger, case_id=case_id,
        case_text=case["user_text"], run_id=f"SCHEME-A-L1-{case_id}",
        code_version=policy.code_version, transport=transport,
        offline=offline, environ=os.environ, trace=trace,
    )
    verifier = LiveModelAdapter(
        role="verifier", policy=policy, ledger=ledger, case_id=case_id,
        case_text=case["user_text"], run_id=f"SCHEME-A-L1-{case_id}",
        code_version=policy.code_version, transport=transport,
        offline=offline, environ=os.environ, trace=trace,
    )
    result = None
    error = None
    last_verification = {}
    orchestrator = DualAgentOrchestrator(platform=platform)
    record_verified = orchestrator._record_verified

    def _record_with_diagnostic(state, verification):
        last_verification["value"] = verification
        return record_verified(state, verification)

    orchestrator._record_verified = _record_with_diagnostic
    started = time.monotonic()
    try:
        result = orchestrator.run(
            DualAgentRequest(
                project_id=project["id"],
                user_text=case["user_text"],
                authorized_project_ids=frozenset({project["id"]}),
                version_id=version_id,
                selected_object_ids=tuple(case.get("selected_object_ids") or ()),
                protected_object_ids=tuple(case.get("protected_object_ids") or ()),
                budget=DualAgentBudget(
                    max_model_requests=REQUEST_LIMIT,
                    max_generation_requests=REQUEST_LIMIT,
                    max_verification_requests=REQUEST_LIMIT,
                    max_tool_calls=80,
                    max_candidate_operations=80,
                    max_input_tokens=INPUT_TOKENS,
                    max_output_tokens=OUTPUT_TOKENS,
                    max_total_tokens=MAX_TOTAL_TOKENS,
                    max_cost_usd=COST_USD,
                    max_elapsed_seconds=WALL_SECONDS,
                    max_repairs=MAX_REPAIRS,
                    max_initial_generation_requests=INITIAL_GENERATION_REQUESTS,
                    max_initial_verification_requests=INITIAL_VERIFICATION_REQUESTS,
                    max_repair_requests=REPAIR_REQUESTS,
                ),
                require_structured_task_contracts=True,
            ),
            generator,
            verifier,
        )
    except BaseException as exc:
        error = exc
        failure_detail = last_verification.get("value") or {}
        trace.record("case_exception", agent_role="system", turn=0,
                     action="case_exception", status="error",
                     error_code=type(exc).__name__,
                     result={
                         "message": str(exc),
                         "last_verification": failure_detail,
                     })
    trace_summary = trace.summary()
    variant = None
    if result and result.get("status") == "committed":
        variants = list((store.get(project["id"]) or {}).get("variants") or [])
        variant = variants[-1] if variants else None
    external = _external_eval(case_id, variant or {})
    usage = (result or {}).get("global_usage") or {}
    record = {
        "schema": "cad.l1-pilot-case-record.v1",
        "batch_id": "L1-PILOT-01",
        "case_id": case_id,
        "mode": "offline" if offline else "live",
        "case_text_sha256": canonical_hash(case["user_text"]),
        "seed_scene": seed,
        "status": (result or {}).get("status") or "exception",
        "reason": (result or {}).get("reason") or (str(error) if error else None),
        "formal_submission": bool((result or {}).get("formal_submission")),
        "readback": (result or {}).get("readback"),
        "transaction": (result or {}).get("transaction"),
        "acceptance_diagnostics": [
            {
                "phase": item.get("phase"),
                "verification_status": (item.get("verification") or {}).get("status"),
                "verification_reason": (item.get("verification") or {}).get("reason"),
            }
            for item in (result or {}).get("attempts", [])
        ],
        "repairs": usage.get("repairs", 0),
        "usage": usage,
        "trace": trace_summary,
        "variant": variant,
        "external_evaluation": external,
        "elapsed_seconds": round(time.monotonic() - started, 6),
    }
    (workspace_dir / "case_record.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return record


def _fatal_case_failure(record: dict) -> str | None:
    if record.get("status") == "exception":
        return "case_exception"
    text = " ".join(str(record.get(key) or "") for key in ("status", "reason")).lower()
    markers = (
        "budget_ledger", "ledger_error", "ledger_mismatch",
        "identity", "permission", "role_not_allowed", "unauthorized",
        "trusted_state", "trust_state",
        "transaction", "readback_mismatch", "stale_candidate",
    )
    for marker in markers:
        if marker in text:
            return marker
    return None


def main(*, offline: bool) -> int:
    cases = load_cases()
    manifest = load_manifest(offline=offline)
    records = []
    stopped_reason = None
    aggregate = {"requests": 0, "input_tokens": 0, "output_tokens": 0,
                 "total_tokens": 0, "cost_usd": 0.0}
    for case in cases:
        if aggregate["requests"] + REQUEST_LIMIT > BATCH_REQUEST_LIMIT:
            raise Blocked("batch_request_budget_exceeded")
        if aggregate["input_tokens"] + INPUT_TOKENS > BATCH_INPUT_TOKENS:
            raise Blocked("batch_input_token_budget_exceeded")
        if aggregate["output_tokens"] + OUTPUT_TOKENS > BATCH_OUTPUT_TOKENS:
            raise Blocked("batch_output_token_budget_exceeded")
        if aggregate["total_tokens"] + MAX_TOTAL_TOKENS > BATCH_TOTAL_TOKENS:
            raise Blocked("batch_total_token_budget_exceeded")
        if aggregate["cost_usd"] + COST_USD > BATCH_COST_USD + 1e-12:
            raise Blocked("batch_cost_budget_exceeded")
        record = run_case(case, offline=offline)
        records.append(record)
        usage = record.get("usage") or {}
        aggregate["requests"] += int(usage.get("model_requests") or 0)
        aggregate["input_tokens"] += int(usage.get("input_tokens") or 0)
        aggregate["output_tokens"] += int(usage.get("output_tokens") or 0)
        aggregate["total_tokens"] += int(usage.get("total_tokens") or 0)
        aggregate["cost_usd"] += float(usage.get("cost_usd") or 0.0)
        stopped_reason = _fatal_case_failure(record)
        if stopped_reason:
            break
        if usage.get("cost_usd", 0.0) > COST_USD + 1e-9:
            break
    summary = {
        "schema": "cad.l1-pilot-batch-record.v1",
        "batch_id": "L1-PILOT-01",
        "mode": "offline" if offline else "live",
        "manifest_status": manifest.get("status"),
        "code_sha256": code_sha256(),
        "case_order": [item["case_id"] for item in cases],
        "records": records,
        "aggregate": aggregate,
        "batch_budget": {
            "request_limit": BATCH_REQUEST_LIMIT,
            "input_tokens": BATCH_INPUT_TOKENS,
            "output_tokens": BATCH_OUTPUT_TOKENS,
            "max_total_tokens": BATCH_TOTAL_TOKENS,
            "cost_usd": BATCH_COST_USD,
        },
        "final_state": (
            "L1_PILOT_COMPLETED" if not stopped_reason and all(
                item.get("status") == "committed" for item in records
            ) else "L1_PILOT_STOPPED"
        ),
        "stopped_reason": stopped_reason,
    }
    path = HERE / ("l1_pilot_rehearsal_record.json" if offline else "l1_pilot_live_record.json")
    path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({
        "mode": summary["mode"],
        "cases": [
            {"case_id": item["case_id"], "status": item["status"],
             "external": item["external_evaluation"]["status"],
             "requests": item["usage"].get("model_requests", 0)}
            for item in records
        ],
        "aggregate": aggregate,
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    raise SystemExit(main(offline=args.offline))
