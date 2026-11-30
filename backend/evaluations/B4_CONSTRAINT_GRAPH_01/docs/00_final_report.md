# B4 最终交付报告：统一约束图与 PlaneGCS 整草图求解

- 阶段：`CAD-CORE-PRODUCTION-CLOSE-01 / B4`
- 固定基线：`main a48b39a60e61829fae6dc785e21ce686b17acfd8` / tree `22744e86864d6c6d78fc1a15810ff8e7bfac5ab0`
- 研发分支：`core/cad-b4-constraint-graph`
- 状态：`B4_CODE_READY / OFFLINE_VERIFIED / MODEL_FROZEN / WAIT_MASTER_REVIEW / DEPLOY_NO_GO`

## 1. 结论

B4 的原定契约是“PlaneGCS 整草图求解”，不是新约束语言、不是 OCP、不是保留集调参。本轮完成了生产侧最小闭环：

1. 新增与求解器无关的统一约束图，按连通分量拆分。
2. 每个分量在 PlaneGCS 中一次注册全部实体和约束，只调用一次 `solve()`。
3. 保留既有子进程 JSON、超时、ABI 隔离和 `_verify_native_scope`。
4. 求解结果继续接受独立残差验收；求解器 `Success` 不作为交付依据。
5. 新增默认关闭的 `XLINE_CONSTRAINT_GRAPH` feature flag，保留逐对旧路径。
6. 新增 `residual_failed_constraint_ids`，不把 solver handle 冒充冲突约束 ID。
7. `equal_size` 明确保留 builtin fallback，不冒充原生能力。

本轮未合并、未部署、未切换默认后端、未调用真实模型。

## 2. 原定契约及来源

仓库没有独立的“B4 任务书”文件。B4 契约来自以下已归档文档和主控指令：

| 来源 | 契约内容 |
| --- | --- |
| `backend/evaluations/OPEN_SOURCE_FOUNDATION_01/docs/production_migration_roadmap.md` 第 31–49 行 | **Phase 2：PlaneGCS 整草图求解**。范围为 `native_constraint_worker._planegcs_pair` → `solve_sketch`；前置为 Python 3.12 或仅 3.12 worker、`planegcs 0.9.6` 可选 extra、保留 builtin 回退。做法：按连通分量注册整草图；保留子进程 JSON、超时、ABI 隔离；回读后继续 `_verify_native_scope` / 独立残差；输出 `residual_failed_constraint_ids`，不冒充 `conflicting_constraint_ids`；feature flag 默认关闭、灰度开启。 |
| 同上 Gate 2 | 可满足案例 100% 独立残差通过；冲突/退化案例 0 错误接受；固定实体位移为 0；旧 builtin 结果不回退。 |
| `backend/evaluations/OPEN_SOURCE_FOUNDATION_01/docs/H_unified_architecture.md` 第 68–91、121–132 行 | 约束图节点=实体+约束，边=`constraint -> entity`；按连通分量联立；环不等于冲突；非目标对象保护；失败以独立残差为准；PlaneGCS 独立子进程、超时、导入失败降级、Python 3.11/3.12 ABI 不混用；不得把 `SolveStatus.Success` 当验收；固定实体位移超容差即失败。 |
| `backend/evaluations/OPEN_SOURCE_FOUNDATION_01/docs/B_planegcs_whole_sketch_report.md` | B 线结论 `PARTIAL`：整草图在可满足案例通过独立残差，但 PlaneGCS 在冲突/退化案例可能返回 `success`；独立残差可拒绝，但冲突诊断不稳定，只能输出 `residual_failed_constraint_ids`。建议保留 `cad_constraint_solver` 为唯一适配边界，替换 `_planegcs_pair` 但保留子进程/超时/JSON/`_verify_native_scope`。 |
| 主控本轮指令 | `D1_B3_CLOSED / B4_AUTHORIZED / OFFLINE_ONLY / MODEL_FROZEN / DEPLOY_NO_GO`；恢复 B4 原定定义；从固定 main 建独立分支；只建 Draft PR，不合并。 |

### 2.1 契约与当前库 API 的差异

路线图写作 `_planegcs_pair` → `solve_sketch`。`planegcs 0.9.6` 的 `Sketch` 没有名为 `solve_sketch` 的方法；`solve_sketch` 是 SolveSpace 绑定的 API。本轮按契约语义实现为：

