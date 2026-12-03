"""Compare A5 full-regression failures with the frozen A4 node-id set."""
from __future__ import annotations

import argparse
import json
import xml.etree.ElementTree as ET
from pathlib import Path


def cases(path: Path) -> tuple[dict[str, dict], dict]:
    root = ET.parse(path).getroot()
    suites = [root] if root.tag == "testsuite" else list(root.iter("testsuite"))
    result: dict[str, dict] = {}
    for suite in suites:
        for case in suite.iter("testcase"):
            classname = case.get("classname") or ""
            name = case.get("name") or ""
            node = f"{classname}::{name}" if classname else name
            bad = case.find("failure") if case.find("failure") is not None else case.find("error")
            skipped = case.find("skipped") is not None
            result[node] = {
                "status": "failed" if bad is not None else ("skipped" if skipped else "passed"),
                "message": (bad.get("message") if bad is not None else None),
            }
    totals = {
        "tests": len(result),
        "failures": sum(1 for item in result.values() if item["status"] == "failed"),
        "errors": 0,
        "skipped": sum(1 for item in result.values() if item["status"] == "skipped"),
    }
    return result, totals


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("a4_xml")
    parser.add_argument("a5_xml")
    parser.add_argument("out")
    args = parser.parse_args()
    a4, a4_totals = cases(Path(args.a4_xml))
    a5, a5_totals = cases(Path(args.a5_xml))
    a4_failed = {node for node, item in a4.items() if item["status"] == "failed"}
    a5_failed = {node for node, item in a5.items() if item["status"] == "failed"}
    report = {
        "a4_totals": a4_totals,
        "a5_totals": a5_totals,
        "frozen_count": len(a4_failed),
        "a5_failure_count": len(a5_failed),
        "new_failures": sorted(a5_failed - a4_failed),
        "fixed_failures": sorted(a4_failed - a5_failed),
        "symmetric_difference": sorted(a4_failed ^ a5_failed),
        "frozen_node_ids": sorted(a4_failed),
        "a5_failed_node_ids": sorted(a5_failed),
        "unchanged": a4_failed == a5_failed,
    }
    Path(args.out).write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
