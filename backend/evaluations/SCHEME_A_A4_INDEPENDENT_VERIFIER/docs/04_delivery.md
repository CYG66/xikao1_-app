# A4 delivery record

## Identity

| Item | Value |
| --- | --- |
| Task | `SCHEME-A / A4-INDEPENDENT-VERIFIER-01` + `A4-R01..R04` |
| Branch | `scheme-a/a4-independent-verifier-01` |
| Base | formal `main` `71b6effc3d454eaa4116c2ba4e9f143c237e94f3` |
| Base tree | `feacc14ad5695c710cba7f40301efd673166379d` |
| Base parents | `af5907edcbd970ba7aee6c5a2949512d55890673` + `c0d9a46f831db1144c5548ed8d91f8850ba5e3b8` |
| A4 initial head | `109f16502eb6775c53095e807844bd8614ff93f5` |
| A4 initial tree | `801abb1a335eb30a70534f5cc94130655a12fcaf` |

The initial A4 implementation added the independent verifier, tests, design
records, one CI step and one revision/version equality check in the A3 trusted
handoff. The R01–R04 closeout adds authoritative context binding, unit-scoped
tolerance, read-only queries/object diff, coverage grading and `accref:` trusted
handoff.

No production default entry imports or invokes A4. `MODEL_FROZEN` and
`DEPLOY_NO_GO` remain.

## Production diff

Initial A4:

```text
.github/workflows/release-test-01-regression.yml   |    7 +
backend/app/scheme_a/a3_handoff.py                 |    1 +
backend/app/scheme_a/a4_verifier.py                | 1000 ++++++++++++++++++++
backend/evaluations/.../README.md                  |   65 ++
backend/evaluations/.../docs/01_acceptance_protocol.md | 184 ++++
backend/evaluations/.../docs/02_offline_validation.md  |   60 ++
backend/evaluations/.../docs/03_boundaries_and_a5.md   |   82 ++
backend/tests/scheme_a/test_a4_verifier.py         |  594 ++++++++++++
8 files changed, 1993 insertions(+)
```

Closeout adds:

```text
backend/app/scheme_a/a4_verifier.py       coverage grading, queries, diff,
                                          authoritative context, tolerance scope
backend/app/scheme_a/a4_handoff.py        accref: trusted acceptance registry
backend/app/scheme_a/a3_handoff.py        commit_workspace()
backend/tests/scheme_a/test_a4_verifier.py  +12 R01–R04 cases
backend/evaluations/SCHEME_A_A4_INDEPENDENT_VERIFIER/
```

The A3 handoff change compares `scene_version` in addition to project, request,
candidate id, revision and geometry hash. It does not add a second geometry store
or persistence authority.

## Verification evidence

| Check | Result |
| --- | --- |
| A4 offline tests | `34 passed` |
| Full `tests/scheme_a` | `158 passed, 2 skipped` (A5 staged separately, not part of this branch) |
| Native PlaneGCS gate | local env lacks `planegcs`; delegated to CI `native-cad-gate` |
| Full offline regression | `2737 collected / 9 failed / 2690 passed / 38 skipped / 1182.53s`; frozen node ids unchanged |
| Failure node-id comparison | compared against the frozen A3 JUnit; no assertions/tolerances changed |
| Real model calls | 0; every provider is `scripted` |
| Production default entry | unchanged; A4 not wired |
| Device / OCP / SQLite Phase 5 | not started / not activated / not started |
| Reserved set / Oracle | not read |

The frozen failures are the nine A3 baseline node ids; no assertion, tolerance or
production behavior was changed to remove them. The two skips are the existing
native PlaneGCS tests that require the native wheel.

## Main recheck after A3 merge

| Check | Result |
| --- | --- |
| Independent main worktree | detached `71b6effc3d454eaa4116c2ba4e9f143c237e94f3` |
| main `tests/scheme_a` | `124 passed, 2 skipped in 24.16s` |
| main manual CI | run `46898060882` @ `71b6eff`; 9/9 jobs success |

## Reproduction

```text
python -m pytest tests/scheme_a/test_a4_verifier.py -q -p no:cacheprovider
python -m pytest tests/scheme_a -q -p no:cacheprovider
python -m pytest tests -q -p no:cacheprovider --junitxml=<file>
```

Environment: `PYTHONUTF8=0`, `XLINE_CONSTRAINT_GRAPH=''`,
`XLINE_TEST_ISOLATION_ROOT` under the worktree, `PYTHONPATH` = `backend`.

## Boundary

These results prove the independent verification architecture, read-only
authority, real CAD measurement and deterministic adjudication. They do not prove
a real model's natural-language obligation extraction, semantic completeness,
tool-selection quality or production readiness. `semantic_completeness_proven`
remains false in every A4 result. A4 is a Draft work item and is not merged by
this record.

| Remote CI on final A4 head | run `46927420271` @ `3addeb9`; 9/9 jobs success |

