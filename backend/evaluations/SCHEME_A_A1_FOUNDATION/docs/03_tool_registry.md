# A1 Tool Registry

The registry is intentionally small. A0 produced 54 registration drafts; A1 registers only tools that can execute against the current production code. The full machine-readable descriptor set is in `evidence/a1_closed_loop.json` under `tool_registry`.

| Tool id | Capability | Status | Roles | Side effects | Units / precision |
| --- | --- | --- | --- | --- | --- |
| `scene.get` | Read current versioned scene | available | generator, verifier, transaction | none | mm |
| `scene.get_object` | Resolve geometry or logical object identity | available | generator, verifier, transaction | none | mm |
| `construct.line` | Existing `add_line` primitive | available | generator | workspace only | mm; join tolerance 1e-6 |
| `construct.circle` | Existing `add_circle` primitive | available | generator | workspace only | mm; join tolerance 1e-6 |
| `edit.translate` | Existing translate edit | available | generator | workspace only | mm |
| `measure.radius` | Real circle radius from geometry | available | generator, verifier | none | mm; floor 0.5 |
| `measure.length` | Real line/outline length | available | generator, verifier | none | mm; floor 0.5 |
| `measure.distance` | Real outline distance | available | generator, verifier | none | mm; floor 0.5 |
| `version.diff` | Compare two versions | available | generator, verifier | none | mm |
| `constraint.capabilities` | Report solver backends and six native kinds | available | generator, verifier | none | n/a |
| `transaction.persist_candidate` | Persist a verified candidate through the existing commit boundary | available | transaction | project store write | mm |
| `edit.trim` | Trim to boundary | **unsupported** | none | n/a | n/a |

## Why these tools

- The six create/query/measure tools cover the smallest real closed loop: create a circle or line, measure it, compare versions, inspect constraints.
- `edit.translate` is the smallest existing edit that can prove an edit path without inventing an editor.
- `transaction.persist_candidate` is the only write path and reuses `persist_candidate_variant` / `add_variant_with_receipt`.
- `edit.trim` is registered explicitly as unavailable. A1 does not synthesize a fake tool or silently route trim to a generic edit. The reason is recorded in the descriptor and returned as `TOOL_UNSUPPORTED`.

## Descriptor fields

Every descriptor carries:

- stable `tool_id` and human title;
- `capability` statement;
- input and output JSON schema;
- applicable object types;
- precision (`units`, tolerance where relevant);
- `side_effects`;
- permission scope;
- allowed roles;
- timeout and resource budget;
- error codes;
- explicit available/unsupported status and unsupported reason.

`descriptors_json()` is the review surface; `registry.invoke()` validates the role, params, timeout and output budget before returning a result. A tool result without a real adapter is `ADAPTER_MISSING`, not a fabricated success.

## Deliberate omissions

The registry does not wrap any of the 54 A0 drafts that lack a verified adapter. In particular it does not claim:

- trim, fillet, chamfer or general Boolean operations;
- NURBS rational curves;
- angle, coincident, tangent or symmetric native constraints;
- device/motion execution.

Those are candidate tools for later phases only after an adapter and a test exist.
