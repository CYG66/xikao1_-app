"""Build a machine-readable archive manifest for the A0 audit package.

This script only reads repository files and writes two package-level metadata
files. It never touches production source.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PACKAGE = ROOT / "backend" / "evaluations" / "SCHEME_A_A0_ARCHITECTURE"
BASELINE = "8ab7baebb855b9588b7d5d57acfe458e5f34ed50"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def git(*args: str) -> str:
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


def main() -> None:
    head = git("rev-parse", "HEAD")
    tree = git("rev-parse", "HEAD^{tree}")
    production_diff = git(
        "diff", "--name-only", f"{BASELINE}..{head}", "--", "backend/app", "backend/tests"
    )
    docs = sorted((PACKAGE / "docs").glob("*.md"))
    routes = (PACKAGE / "route_inventory.csv").read_text(encoding="utf-8-sig").splitlines()
    route_count = max(0, len(routes) - 1)
    tools = json.loads((PACKAGE / "tool_registry.draft.json").read_text(encoding="utf-8"))["tools"]
    probes = json.loads((ROOT / "a0_route_probe.json").read_text(encoding="utf-8"))
    ast = json.loads((ROOT / "a0_ast_inventory.json").read_text(encoding="utf-8"))
    ast_functions = ast if isinstance(ast, list) else ast.get("functions", [])

    tracked = [
        PACKAGE / "README.md",
        PACKAGE / "route_inventory.csv",
        PACKAGE / "tool_registry.draft.json",
        PACKAGE / "VALIDATION_RESULT.txt",
        *docs,
    ]
    tracked += sorted(ROOT.glob("a0_*.py")) + sorted(ROOT.glob("a0_*.json")) + sorted(ROOT.glob("a0_*.md"))
    tracked += [ROOT / "route_table.md"]
    tracked = [path for path in dict.fromkeys(tracked) if path.is_file()]

    manifest = {
        "schema": "scheme-a.a0-archive-manifest.v1",
        "generated_at": "2026-12-01",
        "repository": "https://github.com/CYG66/xikao1_-app",
        "baseline": {
            "ref": "main",
            "sha": BASELINE,
            "tree": "e492c16422f5426ebc78cbc28bd39fdbe457acd8",
        },
        "a0": {
            "branch": "scheme-a/a0-architecture-audit",
            "described_commit": head,
            "described_tree": tree,
            "final_commit_note": "The final A0 commit adds this manifest; its SHA/tree are recorded in the Draft PR body and sync list.",
        },
        "production_diff": {
            "paths": production_diff.splitlines() if production_diff else [],
            "file_count": len(production_diff.splitlines()) if production_diff else 0,
            "statement": "A0 contains documentation, manifests and audit scripts only.",
        },
        "counts": {
            "documents": len(docs),
            "routes": route_count,
            "tools": len(tools),
            "route_probes": len(probes) if isinstance(probes, list) else len(probes.get("cases", [])),
            "ast_top_level_functions": len(ast_functions),
            "ast_audit_selected_functions": sum(
                1 for item in ast_functions if isinstance(item, dict) and item.get("audit_selected")
            ),
        },
        "documents": [
            {"path": path.relative_to(ROOT).as_posix(), "sha256": sha256(path), "bytes": path.stat().st_size}
            for path in docs
        ],
        "files": [
            {"path": path.relative_to(ROOT).as_posix(), "sha256": sha256(path), "bytes": path.stat().st_size}
            for path in tracked
        ],
        "validation": {
            "script": "a0_validate_package.py",
            "expected_stdout": "docs=14 tools=54\nA0_PACKAGE_VALID",
        },
        "archive": {
            "filename": "方案A_A0_架构迁移审计包_20261201.zip",
            "sha256": None,
            "sha256_note": "Final archive hash is recorded in the delivery sidecar, PR body and sync list after the archive is built.",
            "contains_source_snapshot": False,
            "source_reference": "A0 branch commit in https://github.com/CYG66/xikao1_-app; checkout the Draft PR head to run implementation-level validation.",
        },
        "limits": [
            "No production acceptance tests were run for A0; remote CI only ran the repository regression workflow and is not a production acceptance result.",
            "The 27 route probes use mode=local with empty API keys; they are not model-configured results.",
            "The tool registry is a design draft, not a runtime registry.",
        ],
    }

    (PACKAGE / "ARCHIVE_MANIFEST.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    lines = [f"{item['sha256']}  {item['path']}" for item in manifest["files"]]
    (PACKAGE / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps(manifest["counts"], ensure_ascii=False, sort_keys=True))
    print(f"production_diff_files={manifest['production_diff']['file_count']}")


if __name__ == "__main__":
    main()
