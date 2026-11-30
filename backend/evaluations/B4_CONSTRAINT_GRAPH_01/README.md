# B4：统一约束图与 PlaneGCS 整草图求解

本目录是 `CAD-CORE-PRODUCTION-CLOSE-01` 后续阶段 B4 的离线证据包。B4 已按原定 Phase 2 契约实现，但没有合并、没有部署、没有调用真实模型。

## 结论

- 生产入口 `execute_construction_plan` 仍只调用 `solve_geometric_constraints` 这一个约束求解边界。
- 新增确定性约束图：节点是几何实体，边是二元约束，按连通分量生成独立整草图请求。
- 新增 `XLINE_CONSTRAINT_GRAPH` feature flag，默认 `off`；只有显式开启且后端为 PlaneGCS 才走整草图。
- 每个连通分量一次注册全部实体与全部约束，调用一次 `Sketch.solve()`；不是逐对新建草图。
- 求解后仍执行 `_verify_native_scope` 与独立残差；求解器 `Success` 不构成验收。
- 失败输出 `residual_failed_constraint_ids`，不把求解器内部 handle 冒充约束 ID。
- `equal_size` 继续显式走 builtin fallback，并如实报告。

## B4-R 复修

主控对 B4 的裁决为 `B4_IMPLEMENTATION_ACCEPTED / FINAL_REVIEW_OPEN / MERGE_HOLD / MODEL_FROZEN / DEPLOY_NO_GO`。B4-R01～R06 只处理终验收口项，仍保持 Draft PR 与生产默认关闭。

- `B4-R02`：`center_distance` 不再把初始方位注册为硬角度约束，只保留距离与确定性种子。
- `B4-R03`：方向终点改为相对中心的自由点，中心与方向自由度解耦。
- `B4-R04`：`equal_size` 改为闭包锚定缩放，无法保证正确性的混合显式拒绝。
- `B4-R05`：原生分量响应协议做结构、身份、归属、重复/缺失完整校验。
- `B4-R06`：新增 Python 3.12 原生 PlaneGCS CI job，实际安装并导入 `planegcs==0.9.6`。
- `B4-R01`：固定 `main` 与候选 HEAD 的 legacy PlaneGCS/SolveSpace 路径逐项对照。

B4-R 的完整说明见 `docs/01_b4r_final_report.md`，原始输出见 `results/b4r_*`。

## 证据文件

| 文件 | 说明 |
| --- | --- |
| `docs/00_final_report.md` | 完整交付报告：契约、调用链、根因、diff、能力、测试、风险 |
| `docs/01_b4r_final_report.md` | B4-R01～R06 复修报告：根因、修复、验证、限制 |
| `results/b4r_only_tests.txt` / `.xml` | B4-R 新增 33 项独立统计（PlanGCS 3.12） |
| `results/b4r_new_tests.txt` / `.xml` | B4 原 16 项 + B4-R 33 项（49 passed） |
| `results/b4r_legacy_history.txt` / `.xml` | 旧 PlaneGCS/SolveSpace 历史约束测试 35 passed / 1 skipped |
| `results/b4r_cad_gate.txt` / `.xml` | 本轮原 CAD 门禁 + B4 文件，679 passed / 8 skipped |
| `results/b4r_regression_full.txt` / `.xml` | 本轮全量离线回归 9 failed / 2472 passed / 36 skipped |
| `results/b4r_failure_diff.txt` / `.json` | 与冻结 9 项失败的逐项对照，`IDENTICAL_FAILURE_SET` |
| `results/b4r_native_env.txt` | 原生 Python 与 `planegcs 0.9.6` 导入记录 |
| `results/legacy_compare.md` / `.json` 等 | 固定 main 与候选 legacy 路径 17 用例对照 |
| `results/b4r_git_metadata.json` / `results/b4r_ci.txt` | 提交后的 HEAD/tree/PR/CI 记录 |
| `results/native-cad.xml` | 远端 `native-cad-gate` 的 B4 16 项 + B4-R 33 项 JUnit（49 tests / 0 failures） |
| `results/native-cad-legacy.xml` | 远端旧 PlaneGCS/SolveSpace、D1/B3 与生产入口集成 JUnit（72 tests / 1 skipped） |
| `results/b4_evidence.json` | 通过生产入口生成的机器可读证据 |
| `results/new_tests.txt` | B4 定向测试（PlanGCS 可用） |
| `results/new_tests_no_native.txt` | B4 定向测试（无 PlanGCS，验证诚实跳过） |
| `results/cad_gate.txt` / `results/cad_gate.xml` | 原 671 项 CAD 门禁原始输出 |
| `results/regression_full.txt` / `results/regression_full.xml` | 全量离线回归原始输出 |
| `results/failure_diff.txt` / `results/failure_diff.json` | 与冻结 9 项失败集合的逐项对照 |
| `results/frozen_baseline_failures.txt` | 冻结失败 node id 清单 |
| `src/produce_evidence.py` | 生产入口证据生成器 |
| `src/compare_failures.py` | JUnit 与冻结失败集合对照器 |

## 复现

```powershell
$py='C:\Users\29924\Softwares\miniconda\envs\xikao\python.exe'
$root='<backend>'
Set-Location $root
$env:PYTHONPATH=$root
$env:XLINE_PLANEGCS_PYTHON='<python-3.12-with-planegcs-0.9.6>'
$env:XLINE_CONSTRAINT_GRAPH='on'
& $py evaluations\B4_CONSTRAINT_GRAPH_01\src\produce_evidence.py
```

约束求解 worker 仍是独立子进程；主进程 Python 3.11 不导入 `planegcs`。

## 边界

- 未合并、未部署、未切换默认后端。
- 未调用真实大模型，费用为 0。
- 未修复 9 项冻结基线失败，未接触保留评测集。
- `equal_size` 仍为 builtin fallback；`equal_radius` 不支持精确复合路径。
- 远端 `native-cad-gate` 使用 Python 3.12、`planegcs 0.9.6` 与 `slvs 3.2`，实际执行 49 项 B4/B4-R 与 72 项 legacy/D1 集成测试；本轮最新 run 9/9 job 全绿。
