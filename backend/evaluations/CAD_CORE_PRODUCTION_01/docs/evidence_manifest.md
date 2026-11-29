# 证据清单

SHA-256 为工作区原始字节；Git blob SHA-1 为 Git 对象库中的原始字节哈希。
两者均未做 CRLF 规范化。

| 文件 | 字节 | SHA-256 | Git blob SHA-1 |
| --- | ---: | --- | --- |
| `docs/00_final_report.md` | 17644 | `52433cad902a684a07fd07277f393a1586ad0dc139719eac507a1168a9133a7b` | `4bdaf15a703a1363563398c93f9fb549989c74ed` |
| `README.md` | 2993 | `e86ead9d26948253cb412b3825357d87dd3ba3d0f6b06c070b8a9a2fe0d5817a` | `57fe53e0227093c4a83163a2501f5a3882d74469` |
| `results/cad_gate.txt` | 3686 | `87f6e0796db9b7cc540ee497322e21fc1fafbfc1dcbf19f29e7fbfcd14d6760d` | `7c6183fa5d98c6dc375b5b0b25b2d9520a7b9d25` |
| `results/cad_gate.xml` | 94620 | `2c6a5e84cac799671e1837e04eabcb46aa19e7c44d646512ff261df59d899b8f` | `0409ee685e9f2ec04ef8fbfe3c871651a39426a6` |
| `results/d1_commit_tests.txt` | 185 | `80be53ac2d5440acd7fc36d8ae7251aa708f43576cc84861793a8f452b924199` | `79fb2670203f1f2899e51b6de79406b37ece4505` |
| `results/evidence.json` | 6347 | `b5e0186a00f352ee50d18edf4252c1d7c986a02942c29a7155c69d421a8ca6d1` | `e68feee51a61b6d10b0c288b7c53fe5f05ed0a91` |
| `results/failure_diff.txt` | 1210 | `39bc9ec1d7cad5fff5075c0ca1b14bc1f4bb6bc1c7bbd5e2240f4f469c0785ae` | `e4062f4dc72db3a4e5963dce433ab158b79dc2b1` |
| `results/frozen_plan_base.json` | 3216 | `cb00b9a899040e1b0378cf7d2de3c6c4fd334a893df379a834441253280a3d01` | `bacf57327f591ad2be208b3ed15727b0b1ea6b99` |
| `results/frozen_plan_comparison.json` | 682 | `bcfc8061a8460e39d1dccb5a860bb7faeaf17cd10b1dc9599b31919be2f7768e` | `ac4ad18b226cfb1876cf14342b7e707db631cece` |
| `results/frozen_plan_head.json` | 3242 | `c73f564c1c506711d94d7dff2ddab5f2390c99ad695877fc5d67deb221cded6d` | `bd56d0507ccecbed817d16d94e7a91237c386650` |
| `results/git_metadata.txt` | 1572 | `d7e507aad8b31c5862f9924343bf1b16d0adc1d9a378d765b6395b2f43816c1e` | `351d16218b892b93853ae35c9a5484b9066b4c37` |
| `results/new_tests.txt` | 2946 | `5c4c0f5ff83c610c4ed42cdfe3b110ab9c037592ed8243803b88874a1ba6794d` | `72cdcc58d8d2b9aa8def63f37ba93bf85dc58d9b` |
| `results/regression_full.txt` | 35126 | `70a7c0b22e4baeb6ae081f9489fe7badf44cc36b98f2509e933f98b673c79bd7` | `0d381723ffc32fa46d2cc4405dc5e2dcdec0ec8b` |
| `src/build_evidence_manifest.py` | 2053 | `67fab3f9c283f500736115e924a3fd5f66394f885e799faaceb7930d25469e24` | `06be5289928ac2b4a8fd7bb8a0968d6b6c049f96` |
| `src/produce_evidence.py` | 4356 | `a5a74399e17d8873b2145c9713531f6cfa6dc93b1f6a4c257e9c2e28c3eeedc4` | `33e699de74f8c970d103ecdca3fd3c43c2e09835` |

文件数：15

## 说明

- `results/evidence.json` 由 `src/produce_evidence.py` 生成。
- `results/cad_gate.xml` 是 pytest JUnit 原始输出，可能包含绝对路径；不影响结论。
- `results/regression_full.txt` 为全量离线回归原始输出。
- 本清单不包含自身，避免自引用哈希。
