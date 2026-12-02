"""Execute a representative A2 tool composition and write machine-readable evidence."""
from __future__ import annotations

import json
import sys
import tempfile
import hashlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.creative_projects import CreativeProjectStore
from app.scheme_a.evidence import EvidenceLedger
from app.scheme_a.scene import SceneContextService
from app.scheme_a.tools import CadToolPlatform
from app.scheme_a.workspace import CandidateWorkspace


def main() -> None:
    payload: dict[str, object] = {"schema": "cad.a2-composition-evidence.v1"}
    with tempfile.TemporaryDirectory() as tmp:
        store = CreativeProjectStore(Path(tmp) / "projects.json")
        project = store.create("A2 evidence", "组合构造", {}, {}, [])
        service = SceneContextService(store)
        platform = CadToolPlatform(store=store, scene_service=service)
        base = service.get_scene(project["id"])
        workspace = CandidateWorkspace(
            service=service, project_id=project["id"], base_scene=base,
            candidate_id="cand:a2-evidence",
        )
        ledger = EvidenceLedger()
        context = platform.context(project["id"], workspace=workspace, ledger=ledger, role="generator")

        def call(tool_id: str, parameters: dict, role: str = "generator"):
            ctx = platform.context(project["id"], workspace=workspace, ledger=ledger, role=role)
            return platform.registry.invoke(tool_id, parameters, context=ctx, role=role)

        def ok(tool_id: str, parameters: dict, role: str = "generator") -> dict:
            result = call(tool_id, parameters, role)
            assert result.status == "ok", (tool_id, result.model_dump())
            return result.result

        construction = {}
        construction["line"] = ok("construct.line", {"start": {"x": 0, "y": 0}, "end": {"x": 40, "y": 0}})
        construction["line2"] = ok("construct.line", {"start": {"x": 40, "y": 0}, "end": {"x": 40, "y": 40}})
        construction["rectangle"] = ok("construct.rectangle", {"origin": {"x": 0, "y": 10}, "width_mm": 40, "height_mm": 20})
        construction["circle"] = ok("construct.circle", {"center": {"x": 70, "y": 20}, "radius_mm": 8})
        construction["arc"] = ok("construct.arc", {"center": {"x": 100, "y": 20}, "radius_mm": 10, "start_angle_deg": 0, "end_angle_deg": 90, "clockwise": False})
        construction["ellipse"] = ok("construct.ellipse", {"center": {"x": 130, "y": 20}, "major_radius_mm": 12, "minor_radius_mm": 6})
        construction["bezier"] = ok("construct.bezier", {"control_points": [{"x": 0, "y": 50}, {"x": 10, "y": 60}, {"x": 20, "y": 40}, {"x": 30, "y": 50}]})
        construction["composite"] = ok("construct.composite_path", {
            "segments": [
                {"kind": "line", "start": {"x": 60, "y": 50}, "end": {"x": 80, "y": 50}},
                {"kind": "arc", "center": {"x": 80, "y": 60}, "radius": 10, "start_angle": 270, "end_angle": 360, "clockwise": False},
                {"kind": "line", "start": {"x": 90, "y": 60}, "end": {"x": 90, "y": 50}},
            ]
        })
        payload["construct"] = {
            key: {"geometry_id": value["geometries"][0]["id"], "geometry_type": value["geometries"][0]["type"]}
            for key, value in construction.items()
        }

        circle_id = construction["circle"]["geometries"][0]["id"]
        rect_id = construction["rectangle"]["geometries"][0]["id"]
        line_id = construction["line"]["geometries"][0]["id"]
        line2_id = construction["line2"]["geometries"][0]["id"]
        edit = ok("edit.translate", {"geometry_ids": [rect_id], "dx_mm": 10, "dy_mm": 0})
        rotate = ok("edit.rotate", {"geometry_ids": [rect_id], "angle_degrees": 15})
        duplicate = ok("edit.duplicate", {"geometry_ids": [circle_id], "direction": "right", "distance_mm": 30})
        payload["edit"] = {
            "translate": edit["identity_changes"],
            "rotate": rotate["identity_changes"],
            "duplicate": duplicate["identity_changes"],
        }
        duplicate_id = duplicate["identity_changes"]["added"][0]

        payload["measure"] = {
            "center": ok("measure.center", {"geometry_id": circle_id}),
            "endpoints": ok("measure.endpoints", {"geometry_id": line_id}),
            "diameter": ok("measure.diameter", {"geometry_id": circle_id}),
            "width_height": ok("measure.width_height", {"geometry_id": rect_id}),
            "height": ok("measure.height", {"geometry_id": rect_id}),
            "angle": ok("measure.angle", {"first_geometry_id": line_id, "second_geometry_id": line2_id}),
            "center_distance": ok("measure.center_distance", {"first_geometry_id": circle_id, "second_geometry_id": duplicate_id}),
            "boundary_distance": ok("measure.boundary_distance", {"first_geometry_id": circle_id, "second_geometry_id": duplicate_id}),
            "closure": ok("measure.closure", {"geometry_id": construction["composite"]["geometries"][0]["id"]}),
        }
        payload["non_target_before"] = construction["line"]["geometries"][0]
        payload["non_target_after"] = next(
            item for item in workspace.geometries if item["id"] == line_id
        )
        payload["non_target_preserved"] = payload["non_target_before"] == payload["non_target_after"]
        payload["non_target_sha256"] = hashlib.sha256(
            json.dumps(payload["non_target_after"], sort_keys=True).encode("utf-8")
        ).hexdigest()

        first = ok("construct.circle", {"center": {"x": 0, "y": 100}, "radius_mm": 5})
        second = ok("construct.circle", {"center": {"x": 40, "y": 120}, "radius_mm": 9})
        solved = ok("constraint.solve", {
            "constraints": [
                {"constraint_id": "c1", "kind": "concentric", "target_ref": "a", "reference_ref": "b", "tolerance": 0.001},
                {"constraint_id": "c2", "kind": "equal_radius", "target_ref": "a", "reference_ref": "b", "tolerance": 0.001},
            ],
            "symbol_table": {"a": [first["geometries"][0]["id"]], "b": [second["geometries"][0]["id"]]},
            "backend": "builtin",
        })
        verified = ok("constraint.verify", {
            "constraints": [
                {"constraint_id": "c1", "kind": "concentric", "target_ref": "a", "reference_ref": "b", "tolerance": 0.001},
                {"constraint_id": "c2", "kind": "equal_radius", "target_ref": "a", "reference_ref": "b", "tolerance": 0.001},
            ],
            "symbol_table": {"a": [first["geometries"][0]["id"]], "b": [second["geometries"][0]["id"]]},
        })
        payload["constraint"] = {"solve": solved, "verify": verified}

        payload["workspace_revision"] = workspace.revision
        catalog = json.loads((Path(__file__).with_name("tool_catalog.json")).read_text(encoding="utf-8"))
        payload["tool_count"] = catalog["counts"]

    output = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).with_name("composition_evidence.json")
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()
