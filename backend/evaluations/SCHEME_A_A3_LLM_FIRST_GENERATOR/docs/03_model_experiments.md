# Unverified real-model capability and next controlled experiments

## What is not verified

- Whether a real provider can choose tools correctly from the raw request.
- Whether it can recover from a real tool error within two repairs.
- Whether it asks for clarification at the right ambiguity boundary.
- Whether it refuses unsupported capabilities instead of fabricating tool calls.
- Token and cost estimates from the deterministic `characters/4` accounting.
- Wall-clock hard interruption. Only between-turn and between-call checks exist;
  `timeout_hard_interrupt=false` is recorded truthfully.

No live, replay or worker process was run in A3. `MODEL_FROZEN` and
`DEPLOY_NO_GO` remain in force.

## Proposed controlled experiment (not executed)

Purpose: measure language understanding, tool-selection quality and repair
behaviour against the same 14-scenario matrix, without touching production.

- Isolation: a separate experiment worktree and a dedicated local credential;
  no production database, no real device, no default route.
- Sample: 30 held-out Chinese requests (10 create, 8 edit, 6 query, 4 ambiguous,
  2 unsupported), plus the same 14 offline scenarios.
- Budget per run: at most 240 model requests, 600 tool calls, 120 candidate
  operations, 300k input tokens, 120k output tokens, 600 seconds, USD 9.50.
  Repairs remain capped at 2. Abort on the first real-provider trigger outside
  the experiment harness.
- Measurements: task completion, correct target selection, tool-error recovery,
  false acceptance, unsupported-capability behaviour, candidate hash stability,
  request/token/cost usage, and the rate of unverified claims.
- Evidence: raw request, structured response, tool call, real tool result,
  candidate hash and termination reason for every turn; no hidden chain of
  thought is requested or stored.
- Promotion rule: no production wiring unless a separate master review accepts
  the measured language capability and a fail-closed budget/timeout design.

Estimated ceiling: USD 9.50 per run, 30 scenarios, at most 240 requests. This is
an estimate, not an approved spend. No experiment is authorized by this task.
