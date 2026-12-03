# Scheme A5 — dual-agent CAD closed loop

Status: `A5_DUAL_AGENT_LOOP_READY / BOUNDED_REPAIR_VERIFIED / TRUSTED_DELIVERY_VERIFIED / MULTI_TURN_CAD_VERIFIED / FULL_REGRESSION_VERIFIED / REMOTE_CI_GREEN / LIVE_PILOT_PREPARATION_READY / MODEL_FROZEN / WAIT_MASTER_REVIEW / DEPLOY_NO_GO`

A5 adds a server-side coordinator over the accepted A1/A2/A3/A4 pieces:

```text
user request
  -> generator agent (LLMFirstGenerator)
  -> trusted isolated candidate (TrustedCandidateRegistry)
  -> independent verifier agent (IndependentAcceptanceVerifier)
  -> deterministic evidence adjudication
  -> bounded repair (max 2) or formal transaction
  -> CreativeProjectStore write
  -> read-back
  -> next natural-language edit
```

Only a scripted provider is used. No production default route, real model,
device, OCP or SQLite Phase 5 is activated.

## Key properties

- `DualAgentOrchestrator` owns the task session, candidate lifecycle, global
  budget, failure classification, repair count, commit authorization and
  terminal state.
- Neither agent can declare the task complete.
- The verifier gets an independent message context. It never sees the generator
  artifact, tool log or completion claim.
- The generator receives a structured repair packet, never the verifier's
  internal plan/evidence objects.
- Formal commit requires a trusted `accref:` with `full_task_verified`, complete
  coverage and every obligation verified. A JSON `status=verified` alone is not
  authority.
- Every new revision is independently re-verified. Old acceptance evidence
  cannot authorize a new candidate.
- The orchestrator detects a verifier that silently drops a previously verified
  obligation and blocks delivery, and rejects a candidate whose parent is no
  longer the project head.
- The transaction uses the existing `transaction.persist_candidate` and
  `CreativeProjectStore`; it is not mocked. Read-back compares the accepted and
  persisted geometry hash and parent.

See `docs/01_orchestration_protocol.md`, `docs/02_offline_validation.md`,
`docs/03_boundaries_and_live_pilot.md`, `docs/04_delivery.md` and
`docs/05_live_pilot_plan.md`.
