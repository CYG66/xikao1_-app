import json
from pathlib import Path

TOL = {"length_unit": "mm", "angle_unit": "deg", "tolerance_mm": 0.5, "tolerance_source": "backend_default"}
EXACT = {"length_unit": "mm", "angle_unit": "deg", "tolerance_mm": 0.0, "tolerance_source": "construction_exact"}

def t(tool_id, capability, module, function, line, inp, out, geom=None, precision=None,
      side="none", perms=None, cost=50, timeout=5000, failures=None, status="existing_production",
      agent="generator", note=""):
    return {
        "tool_id": tool_id,
        "capability": capability,
        "implementation": {"module": module, "function": function, "line": line},
        "input_schema": inp,
        "output_schema": out,
        "supported_geometry_types": geom or [],
        "precision_contract": precision or EXACT,
        "side_effects": side,
        "permission_scope": perms or ["generator.scene.read"],
        "cost_budget": {"model_requests": 0, "wall_time_ms": cost},
        "timeout_ms": timeout,
        "failure_codes": failures or ["invalid_input", "not_found", "internal_error"],
        "production_status": status,
        "agent_access": [agent],
        "notes": note,
    }

tools = []

# Scene
tools += [
 t("scene.get_project","scene.query","backend/app/creative_projects.py","CreativeProjectStore.get",199,
   {"type":"object","required":["project_id"],"properties":{"project_id":{"type":"string"}}},
   {"type":"object","properties":{"project":{"type":"object"}}}, side="none",
   perms=["generator.scene.read","verifier.scene.read","gate.scene.read"]),
 t("scene.list_projects","scene.query","backend/app/creative_projects.py","CreativeProjectStore.list",204,
   {"type":"object","properties":{"limit":{"type":"integer"},"status":{"type":"string"},"conversation_id":{"type":"string"},"summary":{"type":"boolean"}}},
   {"type":"array","items":{"type":"object"}}, side="none",
   perms=["generator.scene.read","verifier.scene.read","gate.scene.read"]),
 t("scene.get_variant","scene.query","backend/app/creative_projects.py","CreativeProjectStore.get",199,
   {"type":"object","required":["project_id","variant_id"],"properties":{"project_id":{"type":"string"},"variant_id":{"type":"string"}}},
   {"type":"object","properties":{"project":{"type":"object"},"variant":{"type":"object"}}}, side="none",
   perms=["generator.scene.read","verifier.scene.read","gate.scene.read"],
   note="版本选择由调用方在 CreativeProjectStore.get 返回值上按 variant_id 过滤，没有独立 get_variant 函数。"),
 t("scene.validate_selection","scene.query","backend/app/agent_http_service.py","_prepare_agent_chat_context",1107,
   {"type":"object","required":["project_id"],"properties":{"project_id":{"type":"string"},"variant_id":{"type":"string"},"geometry_ids":{"type":"array","items":{"type":"integer"}},"object_ids":{"type":"array","items":{"type":"string"}}}},
   {"type":"object","properties":{"ok":{"type":"boolean"},"binding":{"type":"object"},"error_code":{"type":"string"}}}, side="none",
   perms=["generator.scene.read","verifier.scene.read","gate.scene.read"],
   status="design_only", note="当前没有独立选区校验函数；设计为从 _prepare_agent_chat_context 的绑定块抽取只读校验器。"),
 t("scene.resolve_target","scene.query","backend/app/cad_target_resolver.py","resolve_cad_target",488,
   {"type":"object","required":["target_spec","geometries"],"properties":{"target_spec":{"type":"object"},"geometries":{"type":"array"},"previous_contract":{"type":"object"},"drawing_selection":{"type":"object"}}},
   {"type":"object","properties":{"status":{"enum":["resolved","clarification_required"]},"scope":{"type":"string"},"geometry_ids":{"type":"array"},"object_id":{"type":"string"},"reason":{"type":"string"}}}, side="none",
   perms=["generator.scene.read","verifier.scene.read"]),
 t("scene.get_object_inventory","scene.query","backend/app/cad_atomic_requirement_proof.py","build_inventory",422,
   {"type":"object","properties":{"logical_objects":{"type":"array"}}},{"type":"object"}, side="none",
   perms=["generator.scene.read","verifier.scene.read"]),
 t("scene.get_requirement_ledger","scene.query","backend/app/cad_requirement_ledger.py","project_requirement_ledger",8,
   {"type":"object","required":["original"],"properties":{"original":{"type":"string"},"followups":{"type":"array"},"missing":{"type":"array"},"previous":{"type":"object"}}},
   {"type":"object","properties":{"sources":{"type":"array"},"requirements":{"type":"array"},"revision_sha256":{"type":"string"}}}, side="none",
   perms=["generator.scene.read","verifier.scene.read","gate.scene.read"]),
 t("scene.get_generation_context","scene.query","backend/app/cad_project_candidates.py","candidate_generation_context",547,
   {"type":"object","required":["project_id"],"properties":{"project_id":{"type":"string"},"variant_id":{"type":"string"},"selection":{"type":"object"}}},
   {"type":"object"}, side="none", perms=["generator.scene.read"]),
]

