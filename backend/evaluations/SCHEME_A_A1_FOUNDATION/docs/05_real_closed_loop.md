# A1 Real Minimal Closed Loop

This is not a schema round-trip. The following path was executed locally with a real `CreativeProjectStore`, the real construction engine, the real measurement engine and the real candidate commit boundary. No model was called and no production database was touched.

## Path

1. Create an empty project.
2. Read the empty scene (`workspace-draft`, zero geometry).
3. Execute `construct.circle` with radius 25 mm in an isolated candidate.
4. Execute `measure.radius` on object `1`.
5. Build an independent `AcceptanceRequirement` for `radius_mm = 25.0`, tolerance 0.5 mm.
6. Verify the plan with the verifier role.
7. Commit with the transaction role through `transaction.persist_candidate`.
8. Read the accepted scene back by the candidate id.
9. Start a second candidate from the accepted native variant.
10. Execute `edit.translate` by `dx=10 mm`.
11. Measure the radius again.
12. Verify and commit the second candidate.
13. Read both accepted scenes and confirm the second variant's parent is the first.

## Actual values from `evidence/a1_closed_loop.json`

| Item | Create run | Edit run |
| --- | --- | --- |
| Candidate id | `cand:aed6461d2c744754bd54ffd9` | `cand:fbece0a07ca3494a8c52c587` |
| Base version | none (empty project) | `ff99b2ba-cbf8-4ac8-b6ce-391bfc12f80e` |
| Base geometry hash | `4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945` | `ff249fd747a93a257184ca2311e3ac44ed2959b09439146fb1e0384e9305f586` |
| Result geometry hash | `ff249fd747a93a257184ca2311e3ac44ed2959b09439146fb1e0384e9305f586` | `5612ef30659e121afabb132d9c8e3a39ec7818dc90e2e92a0c0ff06ea2f8d606` |
| Native variant | `ff99b2ba-cbf8-4ac8-b6ce-391bfc12f80e` | `5c199316-52c0-478f-a029-67e1b5888db7` |
| Acceptance plan | `ap:293fa85221f64001adfe` | `ap:2380873bfddd42deae3f` |
| Acceptance status | `verified` | `verified` |
| Measured radius | `25.0` | `25.0` |
| Measurement evidence | `ev:58e181c64f81b361b1a01b89b208525c` | `ev:41162907ebb70a332bea4e1208036b4c` |
| Commit status | `ok` | `ok` |
| Commit evidence | `ev:bbfb913b9d7317d5613e1f94c0a92880` | `ev:8e9decd77bbaaf4dfffff4cbfce3f6d3` |
| Write receipt | created, 0 → 1 variant | created, 1 → 2 variants |

The second variant's `parent_version_id` is `ff99b2ba-cbf8-4ac8-b6ce-391bfc12f80e`, and the stored variant count after both commits is 2.

## What the evidence proves

- The create path produces a real native circle with id `1` and a logical object `obj_circle_1`.
- The edit path derives from the accepted native variant, not from the live working file.
- Both acceptance plans bind a measurement to the candidate scene version and the post-measurement geometry hash.
- The transaction path writes the actual `cad.construction-record.v1` schema and receives a real write receipt.
- The accepted scene can be read back by the A1 candidate id and reports `candidate_state="accepted"`.

## What it does not prove

- It does not prove natural-language completeness. The task and requirement were hand-authored structured contracts.
- It does not prove the complete dual-agent loop, model reasoning, router behavior or production HTTP behavior.
- It does not prove that the old `agent_chat_stream` path is covered.

Reproduce with:

```text
cd backend
python scripts/scheme_a_a1_evidence.py
```

The script writes only `backend/evaluations/SCHEME_A_A1_FOUNDATION/evidence/a1_closed_loop.json` and uses a temporary project store.
