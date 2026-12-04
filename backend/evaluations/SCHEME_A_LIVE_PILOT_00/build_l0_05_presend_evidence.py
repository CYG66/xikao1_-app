"""Build the L0-05 pre-send evidence pack.

The pack binds each of the nine master-required pre-send checks to an executed
test node, and derives per-request token reservation / synthetic-pressure
figures from the actual offline rehearsal record.  It never sends a model
request.
"""
from __future__ import annotations

import hashlib
import json
import os
import pathlib
import re
import subprocess
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
BACKEND = HERE.parents[1]
RECORD = HERE / "l0_05_rehearsal_record.json"
PYTHON = sys.executable

CHECKS = [
    {
        "id": 1,
        "name": "原生来源消歧",
        "mechanism": "acceptance_plan action 的 source_occurrence 经原生控制接口选中重复引用的指定位置",
        "nodes": [
            "tests/scheme_a/test_agent_reliability_02.py::test_counterexample_native_plan_source_occurrence",
        ],
    },
    {
        "id": 2,
        "name": "合法多个对象不被误拦截",
        "mechanism": "两个圆加一条直线按模型契约分别登记，不因参数签名或形状词表被合并",
        "nodes": [
            "tests/scheme_a/test_agent_reliability_02.py::test_counterexample_two_circles_and_one_line",
        ],
    },
    {
        "id": 3,
        "name": "重复逻辑操作不产生额外对象",
        "mechanism": "同一 task_id 与同一契约重复提交时返回既有对象并标记重复，不新增",
        "nodes": [
            "tests/scheme_a/test_agent_reliability_02.py::test_counterexample_repeated_logical_operation_adds_nothing",
        ],
    },
    {
        "id": 4,
        "name": "验收协议错误保持原候选",
        "mechanism": "验证端协议异常在同一可信候选上重试验收，不重绘、不提交",
        "nodes": [
            "tests/scheme_a/test_live_control_protocol_r02.py::test_candidate_built_but_verifier_exception_does_not_commit",
        ],
    },
    {
        "id": 5,
        "name": "可信候选错误才触发定向修复",
        "mechanism": "D 类必须有绑定当前 candidate_revision/geometry_hash 的测量或对象差异证据；自由文本与裸数值归 C",
        "nodes": [
            "tests/scheme_a/test_agent_reliability_02.py::test_counterexample_failure_routing_evidence_gate",
        ],
    },
    {
        "id": 6,
        "name": "阶段额度在第 9 次初始生成请求前阻断",
        "mechanism": "A5 SharedBudgetLedger 与真实发送前 LiveUsageLedger 双重执行 initial_generation=8 阶段额度",
        "nodes": [
            "tests/scheme_a/test_agent_reliability_02.py::test_counterexample_ninth_initial_generation_is_blocked",
            "tests/scheme_a/test_agent_reliability_02.py::test_counterexample_live_ledger_stage_quota_before_send",
        ],
    },
    {
        "id": 7,
        "name": "全局 20 次边界",
        "mechanism": "无阶段标签时第 21 次请求由 request_limit 硬阻断",
        "nodes": [
            "tests/scheme_a/test_agent_reliability_02.py::test_counterexample_global_twenty_request_boundary",
        ],
    },
    {
        "id": 8,
        "name": "修复与复验预算不足时停止",
        "mechanism": "D 类修复前同时检查 repair_generation 与 repair_verification 容量，不足即 budget_exhausted，不重绘",
        "nodes": [
            "tests/scheme_a/test_agent_reliability_02.py::test_counterexample_repair_capacity_shortage_stops_before_redraw",
        ],
    },
    {
        "id": 9,
        "name": "完整生成、验收、事务及回读",
        "mechanism": "正式入口离线彩排真实执行 A3/A4/A5、CAD 工具、证据、事务与回读；仅替换网络传输",
        "nodes": [
            "tests/scheme_a/test_formal_entry_rehearsal.py::test_formal_entry_offline_rehearsal",
        ],
    },
]


def _run_pytest(nodes: list[str]) -> dict:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(BACKEND)
    env.setdefault("XLINE_TEST_ISOLATION_ROOT", str(BACKEND.parent / ".test-isolation"))
    completed = subprocess.run(
        [PYTHON, "-m", "pytest", *nodes, "-q", "--tb=short", "--no-header"],
        cwd=BACKEND,
        env=env,
        text=True,
        capture_output=True,
    )
    tail = completed.stdout.strip().splitlines()[-1] if completed.stdout.strip() else ""
    counts = {
        word: int(number)
        for number, word in re.findall(r"(\d+)\s+(passed|failed|error|errors|skipped)", tail)
    }
    return {
        "nodes": nodes,
        "exit_code": completed.returncode,
        "summary": tail,
        "counts": counts,
        "output_tail": "\n".join(completed.stdout.strip().splitlines()[-8:]),
    }