# Construction
construct_defs = [
 ("construct.line","AddLineStep",153,{"start":{"type":"object"},"end":{"type":"object"}},["line"]),
 ("construct.polyline","AddPolylineStep",159,{"vertices":{"type":"array"},"closed":{"type":"boolean"}},["polyline"]),
 ("construct.rectangle","AddRectangleStep",165,{"origin":{"type":"object"},"width_mm":{"type":"number"},"height_mm":{"type":"number"}},["line","polyline"]),
 ("construct.centered_rectangle","AddCenteredRectangleStep",173,{"center":{"type":"object"},"width_mm":{"type":"number"},"height_mm":{"type":"number"}},["line","polyline"]),
 ("construct.circle","AddCircleStep",181,{"center":{"type":"object"},"radius_mm":{"type":"number"}},["circle"]),
 ("construct.arc","AddArcStep",187,{"center":{"type":"object"},"radius_mm":{"type":"number"},"start_angle_deg":{"type":"number"},"end_angle_deg":{"type":"number"},"clockwise":{"type":"boolean"}},["arc"]),
 ("construct.ellipse","AddEllipseStep",214,{"center":{"type":"object"},"major_axis":{"type":"object"},"ratio":{"type":"number"}},["ellipse"]),
 ("construct.bezier","AddBezierStep",230,{"control_points":{"type":"array"}},["polyline"]),
 ("construct.spline","AddSplineStep",241,{"degree":{"type":"integer"},"control_points":{"type":"array"},"closed":{"type":"boolean"},"periodic":{"type":"boolean"}},["spline","polyline"]),
 ("construct.composite_path","AddCompositePathStep",328,{"segments":{"type":"array"},"connection_tolerance":{"type":"number"},"tangent_tolerance_deg":{"type":"number"}},["polyline"]),
 ("construct.rotational_path","AddRotationalPathStep",370,{"segments":{"type":"array"},"count":{"type":"integer"},"period_deg":{"type":"number"}},["arc","line"]),
 ("construct.parametric_curve","AddParametricCurveStep",517,{"expression":{"type":"string"},"parameters":{"type":"object"}},["polyline"]),
 ("construct.array","RectangularArrayStep",527,{"target_ref":{"type":"string"},"rows":{"type":"integer"},"cols":{"type":"integer"},"spacing_mm":{"type":"number"}},["line","circle","arc","polyline"]),
 ("construct.template","AddTemplateStep",561,{"template":{"enum":["parking","parking_lot","basketball","badminton"]},"width_mm":{"type":"number"},"height_mm":{"type":"number"},"quantity":{"type":"integer"},"placement":{"type":"object"}},["line","polyline","circle","arc"]),
]
for tool_id, op, line_no, props, geom in construct_defs:
    tools.append(t(tool_id,"geometry.construct","backend/app/cad_construction.py",op,line_no,
      {"type":"object","required":list(props.keys()),"properties":props},
      {"type":"object","properties":{"step":{"type":"object"},"output_ref":{"type":"string"}}},
      geom=geom, side="none", perms=["generator.geometry.plan"],
      status="existing_step_type_not_standalone", note="Compiled into execute_construction_plan; not a standalone runtime tool yet."))

