"""A0 delivery validator: checks the audit package is internally consistent.

Read-only. No production imports, no model calls, no network.
Exit code 0 only if every check passes.
"""
from __future__ import annotations

import ast
import csv
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DOCS = ROOT / "backend" / "evaluations" / "SCHEME_A_A0_ARCHITECTURE" / "docs"
REGISTRY = ROOT / "backend" / "evaluations" / "SCHEME_A_A0_ARCHITECTURE" / "tool_registry.draft.json"
ROUTE_CSV = ROOT / "backend" / "evaluations" / "SCHEME_A_A0_ARCHITECTURE" / "route_inventory.csv"
PROBE = ROOT / "a0_route_probe.json"

errors: list[str] = []
warnings: list[str] = []

REQUIRED_DOCS = [
    "00_final_report.md",
    "01_current_architecture.md",
    "02_route_classification.md",
    "03_capability_inventory.md",
    "04_gap_matrix.md",
    "05_tool_registry_and_permissions.md",
    "06_scene_and_task_contract.md",
    "07_generation_agent.md",
    "08_verification_agent.md",
    "09_delivery_gate.md",
    "10_migration_rollback.md",
    "11_roadmap_acceptance.md",
    "12_task_disposition.md",
    "evidence_index.md",
]

STATUSES = {
    "existing_production",
    "existing_step_type_not_standalone",
    "test_only",
    "design_only",
}
SIDE_EFFECTS = {"none", "isolated_copy", "writes_project"}
PRINCIPALS = {"generator", "verifier", "gate"}
TOOL_ID_RE = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$")


def check_docs() -> None:
    for name in REQUIRED_DOCS:
        path = DOCS / name
        if not path.exists():
            errors.append(f"missing doc: {name}")
            continue
        text = path.read_text(encoding="utf-8")
        if len(text.strip()) < 200:
            errors.append(f"doc too short: {name}")


def check_registry() -> None:
    if not REGISTRY.exists():
        errors.append("missing tool_registry.draft.json")
        return
    data = json.loads(REGISTRY.read_text(encoding="utf-8"))
    tools = data.get("tools", [])
    if not isinstance(tools, list) or len(tools) < 50:
        errors.append(f"registry tool count unexpected: {len(tools)}")
    ids = [t.get("tool_id") for t in tools]
    if len(ids) != len(set(ids)):
        errors.append("duplicate tool_id in registry")

    required = [
        "tool_id", "capability", "implementation", "input_schema", "output_schema",
        "supported_geometry_types", "precision_contract", "side_effects",
        "permission_scope", "cost_budget", "timeout_ms", "failure_codes",
        "production_status", "agent_access",
    ]
    for tool in tools:
        tid = tool.get("tool_id", "<missing>")
        for field in required:
            if field not in tool:
                errors.append(f"{tid}: missing field {field}")
        if not TOOL_ID_RE.match(str(tid)):
            errors.append(f"{tid}: invalid tool_id")
        if not isinstance(tool.get("input_schema"), dict) or not isinstance(tool.get("output_schema"), dict):
            errors.append(f"{tid}: schema is not an object")
        if not isinstance(tool.get("supported_geometry_types"), list):
            errors.append(f"{tid}: supported_geometry_types is not a list")
        precision = tool.get("precision_contract") or {}
        for key in ("length_unit", "angle_unit", "tolerance_mm"):
            if key not in precision:
                errors.append(f"{tid}: precision_contract missing {key}")
        if tool.get("side_effects") not in SIDE_EFFECTS:
            errors.append(f"{tid}: invalid side_effects")
        if not tool.get("permission_scope"):
            errors.append(f"{tid}: empty permission_scope")
        if tool.get("production_status") not in STATUSES:
            errors.append(f"{tid}: invalid production_status")
        access = set(tool.get("agent_access") or [])
        if not access or not access <= PRINCIPALS:
            errors.append(f"{tid}: invalid agent_access {sorted(access)}")
        budget = tool.get("cost_budget") or {}
        for key in ("model_requests", "wall_time_ms"):
            if key not in budget:
                errors.append(f"{tid}: cost_budget missing {key}")
        if not isinstance(tool.get("timeout_ms"), int) or tool.get("timeout_ms") <= 0:
            errors.append(f"{tid}: invalid timeout_ms")
        if not tool.get("failure_codes"):
            errors.append(f"{tid}: empty failure_codes")
        check_permission_consistency(tid, tool)
        check_implementation(tid, tool.get("implementation") or {})