def _request_rows(record: dict) -> tuple[list[dict], dict]:
    rows = []
    actual_input = actual_output = actual_cost = 0.0
    peak_bound = 0
    for index, item in enumerate(record.get("requests") or [], start=1):
        bound = int(item.get("input_upper_bound") or 0)
        output_bound = int(item.get("max_output_tokens") or 0)
        reserved_cost = float(item.get("reserved_cost_usd") or 0.0)
        prompt = int(item.get("prompt_tokens") or 0)
        completion = int(item.get("completion_tokens") or 0)
        cost = float(item.get("cost_usd") or 0.0)
        before_input, before_output = actual_input, actual_output
        actual_input += prompt
        actual_output += completion
        actual_cost += cost
        peak_bound = max(peak_bound, bound + output_bound)
        rows.append({
            "sequence": index,
            "request_id": item.get("request_id"),
            "role": item.get("agent_role"),
            "stage": item.get("stage"),
            "turn": item.get("turn"),
            "context_id": item.get("context_id"),
            "reservation": {
                "input_upper_bound": bound,
                "max_output_tokens": output_bound,
                "total_upper_bound": bound + output_bound,
                "cost_upper_bound_usd": round(reserved_cost, 10),
            },
            "admission_check": {
                "prior_actual_input_tokens": before_input,
                "prior_actual_output_tokens": before_output,
                "projected_input_tokens": int(before_input) + bound,
                "projected_output_tokens": int(before_output) + output_bound,
                "input_limit": 300000,
                "output_limit": 40000,
                "total_limit": 340000,
                "cost_limit_usd": 0.30,
            },
            "actual": {
                "prompt_tokens": prompt,
                "completion_tokens": completion,
                "total_tokens": prompt + completion,
                "cost_usd": cost,
                "cumulative_input_tokens": int(actual_input),
                "cumulative_output_tokens": int(actual_output),
                "cumulative_total_tokens": int(actual_input + actual_output),
                "cumulative_cost_usd": round(actual_cost, 10),
            },
            "status": item.get("status"),
            "finish_reason": item.get("finish_reason"),
        })
    stages: dict[str, int] = {}
    for item in record.get("requests") or []:
        key = str(item.get("stage") or "")
        stages[key] = stages.get(key, 0) + 1
    pressure = {
        "synthetic_pressure_test": bool(record.get("synthetic_pressure_test")),
        "synthetic_usage_note": record.get("synthetic_usage_note"),
        "request_count": len(rows),
        "stage_counts": stages,
        "max_single_request_output_bound": max(
            (int(item.get("max_output_tokens") or 0) for item in record.get("requests") or []),
            default=0,
        ),
        "max_single_request_total_bound": peak_bound,
        "sum_per_request_reservation_bounds": sum(
            item["reservation"]["total_upper_bound"] for item in rows
        ),
        "actual_input_tokens": int(actual_input),
        "actual_output_tokens": int(actual_output),
        "actual_total_tokens": int(actual_input + actual_output),
        "actual_cost_usd": round(actual_cost, 10),
        "budget": {
            "requests": 20,
            "input_tokens": 300000,
            "output_tokens": 40000,
            "max_total_tokens": 340000,
            "cost_usd": 0.30,
            "initial_generation_requests": 8,
            "initial_verification_requests": 8,
            "repair_requests": 4,
            "max_output_tokens_per_request": 2000,
        },
        "within_limits": {
            "requests": len(rows) <= 20,
            "input_tokens": actual_input <= 300000,
            "output_tokens": actual_output <= 40000,
            "max_total_tokens": actual_input + actual_output <= 340000,
            "cost_usd": actual_cost <= 0.30,
            "per_request_output": all(
                int(item.get("max_output_tokens") or 0) <= 2000
                for item in record.get("requests") or []
            ),
            "initial_generation_stage": stages.get("initial_generation", 0) <= 8,
            "initial_verification_stage": stages.get("initial_verification", 0) <= 8,
            "repair_stage": (
                stages.get("repair_generation", 0) + stages.get("repair_verification", 0)
            ) <= 4,
        },
        "reservation_semantics": (
            "Each send reserves that request's prompt upper bound plus max output "
            "while it is in flight; settled requests contribute actual usage, not "
            "their released reservation. Summing per-request bounds is therefore a "
            "stress figure, not a concurrent reservation figure."
        ),
    }
    return rows, pressure


