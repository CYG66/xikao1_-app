"""Run the A2 constraint tool through the native PlaneGCS worker and record evidence."""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.cad_constraint_solver import available_constraint_backends
from app.creative_projects import CreativeProjectStore
from app.scheme_a.evidence import EvidenceLedger
from app.scheme_a.scene import SceneContextService
from app.scheme_a.tools import CadToolPlatform
from app.scheme_a.workspace import CandidateWorkspace


def main() -> None:
    capabilities = available_constraint_backends()
    report: dict[str, object] = {
        "schema": "cad.a2-native-solver-evidence.v1",
        "backend_capabilities": capabilities,
    }
    if not capabilities["planegcs"]["available"]:
        report["status"] = "NATIVE_BACKEND_UNAVAILABLE"
        Path(__file__).with_name("native_solver_evidence.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8"
        )
        raise SystemExit("planegcs backend is not available")

    with tempfile.TemporaryDirectory() as tmp:
        store = CreativeProjectStore(Path(tmp) / "projects.json")
        project = store.create("A2 native evidence", "原生约束联立", {}, {}, [])
        service = SceneContextService(store)
        platform = CadToolPlatform(store=store, scene_service=service)
        base = service.get_scene(project["id"])
        workspace = CandidateWorkspace(
            service=service, project_id=project["id"], base_scene=base,
            candidate_id="cand:a2-native",
        )
        ledger = EvidenceLedger()

        def call(tool_id: str, parameters: dict):
            context = platform.context(project["id"], workspace=workspace, ledger=ledger, role="generator")
            result = platform.registry.invoke(tool_id, parameters, context=context, role="generator")
            if result.status != "ok":
                raise SystemExit(f"{tool_id} failed: {result.error_code} {result.message}")
            return result.result

        first = call("construct.circle", {"center": {"x": 0, "y": 0}, "radius_mm": 5})["geometry_ids"][0]
        second = call("construct.circle", {"center": {"x": 50, "y": 20}, "radius_mm": 9})["geometry_ids"][0]
        solved = call("constraint.solve", {
            "constraints": [
                {"constraint_id": "native-concentric", "kind": "concentric", "target_ref": "target",
                 "reference_ref": "reference", "tolerance": 0.001},
                {"constraint_id": "native-radius", "kind": "equal_radius", "target_ref": "target",
                 "reference_ref": "reference", "tolerance": 0.001},
            ],
            "symbol_table": {"target": [int(first)], "reference": [int(second)]},
            "backend": "planegcs",
        })
        verify = call("constraint.verify", {
            "constraints": [
                {"constraint_id": "native-concentric", "kind": "concentric", "target_ref": "target",
                 "reference_ref": "reference", "tolerance": 0.001},
                {"constraint_id": "native-radius", "kind": "equal_radius", "target_ref": "target",
                 "reference_ref": "reference", "tolerance": 0.001},
            ],
            "symbol_table": {"target": [int(first)], "reference": [int(second)]},
        })
        solved_geometry = next(item for item in workspace.geometries if item["id"] == int(first))
        report.update({
            "status": "NATIVE_PLANEGCS_EXECUTED",
            "solve_report": solved["solve_report"],
            "execution": solved.get("execution"),
            "independent_verify": verify,
            "solved_geometry": solved_geometry,
        })

    output = Path(__file__).with_name("native_solver_evidence.json")
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()
