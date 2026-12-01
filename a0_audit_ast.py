"""Read-only source inventory helper for A0 audit."""
from __future__ import annotations
import ast
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

root = Path(__file__).parent / "backend"
app = root / "app"
tests = root / "tests"
files = sorted(app.glob("*.py"))
all_src = {p.name: p.read_text(encoding="utf-8", errors="replace") for p in files}
test_src = {p.name: p.read_text(encoding="utf-8", errors="replace") for p in tests.glob("test_*.py")}
funcs = []
for name, src in all_src.items():
    try:
        tree = ast.parse(src)
    except SyntaxError:
        continue
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            calls = []
            for child in ast.walk(node):
                if isinstance(child, ast.Call):
                    f = child.func
                    if isinstance(f, ast.Name):
                        calls.append(f.id)
                    elif isinstance(f, ast.Attribute):
                        calls.append(f.attr)
            funcs.append({
                "module": name, "name": node.name, "line": node.lineno,
                "end": getattr(node, "end_lineno", node.lineno),
                "args": [a.arg for a in node.args.args],
                "calls": sorted(set(calls)),
            })
# call sites by symbol: other functions calling symbol
callers = defaultdict(list)
for f in funcs:
    for c in f["calls"]:
        callers[c].append(f"{f['module']}:{f['name']}@{f['line']}")
selected_ids = {(f["module"], f["name"], f["line"]) for f in funcs if f["module"].startswith("cad_") or f["module"] in {
    "agent_service.py", "agent_http_service.py", "incremental_cad.py", "creative_projects.py"
}}
out = []
for f in funcs:
    tests_hit = sorted(t for t, s in test_src.items() if f["name"] in s)
    out.append({**f, "audit_selected": (f["module"], f["name"], f["line"]) in selected_ids,
                "production_callers": callers.get(f["name"], [])[:12],
                "test_files": tests_hit[:10]})
Path("a0_ast_inventory.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
# concise markdown for capstone functions
wanted_modules = {
    "cad_construction.py", "cad_construction_interpreter.py", "cad_construction_commit.py",
    "cad_constraint_solver.py", "cad_constraint_graph.py", "cad_sketch_graph.py",
    "cad_source_acceptance.py", "cad_semantic_acceptance.py", "cad_geometric_predicates.py",
    "cad_repetition_acceptance.py", "cad_assertions.py", "cad_edit_plan.py",
    "cad_edit_interpreter.py", "cad_selected_operations.py", "cad_composition_addition.py",
    "cad_project_candidates.py", "cad_target_resolver.py", "cad_candidate_state.py",
    "cad_revision.py", "cad_edit_preview.py", "cad_edit_session.py",
    "cad_curve_evaluation.py", "cad_parametric.py", "cad_import.py",
    "cad_standard_templates.py", "cad_template_plan.py", "cad_requirement_binding.py",
    "cad_requirement_ledger.py", "cad_candidate_orchestrator.py", "creative_projects.py",
    "incremental_cad.py",
}
lines = []
for f in out:
    if f["module"] not in wanted_modules:
        continue
    if f["name"].startswith("_"):
        continue
    lines.append(f"- `{f['module']}:{f['line']}` `{f['name']}({', '.join(f['args'])})` -> calls: {', '.join(f['calls'][:10])}; callers: {', '.join(f['production_callers'][:6])}; tests: {', '.join(f['test_files'][:5])}")
Path("a0_ast_summary.md").write_text("\n".join(lines), encoding="utf-8")
print(f"functions={len(funcs)} selected={len(selected_ids)} summary_lines={len(lines)}")
