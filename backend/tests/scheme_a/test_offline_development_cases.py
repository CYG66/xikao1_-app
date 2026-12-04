"""Six public development cases for AGENT-RELIABILITY-01.

These are development fixtures, not a held-out generalization set.  They cover
single construction, multiple objects, legal coincident duplicates, repeated
task submission, continuous editing with non-target protection, and trusted
candidate preservation after an acceptance-plan error.
"""
from __future__ import annotations

from app.scheme_a.a3_generator import LLMFirstGenerator
from tests.scheme_a.test_a3_generator import (
    ScriptedModel,
    _request as a3_request,
    _setup as a3_setup,
)
from tests.scheme_a.test_a5_orchestrator import (
    Scripted,
    _accept,
    _generate,
    _request as a5_request,
    _setup as a5_setup,
)


def _generate_case(tmp_path, text, actions):
    _, project, platform, service = a3_setup(tmp_path)
    result = LLMFirstGenerator(
        platform=platform, scene_service=service
    ).generate(a3_request(project["id"], text), ScriptedModel(actions))
    return result


def test_case_01_single_object_construction(tmp_path) -> None:
    result = _generate_case(
        tmp_path,
        "在空白草图中创建一条从原点到 (100,0) 的水平直线，只创建这一条",
        [
            {"action": "tool_calls", "calls": [{
                "tool_id": "construct.line",
                "arguments": {
                    "start": {"x": 0, "y": 0}, "end": {"x": 100, "y": 0},
                },
            }]},
            {"action": "output_candidate"},
        ],
    )
    assert result["status"] == "completed"
    assert result["candidate"]["geometry_count"] == 1
    geometry = result["candidate_artifact"]["geometries"][0]
    assert geometry["type"] == "line"
    assert geometry["start"]["x"] == 0 and geometry["end"]["x"] == 100


def test_case_02_multiple_independent_objects(tmp_path) -> None:
    result = _generate_case(
        tmp_path,
        "画两个圆，半径分别是五毫米和八毫米",
        [
            {"action": "tool_calls", "calls": [
                {"tool_id": "construct.circle",
                 "arguments": {"center": {"x": 0, "y": 0}, "radius_mm": 5}},
                {"tool_id": "construct.circle",
                 "arguments": {"center": {"x": 20, "y": 0}, "radius_mm": 8}},
            ]},
            {"action": "output_candidate"},
        ],
    )
    assert result["status"] == "completed"
    assert result["candidate"]["geometry_count"] == 2
    assert sorted(
        round(item["radius"], 6) for item in result["candidate_artifact"]["geometries"]
    ) == [5.0, 8.0]


def test_case_03_legal_coincident_duplicates(tmp_path) -> None:
    call = {"tool_id": "construct.circle",
            "arguments": {"center": {"x": 0, "y": 0}, "radius_mm": 5}}
    result = _generate_case(
        tmp_path,
        "画两个完全重合的圆，半径都是五毫米，这是用户明确要求的两个对象",
        [
            {"action": "tool_calls", "calls": [dict(call), dict(call)]},
            {"action": "output_candidate"},
        ],
    )
    assert result["status"] == "completed", result.get("reason")
    assert result["candidate"]["geometry_count"] == 2
    assert result.get("task_state", {}).get("duplicate_events", 0) == 0


def test_case_04_repeated_task_submission(tmp_path) -> None:
    contract = {
        "operation": "create",
        "source_text": "一个半径五毫米的圆",
        "quantity": 1,
        "scope": "objects",
    }
    call = {"task_id": "t1", "depends_on": [], "calls": [{
        "tool_id": "construct.circle",
        "arguments": {"center": {"x": 0, "y": 0}, "radius_mm": 5},
    }], "contract": dict(contract)}
    repeat = {"task_id": "t1", "depends_on": [], "calls": [{
        "tool_id": "construct.circle",
        "arguments": {"center": {"x": 0, "y": 0}, "radius_mm": 5},
    }], "contract": dict(contract)}
    result = _generate_case(
        tmp_path,
        "画一个半径五毫米的圆",
        [
            {"action": "execute_plan", "tasks": [call]},
            {"action": "execute_plan", "tasks": [repeat]},
            {"action": "output_candidate"},
        ],
    )
    assert result["status"] == "completed"
    assert result["candidate"]["geometry_count"] == 1
    assert "duplicate_detected" in str(result["observations"])


def test_case_05_continuous_edit_and_non_target_protection(tmp_path) -> None:
    result = _generate_case(
        tmp_path,
        "画两个圆，第一个在原点、第二个在横坐标二十，然后把第一个圆向右移动两次，第二个圆的圆心不要动",
        [
            {"action": "tool_calls", "calls": [
                {"tool_id": "construct.circle",
                 "arguments": {"center": {"x": 0, "y": 0}, "radius_mm": 5}},
                {"tool_id": "construct.circle",
                 "arguments": {"center": {"x": 20, "y": 0}, "radius_mm": 5}},
            ]},
            {"action": "tool_calls", "calls": [{
                "tool_id": "edit.translate",
                "arguments": {"geometry_ids": [1], "dx_mm": 2, "dy_mm": 0},
            }]},
            {"action": "tool_calls", "calls": [{
                "tool_id": "edit.translate",
                "arguments": {"geometry_ids": [1], "dx_mm": 3, "dy_mm": 0},
            }]},
            {"action": "output_candidate"},
        ],
    )
    assert result["status"] == "completed", result.get("reason")
    geometries = {str(item["id"]): item for item in result["candidate_artifact"]["geometries"]}
    assert geometries["1"]["center"]["x"] == 5
    assert geometries["2"]["center"]["x"] == 20


def test_case_06_candidate_preserved_after_plan_error(tmp_path) -> None:
    project, _, orchestrator = a5_setup(tmp_path)
    bad_plan = {
        "action": "acceptance_plan",
        "obligations": [{
            "requirement_id": "r1", "source": "user", "source_text": "不存在的原文",
            "property": "radius_mm", "expected_value": 5, "unit": "mm",
            "tolerance": 0.001, "object_ids": ["1"],
        }],
    }
    result = orchestrator.run(
        a5_request(project),
        Scripted(_generate(5)),
        Scripted([bad_plan, {"action": "finish"}] + _accept(5)),
    )
    assert result["status"] == "committed", result
    assert len(result["candidate_refs"]) == 1
    assert result["verification_retries"] == 1
    assert result["failure_matrix"][0]["failure_type"] == "A"
    assert result["failure_matrix"][0]["regenerate_geometry"] is False
    assert (
        result["failure_matrix"][0]["geometry_hash"]
        == result["transaction"]["geometry_hash"]
    )
