# A1 Tests and Legacy Regression

## A1 test suite

`backend/tests/scheme_a/` contains 34 tests:

| File | Tests | What is covered |
| --- | --- | --- |
| `test_contracts.py` | 7 | single create, single edit, mixed tasks, dependency order, cycle rejection, device authorization rejection, unsupported/clarify reasons, operation-kind matching, acceptance source/tolerance. |
| `test_scene.py` | 4 | all required scene fields, authority chain, object identity/type/selection queries, candidate isolation, real version diff. |
| `test_acceptance.py` | 9 | evidence required before verified, missing evidence, unknown requirement, stale plan, real scene change invalidates, unknown object, cross-version evidence, verified-without-evidence rejection, verifier role. |
| `test_tools_permissions.py` | 8 | only real tools available, role separation, unsupported trim, unverified transaction refusal, generator commit refusal, measurement evidence binding, real measured values, distance/length/constraints. |
| `test_minimal_loop.py` | 4 | real create → verify → commit → readback, edit of accepted version, mixed create+edit multi-subtask, query-only no candidate geometry. |
| `test_zero_model_guard.py` | 2 | model double is unusable; external network is blocked. |

Execution:

```text
cd backend
set XLINE_TEST_ISOLATION_ROOT=<repo>/.pytest-isolation
set PYTHONPATH=.
python -m pytest tests/scheme_a -q
```

Result: `34 passed in 3.22s`.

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

Aggregate: `1 failed, 291 passed, 14 subtests passed in 150.82s`.

The single failure is the known `test_parametric_sampling_accounts_for_final_layout_amplification` failure. It reproduces unchanged on the A0 worktree, whose production diff against main is zero. A1 did not modify that code, its assertions or its tolerance.

## Not covered

- `agent_chat` and `agent_chat_stream` production routing are not exercised by A1.
- No real model, live evaluation, replay or worker run was performed.
- No full repository test suite was run; the selected files are the CAD/creative/tooling regression surface relevant to A1.
- Remote CI results are recorded in `08_ci_and_pr.md`.
