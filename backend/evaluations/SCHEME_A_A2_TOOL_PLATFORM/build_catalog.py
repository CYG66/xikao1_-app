"""Build the A2 tool catalog from the live registry and map it to A0."""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.creative_projects import CreativeProjectStore
from app.scheme_a.tools import CadToolPlatform

A0_TO_A2 = {
    "scene.get_project": {"status": "existing_a1", "a2_tool": "scene.get"},
    "scene.list_projects": {"status": "not_exposed", "reason": "not needed by A2 composition"},
    "scene.get_variant": {"status": "existing_a1", "a2_tool": "scene.get"},
    "scene.validate_selection": {"status": "existing_a1", "a2_tool": "scene.get"},
    "scene.resolve_target": {"status": "not_exposed", "reason": "server-side target resolver, not a public tool"},
    "scene.get_object_inventory": {"status": "existing_a1", "a2_tool": "scene.get_object"},
    "scene.get_requirement_ledger": {"status": "not_exposed", "reason": "evidence issuer stays server-side"},
    "scene.get_generation_context": {"status": "existing_a1", "a2_tool": "scene.get"},
    "construct.line": {"status": "available", "a2_tool": "construct.line"},
    "construct.polyline": {"status": "available", "a2_tool": "construct.polyline"},
    "construct.rectangle": {"status": "available", "a2_tool": "construct.rectangle"},
    "construct.centered_rectangle": {"status": "available", "a2_tool": "construct.centered_rectangle"},
    "construct.circle": {"status": "available", "a2_tool": "construct.circle"},
    "construct.arc": {"status": "available", "a2_tool": "construct.arc"},
    "construct.ellipse": {"status": "available", "a2_tool": "construct.ellipse"},
    "construct.bezier": {
        "status": "available", "a2_tool": "construct.bezier",
        "note": "executed through the existing spline representation; control points stay authoritative",
    },
    "construct.spline": {"status": "available", "a2_tool": "construct.spline"},
    "construct.composite_path": {"status": "available", "a2_tool": "construct.composite_path"},
    "construct.rotational_path": {"status": "available", "a2_tool": "construct.rotational_path"},
    "construct.parametric_curve": {"status": "deferred", "reason": "no new parametric kernel in A2"},
    "construct.array": {"status": "available", "a2_tool": "edit.array"},
    "construct.template": {"status": "deferred", "reason": "template instantiation is outside general CAD tools"},
    "construct.execute_plan": {"status": "not_exposed", "reason": "single-step tools compose plans internally"},
    "edit.translate": {"status": "available", "a2_tool": "edit.translate"},
    "edit.rotate": {"status": "available", "a2_tool": "edit.rotate"},
    "edit.scale": {"status": "available", "a2_tool": "edit.scale"},
    "edit.resize": {"status": "unsupported", "reason": "non-uniform resize is intentionally not certified"},
    "edit.duplicate": {"status": "available", "a2_tool": "edit.duplicate"},
    "edit.mirror": {"status": "available", "a2_tool": "edit.mirror"},
    "edit.offset": {"status": "unsupported", "reason": "offset remains outside the A2 certified set"},
    "edit.array": {"status": "available", "a2_tool": "edit.array"},
    "edit.delete": {"status": "available", "a2_tool": "edit.delete"},
    "edit.retain": {"status": "not_exposed", "reason": "retain is an acceptance invariant, not a mutation"},
    "edit.align": {"status": "deferred", "reason": "alignment semantics need a separate design"},
    "edit.chain": {"status": "deferred", "reason": "chain editing needs a separate design"},
    "edit.plan": {"status": "deferred", "reason": "planning belongs to the future agent, not a CAD tool"},
    "edit.verify_plan": {"status": "deferred", "reason": "planning verification is not A2"},
    "edit.preview": {"status": "deferred", "reason": "no separate preview authority in A2"},
    "edit.validate_preview": {"status": "deferred", "reason": "no separate preview authority in A2"},
    "edit.apply": {"status": "available", "a2_tool": "edit.translate"},
    "constraint.solve": {"status": "available", "a2_tool": "constraint.solve"},
    "constraint.graph": {"status": "deferred", "reason": "constraint graph is an internal backend mode"},
    "constraint.backends": {"status": "available", "a2_tool": "constraint.capabilities"},
    "measure.geometry": {
        "status": "available",
        "a2_tool": "measure.center/measure.width_height/measure.area",
    },
    "measure.rectangle": {"status": "available", "a2_tool": "measure.width_height"},
    "measure.symmetry": {"status": "deferred", "reason": "existing predicate exists but is not exposed yet"},
    "measure.closure": {"status": "available", "a2_tool": "measure.closure"},
    "measure.path_relations": {"status": "deferred", "reason": "not required for A2 composition"},
    "measure.repetition": {"status": "deferred", "reason": "not required for A2 composition"},
    "measure.requirement_coverage": {"status": "not_exposed", "reason": "acceptance planning remains server-side"},
    "transaction.persist_candidate": {"status": "available", "a2_tool": "transaction.persist_candidate"},
    "transaction.commit": {"status": "available", "a2_tool": "transaction.persist_candidate"},
    "transaction.bind_acceptance_receipt": {"status": "not_exposed", "reason": "acceptance receipt issuer stays server-side"},
    "transaction.verify_revision": {"status": "not_exposed", "reason": "verification is server-side"},
}

