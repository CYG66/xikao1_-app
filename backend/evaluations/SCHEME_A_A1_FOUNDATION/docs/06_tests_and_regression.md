# A1 Tests and Legacy Regression

## A1 test suite

`backend/tests/scheme_a/` contains 61 tests:

| File | Tests | What is covered |
| --- | --- | --- |
| `test_contracts.py` | 7 | single create, single edit, mixed tasks, dependency order, cycle rejection, device authorization rejection, unsupported/clarify reasons, operation-kind matching, acceptance source/tolerance. |
| `test_scene.py` | 4 | all required scene fields, authority chain, object identity/type/selection queries, candidate isolation, real version diff. |
| `test_acceptance.py` | 9 | evidence required before verified, missing evidence, unknown requirement, stale plan, real scene change invalidates, unknown object, cross-version evidence, verified-without-evidence rejection, verifier role. |
| `test_tools_permissions.py` | 8 | only real tools available, role separation, unsupported trim, unverified transaction refusal, generator commit refusal, measurement evidence binding, real measured values, distance/length/constraints. |
| `test_minimal_loop.py` | 4 | real create → verify → commit → readback, edit of accepted version, mixed create+edit multi-subtask, query-only no candidate geometry. |
| `test_zero_model_guard.py` | 2 | model double is unusable; external network is blocked. |
| `test_a1_r_negatives.py` | 23 | trust-boundary and lifecycle counterexamples: forged candidate/summary, wrong candidate/hash/revision, substituted plan, post-verification mutation, duplicate commit, forged/tampered evidence, incomplete object sets, wrong capability/property, strict tolerance, uncertified curves, failed-parent propagation, independent continuation, clarify blocking, cross-project and cross-version queries, unissued contexts, nested-schema/bool/NaN rejection, multi-object edit isolation, timeout rollback, transaction failure status, and construction execution not impersonating measurement. |
| `test_a1_final_checks.py` | 4 | five native geometries and two logical objects with separate full-scene/selected count scopes; unknown selected object rejection; A→B→C dependency failure with independent D continuation; public catalog excludes evidence/role/context issuers and restricts the transaction tool to the trusted role. |

Execution:

```text
cd backend
set XLINE_TEST_ISOLATION_ROOT=<repo>/.pytest-isolation
set PYTHONPATH=.
python -m pytest tests/scheme_a -q
```

Result after the A1 final limited check: `61 passed in 5.86s`.

## A1-R01–R06 trust-boundary scope

- R01: `transaction.persist_candidate` accepts only server-side workspace geometry, a server-issued verified plan and a trusted evidence ledger; free candidate payloads and free summaries are rejected.
- R02: evidence binding checks type, tool/version, capability, property, unit, object set/roles, scene identity, tolerance and error bound; only ledger-attested records are usable.
- R03: candidate revision and geometry hash participate in every plan/evidence/commit identity check; post-verification mutation, replacement plans and duplicate commits are refused.
- R04: exact circle/line distance semantics are used for supported pairs; arcs and general/composite curves are `unsupported` unless an exact certification exists. `0.5 mm` is a default, not a floor.
- R05: failed, blocked, unsupported and clarify subtasks do not become `done`; dependent subtasks are blocked, independent continuation is recorded, and incomplete contracts cannot commit.
- R06: roles are bound by HMAC-issued platform contexts; unknown/nested/non-finite/bool parameters and output-schema violations fail closed; workspace mutations roll back on adapter failure, timeout and budget failure.


The `conftest.py` guard is autouse and does all of the following before any test:

- rejects `XLINE_ALLOW_EXTERNAL_TEST_NETWORK=1`;
- clears twelve model-related environment keys, covering every provider in `agent_service_config.PROVIDERS` plus the legacy Ark/Volcengine/Doubao/XLINE names;
- blocks non-loopback `socket.connect`, `connect_ex`, `create_connection` and `getaddrinfo`;
- makes `ModelDouble` raise if invoked.

## Zero-model precheck

`backend/scripts/scheme_a_zero_model_precheck.py` executes before tests and before the evidence script. Result:

```text
ZERO_MODEL_PRECHECK_OK
model_calls=0
network_calls=0
model_keys=[]
```

The precheck only proves the inspected process environment and guard state. It is not a substitute for network policy or a production sandbox.

## Full offline regression comparison

The full repository suite was executed in two independent but isomorphic worktrees with the same Python 3.11.18 environment, the same test files and separate isolation roots. The suite was sharded by test file only to shorten wall time; every `tests/test_*.py` file was executed in exactly one shard. JUnit XML was produced for every shard.

| Baseline | Tests | Failed | Skipped | Failing node-id set |
| --- | --- | --- | --- | --- |
| Formal `main` `2c4d3dc` | 2569 | 9 | 36 | baseline set |
| A1 candidate (with final limited-check fixes) | 2569 | 9 | 36 | identical |
| Difference | 0 | 0 new | 0 | symmetric difference `[]` |

The nine shared failures are the historical baseline failures, including `test_parametric_sampling_accounts_for_final_layout_amplification`. They were reproduced on both baselines in this round; none was accepted merely because an earlier report had listed it. No test assertion or tolerance was modified.

Machine-readable comparison: `evidence/full_regression_comparison.txt`.

The earlier selected CAD/creative/tooling regression was `1 failed, 291 passed, 14 subtests passed`; that focused run is superseded by the full comparison above but retained in `evidence/legacy_regression_r06.txt`.

## Not covered

- `agent_chat` and `agent_chat_stream` production routing are not exercised by A1.
- No real model, live evaluation, replay or worker run was performed.
- Remote CI results are recorded in `08_ci_and_pr.md`.