def check_permission_consistency(tid: str, tool: dict) -> None:
    access = set(tool.get("agent_access") or [])
    scopes = tool.get("permission_scope") or []
    for principal in access:
        if not any(str(scope).startswith(principal + ".") for scope in scopes):
            errors.append(f"{tid}: principal {principal} has no matching scope in {scopes}")
    if tid.startswith("transaction.") and tid != "transaction.verify_revision":
        if access != {"gate"}:
            errors.append(f"{tid}: transaction tool must be gate-only, got {sorted(access)}")
    if tid == "transaction.verify_revision" and not access <= {"gate", "verifier"}:
        errors.append(f"{tid}: verify_revision must be gate/verifier only")
    if (tid.startswith("construct.") or tid.startswith("edit.") or tid == "constraint.solve"):
        if "verifier" in access:
            errors.append(f"{tid}: verifier must not get construction/edit access")
    if tid in {"measure.path_relations", "measure.repetition", "measure.requirement_coverage"}:
        if "generator" in access:
            errors.append(f"{tid}: generator must not get official acceptance measurement")


def check_implementation(tid: str, impl: dict) -> None:
    module = impl.get("module")
    function = impl.get("function")
    line = impl.get("line")
    if not module or not function or not isinstance(line, int):
        errors.append(f"{tid}: incomplete implementation")
        return
    path = ROOT / module
    if not path.exists():
        errors.append(f"{tid}: implementation module missing: {module}")
        return
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except SyntaxError as exc:
        errors.append(f"{tid}: cannot parse {module}: {exc}")
        return
    top_funcs = {n.name: n.lineno for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    classes = {n.name: n for n in tree.body if isinstance(n, ast.ClassDef)}
    target = function
    found_line = None
    if "." in function:
        cls_name, meth_name = function.rsplit(".", 1)
        cls = classes.get(cls_name)
        if cls is None:
            errors.append(f"{tid}: class not found: {cls_name}")
            return
        methods = {n.name: n.lineno for n in cls.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
        found_line = methods.get(meth_name)
        if found_line is None:
            errors.append(f"{tid}: method not found: {function}")
            return
    elif function in classes:
        found_line = classes[function].lineno
    elif function in top_funcs:
        found_line = top_funcs[function]
    else:
        errors.append(f"{tid}: function/class not found: {function}")
        return
    if found_line != line:
        warnings.append(f"{tid}: declared line {line}, actual {found_line} for {function}")
    if line < 1 or line > len(path.read_text(encoding="utf-8").splitlines()):
        errors.append(f"{tid}: line out of range: {line}")


def check_routes() -> None:
    if not ROUTE_CSV.exists():
        errors.append("missing route_inventory.csv")
        return
    with ROUTE_CSV.open(encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh))
    if len(rows) != 45:
        errors.append(f"route_inventory rows expected 45, got {len(rows)}")
    ids = [r.get("route_id") for r in rows]
    if len(ids) != len(set(ids)):
        errors.append("duplicate route_id")
    for row in rows:
        for key in ("route_id", "classification", "disposition", "target_owner"):
            if not row.get(key):
                errors.append(f"route row missing {key}: {row}")
                break


def check_probe() -> None:
    if not PROBE.exists():
        errors.append("missing a0_route_probe.json")
        return
    data = json.loads(PROBE.read_text(encoding="utf-8"))
    if not isinstance(data, list) or len(data) != 27:
        errors.append(f"probe cases expected 27, got {len(data) if isinstance(data, list) else 'not-a-list'}")
        return
    by_id = {x.get("case_id"): x for x in data}
    expected = {
        "new_dimension_circle": ("conversation", "query"),
        "draw_dimension_circle": ("drawing_design", "create"),
        "geometry_then_robot": ("drawing_design", "create"),
        "robot_circle": ("motion_control", "execute"),
        "add_without_new": ("drawing_design", "create"),
        "trim_unsupported": ("drawing_design", "create"),
    }
    for case_id, (name, op) in expected.items():
        case = by_id.get(case_id)
        if not case:
            errors.append(f"probe missing case: {case_id}")
            continue
        resolved = case.get("resolved") or {}
        if resolved.get("name") != name or resolved.get("operation") != op:
            errors.append(
                f"probe case {case_id} changed: got {resolved.get('name')}/{resolved.get('operation')}, "
                f"expected {name}/{op}"
            )
    for case in data:
        if not case.get("message") or "resolved" not in case or "rules" not in case:
            errors.append(f"probe case malformed: {case.get('case_id')}")


def check_claims() -> None:
    """Guard against accidental overclaims in the package."""
    forbidden = [
        "已上线双 Agent",
        "已切换默认",
        "已调用真实大模型",
        "已合并 PR #24",
    ]
    for path in DOCS.glob("*.md"):
        text = path.read_text(encoding="utf-8")
        for phrase in forbidden:
            if phrase in text:
                errors.append(f"{path.name}: overclaim phrase: {phrase}")


def main() -> int:
    check_docs()
    check_registry()
    check_routes()
    check_probe()
    check_claims()
    print(f"docs={len(REQUIRED_DOCS)} tools={len(json.loads(REGISTRY.read_text(encoding='utf-8')).get('tools', []))}")
    if warnings:
        print("WARNINGS:")
        for w in warnings:
            print(" -", w)
    if errors:
        print("FAILED:")
        for e in errors:
            print(" -", e)
        return 1
    print("A0_PACKAGE_VALID")
    return 0


if __name__ == "__main__":
    sys.exit(main())