tools.append(t("construct.execute_plan","geometry.construct","backend/app/cad_construction.py","execute_construction_plan",696,
  {"type":"object","required":["plan"],"properties":{"plan":{"type":"object","description":"cad.construction-plan.v1"}}},
  {"type":"object","properties":{"geometries":{"type":"array"},"logical_objects":{"type":"array"},"topology":{"type":"object"},"curve_quality":{"type":"array"},"assertions":{"type":"object"},"constraint_solve":{"type":"object"},"feasibility":{"type":"object"}}},
  geom=["line","polyline","circle","arc","ellipse","spline","text"],
  precision=EXACT, side="isolated_copy", perms=["generator.geometry.trial"], cost=200, timeout=15000,
  failures=["invalid_plan","step_failed","assertion_failed","constraint_solve_failed","internal_error"],
  note="Authoritative construction executor; returns no partial geometry on failure."))

# Edit
edit_defs = [
 ("edit.translate","translate",{"target":{"type":"object"},"dx_mm":{"type":"number"},"dy_mm":{"type":"number"}}),
 ("edit.rotate","rotate",{"target":{"type":"object"},"angle_deg":{"type":"number"},"center":{"type":"object"}}),
 ("edit.scale","scale",{"target":{"type":"object"},"factor":{"type":"number"},"center":{"type":"object"}}),
 ("edit.resize","resize",{"target":{"type":"object"},"width_mm":{"type":"number"},"height_mm":{"type":"number"}}),
 ("edit.duplicate","duplicate",{"target":{"type":"object"},"offset_mm":{"type":"object"},"count":{"type":"integer"}}),
 ("edit.mirror","mirror",{"target":{"type":"object"},"axis":{"type":"object"}}),
 ("edit.offset","offset",{"target":{"type":"object"},"distance_mm":{"type":"number"}}),
 ("edit.array","array",{"target":{"type":"object"},"rows":{"type":"integer"},"cols":{"type":"integer"},"spacing_mm":{"type":"object"}}),
 ("edit.delete","delete",{"target":{"type":"object"}}),
 ("edit.retain","retain",{"target":{"type":"object"}}),
 ("edit.align","align",{"target":{"type":"object"},"reference":{"type":"object"}}),
]
for tool_id, op, props in edit_defs:
    tools.append(t(tool_id,"geometry.edit","backend/app/incremental_cad.py","_edit_candidate_geometries",2157,
      {"type":"object","required":["source","target"],"properties":{"source":{"type":"array"},"target":{"type":"object"},**props}},
      {"type":"object","properties":{"geometries":{"type":"array"},"error":{"type":"string"}}},
      geom=["line","polyline","circle","arc","ellipse","spline"], side="isolated_copy",
      perms=["generator.geometry.trial"], failures=["invalid_target","unsupported_operation","geometry_conflict","no_change"],
      note="Design-level per-op facade; wrapper compiles tool_id+target+params into the `edit` dict consumed by _edit_candidate_geometries(source, edit)."))