> 每个连通分量创建一个 `Sketch()`，一次注册该分量全部实体与全部约束，再调用一次 `Sketch.solve()`。

这不是按方法名猜测，而是用 Python 3.12 / `planegcs 0.9.6` 实际 introspection 和运行验证的结果。

### 2.2 不属于 B4 的内容

- 不新增水平、垂直、长度、相切等生产约束类型；当前生产 schema 仍只有六类二元约束。
- 不接入 OCP，不改变精确曲线表示，不重做 D1/B3。
- 不实现 NetworkX 依赖；连通分量用确定性 union-find 完成。
- 不修复 9 项冻结基线失败。
- 不处理 Phase 4/5/6 的 Shapely、SQLite、许可证清理。
- 不接触正式保留评测集及其 Oracle。

## 3. 研发前后的生产调用链

### 3.1 研发前

```text
execute_construction_plan
  -> solve_geometric_constraints
     -> backend=planegcs: _run_native_solver
        -> _invoke_native_worker（一次子进程，payload 含全部 constraints）
           -> native_constraint_worker.run()
              -> 逐 constraint 循环
                 -> _planegcs_pair
                    -> 每个约束新建 Sketch()
                    -> 只注册当前 target/reference
                    -> solve()
     -> _verify_native_scope
     -> 逐约束独立残差
```

关键缺口：一个 payload 里虽然有全部约束，worker 仍逐条新建草图；没有连通分量，没有整草图联立；前一约束的结果作为后一约束的初始值，顺序敏感。

### 3.2 研发后（`XLINE_CONSTRAINT_GRAPH=on` 且 `constraint_backend=planegcs`）

```text
execute_construction_plan
  -> solve_geometric_constraints
     -> _build_constraint_graph
        -> 严格解析 target/reference 为单一 geometry
        -> 确定性 union-find
        -> 每个连通分量：geometry_ids / target ids / constraint ids
     -> _run_native_graph_solver
        -> _invoke_native_worker（一次子进程，payload.mode=constraint_graph）
           -> native_constraint_worker._run_constraint_graph
              -> 每个 component 调 _planegcs_whole_component
                 -> 一个 Sketch()
                 -> 一次注册全部实体
                 -> 一次注册全部约束
                 -> solve()
                 -> 回读 target 中心/方向/半径
                 -> 通过权威 _translate/_rotate/_scale 写回 exact + preview
     -> _verify_native_scope
     -> 逐约束独立残差
     -> 成功报告 residual_failed_constraint_ids=[]
```

### 3.3 研发后（flag 关闭）

完全保留研发前的逐对路径，`native_result.mode="pairwise"`，`constraint_graph={"enabled": false}`。默认不改变生产行为。

### 3.4 唯一生产入口审计

- `backend/app/cad_construction.py` 中只有一处调用 `solve_geometric_constraints`；`ConstraintSolveError` 统一转为 `ConstructionPlanError`。
- `backend/app/cad_candidate_state.py` 要求 `construction_record.constraint_solve.verified is True`，未发现“验证失败仍正式交付”的第二路径。
- `backend/app/cad_sketch_graph.py` 是候选/对象/段拓扑图，不是约束求解图；本轮未修改，也未复用为 B4 图。
- worker 仍是唯一导入 `planegcs` 的进程。

## 4. 前置审计发现与根因

| 发现 | 根因 | 本轮处理 |
| --- | --- | --- |
| `_planegcs_pair` 每个约束新建 `Sketch()` | 逐对适配器只处理 target/reference 两点/两线/两圆 | 新增按分量整草图；flag 开启才启用 |
| 外层一次发送全部 constraints，但 worker 逐条求解 | 传输层批量、求解层串行，二者语义不一致 | worker 新增 `mode=constraint_graph` 分量循环 |
| worker 不读取 `exact_composite` | worker 曾维护自己的 `_center/_size/_direction` 语义，与 D1/B3 权威层可能分叉 | worker 改为复用 `cad_constraint_solver` 的 `_center/_size/_translate/_rotate/_scale`；`_direction` 对精确复合取成员方向 |
| 显示几何、逻辑几何、持久化几何不一致风险 | 精确成员与 `vertices` 预览可能只改一边 | 所有写回走 D1/B3 已有操作层，成员与预览同步刷新；新增精确复合生产测试 |
| 无 `residual_failed_constraint_ids` | 旧异常只给 `failed_constraints` | 失败异常新增 `residual_failed_constraint_ids`；成功报告为空列表 |
| SolveSpace 可能被误当整草图后端 | 没有 graph 能力声明 | `solvespace + flag` 明确抛 `constraint_graph_backend_unsupported`，不静默降级 |
| 测试只覆盖求解器辅助函数 | 缺少真实 `execute_construction_plan` 图路径 | 新增生产入口集成、精确复合、异常拒绝、分量隔离、方向/半径用例 |

