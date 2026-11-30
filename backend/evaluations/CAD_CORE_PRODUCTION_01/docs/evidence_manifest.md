# 证据清单

记录的 Git HEAD：`e1ee4e42b8194921788d72df4b88eb5ff50cb909`。

`工作区 SHA-256` 是当前磁盘字节（未做 Git 规范化）；`Git blob` 通过 `git ls-tree` 从该 HEAD 的 Git 对象库读取，未跟踪文件记为 `uncommitted`。两者不是同一种哈希。

| 文件 | 字节 | 工作区 SHA-256 | Git blob (HEAD) |
| --- | ---: | --- | --- |
| `docs/00_final_report.md` | 23020 | `7f5bbef70c153b748ba421a4aeca60188be45029f64a802b2f554feab22e3822` | `edaccfc3f8f188321f60f106aae06f4a7bf7ca62` |
| `README.md` | 3331 | `8106998e1a948a4a435f0c662b675a66e44f57c7ba0dd65580801724ca56db7c` | `03bbeb10ab36ab188c1c3ff8dd69d179b7cb363e` |
| `results/cad_gate.txt` | 3767 | `22eadcb254aeb48e3f255b5f8ac5b69cbcb2cbffaec6efa2b48ced118c66595f` | `92352a14b42e7738ede3afa511c87922b834c249` |
| `results/cad_gate.xml` | 98481 | `4197fddbb1b3292468d9db0d48b386f61c56967e59c79942023e330602382a91` | `9260dc5b3ae534b97da2015f91664b062c73a0b3` |
| `results/d1_commit_tests.txt` | 185 | `80be53ac2d5440acd7fc36d8ae7251aa708f43576cc84861793a8f452b924199` | `993a31409bf797ee49b8ffb36eb772a2634abd91` |
| `results/evidence.json` | 6514 | `a9bbcefbc01751f2a9a032222769b07658825bd311eab2b84f09c701db948541` | `86e33487780174272d2fa8b16490053a573f401c` |
| `results/failure_diff.txt` | 1623 | `b69202fde2daea8cca443bff173d103fc606878d2e09933db0c59c3200186cbb` | `064456bc922e8246c8d638a1816e816894a99eab` |
| `results/frozen_plan_base.json` | 3216 | `cb00b9a899040e1b0378cf7d2de3c6c4fd334a893df379a834441253280a3d01` | `73ca4c9b62251c1e625bb65b1b92b8714cc0c717` |
| `results/frozen_plan_comparison.json` | 682 | `bcfc8061a8460e39d1dccb5a860bb7faeaf17cd10b1dc9599b31919be2f7768e` | `b034e0dc1f796254d81d8c0b0245850250eaefba` |
| `results/frozen_plan_head.json` | 3242 | `c73f564c1c506711d94d7dff2ddab5f2390c99ad695877fc5d67deb221cded6d` | `c14bccd574871509575fc893de4fe1a97decd760` |
| `results/git_metadata.txt` | 2145 | `6791a2d91bee69704adbe4007e47912d9e01a4e1749a657709ab76ac0bf829bf` | `a613f4c5198c0682de170553d2bcc891c25a6a9c` |
| `results/new_tests.txt` | 2957 | `38b01615fdd60fa8d526c865fe82b4545e20a767759053389866513b0186b8bd` | `a66d0c65a484104436f08f050e36d4147c3614bb` |
| `results/regression_full.txt` | 13786 | `a69351f014cb5db6bdb4a9c13e651d2a08e239e96056552a9505bd64f418b8a1` | `b444c7a251862685c403bb8493e737c0fb1a597d` |
| `src/build_evidence_manifest.py` | 3289 | `7ca03d83937fcd103c404ccbad2097945296c7225a9d906ed2bcb04a192b1e9b` | `386eae1778ada60009df766846c22fbd424ad327` |
| `src/produce_evidence.py` | 4356 | `a5a74399e17d8873b2145c9713531f6cfa6dc93b1f6a4c257e9c2e28c3eeedc4` | `33e699de74f8c970d103ecdca3fd3c43c2e09835` |

文件数：15

## 说明

- `results/evidence.json` 由 `src/produce_evidence.py` 生成。
- `results/cad_gate.xml` 是 pytest JUnit 原始输出，可能包含绝对路径；不影响结论。
- `results/regression_full.txt` 为全量离线回归原始输出。
- 本清单不包含自身，避免自引用哈希。
- 证据包提交后重新运行本脚本，即可把证据文件自身的已提交 blob 记录到下一版清单。
