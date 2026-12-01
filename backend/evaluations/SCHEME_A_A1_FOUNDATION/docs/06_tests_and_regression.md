# A1 Tests and Legacy Regression

## A1 test suite

`backend/tests/scheme_a/` contains 57 tests:

| File | Tests | What is covered |
| --- | --- | --- |
| `test_contracts.py` | 7 | single create, single edit, mixed tasks, dependency order, cycle rejection, device authorization rejection, unsupported/clarify reasons, operation-kind matching, acceptance source/tolerance. |
| `test_scene.py` | 4 | all required scene fields, authority chain, object identity/type/selection queries, candidate isolation, real version diff. |
| `test_acceptance.py` | 9 | evidence required before verified, missing evidence, unknown requirement, stale plan, real scene change invalidates, unknown object, cross-version evidence, verified-without-evidence rejection, verifier role. |
| `test_tools_permissions.py` | 8 | only real tools available, role separation, unsupported trim, unverified transaction refusal, generator commit refusal, measurement evidence binding, real measured values, distance/length/constraints. |
| `test_minimal_loop.py` | 4 | real create → verify → commit → readback, edit of accepted version, mixed create+edit multi-subtask, query-only no candidate geometry. |
| `test_zero_model_guard.py` | 2 | model double is unusable; external network is blocked. |
| `test_a1_r_negatives.py` | 23 | trust-boundary and lifecycle counterexamples: forged candidate/summary, wrong candidate/hash/revision, substituted plan, post-verification mutation, duplicate commit, forged/tampered evidence, incomplete object sets, wrong capability/property, strict tolerance, uncertified curves, failed-parent propagation, independent continuation, clarify blocking, cross-project and cross-version queries, unissued contexts, nested-schema/bool/NaN rejection, multi-object edit isolation, timeout rollback, transaction failure status, and construction execution not impersonating measurement. |

Execution:

```text
cd backend
set XLINE_TEST_ISOLATION_ROOT=<repo>/.pytest-isolation
set PYTHONPATH=.
python -m pytest tests/scheme_a -q
```

Result after A1-R06: `57 passed in 8.06s`.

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

## Selected legacy regression

Run against the A1 worktree with the same Python environment:

| Test file | Result |
| --- | --- |
| `tests/test_cad_construction.py` | 1 failed (frozen baseline, see `07_frozen_failures.md`), rest passed |
| `tests/test_cad_construction_commit.py` | passed |
| `tests/test_cad_construction_interpreter.py` | passed |
| `tests/test_construction_quality.py` | passed |
| `tests/test_creative_projects.py` | passed |
| `tests/test_creative_execution.py` | passed |
| `tests/test_incremental_cad.py` | passed |
| `tests/test_cad_candidate_orchestrator.py` | passed |
| `tests/test_tooling.py` | passed |

Aggregate after A1-R06: `1 failed, 291 passed, 14 subtests passed in 134.19s`.

The single failure is the known `test_parametric_sampling_accounts_for_final_layout_amplification` failure. It reproduces unchanged on the A0 worktree, whose production diff against main is zero. A1 did not modify that code, its assertions or its tolerance.

## Not covered

- `agent_chat` and `agent_chat_stream` production routing are not exercised by A1.
- No real model, live evaluation, replay or worker run was performed.
- No full repository test suite was run; the selected files are the CAD/creative/tooling regression surface relevant to A1.
- Remote CI results are recorded in `08_ci_and_pr.md`.