### 4.1 实现中实际遇到的问题

1. `planegcs.Sketch.get_point()` 返回 `(x, y)` tuple，不是带 `.x/.y` 的对象。首版按对象访问报 `'tuple' object has no attribute 'x'`，已改为解包。
2. `planegcs` 同时提供 `set_p2p_distance(pt1, pt2, float)` 与 `p2p_distance(pt1, pt2, ParamId)`。首版把 fixed param 传给 `set_p2p_distance` 导致距离错误，已改为 `p2p_distance(... fixed_param)` 与 `set_p2p_angle(... angle)`。
3. `parallel/perpendicular` 首版在 `_add_entity` 创建 line 后又 `add_line` 一次，重复注册；已改为复用实体上的 `line_id`。
4. `center_distance` 如果只固定距离，PlaneGCS 可让目标绕参考旋转，导致链式残差失败；已用 `set_p2p_angle` 固定当前中心连线方位。
5. 三圆全部 `concentric` 的生产 smoke test 被 `check_drawing_feasibility` 以“重复几何”拒绝。这不是 B4 求解失败，而是产品层禁止完全重合实体；证据改用 `center_distance` 链，并把这个边界写入限制。
6. `planegcs 0.9.6` 没有 `Sketch.solve_sketch`；按“一个分量一个 Sketch、一次 solve”实现。

## 5. 修改文件与生产 diff

| 文件 | 类型 | 说明 |
| --- | --- | --- |
| `backend/app/cad_constraint_graph.py` | 新增 | 确定性约束图、连通分量、summary；不依赖 NetworkX/PlanGCS |
| `backend/app/cad_constraint_solver.py` | 修改 | feature flag、图构建、整草图请求、worker 调用抽取、报告字段 |
| `backend/app/native_constraint_worker.py` | 修改 | 复用权威几何操作层、整分量注册、一次 solve、回读写回、拒绝部分交付 |
| `backend/tests/test_cad_b4_constraint_graph.py` | 新增 | 16 项 B4 定向/集成/异常测试 |
| `.github/workflows/release-test-01-regression.yml` | 修改 | 把 B4 测试加入 `cad-acceptance-gate` 显式文件列表 |
| `backend/evaluations/B4_CONSTRAINT_GRAPH_01/**` | 新增 | 本证据包 |

生产 diff 统计见 `results/git_metadata.txt`。没有修改 main，没有 force push。

### 5.1 关键实现点

- `ConstraintGraphEdge` 保存 `constraint_id/kind/target_ref/reference_ref/target_geometry_id/reference_geometry_id/constraint`。
- 组件 id 为 `component:<排序后的 geometry id>`；组件内约束顺序保持输入顺序。
- 仅被约束涉及的 geometry 进入组件；未涉及 geometry 列入 `uninvolved_geometry_ids`。
- 非 target geometry 在整草图里以 fixed point/fixed direction/fixed radius 注册；最终仍由 `_verify_native_scope` 逐字典比较。
- 只有被 `parallel/perpendicular` 约束的实体注册方向线；只有被 `equal_radius` 约束的实体注册圆。
- target 的相关自由度才自由：`concentric/center_distance` 放开中心，`parallel/perpendicular` 放开方向，`equal_radius` 放开半径。
- `equal_size` 在 native 求解前按组件边顺序用 `_scale` 预处理，worker 报告 `builtin_fallback`；outer 报告 `builtin_fallback_constraint_ids`。
- worker 只接受 `SolveStatus.Success` / `Converged`；失败带 `dof`、solver handles 抛错，不返回部分几何。

## 6. 新增能力与未实现能力

### 6.1 新增能力

