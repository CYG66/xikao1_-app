# A3 loop protocol

## Preflight (deterministic only)

Before the model sees the request, the route checks exactly five things:

1. `project_id` is in the caller-supplied authorized set;
2. the project exists and its scene state is readable;
3. the request is non-empty text, within `max_user_text`, and contains no NUL;
4. an explicit `GenerationBudget` is present;
5. the model adapter's provider is exactly `scripted`.

It sets `intent_inferred=false`. It does not inspect CAD keywords, object names,
or create/modify verbs. A physical-device flag produces
`separate_authorization_required` or `separate_authorization_granted`; it never
grants device authority inside this loop.

## Response actions

| Action | Required fields | Effect |
| --- | --- | --- |
| `query_scene` | optional `selected_object_ids` | calls real `scene.get` and returns the actual scene |
| `query_tools` | optional `tool_ids` | returns catalog capability and full input schema; no execution |
| `tool_calls` | `calls[{tool_id, arguments}]` | validates and invokes tools sequentially |
| `execute_plan` | `tasks[{task_id, depends_on, calls}]` | topologically executes dependent call groups |
| `clarify` | `message` or `reason` | stops as `needs_clarification` |
| `unsupported` | `reason` | stops as `unsupported` |
| `failure` | `reason` | stops as `failed` |
| `output_candidate` | none | returns the current read-only candidate |

Unknown actions, non-object responses, missing arguments, more than 50 calls per
turn, code keys (`code`, `python`, `shell`, `sql`, `command`, `script`, `exec`,
`eval`), or non-scripted providers stop the loop. No Python/Shell/SQL is executed.

## Tool dispatch

`tool_calls` and `execute_plan` use the real `CadToolPlatform.registry.invoke`.
Each call gets a fresh `role="generator"` context bound to the same candidate
workspace and evidence ledger. The model-facing set is built from the live
registry: `status=available`, excluding all `transaction.*` ids. A call outside
that set returns `TOOL_NOT_EXPOSED` before context creation and is recorded in the
tool log. Schema validation is performed by the existing registry adapters; the
route does not reimplement geometry.

The model observes the actual `ToolResult` payload: geometry ids, scene version,
measurements, solve reports, errors and evidence ids. It never receives a
simulated success. Failed tool calls increment the repair counter and are
reported back for the next turn.

## Budget and termination

`GenerationBudget` requires all seven limits:

- model requests;
- tool calls (including scene/tool queries and plan calls);
- candidate operations (workspace-mutating calls);
- input tokens;
- output tokens;
- cost in USD;
- elapsed seconds.

`max_repairs` is fixed at 2. Termination statuses are:

| Status | Meaning |
| --- | --- |
| `completed` | a draft candidate and A4 handoff were produced |
| `needs_clarification` | the model asked for missing information |
| `unsupported` | the model named a capability the tool platform lacks |
| `failed` | invalid response or explicit model failure |
| `budget_exhausted` | a configured limit was reached |
| `repair_budget_exhausted` | more than two failed tool calls |
| `blocked_real_provider` | non-scripted provider attempted |
| `budget_missing` | no explicit budget |
| `permission_denied` | project not authorized |
| `project_state_invalid` | project/scene cannot be read |
| `invalid_request` | empty/oversized/illegal raw text |

Token accounting is a deterministic estimate (`characters/4`) and is stated as
such; it is not a provider tokenizer. Cost is the adapter-declared
`cost_per_request` (zero for the scripted double). Elapsed time is checked
between turns and calls; there is no pre-emptive thread or process hard
interrupt, so every result records `timeout_hard_interrupt=false`. A real
enforcement of wall-clock interruption remains future work.

## Candidate authority

A candidate is built only by `CandidateWorkspace` through real tool results. The
result is `draft`; the A4 handoff contains the original request, candidate id,
scene version, revision, geometry hash, completed/remaining tasks, diagnostics
and evidence ids. It has `read_only=true` and `acceptance_verdict=null`. The route
never calls `transaction.persist_candidate` and never reports formal delivery
acceptance.
