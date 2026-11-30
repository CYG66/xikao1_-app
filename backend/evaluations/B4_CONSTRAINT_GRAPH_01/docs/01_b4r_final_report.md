# B4-R 主控终验收口复修报告

## 状态

`B4_REWORK_READY / NATIVE_CI_VERIFIED / OFFLINE_VERIFIED / MODEL_FROZEN / WAIT_MASTER_REVIEW / DEPLOY_NO_GO`

本报告只覆盖主控提出的 `B4-R01`～`B4-R06`。未合并 PR #22，未修改 `main`，未切换生产默认后端，未打开生产默认 feature flag，未激活 OCP，未调用真实大模型，未运行 live/replay/worker，未接触独立保留集、Oracle 及答案。

## 1. 固定基线与候选

| 项 | 值 |
| --- | --- |
| 仓库 | `CYG66/xikao1_-app` |
| 固定 `main` | `a48b39a60e61829fae6dc785e21ce686b17acfd8` |
| 固定 `main` tree | `22744e86864d6c6d78fc1a15810ff8e7bfac5ab0` |
| B4 原 HEAD | `59448c052d350f2f6100c7678b40b830c500f4cd` |
| B4 原 tree | `7971f5089e17912864e7d3d5888bea454de412dc` |
| B4-R 代码 HEAD | `2b51f53d16662b7733e9bb70524bc7dff5f42410` |
| B4-R 代码 tree | `c1ed0ecc985daee67094459d4826b97be35ec926` |
| 分支 | `core/cad-b4-constraint-graph` |
| Draft PR | [#22](https://github.com/CYG66/xikao1_-app/pull/22) |

本轮最终代码 HEAD、tree、生产 diff 与 CI run 记录于 `results/b4r_git_metadata.json`、`results/b4r_ci.txt`。本报告与证据文件的最后一次同步是 docs-only 提交，不改变生产代码、测试或求解语义。

## 2. B4-R01 旧路径兼容性

### 根因与判断

B4 的整草图实现只改变 `XLINE_CONSTRAINT_GRAPH=on` 且后端为 PlaneGCS 的路径。旧 PlaneGCS 逐对路径与 SolveSpace 路径理论上不应改变；但仅凭 flag 关闭不能证明行为不变，必须用固定 `main` 与候选 HEAD 在同一离线原生环境执行同一生产入口后逐项对照。

### 实施

新增 `src/legacy_path_probe.py`，对固定 `main` worktree 和候选 worktree 分别执行真实生产入口 `execute_construction_plan`，并显式关闭 `XLINE_CONSTRAINT_GRAPH`，分别运行 `planegcs` 与 `solvespace`。17 个用例覆盖：

- 六类约束：`concentric`、`center_distance`、`parallel`、`perpendicular`、`equal_radius`、`equal_size`；
- 圆弧、椭圆、普通折线、精确复合线、精确复合圆弧；
- 固定参考、未涉及图元保护、混合单位、不同 target/reference 排列。

`src/compare_legacy_paths.py` 比较几何结果、`verified`、错误类别、非目标对象保护（以无约束基线为对照）和身份（id/type/符号表）。

### 结果

| 后端 | 用例 | `preserved_exact` | `candidate_repairs_legacy_failure` | 新增失败 | 非预期几何差异 | 候选失败 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| PlaneGCS | 17 | 14 | 3 | 0 | 0 | 0 |
| SolveSpace | 17 | 14 | 3 | 0 | 0 | 0 |

3 个修复用例为 `center_distance_exact_line`、`equal_size_exact_line_shape`、`exact_arc_center_distance`：固定 `main` 返回 `constraint_residual_exceeded`，候选成功。该差异归因为 D1/B3 权威几何层一致性修复，不是旧路径行为漂移。所有成功用例 `non_target_protected=true`、`identity_equal=true`。原有行为保持 14 项；非预期变化 0 项。

证据：`results/legacy_*.json`、`results/legacy_compare.md`、`results/legacy_slvs_*.json`、`results/legacy_slvs_compare.md`、`results/b4r_legacy_history.txt`。

## 3. B4-R02 `center_distance` 方位硬约束

### 根因

`_planegcs_whole_component` 对 `center_distance` 无条件调用 `set_p2p_angle(reference.center, target.center, 初始方位角)`。这把“初始连线方向”注册成硬约束，而用户契约只声明距离；产品也没有“必须保持初始方位”的强制语义。结果是合法非共线解被排除，自由度被错误消去，完全共线时还会制造奇异 Jacobian。

### 修复

- 删除 `center_distance` 的 `set_p2p_angle`，只保留 `p2p_distance` 作为用户约束。
- 对参与 `center_distance` 的自由中心加入 `1e-4` 量级的确定性种子位移；角度按 `geometry_id * 2.399963229728653` 计算，仅作为求解初值，不注册为约束。
- 最终写回仍以 `_SketchEntity.old_center` 为基准，独立残差仍逐条检查声明距离。

### 验证

| 场景 | 结果 |
| --- | --- |
| 三圆链，距离 5/20，固定 C | A=15、B=20、C 不动；DOF=2 |
| 三圆初始共线、三条等距约束 | 得到非共线合法解；DOF≥1 |
| 3-4-5 非等边三角形闭环 | 可满足，独立残差 0，`verified=true`；DOF=1 |
| 1-1-10 真实不可满足三角形 | 受控失败，不产生正式交付 |
| 约束输入顺序反转 | 结果一致 |
| 固定参考、欠约束 | 固定参考不动，保留剩余自由度 |

证据：`tests/test_cad_b4r_constraint_semantics.py` 的 R02 用例；`results/b4r_new_tests.txt`。

## 4. B4-R03 自由度隔离

### 根因

`_add_entity` 在 `direction_free=false` 时把方向终点创建为**固定世界坐标点** `(cx+dx, cy+dy)`。当中心因其他约束变为自由时，求解器移动中心，但固定终点不动，实体被迫绕该点旋转；同时 `direction_free=false` 分支不注册中心—终点距离，实体长度也可能被改变。这使“中心自由、方向固定”与“中心固定、方向自由”不再正交。

### 修复

- 方向终点始终用 `sketch.add_point(sx + dx, sy + dy)` 创建为自由点，位置相对中心种子。
- 始终注册 `set_p2p_distance(center_id, end_id, length)`。
- 仅当 `direction_free=false` 时，再注册 `set_p2p_angle(center_id, end_id, 原相对角度)`，把方向固定在“相对中心”的角度，而不是固定世界终点。

### 验证

覆盖并通过：

- 中心可移动、方向固定：中心移动后方向角保持，中心不再绕固定端点旋转；
- 方向可调整、中心固定：中心坐标不变，方向改变；
- 中心与方向同时可调整：两者均可变且长度保持；
- 半径可调整但中心固定；
- 同一实体分别作为 target 与 reference；
- 固定实体、非目标自由度、未涉及实体保护。

自由度保护断言基于求解后的几何结果，不依赖 solver handle。未降低几何残差容差。

## 5. B4-R04 `equal_size` 混合边界

### 根因

原实现按边逐条把 target 缩放到 reference。链 `A→B→C` 的结果依赖输入顺序，且可能把 reference-only 图元当作写入目标；`equal_size` 与旋转类约束、`equal_radius` 混合时也可能在 builtin fallback 之后被原生求解再次改变尺寸。

### 修复

- 新增 `_equal_size_groups()`：按 `equal_size` 边构建无向闭包组。
- 新增 `_validate_equal_size_mix()`：对无法保证正确性的混合显式拒绝。
- 新增 `_apply_equal_size_closure()`：在原生求解前按闭包一次性缩放。
- 锚点优先选择“非任何 `equal_size` 边 target”的 sink reference；环则选最小 id。
- 只缩放 target 节点，reference-only 节点绝不写入。
- `equal_size` 仍明确报告 `builtin_fallback`，并附 `closure_geometry_ids`。

### 验证矩阵

| 场景 | 处理 | 结果 |
| --- | --- | --- |
| `equal_size` 链 A→B→C，两种输入顺序 | 允许 | 全部锚定 C，C 不变，顺序无关 |
| `equal_size` + `center_distance` 共享图元 | 允许 | 平移不改变尺寸，残差通过 |
| `equal_size` + `equal_radius`，闭包全为圆/圆弧且两端在闭包内 | 允许 | 通过 |
| `equal_size` + `parallel` 共享图元 | 显式拒绝 | 受控 `unsupported constraint mix` |
| `equal_size` + `perpendicular` 共享图元 | 显式拒绝 | 受控 `unsupported constraint mix` |
| `equal_size` + `equal_radius` 在 all-circle 闭包之外 | 显式拒绝 | 受控 `unsupported constraint mix` |
| 精确复合线路径、非等比允许 | 允许 | 轴方向分别缩放，`verified=true` |
| 精确复合圆弧路径、非等比 | 拒绝 | 受控“非等比缩放”错误 |

限制性拒绝共 3 类（parallel、perpendicular、equal_radius 越出全圆闭包），均如实报告，不统计为成功；支持矩阵内观察到的误拒为 0。

## 6. B4-R05 分量响应协议完整性

### 修复

`_run_native_graph_solver` 现在验证：

- result schema、backend、mode；
- 几何集合长度、顺序、id、type、`source_step_id`、`logical_object_id`、`assembly_id`；
- 精确复合 `source_step_id`；
- component ID 缺失、重复、未知；
- component 记录必须为 dict；
- constraint 记录必须为 dict；
- constraint ID 缺失、重复、未知；
- constraint 是否归属正确 component；
- 顶层 `constraints` 必须为列表、ID 集合完整且无重复。

所有异常统一抛 `ConstraintSolveError("constraint_backend_invalid_response", ...)`。`_invoke_native_worker` 额外拒绝非 dict 的 JSON 顶层结果，避免 `result.get` 触发未处理异常。

### 验证

覆盖并通过 9 种结构异常：缺失/重复/未知 component、非 dict component、缺失/重复/未知 constraint、非 dict constraint、几何身份异常；另覆盖 constraint 错误归属分量、worker 超时、异常退出、不完整 JSON、顶层非对象。失败诊断只暴露 `residual_failed_constraint_ids`，不把 solver handle 冒充用户约束 ID。

## 7. B4-R06 原生 CI 门禁

### Workflow

保留原 8 个 job，新增独立 `native-cad-gate`：

- `ubuntu-24.04` + Python `3.12`；
- `pip install -r requirements.txt -r requirements-dev.txt`；
- `pip install -r requirements-native-cad.txt`，安装 `planegcs==0.9.6` 与 `slvs==3.2`，并用 `importlib.metadata` 校验两个版本；
- 预检 `available_constraint_backends()` 中 `planegcs` 与 `solvespace` 均为 `available=True`，缺失任一原生后端时 job 直接失败；
- 第一组：`XLINE_CONSTRAINT_GRAPH=on` 执行 B4 原 16 项与 B4-R 全部原生用例；
- 第二组：`XLINE_CONSTRAINT_GRAPH=""` 执行旧 PlaneGCS 回归、D1/B3 权威几何回归、真实生产入口集成；
- 上传两份 JUnit，并纳入 `report-diff` 的失败对照。

`planegcs==0.9.6` 的 `cp312 manylinux_2_27/2_28 x86_64` wheel 在 PyPI 可用，`ubuntu-24.04` 满足 glibc 要求。未使用 `importorskip` 把缺失原生环境伪装成通过；预检失败会使 job 红。

### 本地执行

| 集合 | 环境 | 结果 |
| --- | --- | --- |
| B4 原 16 项 | Python 3.12.16 + planegcs 0.9.6 | 16 passed |
| B4-R 新增 | 同上 | 33 passed |
| 旧 PlaneGCS/SolveSpace 历史 4 文件 | 同上 | 35 passed, 1 skipped |
| D1/B3 权威几何 3 文件 | 项目 Python 3.11 | 36 passed |

原生环境记录：`results/b4r_native_env.txt`。

### 远端 CI 实际执行

- 最终代码 HEAD 成功 run：[46388452734](https://github.com/CYG66/xikao1_-app/actions/runs/46388452734)，HEAD `2b51f53`，9/9 job 成功；
- `native-cad-gate`：[141744848385](https://github.com/CYG66/xikao1_-app/actions/runs/46388452734/job/141744848385)；
- 实际导入：Python `3.12.16`，`planegcs 0.9.6`，`slvs 3.2`；`planegcs` 与 `solvespace` 均 `available=True`；
- B4 原 16 项 + B4-R 33 项：`49 passed`；
- 旧 PlaneGCS/SolveSpace、D1/B3 与生产入口集成：`71 passed, 1 skipped`；
- JUnit 原文件：`results/native-cad.xml`（49 tests / 0 failures）与 `results/native-cad-legacy.xml`（72 tests / 1 skipped，即 71 passed）；
- 前一代码 HEAD `b053166` 的成功 run [46387494730](https://github.com/CYG66/xikao1_-app/actions/runs/46387494730) 同样 9/9，作为首次全绿记录保留；
- 首轮 run [46386807065](https://github.com/CYG66/xikao1_-app/actions/runs/46386807065) 因 workflow 只装了 `planegcs`、未装 `slvs` 导致 `[solvespace]` 用例失败；已改为安装 `requirements-native-cad.txt` 并对两个后端做预检，重跑后全绿。未使用 `importorskip` 掩盖缺失依赖。

完整记录：`results/b4r_ci.txt`。

## 8. 原 CAD 门禁与全量回归

- 原 CAD 门禁 39 文件：`671 passed` 全部保持；加入 B4 文件后本轮本地为 `679 passed / 8 skipped`，8 项为无原生环境时的 B4 原生用例，失败 0。
- 全量离线回归：`9 failed / 2472 passed / 36 skipped / 62 subtests passed`，共 2517 用例；与冻结基线 `9 failed / 2452 passed / 7 skipped` 相比，失败集合逐项一致，`new_failures=0`、`missing_expected_failures=0`、`failure_set=IDENTICAL_FAILURE_SET`。新增 21 项 skip 全部是 B4-R 在无 PlanGCS 环境下的原生语义用例；新增 12 项 pass 是 B4-R 的响应协议用例。失败集合对照写入 `results/b4r_failure_diff.json` 和 `results/b4r_failure_diff.txt`。

## 9. 研发纪律

- 未合并 PR #22，未直接修改 `main`，未 force push。
- 未切换生产默认求解器，未打开生产默认 feature flag，未激活 OCP。
- 未调用真实大模型，未运行真实模型 live/replay/worker。
- 仅执行纯离线原生几何 worker 测试。
- 未接触独立保留集、Oracle 及答案。
- 未修复范围外 9 项冻结失败，未修改既有验收断言，未降低残差容差。

## 10. 剩余风险与限制

- `equal_size` 仍是 builtin fallback，不实现原生 primitive；3 类混合明确拒绝，属于能力边界而非静默接受。
- `center_distance` 的确定性来自种子扰动和求解器收敛，不保证所有欠约束情形下唯一解；独立残差和固定参考保护仍是验收边界。
- 原生 CI 依赖 PyPI 上 `planegcs==0.9.6` 的 manylinux wheel；若上游撤回 wheel 或 ABI 变化，job 会红并需主控裁决。
- 全量离线回归中的 9 项冻结失败仍未修复，与本轮范围无关。