tools += [
 t("edit.chain","geometry.edit","backend/app/cad_edit_chain.py","replay_cad_edit_chain",68,
   {"type":"object","required":["source","chain"],"properties":{"source":{"type":"array"},"chain":{"type":"array"}}},
   {"type":"object","properties":{"geometries":{"type":"array"},"evidence":{"type":"array"},"error":{"type":"string"}}},
   side="isolated_copy", perms=["generator.geometry.trial"], cost=300, failures=["invalid_step","preflight_failed","no_partial_result"]),
 t("edit.plan","geometry.edit","backend/app/cad_edit_plan.py","build_cad_edit_plan",68,
   {"type":"object","required":["command","source"],"properties":{"command":{"type":"object"},"source":{"type":"array"}}},
   {"type":"object","properties":{"plan":{"type":"object"},"verification":{"type":"object"}}}, side="none", perms=["generator.geometry.trial"]),
 t("edit.verify_plan","geometry.edit","backend/app/cad_edit_plan.py","verify_cad_edit_plan",304,
   {"type":"object","required":["plan","source"],"properties":{"plan":{"type":"object"},"source":{"type":"array"}}},
   {"type":"object","properties":{"verified":{"type":"boolean"},"checks":{"type":"array"}}}, side="none", perms=["generator.geometry.trial","verifier.evidence.read"]),
 t("edit.preview","geometry.edit","backend/app/cad_edit_preview.py","build_cad_edit_preview",44,
   {"type":"object","required":["source","target","command"],"properties":{"source":{"type":"array"},"target":{"type":"array"},"command":{"type":"object"}}},
   {"type":"object","properties":{"preview":{"type":"object"}}}, side="none", perms=["generator.geometry.trial"]),
 t("edit.validate_preview","geometry.edit","backend/app/cad_edit_preview.py","validate_cad_edit_preview",107,
   {"type":"object","required":["preview","source","target","command"],"properties":{"preview":{"type":"object"},"source":{"type":"array"},"target":{"type":"array"},"command":{"type":"object"}}},
   {"type":"object","properties":{"verified":{"type":"boolean"}}}, side="none", perms=["gate.evidence.read"]),
 t("edit.apply","geometry.edit","backend/app/incremental_cad.py","edit_candidate_geometries",2114,
   {"type":"object","required":["source","edit"],"properties":{"source":{"type":"array"},"edit":{"type":"object"}}},
   {"type":"object","properties":{"geometries":{"type":"array"},"error":{"type":"string"}}}, side="isolated_copy", perms=["generator.geometry.trial"]),
]

# Constraints
tools += [
 t("constraint.solve","constraint.solve","backend/app/cad_constraint_solver.py","solve_geometric_constraints",125,
   {"type":"object","required":["geometries","symbol_table","constraints","unit_scale"],"properties":{"geometries":{"type":"array"},"symbol_table":{"type":"object"},"constraints":{"type":"array"},"unit_scale":{"type":"number"},"backend":{"enum":["auto","builtin","solvespace","planegcs"]}}},
   {"type":"object","properties":{"geometries":{"type":"array"},"report":{"type":"object"}}}, side="isolated_copy",
   perms=["generator.constraint.solve"], cost=500, timeout=20000,
   failures=["constraint_backend_unavailable","constraint_solve_failed","constraint_graph_backend_unsupported"]),
 t("constraint.graph","constraint.solve","backend/app/cad_constraint_graph.py","build_constraint_graph",80,
   {"type":"object","required":["geometry_ids","edges"],"properties":{"geometry_ids":{"type":"array","items":{"type":"integer"}},"edges":{"type":"array"}}},
   {"type":"object","properties":{"components":{"type":"array"}}}, side="none", perms=["generator.constraint.solve","verifier.evidence.read"]),
 t("constraint.backends","constraint.solve","backend/app/cad_constraint_solver.py","available_constraint_backends",101,
   {"type":"object","properties":{}},{"type":"object"}, side="none", perms=["generator.scene.read","verifier.scene.read"]),
]

