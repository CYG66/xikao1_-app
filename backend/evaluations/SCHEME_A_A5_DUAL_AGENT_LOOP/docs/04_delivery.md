# A5 delivery record

## Identity

| Item | Value |
| --- | --- |
| Task | `SCHEME-A / A5-DUAL-AGENT-CLOSED-LOOP-01` |
| Branch | `scheme-a/a5-dual-agent-closed-loop-01` |
| Base | merged formal `main` `b81851d16d45fdf229efc533d82022e65c837089` (PR #30 merge, parents `71b6eff` + `a9e9964`) |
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
8. 19 offline tests covering the required matrix, plus A4 R01–R04 cases.

## Verification

```text
tests/scheme_a/test_a5_orchestrator.py: 19 passed
tests/scheme_a/test_a4_verifier.py: 34 passed
tests/scheme_a: 177 passed, 2 skipped
native gate: CI native-cad-gate (local env lacks planegcs)
full offline: see a5-full-regression.log/.xml
real model calls: 0
```

## Boundary

The suite uses scripted structured responses, not real model output. It does not
prove that a future model will extract all semantics or choose correct tools.
A4 keeps `semantic_completeness_proven=false`; A5 refuses full delivery when
coverage is not complete. `MODEL_FROZEN` and `DEPLOY_NO_GO` remain. The A5 work is
not self-merged; it waits for master review.
