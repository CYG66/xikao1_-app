# Scheme A / A3 LLM-First Generation Agent

Status: `A3_LLM_FIRST_GENERATOR_READY / ACTIVE_TOOL_LOOP_VERIFIED / LEGACY_ROUTE_BYPASS_VERIFIED / CANDIDATE_AUTHORITY_PRESERVED / A4_INTERFACE_READY / MODEL_FROZEN / WAIT_MASTER_REVIEW / DEPLOY_NO_GO`

Implementation head: `80df080f65fcc37ebbf116d0865af211b86efa28` (tree
`99bf15105c76c477bc30800223beb68b833a712c`), parent and formal-main baseline
`af5907edcbd970ba7aee6c5a2949512d55890673`, Draft PR #29. Remote CI run
`46867237050` is 9/9 success, including the A3 step `21 passed in 0.80s`. The
later documentation/evidence commit changes no code or test.

Baseline: the formal `main` produced by merging A2 PR #28. A3 lives on an
independent branch and worktree. It does not change the production default
entry point, delete the old deterministic route, switch the default solver or
graph flag, activate OCP, start SQLite Phase 5, touch a reserved set or Oracle,
or call a real model.

## What this is

`backend/app/scheme_a/a3_generator.py` implements a candidate generation agent:

```
user raw text
  -> deterministic preflight only (permission, project state, request legality,
     explicit budget, device-scope separation)
  -> injected model response
  -> schema and authority validation
  -> real A1/A2 tool registry invocation under role="generator"
  -> real tool result returned to the model
  -> next model turn
  -> read-only candidate + A4 handoff
```

There is no fallback into the old deterministic route. If the model asks for an
unpublished tool, supplies executable code, exceeds a budget, or cannot decide,
the loop terminates with an explicit status. `legacy_route_invoked` is always
false on this route.

## Authority boundary

The model can see 37 model-facing tools. `transaction.persist_candidate` and all
other `transaction.*` tools are excluded from the catalog and rejected before
dispatch. The model cannot issue evidence, mint a trusted role, write the
ledger, or commit. The generator uses the existing trusted dispatcher with
`role="generator"`; a candidate remains `draft` and its evidence is read-only for
A4.

## Evidence

- `docs/01_loop_protocol.md` — action schema, validation, tool dispatch, budget
  and termination states.
- `docs/02_offline_validation.md` — the 14 required offline scenarios plus
  authority and A4 checks, and the A/B evidence distinction.
- `docs/03_model_experiments.md` — unverified real-model capability and the
  proposed controlled experiment budget.
- `docs/04_delivery.md` — the required-deliverable map and the final head,
  diff, regression and CI record.
- `evidence/a3_pytest.txt` — the offline test result.
- `evidence/a3_offline_loop.json` — actual scripted-model loop records with real
  tool observations, candidate hashes and evidence ids.
- `evidence/a3_full-regression.txt` / `.xml` — the full offline regression and
  JUnit.
- `evidence/a3_full_regression_comparison.txt` — node-id failure diff against
  merged A2.
- `evidence/a3_zero_model_precheck.json` — proof that the candidate route only
  accepts `provider="scripted"` and makes no external model call.
- `evidence/a3_ci_summary.txt` — the remote CI matrix for the A3 head.

## Explicit non-claims

This phase proves the dispatch architecture and the real CAD tool loop (evidence
A). It does not prove that a real LLM understands unfamiliar natural language
(evidence B). Every scripted response is written by the test author, so no
language-understanding claim is made. Real-provider replay, live workers and
model quality evaluation remain blocked until a separately authorized phase.

## Reading order

1. `docs/04_delivery.md` — delivery map and final verification record.
2. `docs/01_loop_protocol.md` — actions, budget, termination and authority.
3. `docs/02_offline_validation.md` — the 14 scenarios and A/B evidence split.
4. `docs/03_model_experiments.md` — unverified capability and next budget.
