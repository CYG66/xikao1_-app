"""Compare fixed-main and candidate legacy-path probes (B4-R01)."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path


def _equal(left, right, tolerance: float = 1e-9) -> bool:
    if isinstance(left, dict) and isinstance(right, dict):
        return set(left) == set(right) and all(
            _equal(left[key], right[key], tolerance) for key in left
        )
    if isinstance(left, list) and isinstance(right, list):
        return len(left) == len(right) and all(
            _equal(a, b, tolerance) for a, b in zip(left, right)
        )
    if isinstance(left, float) or isinstance(right, float):
        try:
            return math.isclose(float(left), float(right), rel_tol=0.0, abs_tol=tolerance)
        except (TypeError, ValueError):
            return False
    return left == right


def _non_target_protected(case: dict) -> bool:
    before = {int(item["id"]): item for item in case.get("baseline_geometries") or []}
    after = {int(item["id"]): item for item in case.get("geometries") or []}
    if set(before) != set(after):
        return False
    targets = set(case.get("target_geometry_ids") or [])
    return all(
        _equal(before[geometry_id], after[geometry_id])
        for geometry_id in before
        if geometry_id not in targets
    )


def _identity_equal(case: dict) -> bool:
    before = {int(item["id"]): item for item in case.get("baseline_geometries") or []}
    after = {int(item["id"]): item for item in case.get("geometries") or []}
    if set(before) != set(after):
        return False
    for geometry_id, source in before.items():
        if source.get("type") != after[geometry_id].get("type"):
            return False
    return True


def _classify(main: dict, candidate: dict) -> tuple[str, str]:
    main_ok = bool(main.get("ok"))
    candidate_ok = bool(candidate.get("ok"))
    if main_ok and candidate_ok:
        if _equal(main.get("geometries"), candidate.get("geometries")):
            return "preserved_exact", "几何与约束报告完全一致"
        return "unexpected_geometry_difference", "两端均成功但几何结果不同"
    if not main_ok and candidate_ok:
        return "candidate_repairs_legacy_failure", "main 失败、候选按权威几何层成功"
    if main_ok and not candidate_ok:
        return "candidate_regression", "main 成功、候选失败"
    main_code = (main.get("error") or {}).get("code")
    candidate_code = (candidate.get("error") or {}).get("code")
    if main_code == candidate_code:
        return "unchanged_error", f"两端同类受控失败：{main_code}"
    return "changed_error", f"错误类别变化：{main_code} -> {candidate_code}"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--main", required=True)
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--output-json", required=True)
    parser.add_argument("--output-md", required=True)
    args = parser.parse_args()
    main_probe = json.loads(Path(args.main).read_text(encoding="utf-8"))
    candidate_probe = json.loads(Path(args.candidate).read_text(encoding="utf-8"))
    rows = []
    for name in sorted(main_probe["cases"]):
        main_case = main_probe["cases"][name]
        candidate_case = candidate_probe["cases"][name]
        classification, reason = _classify(main_case, candidate_case)
        rows.append({
            "case": name,
            "classification": classification,
            "reason": reason,
            "main_ok": bool(main_case.get("ok")),
            "candidate_ok": bool(candidate_case.get("ok")),
            "main_error": (main_case.get("error") or {}).get("code"),
            "candidate_error": (candidate_case.get("error") or {}).get("code"),
            "candidate_verified": (
                (candidate_case.get("constraint_solve") or {}).get("verified")
                if candidate_case.get("ok") else None
            ),
            "geometry_exact_equal": (
                _equal(main_case.get("geometries"), candidate_case.get("geometries"))
                if main_case.get("ok") and candidate_case.get("ok") else None
            ),
            "non_target_protected": (
                _non_target_protected(candidate_case)
                if candidate_case.get("ok") else None
            ),
            "identity_equal": (
                _identity_equal(candidate_case)
                if candidate_case.get("ok") else None
            ),
        })
    summary: dict[str, int] = {}
    for row in rows:
        summary[row["classification"]] = summary.get(row["classification"], 0) + 1
    result = {
        "schema": "b4r.legacy-path-comparison.v1",
        "main": {
            "backend_root": main_probe.get("backend_root"),
            "python": main_probe.get("python"),
        },
        "candidate": {
            "backend_root": candidate_probe.get("backend_root"),
            "python": candidate_probe.get("python"),
        },
        "total_cases": len(rows),
        "summary": summary,
        "new_failures": summary.get("candidate_regression", 0),
        "unexpected_geometry_differences": summary.get(
            "unexpected_geometry_difference", 0
        ),
        "candidate_failures": sum(1 for row in rows if not row["candidate_ok"]),
        "rows": rows,
    }
    Path(args.output_json).write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8",
    )
    lines = [
        "# B4-R01 固定 main 与候选 legacy 路径对照",
        "",
        f"- 用例数：{len(rows)}",
        f"- 候选失败数：{result['candidate_failures']}",
        f"- 新增失败：{result['new_failures']}",
        f"- 非预期几何差异：{result['unexpected_geometry_differences']}",
        "",
        "| 用例 | 分类 | main | 候选 | 候选验证 | 非目标保护 | 身份 |",
        "|---|---|---|---|---|---|---|",
    ]
    for row in rows:
        lines.append(
            "| {case} | {classification} | {main_ok} | {candidate_ok} | "
            "{candidate_verified} | {non_target_protected} | {identity_equal} |".format(
                **row
            )
        )
    Path(args.output_md).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
