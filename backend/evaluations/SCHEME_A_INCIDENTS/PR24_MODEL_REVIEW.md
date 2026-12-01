# PR #24 Model Review Incident Record

Status: `INCIDENT_RECORDED / EVIDENCE_INSUFFICIENT / NO_USAGE_OR_BILLING_PROOF / MODEL_FROZEN / DEPLOY_NO_GO`

## Source

PR #24 body, section “Audit deviation”:

> One standalone routing probe ran with the configured `deepseek` mode and triggered one `model_review`. It produced no geometry, candidate, acceptance or delivery result, is not used as evidence, and its output was deleted. Reported E2E results all ran with `mode=local` and empty API keys.

Source: `https://github.com/CYG66/xikao1_-app/pull/24` (Draft, open, not merged).

This record uses only that statement plus repository inspection. It does not reconstruct a request that is no longer available.

## Incident fields

| Field | Recorded value | Certainty |
| --- | --- | --- |
| Event type | One `model_review` during a standalone routing probe | Declared in PR #24 body |
| Declared request count | 1 | Declared; not independently measured |
| Measured request count | `unknown` | No request log or counter was preserved |
| Provider | `deepseek` | Declared |
| Exact model id | `unknown` | PR #24 does not state `deepseek-chat`, `deepseek-reasoner` or another version |
| Trigger | Standalone routing probe running with the configured `deepseek` mode instead of `mode=local` with empty keys | Declared cause; exact message and code path `unknown` |
| Input message | `unknown` | Not retained |
| Output | `unknown` | PR #24 says the output was deleted |
| Usage tokens | `unknown` | No usage payload retained |
| Cost | `unknown` | No billing record retained |
| Timestamp | `unknown` | Not recorded in the PR |
| Geometry / candidate / acceptance / delivery | None | Declared; consistent with the probe being routing-only |
| Evidence status | PR body self-report only | No raw request, response, usage, bill or log |

`unknown` means **not measured or not preserved**. It is not converted to `0`. The declared count of 1 is not upgraded to a measured count.

## Why this is a control failure

The probe was intended to be offline, but the environment was not fail-closed:

- the configured provider mode was `deepseek`, not `local`;
- the probe did not force empty API keys;
- no evidence shows that `XLINE_INTEGRATION_PROFILE` was enabled;
- the model path was allowed to perform `model_review`;
- no pre-request zero-model precheck output was retained.

The failure is therefore an admission/guard failure, not a CAD geometry failure. It also shows that “offline” must be an enforced runtime property, not a label in a document.

## Existing hard-block capability

Repository inspection on `main` at `8ab7bae` found a runtime-level block that existed before this incident record:

- `backend/app/integration_profile.py` exposes `integration_profile_enabled()` and `require_external_model_calls_permitted()`.
- When `XLINE_INTEGRATION_PROFILE` is truthy and the required isolation paths pass validation, the profile forces `XLINE_AGENT_PROVIDER=local`, `XLINE_INTEGRATION_MODEL_CALLS=disabled`, `XLINE_INTEGRATION_ROBOT_EXECUTION=disabled` and the virtual runtime profile.
- `backend/app/model_request_gateway.py`, `backend/app/deepseek_transport.py` and `backend/app/model_providers.py` call `require_external_model_calls_permitted()` before sending a request.
- A function-level check with the profile enabled returned `MODEL_CALL_BLOCKED: 集成验证 profile 禁止外部模型请求`.

This is a real fail-closed gate, but it is **opt-in**. It does not protect a process that starts without `XLINE_INTEGRATION_PROFILE` and with provider credentials. The PR #24 incident does not show that the profile was enabled.

## A1 test-level guard

A1 adds a separate, pytest-scoped guard in `backend/tests/scheme_a/conftest.py`:

- rejects `XLINE_ALLOW_EXTERNAL_TEST_NETWORK=1`;
- clears twelve provider/legacy model key variables;
- blocks non-loopback `connect`, `connect_ex`, `create_connection` and `getaddrinfo`;
- makes `ModelDouble` raise if invoked.

This is stricter than the runtime profile for tests, but it does not replace the runtime profile and does not apply outside pytest.

## Required protocol for future offline runs

Every offline test or probe must satisfy all of the following before it starts:

1. `XLINE_INTEGRATION_PROFILE=1` with valid isolation paths, or an equivalent process-level egress block that is proven in the same run.
2. Empty provider credentials for all supported providers.
3. A controlled model double that raises on invocation.
4. Non-loopback network blocked at the process or test boundary.
5. A pre-run zero-model precheck whose output is retained.
6. A post-run assertion that model-call and network counters are zero.

A test that satisfies only “empty API keys” is not sufficient.

## Open actions

- Preserve the PR #24 self-report as the only incident evidence; do not invent usage or cost.
- Require `XLINE_INTEGRATION_PROFILE` evidence in every future offline run record.
- Keep `MODEL_FROZEN` and `DEPLOY_NO_GO` in force.
- Do not use this incident as a CAD result or as a reason to relax a test.
