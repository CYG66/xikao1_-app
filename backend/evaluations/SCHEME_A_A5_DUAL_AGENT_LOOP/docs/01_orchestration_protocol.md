# A5 orchestration protocol

## 1. Task session

`DualAgentRequest` carries the project, original request, authorized projects,
optional base version, selection, protected object IDs, preview flag and an
explicit `DualAgentBudget`. `DualAgentOrchestrator` creates one generator and one
verifier with separate model instances and separate message contexts.

The coordinator holds:

- original request and project;
- generator/verifier attempt records;
- candidate references and acceptance references;
- failure history and repair count;
- prior verified obligations (for regression detection);
- global usage counters;
- terminal status.

## 2. Global budget

`DualAgentBudget` limits model requests, generator requests, verifier requests,
tool calls, candidate operations, input tokens, output tokens, their combined
total, cost, elapsed time and repair rounds. Repairs are fixed at two and cannot
be reset by recreating an agent, candidate or task session.

Each attempt receives the remaining budget. Usage is recorded after every
generation and verification. Exhaustion returns `budget_exhausted` and never
commits. Estimated and actual provider usage remain separate; scripted runs set
`usage_available=false`.

## 3. Generation

The generator is the accepted A3 `LLMFirstGenerator`. It returns:
`status=completed`, `candidate_ready=true` and a `candref:` only when a real
workspace mutation, candidate revision and geometry hash exist. Its own
completion claim is not acceptance authority.

On a repair round, the generator receives `repair_feedback`:

```text
requirement_id, original requirement, target objects, expected value, unit,
tolerance, actual measurement, error bound, failure category, candidate revision,
allowed modification scope, protected objects
```

The original user request remains authoritative. The generator may choose any
general CAD tool; it may not delete obligations, loosen tolerances, rewrite the
request or fake acceptance.

## 4. Independent verification

The A4 verifier reads the candidate through `candref:`. Its messages contain the
original request, authoritative history, selection, base version/hash, protected
objects, parent/candidate diff summary and read-only candidate metadata. They do
not contain generator artifacts, logs, plans or completion claims.

It may query `scene`, `parent`, `object`, `selection`, `history`, `tools` and
`diff`. Construct/edit/transaction/device calls are rejected. Every mathematical
measurement uses the real A2 registry.

The result distinguishes:

- text-range coverage;
- structured obligation completeness;
- extracted obligations all verified;
- `full_task_verified`;
- unsupported/unverified obligations;
- `semantic_completeness_proven=false`.

A verified subset is downgraded to `unverified` if full-task coverage is not
established.

## 5. Repair and regression control

After a failed or unverified round, the coordinator builds a structured repair
packet and calls the generator again. Every round is independently verified.

Before authorizing a commit, the coordinator compares the current verified
obligation set with all obligations verified in earlier rounds. If a previously
verified obligation is missing, the round is classified
`requirement_regression` and delivery is blocked. This catches "fix center,
break radius" and silent omission of a previously accepted requirement.

## 6. Trusted delivery

The coordinator obtains the live candidate workspace from
`TrustedCandidate.commit_workspace()` and the frozen plan/ledger from
`TrustedAcceptanceRegistry.require_complete()`. It rechecks:

- project, original request and effective history;
- candidate id/revision/scene version/geometry hash;
- base version and parent;
- acceptance plan identity;
- complete coverage and all obligation statuses;
- the candidate base version is still the live project head. A candidate whose
  parent has been superseded is rejected before the transaction; a stale
  candidate never overwrites a newer version.

It then calls the existing `transaction.persist_candidate` with
`candidate_id`, `acceptance_plan_id`, `expected_geometry_hash`,
`expected_scene_revision` and `expected_candidate_revision`. The tool revalidates
workspace, plan, scene version/revision, hash and candidate revision and writes a
real variant through `CreativeProjectStore`.

After the write, the coordinator re-reads the project and the persisted variant:

- geometry hash equals the accepted hash;
- parent equals the candidate base version;
- the variant is present in the store;
- logical objects and native geometry remain readable.

If the transaction raises or returns a non-ok/no-persist payload, the result is
`transaction_failed` and no success is claimed. `preview_only` returns
`preview_ready` and never writes.

## 7. Terminal states

`committed`, `preview_ready`, `repair_exhausted`, `transaction_failed`,
`budget_exhausted`, `preflight_rejected`, `generation_failed`, `failed`.

A committed version can be used as the base for the next request, which creates
a new candidate and repeats independent verification.