A2_ADDITIONS = {
    "measure.center": "circle/arc/line/outline centre",
    "measure.endpoints": "line or open outline endpoints",
    "measure.diameter": "circle/arc diameter",
    "measure.width_height": "axis-aligned width and height",
    "measure.angle": "acute and directed angle between two lines",
    "measure.center_distance": "centre-to-centre distance",
    "measure.boundary_distance": "boundary minimum distance, certified only for exact line/circle pairs",
    "measure.area": "exact circle/composite area or closed exact-vertex outline area",
    "measure.closure": "endpoint gap and closed state",
    "constraint.solve": "real native/builtin constraint solve",
    "constraint.verify": "independent residual evaluation",
}


def adapter_for(tool_id: str) -> str:
    """Return the real adapter entry point for a registered tool."""
    inherited = {
        "construct.line": "_construct_line",
        "construct.circle": "_construct_circle",
        "edit.translate": "_edit_translate",
        "edit.trim": None,
        "measure.radius": "_measure_radius",
        "measure.length": "_measure_length",
        "measure.distance": "_measure_distance",
        "constraint.capabilities": "_constraint_capabilities",
        "scene.get": "_scene_get",
        "scene.get_object": "_scene_get_object",
        "version.diff": "_version_diff",
        "transaction.persist_candidate": "_persist_candidate",
    }
    if tool_id in inherited:
        method = inherited[tool_id]
        if method is None:
            return "backend/app/scheme_a/tools.py::unsupported descriptor (no adapter)"
        suffix = ""
        if tool_id == "version.diff":
            suffix = " -> backend/app/scheme_a/scene.py::diff_versions"
        return f"backend/app/scheme_a/tools.py::{method}{suffix}"
    if tool_id.startswith("construct."):
        return (
            "backend/app/scheme_a/a2_tools.py::_install_construction/_run_construction"
            " -> backend/app/cad_construction.py::execute_construction_plan"
        )
    if tool_id.startswith("edit."):
        return (
            "backend/app/scheme_a/a2_tools.py::_install_edits"
            " -> backend/app/incremental_cad.py::edit_candidate_geometries"
        )
    if tool_id.startswith("measure."):
        return (
            "backend/app/scheme_a/a2_tools.py::_install_measures"
            " -> backend/app/cad_geometric_predicates.py::measure_geometry"
        )
    if tool_id == "constraint.solve":
        return (
            "backend/app/scheme_a/a2_tools.py::_install_constraints"
            " -> backend/app/cad_constraint_solver.py::solve_geometric_constraints"
        )
    if tool_id == "constraint.verify":
        return (
            "backend/app/scheme_a/a2_tools.py::_install_constraints:verify/_residual"
            " -> backend/app/cad_geometric_predicates.py::measure_geometry"
        )
    return "backend/app/scheme_a/tools.py"



def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        store = CreativeProjectStore(Path(tmp) / "projects.json")
        platform = CadToolPlatform(store=store)
        descriptors = {item["tool_id"]: item for item in platform.registry.descriptors_json()}
    a2 = {
        tool_id: descriptor for tool_id, descriptor in descriptors.items()
        if tool_id not in {
            "scene.get", "scene.get_object", "construct.line", "construct.circle",
            "measure.radius", "measure.length", "measure.distance",
            "version.diff", "constraint.capabilities",
            "transaction.persist_candidate", "edit.trim", "edit.translate",
        }
    }
    payload = {
        "schema": "cad.a2-tool-catalog.v1",
        "baseline_main": "6b40f762251435e4bce6c60201347d274d3a31b8",
        "status": "A2_TOOL_PLATFORM_READY",
        "counts": {"a2_added": len(a2), "full_catalog": len(descriptors)},
        "a2_tools": a2,
        "adapter_locations": {
            tool_id: adapter_for(tool_id) for tool_id in sorted(descriptors)
        },
        "a0_mapping": A0_TO_A2,
        "a2_semantic_additions": A2_ADDITIONS,
        "deferred_gaps": sorted(
            tool_id for tool_id, item in A0_TO_A2.items()
            if item["status"] in {"deferred", "unsupported", "not_exposed"}
        ),
    }
    output = Path(__file__).with_name("tool_catalog.json")
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")

    available = {
        tool_id: descriptor for tool_id, descriptor in descriptors.items()
        if descriptor["status"] == "available" and tool_id != "transaction.persist_candidate"
    }
    a3 = {
        "schema": "cad.a3-tool-catalog.v1",
        "source_catalog": "cad.a2-tool-catalog.v1",
        "status": "A3_LLM_FIRST_READY",
        "model_facing": True,
        "excluded_trusted_tools": ["transaction.persist_candidate"],
        "tools": available,
        "gaps": payload["deferred_gaps"],
    }
    Path(__file__).with_name("a3_tool_catalog.json").write_text(
        json.dumps(a3, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8"
    )
    print(output)
    print(json.dumps(payload["counts"], ensure_ascii=False))


if __name__ == "__main__":
    main()