# Measurement
tools += [
 t("measure.geometry","measure","backend/app/cad_geometric_predicates.py","measure_geometry",96,
   {"type":"object","required":["geometry"],"properties":{"geometry":{"type":"object"}}},
   {"type":"object","properties":{"kind":{"type":"string"},"bounds":{"type":"object"},"radius_mm":{"type":"number"},"length_mm":{"type":"number"}}},
   precision=TOL, side="none", perms=["generator.measure.trial","verifier.measure.official"]),
 t("measure.rectangle","measure","backend/app/cad_geometric_predicates.py","rectangle_measure",236,
   {"type":"object","required":["geometry"],"properties":{"geometry":{"type":"object"},"tolerance_mm":{"type":"number"}}},
   {"type":"object","properties":{"width_mm":{"type":"number"},"height_mm":{"type":"number"},"axis_aligned":{"type":"boolean"}}},
   geom=["polyline","line"], precision=TOL, side="none", perms=["generator.measure.trial","verifier.measure.official"]),
 t("measure.symmetry","measure","backend/app/cad_geometric_predicates.py","mirror_symmetry",378,
   {"type":"object","required":["original","mirrored","axis"],"properties":{"original":{"type":"array"},"mirrored":{"type":"array"},"axis":{"type":"object"},"tolerance_mm":{"type":"number"}}},
   {"type":"object","properties":{"verified":{"type":"boolean"},"lower_bound_mm":{"type":"number"},"upper_bound_mm":{"type":"number"}}},
   precision=TOL, side="none", perms=["generator.measure.trial","verifier.measure.official"]),
 t("measure.closure","measure","backend/app/cad_geometric_predicates.py","closure_measure",439,
   {"type":"object","required":["outline"],"properties":{"outline":{"type":"array"},"tolerance_mm":{"type":"number"}}},
   {"type":"object","properties":{"closed":{"type":"boolean"},"gaps":{"type":"array"},"corners":{"type":"array"}}},
   precision=TOL, side="none", perms=["generator.measure.trial","verifier.measure.official"]),
 t("measure.path_relations","measure","backend/app/cad_path_relation_acceptance.py","verify_path_relations",281,
   {"type":"object","required":["text","geometries"],"properties":{"text":{"type":"string"},"geometries":{"type":"array"}}},
   {"type":"object","properties":{"status":{"type":"string"},"checks":{"type":"array"}}},
   precision=TOL, side="none", perms=["verifier.measure.official"]),
 t("measure.repetition","measure","backend/app/cad_repetition_acceptance.py","verify_repetition_requirements",109,
   {"type":"object","required":["text","geometries"],"properties":{"text":{"type":"string"},"geometries":{"type":"array"}}},
   {"type":"object","properties":{"status":{"type":"string"},"checks":{"type":"array"}}},
   precision=TOL, side="none", perms=["verifier.measure.official"]),
 t("measure.requirement_coverage","measure","backend/app/cad_source_acceptance.py","build_requirement_coverage_evidence",1257,
   {"type":"object","required":["text","source_acceptance"],"properties":{"text":{"type":"string"},"source_acceptance":{"type":"object"},"geometries":{"type":"array"},"logical_objects":{"type":"array"}}},
   {"type":"object","properties":{"state":{"enum":["complete","partial"]},"clauses":{"type":"array"},"blocking_requirements":{"type":"array"}}},
   precision=TOL, side="none", perms=["verifier.measure.official","gate.evidence.read"]),
]

# Transaction
tools += [
 t("transaction.persist_candidate","transaction","backend/app/cad_candidate_orchestrator.py","persist_candidate_variant",27,
   {"type":"object","required":["project_id","name","geometries","rationale","assessment"],"properties":{"project_id":{"type":"string"},"name":{"type":"string"},"geometries":{"type":"array"},"rationale":{"type":"string"},"assessment":{"type":"object"},"acceptance_summary":{"type":"object"},"construction_record":{"type":"object"},"logical_objects":{"type":"array"},"topology":{"type":"object"},"stored_preview":{"type":"array"}}},
   {"type":"object","properties":{"ok":{"type":"boolean"},"variant":{"type":"object"},"write_receipt":{"type":"object"}}},
   side="writes_project", perms=["gate.transaction.write"], cost=100,
   failures=["project_not_found","project_state_invalid","validation_failed","duplicate_identity"]),
 t("transaction.commit","transaction","backend/app/cad_construction_commit.py","commit_construction_interpretation",78,
   {"type":"object","required":["source_text","interpretation"],"properties":{"source_text":{"type":"string"},"interpretation":{"type":"object"},"project_id":{"type":"string"},"candidate_metadata":{"type":"object"}}},
   {"type":"object","properties":{"schema":{"type":"string"},"project":{"type":"object"},"variants":{"type":"array"},"recommended_variant":{"type":"object"}}},
   side="writes_project", perms=["gate.transaction.commit"], cost=500,
   failures=["no_verified_candidate","project_not_found","project_not_ready","write_failed","readback_mismatch"]),
 t("transaction.bind_acceptance_receipt","transaction","backend/app/creative_projects.py","CreativeProjectStore.update_variant_acceptance_with_receipt",363,
   {"type":"object","required":["project_id","variant_id","acceptance_summary"],"properties":{"project_id":{"type":"string"},"variant_id":{"type":"string"},"acceptance_summary":{"type":"object"},"construction_record":{"type":"object"}}},
   {"type":"object","properties":{"updated":{"type":"boolean"},"variant":{"type":"object"},"receipt":{"type":"object"}}},
   side="writes_project", perms=["gate.transaction.write"]),
 t("transaction.verify_revision","transaction","backend/app/cad_revision.py","verify_cad_revision_state",86,
   {"type":"object","required":["project","variant"],"properties":{"project":{"type":"object"},"variant":{"type":"object"},"expected":{"type":"object"}}},
   {"type":"object","properties":{"verified":{"type":"boolean"},"reasons":{"type":"array"}}},
   side="none", perms=["gate.evidence.read","verifier.evidence.read"]),
]

