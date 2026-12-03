# A5 delivery record

## Identity

| Item | Value |
| --- | --- |
| Task | `SCHEME-A / A5-DUAL-AGENT-CLOSED-LOOP-01` |
| Branch | `scheme-a/a5-dual-agent-closed-loop-01` |
| Base | merged formal `main` `b81851d16d45fdf229efc533d82022e65c837089` (PR #30 merge, parents `71b6eff` + `a9e9964`) |
| Draft PR | `#31`, `https://github.com/CYG66/xikao1_-app/pull/31` |
| A5 schema | `cad.a5-dual-agent-result.v1` |
| Provider | `scripted` only |
| Repair limit | 2 |
| Formal write | real `transaction.persist_candidate` / `CreativeProjectStore` |

## Delivered

1. `DualAgentOrchestrator` with global task session and budget.
2. Separate generator and verifier contexts; verifier sees no generator artifact,
   log or completion claim.
3. Trusted `candref:` and `accref:` handoff with revision/hash/context checks.
4. Structured repair feedback and at most two repairs.
5. Regression check that blocks a verifier which drops a previously verified
   obligation.
6. Real transaction commit and read-back; no mocked success.
7. Second natural-language edit from the committed variant.
8. Stale-parent rejection: a candidate bound to a superseded head cannot commit.
9. 20 offline tests covering the required matrix, plus A4 R01–R04 cases.
10. `docs/05_live_pilot_plan.md`: gated LIVE-PILOT proposal, not authorized.

## Verification

```text
tests/scheme_a/test_a5_orchestrator.py: 20 passed
tests/scheme_a/test_a4_verifier.py: 34 passed
tests/scheme_a: 178 passed, 2 skipped
native gate: CI native-cad-gate
full offline: 2757 collected / 9 failed / 2710 passed / 38 skipped / 836.64s
frozen comparison: new 0 / fixed 0 / symmetric difference empty
remote CI: run 47023747850 @ 0c6f3bf, 9/9 success; A5 step 20 passed, scheme_a 178 passed / 2 skipped
real model calls: 0
```

## Boundary

The suite uses scripted structured responses, not real model output. It does not
prove that a future model will extract all semantics or choose correct tools.
A4 keeps `semantic_completeness_proven=false`; A5 refuses full delivery when
coverage is not complete. `MODEL_FROZEN` and `DEPLOY_NO_GO` remain. The A5 work is
not self-merged; it waits for master review.
