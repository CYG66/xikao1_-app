# Scheme A / A4 Independent Acceptance Verifier

Status: `A4_INDEPENDENT_VERIFIER_READY / REQUIREMENT_OBLIGATION_LOOP_VERIFIED / READ_ONLY_AUTHORITY_VERIFIED / MATHEMATICAL_EVIDENCE_GATE_VERIFIED / A5_INTERFACE_READY / MODEL_FROZEN / WAIT_MASTER_REVIEW / DEPLOY_NO_GO`

Task: `SCHEME-A / A4-INDEPENDENT-VERIFIER-01`
Branch: `scheme-a/a4-independent-verifier-01`
Base: formal `main` merge commit `71b6effc3d454eaa4116c2ba4e9f143c237e94f3`
(tree `feacc14ad5695c710cba7f40301efd673166379d`, parents
`af5907edcbd970ba7aee6c5a2949512d55890673` and
`c0d9a46f831db1144c5548ed8d91f8850ba5e3b8`).

## What this is

`backend/app/scheme_a/a4_verifier.py` is a second, independent agent. It reads
the user's original request, explicit history requirements, the user's selected
objects, the original project/base version, and a server-owned trusted candidate
reference. It extracts acceptance obligations, calls read-only measurement
tools, and hands the resulting evidence to the deterministic A1/A2
`AcceptanceVerifier`.

The model proposes. The deterministic verifier decides. The model cannot write
`verified`, issue evidence, sign a role, construct geometry, edit geometry,
solve constraints, persist a candidate, or execute code.

## Authority and isolation

- The candidate is obtained through `TrustedCandidateRegistry.read(...)`.
  Forged, cross-project, cross-request, changed-revision and changed-hash
  references are rejected.
- The verifier gets a `ReadOnlyCandidateView`; `snapshot()` returns `None` and
  `restore()` raises `PermissionError`.
- The A4 message context contains only the raw request, effective history,
  selected object ids, project/base version and a read-only candidate envelope.
  It does not contain the generator's `candidate_artifact`, `tool_log`,
  `completion`, plan, diagnostics or acceptance claim.
- A4 uses a fresh `EvidenceLedger`. Generator evidence is not consumed.
- Measurement execution uses `platform.issue_context(project_id,
  role="verifier", workspace=view, ledger=ledger)`. Passing a different role in
  model arguments has no effect.

## Required deliverables

| # | Deliverable | Location |
| --- | --- | --- |
| 1 | Actual independent verification call chain | `backend/app/scheme_a/a4_verifier.py`; `docs/01_acceptance_protocol.md` |
| 2 | Context isolation from the generator | `_initial_messages`, `generator_context_used=false`; `test_a4_context_is_independent_from_generator` |
| 3 | Original-text obligation protocol | `AcceptancePlan` construction, `text_span`/`source_text` validation, `candidate_revision` check |
| 4 | Requirement coverage | `_coverage`, `unexplained_spans`, separate history coverage, aggregate downgrade |
| 5 | Read-only tool permission | explicit allowlist, forbidden prefixes, `role="verifier"`, read-only workspace |
| 6 | Authority/revision binding | trusted reference, revision/hash re-check before and after measurement |
| 7 | Real measurement and verdict | real `measure.*`/`constraint.verify` through the A2 registry; deterministic A1 verdict |
| 8 | Positive and negative tests | 22 offline tests; `docs/02_offline_validation.md` |
| 9 | Failure diagnostics | `failed_obligations`, `unverified_obligations`, `unsupported_obligations`, `tool_rejections`, `unresolved_failures` |
| 10 | A5 feedback interface | `cad.a4-a5-feedback.v1`; `docs/03_boundaries_and_a5.md` |
| 11 | Full regression and CI | evidence directory; final response records the exact run |
| 12 | HEAD, tree and production diff | final response and `docs/04_delivery.md` |
| 13 | Unverified real-model boundary | `docs/03_boundaries_and_a5.md` |
| 14 | Sync-list record | `后端最终同步清单.md` |

## Reading order

1. `docs/01_acceptance_protocol.md` — independent plan, measurement and verdict.
2. `docs/02_offline_validation.md` — the 22 test cases and result matrix.
3. `docs/03_boundaries_and_a5.md` — non-claims, A5 feedback and unsupported work.
4. `docs/04_delivery.md` — delivery record and exact verification evidence.
