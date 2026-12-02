# A4 delivery record

## Identity

| Item | Value |
| --- | --- |
| Task | `SCHEME-A / A4-INDEPENDENT-VERIFIER-01` |
| Branch | `scheme-a/a4-independent-verifier-01` |
| Base | formal `main` `71b6effc3d454eaa4116c2ba4e9f143c237e94f3` |
| Base tree | `feacc14ad5695c710cba7f40301efd673166379d` |
| Base parents | `af5907edcbd970ba7aee6c5a2949512d55890673` + `c0d9a46f831db1144c5548ed8d91f8850ba5e3b8` |
| Implementation head | `58d75b23bf78d97b9ab68e57ecda0da1a1c64e93` |
| Implementation tree | `f09a382e4e82aef1e8bc696ac5d8eb48a854f1fe` |
| Implementation parent | `71b6effc3d454eaa4116c2ba4e9f143c237e94f3` |

The implementation commit adds A4 code, tests, design records, one CI step and
one revision/version equality check in the A3 trusted handoff. No production
default entry imports or invokes A4.

## Production diff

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

The A3 handoff change compares `scene_version` in addition to project, request,
candidate id, revision and geometry hash. It does not add a second geometry store
or persistence authority.

## Verification evidence

| Check | Result |
| --- | --- |
| A4 offline tests | `22 passed in 6.40s` |
| Full `tests/scheme_a` | `146 passed, 2 skipped in 21.49s` |
| Full offline regression | `2725 collected / 9 failed / 2678 passed / 38 skipped / 1268.94s` |
| A3 baseline JUnit | `2703 collected / 9 failed / 2656 passed / 38 skipped` |
| Failure node-id comparison | new `[]`, fixed `[]`, symmetric difference `[]` |
| Real model calls | 0; every provider is `scripted` |
| Production default entry | unchanged; A4 not wired |
| Device / OCP / SQLite Phase 5 | not started / not activated / not started |
| Reserved set / Oracle | not read |
| A4 weighted score | not computed or changed |

The 9 failures are the frozen baseline node ids; no assertion, tolerance or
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
tool-selection quality or production readiness. `MODEL_FROZEN` and
`DEPLOY_NO_GO` remain. A4 is a Draft PR and is not merged by this task.
