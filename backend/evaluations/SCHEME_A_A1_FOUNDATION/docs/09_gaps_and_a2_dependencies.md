# Unimplemented Capabilities and A2 Dependencies

## Deliberately unimplemented in A1

| Area | Missing | Consequence |
| --- | --- | --- |
| Editing | trim, fillet, chamfer, general Boolean operations | `edit.trim` is registered as unsupported and returns `TOOL_UNSUPPORTED`. No fake adapter. |
| Curves | NURBS rational curves | A0 found no existing primitive; A1 adds none. |
| Constraints | native angle, coincident, tangent, symmetric | `constraint.capabilities` reports only the six existing kinds. |
| Generation Agent | full LLM-first planner, model tool loop, natural-language task authoring | A1 tasks and acceptance plans are hand-authored structured contracts. |
| Verification Agent | independent semantic understanding of natural language, model-driven obligation discovery | A1 verifies the obligations it is given; it does not prove NL completeness. |
| Production routing | router switch, default entry, streaming, legacy deletion | Old routes are untouched and still default. |
| Device | motion planning,小车 execution, hardware authorization | CAD contracts reject device tools; device permission is outside A1. |
| Persistence migration | Phase 5 SQLite migration | Not started. |
| Geometry kernel | OCP activation, default solver/graph flag changes | Not started. |
| Collaboration | multi-user conflict resolution, locking, merge | Not in A1. |
| UI | selection binding, candidate preview UI | Not in A1. |

## A2 dependencies

1. **Full generation Agent** — needs a model-frozen-safe planning interface and the A1 task/tool contracts. It must produce tasks, not direct store writes.
2. **Independent verification Agent** — needs an independently authored obligation builder and access to real measurement tools. It must not inherit the generator's “done” claim.
3. **Tool expansion** — trim/fillet/chamfer/Boolean/NURBS and additional constraints require real adapters and tests first. No registry entry may appear before its adapter.
4. **Natural-language coverage measurement** — A1 explicitly cannot prove that every user requirement was captured. A2 needs an omission detector and an independent requirement inventory.
5. **Production wiring** — router integration, feature flag, fallback and rollback need a separate approved phase. A1 is not wired.
6. **Transaction hardening** — the current commit gate is demonstrated offline; A2 must integrate authentication, authorization, idempotency and concurrent-write handling.
7. **Version identity ruling** — the master must confirm the `cand:*` `version_id` / native variant split or require a different identity model.

## Explicit non-claims

- A1 does not claim `FULL_AGENT_READY`.
- A1 does not claim that structured contract validation equals natural-language understanding.
- A1 does not claim that the selected legacy regression is fully green.
- A1 does not claim remote CI success until `08_ci_and_pr.md` records an actual run.
- A1 does not claim deployment approval. `DEPLOY_NO_GO` remains in force.
