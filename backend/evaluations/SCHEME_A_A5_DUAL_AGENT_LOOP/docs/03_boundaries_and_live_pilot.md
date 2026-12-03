# A5 boundaries and LIVE-PILOT preparation

## Not in A5

- no advanced CAD algorithm work;
- no RAG/SFT/LoRA/training/full front-end workbench;
- no OCP activation;
- no SQLite Phase 5;
- no change to the production default entry, default solver or graph flag;
- no deletion of the legacy deterministic route;
- no real model/provider live/replay/worker call;
- no device activation;
- no task-specific generator;
- no relaxation of acceptance;
- PR #13 and #24 stay frozen;
- `SYNC_LIST_PATH_CONFLICT` stays OPEN;
- A5 PR is not self-merged.

## LIVE-PILOT preparation (not authorized here)

The detailed proposal is `docs/05_live_pilot_plan.md`. It defines entry gates,
provider/prompt freeze, DEV/EVAL splits, per-task and pilot budgets, stop
conditions, metrics, evidence and rollback. It is a plan, not an authorization.

A later proposal should reuse the existing DeepSeek infrastructure and consider
`deepseek-flash` as the initial candidate. It must add:

1. a separate real-provider send gate, disabled by default;
2. a fixed model identifier and fixed generation/verification configuration;
3. hard request-count, token and cost caps;
4. an immediate stop if provider usage is missing or malformed;
5. no request for hidden chain-of-thought;
6. at most two repair rounds under the same global budget;
7. complete request/response/usage records with a run id;
8. a small independently authored development set, separate from any retained
   evaluation set or oracle;
9. real geometry and semantic evaluation, not only JSON status;
10. re-freeze after the experiment and a new `DEPLOY_NO_GO` decision.

A5 provides the budget/usage hooks and coordinator state needed for that gate,
but never sends a real request.