- 约束图构建与确定性连通分量。
- 每个分量一次注册、一次 `solve()` 的 PlaneGCS 整草图路径。
- 图模式下 `concentric`、`center_distance`、`parallel`、`perpendicular`、`equal_radius` 的联立求解。
- 精确复合曲线 target 的整草图平移（成员 + 预览 + `source_step_id` 保留）。
- 失败报告 `residual_failed_constraint_ids`。
- 报告 `constraint_graph` summary、`native_result.mode`、`components`。
- flag 关闭时零行为变化；SolveSpace + graph 明确拒绝。

### 6.2 未实现 / 保留限制

- 生产约束模型仍只有六类二元约束；没有一元水平/垂直/长度/相切约束。
- 多 geometry ref 不支持；`_single_geometry` 仍要求 ref 唯一对应一个 geometry。
- `equal_size` 仍是 builtin fallback，不是 PlaneGCS 原生。
- `equal_radius` 对精确复合路径明确拒绝。
- PlaneGCS `diagnose().conflicting/.redundant` 是 solver handle，不是约束 ID；只放在 `solver_conflicting_handles`，不冒充 `conflicting_constraint_ids`。
- 冲突/退化案例可能由 worker 直接失败，也可能由独立残差拒绝；两种都拒绝，但不保证给出精确冲突约束 ID。
- 图模式把“某 geometry 在别处是 target”视为可变，即使它在本约束中是 reference；这是联立语义的有意变化，已由分量链测试固定。
- `equal_size` 与 native 约束混用时，预处理顺序与 legacy 全局顺序可能不同；未发现现有生产用例受影响，仍列为风险。
- 生产 Python 仍为 3.11；PlanGCS 只在显式配置的 3.12 worker 中运行。未切换生产运行环境。
- 未做灰度自动放量；flag 由环境显式开启。

## 7. 测试覆盖与完整执行结果

### 7.1 B4 定向测试

文件：`backend/tests/test_cad_b4_constraint_graph.py`，16 项：

1. 图确定性与未涉及几何保留。
2. 独立连通分量拆分。
3. 图外 geometry 拒绝。
4. flag 默认关闭，走 legacy pairwise。
5. 图模式只发一次分量请求，边携带完整约束。
6. 分量响应不完整拒绝。
7. 独立残差失败输出 `residual_failed_constraint_ids`，不产生 `conflicting_constraint_ids`。
8. SolveSpace + graph 明确拒绝。
9. 链式 `center_distance` 同时求解，固定参考位移 0。
10. 两个独立分量分别求解。
11. `concentric + equal_radius` 同分量联立。
12. `parallel + perpendicular` 同分量联立。
13. 冲突约束拒绝。
14. 真实生产入口 `execute_construction_plan` 整草图链。
15. `equal_size` builtin fallback 如实报告。
16. 精确复合成员与预览一起移动，来源保留。

PlanGCS 3.12 环境：`16 passed`。无 PlanGCS 环境：`8 passed, 8 skipped`。跳过是环境能力缺失，不是伪造通过。

### 7.2 生产入口集成

`execute_construction_plan` + `units=mm` + `constraint_backend=planegcs` + `XLINE_CONSTRAINT_GRAPH=on` + 三圆 `center_distance` 链：

- `native_result.mode="constraint_graph"`；
- `component_count=1`；
- 中心 A=15、B=20、C=40；
- 固定参考 C 未移动；
- 两条独立残差均为 0；
- `verified=True`。

精确复合路径：composite 从 0–1000 移到 4990–5990，exact segment 与 preview 一致，`source_step_id` 保留，残差 0。

### 7.3 完整 CAD 门禁

按 `.github/workflows/release-test-01-regression.yml` 的 39 个原文件列表（不含 B4 新文件）执行：

`results/cad_gate.txt`：`671 passed, 8 warnings`。

### 7.4 全量离线回归

`results/regression_full.txt`：

`9 failed / 2460 passed / 15 skipped / 62 subtests passed in 570.20s`，共 2484 个测试用例。

对比冻结基线的 `9 failed / 2452 passed / 7 skipped`：新增 8 个通过（B4 无 PlanGCS 环境下的 8 项非原生测试）、新增 8 个跳过（B4 原生用例），失败数不变。

### 7.5 远端 CI

推送后由 GitHub Actions 执行；结果记录在 `results/ci.txt` 和 PR 检查中。CI 默认 Python 3.13 未安装 `planegcs`，B4 原生用例按设计 skip；非原生图/拒绝/报告用例在 CI 执行。

