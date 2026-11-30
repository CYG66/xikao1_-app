"""Compare a pytest JUnit report with the frozen CLOSE-01 failure set."""

from __future__ import annotations

import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
RESULTS = HERE.parent / "results"


def _node_id(case: ET.Element) -> str:
    classname = str(case.get("classname") or "")
    name = str(case.get("name") or "")
    path = classname.replace(".", "/") + ".py"
    return f"{path}::{name}"


def main() -> int:
    junit = Path(sys.argv[1]) if len(sys.argv) > 1 else RESULTS / "regression_full.xml"
    expected_path = RESULTS / "frozen_baseline_failures.txt"
    expected = [
        line.strip() for line in expected_path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.startswith("#")
    ]

    root = ET.parse(junit).getroot()
    cases = list(root.iter("testcase"))
    failed = sorted({
        _node_id(case) for case in cases
        if case.find("failure") is not None or case.find("error") is not None
    })
    skipped = sum(1 for case in cases if case.find("skipped") is not None)
    failures = sum(1 for case in cases if case.find("failure") is not None)
    errors = sum(1 for case in cases if case.find("error") is not None)
    new = sorted(set(failed) - set(expected))
    missing = sorted(set(expected) - set(failed))
    comparison = {
        "schema": "cad.b4-failure-diff.v1",
        "junit": junit.name,
        "testcases": len(cases),
        "failures": failures,
        "errors": errors,
        "skipped": skipped,
        "expected_failure_count": len(expected),
        "current_failure_count": len(failed),
        "new_failures": new,
        "missing_expected_failures": missing,
        "failure_set": "IDENTICAL_FAILURE_SET" if not new and not missing else "DIFFERS",
        "current_failure_node_ids": failed,
    }
    (RESULTS / "failure_diff.json").write_text(
        json.dumps(comparison, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
    )
    lines = [
        f"junit={junit.name}",
        f"testcases={len(cases)}",
        f"current={failures} failed, {len(cases) - failures - errors - skipped} passed, "
        f"{skipped} skipped",
        f"failure_set={comparison['failure_set']}",
        f"new_failures={len(new)}",
        f"missing_expected_failures={len(missing)}",
        "",
        "[expected and current failure node ids]",
        *failed,
    ]
    (RESULTS / "failure_diff.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return 0 if not new and not missing else 1


if __name__ == "__main__":
    raise SystemExit(main())
