# LIVE-PILOT preparation plan

Status: proposal only. Not authorized, not scheduled, no real provider call has
been made. `MODEL_FROZEN` and `DEPLOY_NO_GO` remain in force until the master
review explicitly changes them.

## 1. Question

Does the A5 closed loop still hold when a real model replaces the scripted
provider: can a generator propose usable CAD operations, can an independent
verifier measure them honestly, and can bounded repair reach a formally
committed variant without false acceptance, silent obligation loss or
uncontrolled cost?

The pilot is an engineering validation, not a production launch. Its output is a
decision package, not a default-route switch.

## 2. Scope

In scope:

- one fixed provider and one fixed model identifier, frozen before the first run;
- generator and verifier as separate requests with separate system prompts;
- A3 generation, A4 verification, A5 orchestration, trusted candidate/acceptance
  handoff, repair, transaction and read-back unchanged;
- a small, independently authored development and evaluation set;
- per-run request, token, cost and elapsed-time accounting;
- human review of geometry and semantic obligations after each run.

Out of scope:

- production default entry, legacy-route deletion, solver or graph-flag change;
- OCP activation, SQLite Phase 5, device authorization or physical execution;
- RAG, SFT, LoRA, training or a full front-end workbench;
- task-specific generators or relaxed acceptance;
- PR #13 and #24;
- hidden chain-of-thought collection.

## 3. Entry gate (G0)

All must be true before any request is sent:

1. formal `main` contains the reviewed A5 merge and its required checks are green;
2. the pilot branch is cut from that main and contains only the provider adapter,
   the send gate and test/evaluation assets;
3. the model identifier, endpoint class, temperature/top-p/max-token settings and
   tool schema version are written into a frozen manifest and hashed;
4. the send gate has an explicit environment flag, default `off`, and refuses to
   run when the manifest hash, model id or budget is absent;
5. a dry run proves that with the flag `off` no network call occurs;
6. the budget ledger and stop path are tested with a synthetic over-budget case;
7. the evaluation set and its oracle were authored and sealed before the first
   real response; authors do not tune prompts against the evaluation split;
8. rollback is a branch/flag disable, not a data migration.

Failure of any item keeps the pilot closed.

## 4. Provider and prompt freeze

- Start with the existing DeepSeek infrastructure. `deepseek-flash` is the
  initial candidate only; the exact model string must be confirmed against the
  deployed gateway and frozen in the manifest.
- Generator and verifier use separate calls and separate message histories. The
  verifier never receives the generator transcript, tool log or completion
  claim; it receives the task, authoritative context and read-only query surface.
- No request asks for or stores hidden reasoning. Only the structured action,
  tool calls, final candidate reference, acceptance plan, measurements and a
  short user-facing rationale are retained.
- Tool schemas and precision metadata come from the server, not from the prompt.
- A prompt or model change invalidates the run and requires a new manifest hash.

## 5. Data set

Two disjoint splits, each authored by someone who did not implement the loop and
did not see the oracle during development:

| Split | Size | Purpose | Oracle |
| --- | --- | --- | --- |
| DEV | 10 tasks | debug adapter, prompts and transport only | visible to implementers |
| EVAL | 20 tasks | final measurement; run once per frozen manifest | sealed until run end |

Coverage for EVAL:

- single primitive with one dimensional obligation (5);
- two or more objects with per-object obligations (4);
- composite relation or position obligation (3);
- history-dependent edit with a preserved prior requirement (3);
- ambiguous or unsupported request that must ask or refuse, not guess (3);
- protected non-target object during an edit (2).

Every task has: original Chinese user text, expected obligation graph, expected
geometry predicates with units and tolerances, allowed object mapping, and an
explicit expected terminal class. The oracle is machine-readable and stored with
a SHA-256 in the evidence package. A task whose oracle cannot be measured by the
existing server tools is removed before the run, not scored by human impression.

## 6. Budget and stop conditions

Per task, reuse the A5 global budget: at most 40 model requests, 600k combined
tokens, USD 3.00, 120 seconds, 80 tool calls, 80 candidate operations and two
repairs.

Pilot envelope: at most 30 tasks (10 DEV + 20 EVAL), 300 model requests, 4.5M
combined tokens, USD 18.00 and 4 hours wall time. The lower of task-level and
pilot-level limits always wins.

Immediate stop, mark the run invalid and do not retry silently when:

- provider usage is missing, malformed or inconsistent with the request count;
- the observed model id differs from the frozen manifest;
- a request would exceed any hard cap;
- a real transaction writes a variant whose read-back hash or parent differs;
- the verifier accepts an obligation that the oracle proves false;
- a protected object changes without an explicit obligation;
- a secret, credential or raw provider payload would enter the evidence package.

A transient transport error may be retried at most twice, with the retries counted
against the budget; a semantic failure is never retried as a transport error.

## 7. Execution sequence

1. Freeze manifest, prompt hashes, tool-schema hash, DEV/EVAL oracle hashes and
   budget ledger schema.
2. Run DEV serially. Adapter and transport fixes are allowed; prompt changes
   require a new manifest and a full DEV rerun.
3. Freeze the code and prompt revision. No change is allowed during EVAL.
4. Run EVAL serially, one task at a time, with a per-task ledger row and a run id.
5. After each task, store: request count, tokens, cost, elapsed, terminal class,
   repair rounds, verifier measurements, coverage units, failure categories and
   read-back result. Geometry is exported for human spot-check.
6. After the last task, unseal the oracle and score mechanically. Two reviewers
   independently adjudicate any mismatch; disagreement is reported, not averaged
   away.
7. Re-freeze evidence, compute the decision matrix and issue a new
   `DEPLOY_NO_GO` or a bounded go recommendation.

## 8. Metrics and pass line

Primary:

- false acceptance: 0. A committed variant that violates the oracle is a hard
  fail, regardless of other metrics.
- silent obligation loss: 0. Every committed task must cover all oracle
  obligations; a dropped obligation is a hard fail.
- formal delivery rate: committed tasks / eligible tasks, reported with the
  exact denominator.
- first-pass rate and repair success rate, by repair round.

Secondary:

- ask/refuse correctness on ambiguous and unsupported tasks;
- protected-object preservation;
- read-back integrity;
- p50/p95 model requests, tokens, cost and elapsed time per task;
- failure taxonomy: generation, measurement, coverage, transaction, budget,
  transport, provider-contract.

Suggested go line for a later bounded pilot (not a production decision): zero
false acceptance, zero silent loss, at least 16/20 EVAL tasks formally committed,
all refusals correct, p95 cost within USD 3.00 per task and no unresolved
transport-contract defect. Missing any hard-safety item is a no-go even if the
delivery rate is higher.

## 9. Evidence package

- frozen manifest and all hashes;
- DEV and EVAL task files and sealed oracle;
- per-task ledger (JSONL) with run id, model id, request/token/cost/elapsed;
- terminal result per task and full failure list;
- transaction/read-back receipts;
- geometry exports and measurement evidence;
- scoring script, raw score table and reviewer adjudication;
- a short report separating observed facts, limits and recommendation.

Secrets, authorization headers and raw provider payloads are excluded. Request
and response bodies are retained only as redacted structured fields needed to
reproduce a failure.

## 10. Exit and rollback

At the end of the pilot: disable the send flag, archive the evidence, restore the
frozen model manifest and issue a written decision. A failed pilot does not
change `main`, the default route, the solver, the graph flag or any user data.
Any production proposal is a separate change with its own review, canary and
rollback plan.