## 8. 冻结基线失败对照

CLOSE-01 冻结基线：`9 failed / 2452 passed / 7 skipped / 62 subtests passed`，失败 node id 共 9 项。

B4 分支全量回归应保持同一失败集合；新增 B4 测试单独统计。逐项对照见：

- `results/failure_diff.txt`
- `results/failure_diff.json`

结论：`new_failures=0`，`missing_expected_failures=0`，`failure_set=IDENTICAL_FAILURE_SET`。当前全量为 `9 failed / 2460 passed / 15 skipped / 62 subtests passed`，共 2484 个测试用例。

9 项冻结失败保持不变，未修复、未用 skip/降低断言掩盖。

## 9. 提交、Tree、PR、CI

| 项 | 值 |
| --- | --- |
| 基线 main | `a48b39a60e61829fae6dc785e21ce686b17acfd8` |
| 基线 tree | `22744e86864d6c6d78fc1a15810ff8e7bfac5ab0` |
| 研发分支 | `core/cad-b4-constraint-graph` |
| 研发提交（HEAD） | `1f5e6a06816a6f40425f7047ef4f4ebbe11d97ed` |
| 研发提交 Tree | `0a7e5da67d723f9b8cfe722ba341e912caf39c0b` |
| 证据/报告提交 | `70df2a608bfe3a5471330fc55a1de587af58e8c7`，tree `8da52561cb90173fec47fd680d4a32975cb974b7` |
| 机器可读元数据 | `results/git_metadata.txt`（含 base、diff stat、changed files） |
| Draft PR | [#22](https://github.com/CYG66/xikao1_-app/pull/22)，状态 `OPEN / Draft`，未合并 |
| CI | run [46367542478](https://github.com/CYG66/xikao1_-app/actions/runs/46367542478)，8/8 success；最终 head 以 [PR checks](https://github.com/CYG66/xikao1_-app/pull/22/checks) 为准 |
| CI 覆盖 | `import-check (3.13)`、`flutter-auth-gate`、`security-isolation`、`cad-acceptance-gate`、`offline-mock-regression`、`manual-collection`、`collect-audit`、`report-diff` 全部 success |

未合并、未 force push、未直接修改 main。

## 10. 尚存风险与明确限制

1. **PlaneGCS 冲突诊断不稳定**：只输出 solver handle 与独立残差 ID，不承诺精确冲突约束语义。
2. **整草图联立语义变化**：reference 若在别处是 target，会在本分量内被视为可变；这是联立求解的必要条件，但与 legacy 逐对“当前约束 reference 固定”不同。
3. **`equal_size` 顺序语义**：component 内先按边顺序预处理，再 native；与全局约束顺序可能不同，现有测试未覆盖所有混合顺序。
4. **下游重复几何拒绝**：`concentric + equal_radius` 使两圆完全重合时，`check_drawing_feasibility` 会以重复几何拒绝；这是产品层规则，不是 B4 求解错误。
5. **精确复合 `equal_radius` 不支持**：明确拒绝，不近似。
6. **CI 不执行原生 B4**：默认 Python 3.13 无 `planegcs`；原生验证只在本地 Python 3.12 worker 完成。
7. **未切换生产 Python 3.12**：PlanGCS 仍是 optional extra，默认后端仍是 builtin。
8. **未做大规模草图性能/内存基准**：只验证了小型分量和 2 分量隔离。
9. **未验证 legacy pairwise 在 PlanGCS 可用环境下的全量历史用例**：只跑了定向 61 项（含 exact/curve authority）和 CAD 门禁（无 PlanGCS，legacy 未执行）。这是明确的覆盖缺口。

## 11. 真实模型调用次数与费用

- 真实模型请求：`0`
- API Key 读取：`0`
- 真实模型费用：`0 USD`
- live/replay/worker：未运行
- OCP worker：未激活
- 正式保留集 / Oracle：未接触

## 12. 同步清单

已在 `后端最终同步清单.md` 追加第 67 节 B4 记录。偏好路径 `D:\xikao\xikao1_-app\xikao1_-app\后端最终同步清单.md` 仍不存在，`SYNC_LIST_PATH_CONFLICT` 未关闭；实际记录写入恢复工作区清单，并在记录中注明冲突。