AGENT_ACCESS = {
    "scene.get_project": ["generator", "verifier", "gate"],
    "scene.list_projects": ["generator", "verifier", "gate"],
    "scene.get_variant": ["generator", "verifier", "gate"],
    "scene.validate_selection": ["generator", "verifier", "gate"],
    "scene.resolve_target": ["generator", "verifier"],
    "scene.get_object_inventory": ["generator", "verifier"],
    "scene.get_requirement_ledger": ["generator", "verifier", "gate"],
    "scene.get_generation_context": ["generator"],
    "edit.verify_plan": ["generator", "gate"],
    "edit.validate_preview": ["gate"],
    "constraint.graph": ["generator", "verifier"],
    "constraint.backends": ["generator", "verifier", "gate"],
    "measure.geometry": ["generator", "verifier", "gate"],
    "measure.rectangle": ["generator", "verifier", "gate"],
    "measure.symmetry": ["generator", "verifier", "gate"],
    "measure.closure": ["generator", "verifier", "gate"],
    "measure.path_relations": ["verifier", "gate"],
    "measure.repetition": ["verifier", "gate"],
    "measure.requirement_coverage": ["verifier", "gate"],
    "transaction.persist_candidate": ["gate"],
    "transaction.commit": ["gate"],
    "transaction.bind_acceptance_receipt": ["gate"],
    "transaction.verify_revision": ["verifier", "gate"],
}

SCOPE_OVERRIDES = {
    "measure.geometry": ["generator.measure.trial", "verifier.measure.official", "gate.measure.official"],
    "measure.rectangle": ["generator.measure.trial", "verifier.measure.official", "gate.measure.official"],
    "measure.symmetry": ["generator.measure.trial", "verifier.measure.official", "gate.measure.official"],
    "measure.closure": ["generator.measure.trial", "verifier.measure.official", "gate.measure.official"],
    "measure.path_relations": ["verifier.measure.official", "gate.measure.official"],
    "measure.repetition": ["verifier.measure.official", "gate.measure.official"],
    "measure.requirement_coverage": ["verifier.measure.official", "gate.measure.official"],
    "edit.verify_plan": ["generator.geometry.trial", "gate.evidence.read"],
    "edit.validate_preview": ["gate.evidence.read"],
    "constraint.graph": ["generator.constraint.solve", "verifier.evidence.read"],
    "constraint.backends": ["generator.scene.read", "verifier.scene.read", "gate.scene.read"],
    "transaction.verify_revision": ["gate.evidence.read", "verifier.evidence.read"],
}

for tool in tools:
    tool["agent_access"] = AGENT_ACCESS.get(tool["tool_id"], ["generator"])
    if tool["tool_id"] in SCOPE_OVERRIDES:
        tool["permission_scope"] = SCOPE_OVERRIDES[tool["tool_id"]]

registry = {
 "schema": "cad.tool-registry.draft.v1",
 "status": "DESIGN_ONLY_NOT_WIRED",
 "baseline": "8ab7baebb855b9588b7d5d57acfe458e5f34ed50",
 "generated_by": "A0-ARCHITECTURE-TRANSITION-AUDIT",
 "notes": [
   "Every entry maps to a real function in main, but no runtime registry or schema validation exists yet.",
   "agent_access is a design proposal, not an enforced permission.",
   "Construct/edit primitives are plan steps in the current implementation; their standalone tool form is design-only.",
   "No tool may modify an accepted variant except transaction.commit, which appends a new candidate."
 ],
 "tools": tools
}
out = Path("backend/evaluations/SCHEME_A_A0_ARCHITECTURE/tool_registry.draft.json")
out.write_text(json.dumps(registry, ensure_ascii=False, indent=2), encoding="utf-8")
print(len(tools))
