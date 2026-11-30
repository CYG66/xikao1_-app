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

## 证据文件

| 文件 | 说明 |
| --- | --- |
| `docs/00_final_report.md` | 完整交付报告：契约、调用链、根因、diff、能力、测试、风险 |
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
- 远端 CI 的默认 Python 3.13 未安装 `planegcs`，原生 B4 用例按设计 skip；本地 PlanGCS 3.12 环境已执行全部 16 项。