def main() -> int:
    checks = []
    for item in CHECKS:
        result = _run_pytest(item["nodes"])
        checks.append({**item, "result": result, "passed": result["exit_code"] == 0})

    record = json.loads(RECORD.read_text(encoding="utf-8"))
    rows, pressure = _request_rows(record)
    evaluation = record.get("independent_math_evaluation") or {}
    rehearsal = record.get("rehearsal_acceptance_protocol") or {}
    all_checks = all(item["passed"] for item in checks)
    record_ok = (
        record.get("result_status") == "committed"
        and record.get("formal_submission") is True
        and (record.get("transaction") or {}).get("ok") is True
        and (record.get("readback") or {}).get("ok") is True
        and evaluation.get("verified") is True
        and rehearsal.get("passed") is True
    )
    payload = {
        "schema": "cad.l0-05-presend-evidence.v1",
        "run_id": record.get("run_id"),
        "case_id": record.get("case_id"),
        "generated_at": time.time(),
        "source_record": str(RECORD.name),
        "source_record_sha256": hashlib.sha256(RECORD.read_bytes()).hexdigest(),
        "checks": checks,
        "all_nine_checks_passed": all_checks,
        "offline_rehearsal": {
            "status": record.get("result_status"),
            "requests": len(rows),
            "formal_submission": record.get("formal_submission"),
            "transaction_ok": (record.get("transaction") or {}).get("ok"),
            "readback_ok": (record.get("readback") or {}).get("ok"),
            "independent_math_verified": evaluation.get("verified"),
            "rehearsal_protocol_passed": rehearsal.get("passed"),
            "network_used": record.get("network_used"),
            "no_external_requests": not bool(record.get("network_used")),
        },
        "request_reservations": rows,
        "synthetic_pressure": pressure,
        "all_gates_passed": all_checks and record_ok,
        "note": "Evidence only; this builder sends no provider request.",
    }
    out = HERE / "l0_05_presend_evidence.json"
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    lines = [
        "# L0-05 发送前验证与逐请求预留证据",
        "",
        f"- run_id：`{payload['run_id']}`",
        f"- 离线彩排记录 SHA-256：`{payload['source_record_sha256']}`",
        f"- 九项发送前验证：{'全部通过' if all_checks else '存在失败'}",
        f"- 离线彩排：{record.get('result_status')}；请求 {len(rows)} 次；"
        f"事务 {'ok' if record_ok else '未完成'}；外部独立验收 "
        f"{'verified' if evaluation.get('verified') else '未通过'}",
        "",
        "## 九项验证",
        "",
        "| # | 验证项 | 结果 | 证据节点 |",
        "| --- | --- | --- | --- |",
    ]
    for item in checks:
        lines.append(
            f"| {item['id']} | {item['name']} | "
            f"{'PASS' if item['passed'] else 'FAIL'} | "
            f"`{'; '.join(item['nodes'])}` |"
        )
    lines += [
        "",
        "## 逐请求 token 预留与合成压力",
        "",
        "| 序 | 角色/阶段 | 发送前输入上界 | 输出上界 | 费用上界 USD | 实际输入 | 实际输出 | 实际费用 USD |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in rows:
        lines.append(
            f"| {row['sequence']} | {row['role']}/{row['stage']} | "
            f"{row['reservation']['input_upper_bound']} | "
            f"{row['reservation']['max_output_tokens']} | "
            f"{row['reservation']['cost_upper_bound_usd']:.8f} | "
            f"{row['actual']['prompt_tokens']} | "
            f"{row['actual']['completion_tokens']} | "
            f"{row['actual']['cost_usd']:.8f} |"
        )
    lines += [
        "",
        f"- 实际合计：{pressure['actual_input_tokens']} 输入 + "
        f"{pressure['actual_output_tokens']} 输出 = "
        f"{pressure['actual_total_tokens']} tokens；"
        f"{pressure['actual_cost_usd']:.8f} USD。",
        f"- 单请求最大预留：{pressure['max_single_request_total_bound']} tokens；"
        f"单请求最大输出上界：{pressure['max_single_request_output_bound']}。",
        f"- 逐请求上界机械求和：{pressure['sum_per_request_reservation_bounds']} tokens"
        "（在飞预留，结算后释放，不是并发总量）。",
        f"- 预算内判定：{json.dumps(pressure['within_limits'], ensure_ascii=False)}",
        "",
    ]
    (HERE / "L0_05_PRESEND_EVIDENCE.md").write_text(
        "\n".join(lines) + "\n", encoding="utf-8"
    )
    print(json.dumps({
        "checks_passed": all_checks,
        "record_ok": record_ok,
        "requests": len(rows),
        "actual_tokens": pressure["actual_total_tokens"],
        "actual_cost_usd": pressure["actual_cost_usd"],
        "output": str(out),
    }, ensure_ascii=False))
    return 0 if all_checks and record_ok and all(pressure["within_limits"].values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
