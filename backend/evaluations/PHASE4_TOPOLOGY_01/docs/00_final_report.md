# Phase 4 生产拓扑能力迁移最终报告

任务编号：`CAD-CORE-PRODUCTION-CLOSE-01 / PHASE-4`  
研发分支：`core/cad-phase4-topology`  
固定基线：`89f2e9a360f9b24d26d9d9a869f8c92e5b50d0da`，tree `81c0b359e944c4d7a6cd890de3bc168b9069cdae`  
报告状态：`PHASE4_REWORK_READY / PRECISION_GATE_VERIFIED / OFFLINE_VERIFIED / MODEL_FROZEN / WAIT_MASTER_REVIEW / DEPLOY_NO_GO`

本轮只做离线源码审计、最小生产迁移、独立数学测试和回归，不调用真实大模型，不运行 live/replay/worker，不激活 OCP worker，不修改 main，不合并 PR。

## 1. 原定契约、实际实现范围与 Gate 4 结论

### 1.1 原定契约

原路线图 Phase 4 的目标是 Shapely / NetworkX 的局部替换。原定 Gate 4 有三条：

1. 直线多边形结果与现有实现一致；
2. 圆弧场景不使用多边形近似作为精确判断依据；
3. 图结构存在环不被误判为冲突。

### 1.2 实际范围

本轮完成了“直线用 Shapely 做精确事实、复合曲线继续用 D1/B3 精确成员、NetworkX 不接入”的最小迁移：

- 新增 `backend/app/cad_topology_facts.py`，把精确直线、精确复合路径、预览采样分成三个精度层；
- `validate_explicit_composition` 的闭合轮廓门禁改用精确事实；
- `assemble_closed_boundary`、`verify_perpendicular_arm_dimensions`、`_build_linework`、`_outline_points` 不再把精确复合路径的预览顶点当成权威；
- `analyze_geometry_topology` 对精确复合路径改用精确成员接触分析，并输出 `precision` 精度声明；
- 对精确复合路径显式保存 `allow_self_intersection`，让构造/结构门的授权不被 `check_drawing_feasibility` 二次否决；
- 新增 27 项独立数学规格测试并加入原 CAD 门禁文件列表。

没有做：

- 没有引入 NetworkX，也没有替换 B4 的确定性 union-find；
- 没有新增空间索引；
- 没有把圆弧/Bezier/B-spline/NURBS 的显示采样送进 Shapely 做精确验收；
- 没有调用 `make_valid`、`buffer(0)` 修复用户图纸；
- 没有改默认求解器、默认约束图 flag、SQLite 持久化或 OCP；
- 没有修复范围外的 9 项冻结失败。

### 1.3 Gate 4 关闭结论

| Gate | 结论 | 证据 |
|---|---|---|
| 4.1 直线多边形结果与现有实现一致 | 关闭 | 矩形、凹多边形、共线拆分、相离/接触/交叉/重叠/包含均有独立期望值；原 CAD 门禁 `706 passed / 8 skipped` |
| 4.2 圆弧不使用多边形近似作为精确判断依据 | 关闭（P4-R 收口） | 精确复合与圆弧接触走 `exact_composite_facts` → `analyze_composite_segments`；`exact_polygon_facts` 对 arc/circle 直接拒绝；`assemble_closed_boundary` 的圆弧/精确复合改用带解析或二阶导上界的认证采样，明确标记 `bounded_measurement`，并扣减位置/长度/面积/拓扑不确定度；见第 14 节 |
| 4.3 图结构存在环不被误判为冲突 | 关闭 | 约束图四节点闭环仍为一个连通分量；几何闭环 `_is_closed_loop` 仍识别为闭环；`NETWORKX_NOT_REQUIRED` |

## 2. 前置审计与真实生产调用链

审计从真实入口反向追踪，不按模块名推断职责。主要链路如下。

| 层级 | 真实入口 / 调用点 | 当前职责 |
|---|---|---|
| HTTP / Agent 工具 | `agent_service.py:3952`、`:11543`、`:11580`、`:11583`、`:11590` | `check_drawing_feasibility`、`analyze_geometry_topology` 的生产出口 |
| 读图检查 | `agent_skills.py:105 inspect_drawing`、`:205 validate_drawing` | 组合边界检查与拓扑报告 |
| 构造执行 | `cad_construction.py:766`、`:920` | 构造步骤质量检查后，以 `check_drawing_feasibility` 做最终图纸门禁 |
| 构造解释 | `cad_construction_interpreter.py:1244`、`:1280` | `validate_explicit_composition` 与 `verify_path_relations` |
| 需求账本 | `cad_requirement_ledger.py:159` | 组成图形契约的几何验收 |
| 重复性验收 | `cad_repetition_acceptance.py:141` | `assemble_closed_boundary` 的闭合面测量 |
| 语义验收 | `cad_semantic_acceptance.py:532`、`:566` | `_build_linework` 构造语义线网 |
| 语义分派 | `cad_semantic_dispatch.py:192`、`:202`、`:549` | `_outline_points` 轮廓分类 |
| 编辑修订 | `cad_revision.py:41` | `logical_object_ids_for_edit` 计算编辑影响范围 |
| 增量编辑 | `incremental_cad.py:2675` | `_is_closed_loop` 判断选中线段是否闭环 |

### 2.1 审计结论

- `cad_topology_safety.py` 已是精确曲线级接触检测的既有权威，`analyze_composite_segments` 使用认证曲线求值，不读显示预览。
- `cad_constraint_graph.py` 是 B4 已验收的确定性 union-find；`build_constraint_graph` 只做约束耦合/连通分量，不表达几何冲突。
- `incremental_cad._is_closed_loop` 继续负责“选中线段是否形成闭环”的编辑判断，不能由 Shapely 多边形有效性替代。
- `logical_topology.logical_object_ids_for_edit` 继续负责对象身份到编辑影响范围的映射。
- `drawing_store.preview_paths` / `geometry_preview_paths` 仍只用于显示和候选路径；本轮新增 `precision` 字段明示它不是验收证据。
- 旧实现中确实存在重复的直线闭合轮廓判断：`cad_structure_contract` 原 `LineString.is_simple`、`cad_semantic_acceptance` 的 `_geometry_points`、`cad_path_relation_acceptance` 的 `_geometry_points`、`cad_semantic_dispatch` 的预览顶点。本轮只统一了“精确直线/精确复合”的权威入口，没有强行合并所有语义层。

### 2.2 重复实现清单

| 位置 | 现状 | 本轮处置 |
|---|---|---|
| `cad_structure_contract.validate_explicit_composition` | 原 `LineString(points + [points[0]]).is_simple` | 改为 `exact_polygon_facts` / `exact_composite_facts` |
| `cad_path_relation_acceptance.assemble_closed_boundary` | 原 `drawing_store._geometry_points` | 改为精确直线顶点；圆弧/精确复合使用有界采样并显式标注 |
| `cad_semantic_acceptance._build_linework` | 原直接读 `vertices` | 改为 `exact_linework_points`，曲线显式拒绝 |
| `cad_semantic_dispatch._outline_points` | 原读 `vertices` | 精确复合改用 `exact_shape_points` |
| `cad_semantic_dispatch.classify_profile` | 仍有 `poly.buffer(0)` | 保留为诊断分类，不修改图纸；不用于精确验收 |
| `cad_geometric_predicates._segment_set_hausdorff` | 五点采样 | 保留为旧诊断函数，生产无调用；`mirror_symmetry` 改用 `_segment_set_hausdorff_bounds` 的连续上界 |
| `cad_path_relation_acceptance.verify_path_relations` | 圆弧仍走采样路径 | 保留；现有 S 形分割线测试依赖该行为，列入残余限制 |
| `cad_repetition_acceptance` | 仍用 `polygonize` 做面积测量 | 保留；其输入已改由精确边界点提供 |

## 3. Shapely / NetworkX 技术决策

### 3.1 依赖事实

- `backend/requirements.txt` 原本已声明 `shapely>=2.0,<3`、`networkx>=3.3,<4`，本轮没有新增依赖行。
- 项目 Python 3.11.18 环境实测：Shapely `2.2.0`，BSD-3-Clause；NetworkX `3.6.1`，BSD-3-Clause。
- 两者均兼容 Python `>=3.11`，无需改变运行时或锁文件。

### 3.2 Shapely 使用范围

只用于以下“直线几何事实”：

1. 直线闭合多边形有效性；
2. 面积、周长、包围盒；
3. 两个直线多边形的相离、接触、相交、重叠、包含、面积差；
4. 两条直线段的距离、交叉、接触、共线重叠长度。

使用前必须经过 `require_exact_linework`。精确复合路径和圆弧不能作为直线多边形输入。

没有使用：

- `make_valid`、`buffer(0)` 自动修复；
- 把曲线预览折线当作精确多边形；
- 用 Shapely 的 `is_valid` 直接判定用户设计错误；
- 用空间索引替代最终精确判断。

### 3.3 NetworkX 裁决：`NETWORKX_NOT_REQUIRED`

理由：

- 生产源码 `backend/app` 没有 NetworkX import；
- B4 的 `build_constraint_graph` 已提供确定性 union-find，满足连通分量、环检测、约束耦合查询；
- 几何闭环由 `_is_closed_loop` 独立判断，编辑影响范围由 `logical_object_ids_for_edit` 独立计算；
- 约束图中的环只表示约束耦合闭环，不是数学冲突；引入 NetworkX 不会改善这一语义，反而会建立新的重复图权威。

证据：新增测试 `test_constraint_cycle_is_connectivity_not_a_geometric_conflict`、`test_closed_geometric_loop_is_not_a_constraint_conflict`、`test_edit_impact_is_the_logical_object_owning_the_target_geometry`；源码扫描无 `networkx` / `nx.`。

## 4. 实际修改文件与生产 diff

| 文件 | 变更 | 说明 |
|---|---:|---|
| `backend/app/cad_topology_facts.py` | 新增 512 行 | 精确/预览分层、Shapely 直线事实、精确复合事实、精确签名 |
| `backend/app/cad_structure_contract.py` | +73/−17 | 闭合轮廓门禁、精确复合闭合/自交/退化拒绝、`_points` |
| `backend/app/cad_path_relation_acceptance.py` | +104/−5 | 边界点精度分类、垂直臂尺寸精确直线 |
| `backend/app/cad_semantic_acceptance.py` | +7/−1 | `_build_linework` 使用精确直线 |
| `backend/app/cad_semantic_dispatch.py` | +4/−1 | `_outline_points` 精确复合成员采样 |
| `backend/app/agent_skills.py` | +124/−22 | 拓扑报告精确复合接触、重复签名、`precision`、跨图元相交保留 |
| `backend/app/exact_composite.py` | +3 | 持久化 `allow_self_intersection` 授权 |
| `.github/workflows/release-test-01-regression.yml` | +1 | CAD 门禁加入新测试 |
| `backend/tests/test_cad_phase4_topology_facts.py` | 新增 340 行 / 27 tests | 独立数学规格与生产门禁测试 |

生产 diff 未触及求解器、默认后端、约束图默认 flag、数据库迁移、OCP worker 或模型调用。

## 5. 精确几何权威保护证据

- `cad_topology_facts.require_exact_linework` 遇到 `exact_composite` 抛 `exact_composite_not_linework`，遇到 arc/circle/ellipse/spline 抛 `exact_curve_not_linework`。
- `exact_composite_facts` 只读 `exact_composite.segments`，调用 `validate_exact_composite` / `measure_exact_composite` / `analyze_composite_segments`，不读 `vertices`。
- `exact_shape_points` 对精确复合调用 `sample_exact_composite`，明确是精确成员求值，不是显示预览。
- `cad_structure_contract.validate_explicit_composition` 对精确复合检查 `closed`、`closure_gap_exceeded`、`unresolved`、`self_intersection`、零面积；普通直线走 Shapely。
- `cad_path_relation_acceptance._boundary_points_mm` 对圆弧按 `sagitta <= tolerance/4` 做有界剖分，返回 `bounded_arc_tessellation`；对精确复合返回 `bounded_exact_member_sampling`；自由曲线拒绝。
- `cad_semantic_acceptance._build_linework` 遇到曲线抛 `StructureContractError`，错误 details 写 `exact_curve_members_required`。
- `cad_semantic_dispatch._outline_points` 对精确复合改用精确成员点，避免 `heart_features` / `_closed_outline` 读预览。
- `cad_topology_facts` 不包含 `make_valid` / `buffer(0)` 调用；`classify_profile` 的 `buffer(0)` 仍是既有诊断分支，未修改图纸。
- OCP worker 未激活；D1/B3 精确几何层仍是权威来源。

正向证据：

- `test_exact_composite_preview_vertices_are_never_the_acceptance_source`：把精确复合的显示顶点改成自交形状，`validate_explicit_composition` 仍按精确成员通过。
- `test_arc_is_not_silently_converted_to_a_straight_polygon`：圆弧进入直线多边形事实时被拒绝。
- `test_bounded_arc_boundary_is_explicitly_labelled`：圆弧边界明确标记为有界剖分。
- `test_exact_composite_uses_members_and_rejects_self_intersection`：精确成员检测到真实交叉并拒绝。
- `test_unallowanced_exact_composite_self_contact_blocks_feasibility` 与 `test_explicitly_allowanced_exact_composite_self_contact_is_not_a_gate_conflict`：未授权自交阻塞、显式授权不被可行性层二次否决。

## 6. 新旧实现数学结果对照

以下期望值来自独立几何计算，不取被测实现输出：

| 场景 | 独立期望 | 实测 |
|---|---|---|
| 1000×1000 矩形 | 面积 1,000,000 mm²，周长 4,000 mm | 面积 1,000,000；周长 4,000 |
| 2000×2000 去 1000×1000 缺口 L 形 | 面积 3,000,000 mm² | 3,000,000 |
| 领结形环 | 无效/自交 | `rejected`，`self_intersection_or_invalid_ring` |
| 四点共线环 | 零面积/退化 | `rejected` |
| 两矩形共享边 | `touches=True`，交集面积 0 | 一致 |
| 两矩形重叠 500×1000 | 交集面积 500,000 mm² | 500,000 |
| 大矩形包含 1000×1000 孔 | `contains=True`，剩余面积 3,000,000 mm²（2000 外框） | 一致 |
| 共线部分重叠线段 | 重叠长度 500 mm | 500 |
| 连续共线边拆分 vs 合并 | 面积与 `Polygon.equals` 等价 | 一致 |
| 精确复合 2 m 正方形 | 面积 4,000,000 mm² | 4,000,000 |
| 精确复合领结 | 自交 | `self_intersection=True`，结构门禁拒绝 |
| 模板“篮球场上下各一个羽毛球场” | 37 几何，合法 | `ok=True`，37 几何，0 重复 |

模板实测 `analyze_geometry_topology` 的 `self_intersection_count=64` 是不同图元之间的交叉（例如场地线与圆），不是同一路径自交；`path_self_intersection_count=0`，`cross_path_intersection_count=64`，`duplicate_geometry_count=0`。`precision.authority=mixed`，7 个曲线图元仍走显示预览，`curve_preview_is_acceptance_evidence=false`。

## 7. 独立测试与完整回归

### 7.1 新增独立数学测试

`backend/tests/test_cad_phase4_topology_facts.py`：27 tests，覆盖：

- 简单矩形、凹 L 形；
- 自相交领结、零面积、零长度边、退化边；
- 闭合/开放轮廓、首尾间隙；
- 外轮廓包含孔洞、内外环关系；
- 相离、接触、交叉、重叠、包含；
- 共线部分重叠、连续共线边等价拆分；
- 极小间隙 0.4 mm 通过、0.6 mm 拒绝（容差 0.5 mm）；
- 单位一致性（mm / mm²）；
- 精确复合成员面积、精确复合自交；
- 精确复合预览顶点不得作为验收源；
- 精确复合与外部直线交叉按跨图元关系报告，不误记为自身自交；
- 圆弧不得静默转直线多边形、圆弧有界剖分标签；
- 约束图环、几何闭环、编辑影响范围；
- 重复几何循环起点规范化；
- 真实生产入口 `check_drawing_feasibility`。

预期值均为几何推导/独立计算；只有 `test_consecutive_collinear_edges_are_equivalent_to_one_edge` 使用 Shapely 的 `Polygon.equals` 作为等价性对照，不把被测实现的数值当期望。

### 7.2 定向结果

| 套件 | 结果 |
|---|---|
| Phase 4 新测试 + 受影响套件（`test_cad_phase4_topology_facts.py`、`test_cad_structure_contract.py`、`test_cad_exact_composite_acceptance.py`） | `85 passed` |
| 原 CAD 门禁（41 文件，`-m "not manual_field"`） | `706 passed, 8 skipped`，0 failed，162.51s |
| B4 + B4-R 原生 | `49 passed`（40.21s，native Python 3.12） |
| 旧 PlaneGCS/SolveSpace 回归 | `71 passed, 1 skipped`（82.66s，native Python 3.12） |
| D1/B3 权威几何 | `36 passed`（58.00s，native Python 3.12） |
| 全量离线回归 | `9 failed / 2499 passed / 36 skipped / 62 subtests passed`（654.62s） |

### 7.3 最终回归与冻结基线

全量命令：项目 Python 3.11.18 + `pytest tests -m "not manual_field" -q -p no:cacheprovider`，设置 `XLINE_TEST_ISOLATION_ROOT`、`PYTHONPATH=backend`、`XLINE_CONSTRAINT_GRAPH=""`、`PYTHONUTF8=0`。未触碰生产数据库。

全量结果：`9 failed / 2499 passed / 36 skipped / 62 subtests passed in 654.62s`；JUnit `tests=2606, failures=9, errors=0, skipped=36`。

冻结基线：`9 failed / 2472 passed / 36 skipped / 62 subtests passed`，共 2517 用例。新增 27 项 Phase 4 测试全部通过，正好解释 `2472 → 2499` 的 `+27 passed`。

失败 node id 对照：最终失败集合与冻结基线逐项一致，`new_failures=0`、`missing_expected_failures=0`、`failure_set=IDENTICAL_FAILURE_SET`。

1. `tests/test_c_round8_caller_wiring.py::test_A1_single_heart_uses_backend_binding_and_heart_channel`
2. `tests/test_c_round8_caller_wiring.py::test_A9_reconstructed_single_heart_fixture_is_not_history_replay`
3. `tests/test_c_round9_g1_summary_guard.py::test_A1_and_A9_heart_fixtures_still_not_accepted`
4. `tests/test_cad_construction.py::test_parametric_sampling_accounts_for_final_layout_amplification`
5. `tests/test_cad_final_source_contract.py::test_upper_bound_not_equality_and_local_size_not_whole_size`
6. `tests/test_cad_final_source_contract.py::test_multi_object_single_subject_size_is_not_measured_as_overall`
7. `tests/test_cad_final_source_contract.py::test_explicit_overall_size_still_measures_all_objects`
8. `tests/test_integration_m2m3_defaults.py::test_missing_environment_variables_default_to_off`
9. `tests/test_integration_m2m3_defaults.py::test_flags_are_independent`

记录一次被弃用的全量运行：26 项新测试版本、`PYTHONUTF8=1` 时得到 `11 failed / 2496 passed / 36 skipped`，多出的 2 项为 `test_auth_token_private_file.py` 在中文 Windows 下 `icacls` 输出 GBK、而 UTF-8 强制解码导致的 `UnicodeDecodeError`。单独以 `PYTHONUTF8=0` 运行该文件为 `4 passed`；该运行不作为本轮证据，最终证据使用上述 `PYTHONUTF8=0` 的 27 项版本。

证据文件：`phase4_full_regression.txt`、`phase4_full_regression.xml`、`phase4_evidence.json`（`full_regression` 字段）。

## 8. 真实生产入口验证

- `backend/tests/test_cad_http_formal_delivery.py` 在原 CAD 门禁内通过，覆盖正式 HTTP 交付入口。
- `execute_construction_plan` 的 `check_drawing_feasibility` 路径通过模板与精确复合测试。
- `recognize_drawing_template_set` → `compose_template_geometries` → `check_drawing_feasibility` → `analyze_geometry_topology` 的模板链路实测：37 几何、`ok=True`、0 错误、0 重复。
- `validate_explicit_composition` 的真实门禁用例：合法精确复合通过；领结精确复合拒绝；预览顶点被伪造时仍按精确成员通过。
- 证据文件：`backend/evaluations/PHASE4_TOPOLOGY_01/results/phase4_evidence.json`。

## 9. 尚存风险、误拒和能力限制

### 9.1 已披露残余限制

1. `analyze_geometry_topology` 对非复合曲线（arc/circle/ellipse/spline/Bezier）仍使用 64 段显示预览做路径自交/重复识别；精确复合的自身自交由精确成员判定，但其与外部路径的跨图元相交仍用显示预览作诊断，`precision.preview_curve_geometry_ids` 与 `curve_preview_is_acceptance_evidence=false` 明示这一点，尚未改成精确曲线验收。
2. `verify_path_relations` 的 S 形分割线仍对圆弧使用采样路径；现有 `test_connected_s_with_independent_circles_passes_without_mutation` 依赖该行为。
3. `assemble_closed_boundary` 的圆弧为 `bounded_arc_tessellation`，精确复合为 `bounded_exact_member_sampling`，不是精确几何验收。
4. `cad_semantic_dispatch.classify_profile` 对无效多边形仍调用 `poly.buffer(0)`，仅用于诊断分类，不修改图纸。
5. `cad_geometric_predicates._segment_set_hausdorff` 仍是五点采样函数，但生产已无调用；`mirror_symmetry` 使用 `_segment_set_hausdorff_bounds` 的均匀采样加 1-Lipschitz 余量给出连续上界，离散值只保留为诊断。
6. `exact_composite_facts` 的拓扑容差下限为 `0.002 mm`。这是数值分辨率下限，不是降低产品 0.5 mm 验收容差；极大半径/极紧曲线仍可能 unresolved 并 fail-closed。
7. 未引入空间索引；大图纸的候选筛选仍走现有路径，性能未做基准。
8. 精确曲线布尔、曲线偏移、曲线面积并集仍不在本轮范围；OCP 未激活。

### 9.2 正确接受 / 正确拒绝 / 错误接受 / 误拒

- 正确接受：直线矩形、凹多边形、孔洞包含、共线拆分、合法精确复合、模板 37 几何。
- 正确拒绝：领结自交、零面积、零长度边、开放轮廓、首尾间隙超容差、圆弧冒充直线多边形、精确复合未授权自交、重复几何。
- 错误接受：本轮新增测试范围内 0；全量回归非预期新增失败 0，失败集合与冻结基线逐项一致。
- 误拒：本轮新增测试范围内 0；有界圆弧/精确复合采样在极紧容差下可能预算失败，属于能力限制而非静默接受。
- 能力不支持：自由曲线（Bezier/B-spline/NURBS）不进入直线多边形验收；未认证曲线接触报 `unsupported_*`，不冒充通过。

## 10. HEAD、Tree、PR 与 CI

| 项 | 值 |
|---|---|
| 固定 main | `89f2e9a360f9b24d26d9d9a869f8c92e5b50d0da` |
| 固定 main tree | `81c0b359e944c4d7a6cd890de3bc168b9069cdae` |
| 研发分支 | `core/cad-phase4-topology` |
| 代码提交 | `959e407d0c7e08ea7330b1ebec82ffb3dd2fa581` |
| 代码 tree | `df44425c1565240ba0994e53c2785467937b0097` |
| Draft PR | `https://github.com/CYG66/xikao1_-app/pull/23`（Draft/open，未合并） |
| CI | run #93 `https://github.com/CYG66/xikao1_-app/actions/runs/46460350583`，HEAD `959e407`，`Success`，4m 18s，9/9 job 成功 |
| CI 关键 job | `cad-acceptance-gate` `141994874203`；`native-cad-gate` `141994874072`；`report-diff` `141996898249` |
| 最终状态 | `PHASE4_CODE_READY / TOPOLOGY_OFFLINE_VERIFIED / MODEL_FROZEN / WAIT_MASTER_REVIEW / DEPLOY_NO_GO` |

报告本身随代码之后的 docs-only 提交进入同一 Draft PR；该提交不改变生产代码或上述代码 tree。PR 页面 HEAD 是包含本报告的最终 HEAD。

保留原 8 个 CI job，并保留既有 `native-cad-gate`，共 9 个 job；本轮只把新测试加入 `cad-acceptance-gate` 文件列表，没有降低门禁、没有增加 skip。

## 11. 真实模型调用及费用记录

- 真实模型请求：0
- API Key 读取：0
- 真实费用：0 USD
- live / replay / worker：未运行
- OCP worker：未激活
- 独立保留集 / Oracle：未接触
- 仅执行本地离线 pytest、Git 操作、GitHub CI 与网页 PR 操作

## 12. 同步清单第 70 节

同步清单第 70 节已追加，记录本轮分支、代码 HEAD/tree、测试结果、Draft PR/CI、残余限制、预算与最终状态。

偏好路径仍不存在，实际记录继续写入恢复工作区的 `后端最终同步清单.md`；`SYNC_LIST_PATH_CONFLICT` 保持 OPEN，不伪造偏好路径已恢复。

## 13. 最终声明

本轮完成 Phase 4 的最小生产迁移与离线验证。未直接修改 main，未自行合并 PR，未开启默认约束图 flag，未切换默认求解器，未调用真实大模型，未新增按题目定制的专用生成器。等待主控复核。

## 14. Phase 4-R 精度验收收口（P4-R01～P4-R04）

本节是 Phase 4 的增量收口，不扩大底层研发范围。前文第 2、5、6、7、9 节描述的是 Phase 4 当时的实现与证据；凡与本节精度等级冲突之处，以本节为准。

### 14.1 P4-R01：精度声明与正式验收一致性

#### 14.1.1 真实生产调用链

从任务书点名的函数出发，沿真实调用者追踪，结果如下。

| 生产者 / 门禁 | 真实调用者 | 是否影响正式交付 | 证据类型与影响 |
|---|---|---|---|
| `analyze_geometry_topology` | `agent_skills.check_drawing_feasibility` ← `cad_construction.execute_construction_plan`（`:920`） | 是 | `ok=False` 直接抛 `drawing_infeasible`；`ok=True` 只是“未发现阻塞证据”的拒绝门，不是曲线拓扑证书 |
| `analyze_geometry_topology` | `agent_skills.inspect_drawing` / `validate_drawing` | 是 | 读图检查与工具返回；`errors`、`warnings`、`precision` 一并进入结果 |
| `check_drawing_feasibility` | `cad_construction.execute_construction_plan`、`cad_construction_interpreter`、HTTP / Agent CAD 出口 | 是 | 正式构造与候选交付门禁；长度、边界、拓扑均在此汇总 |
| `validate_explicit_composition` | `cad_construction_interpreter`、`cad_requirement_ledger` | 是 | 结构契约门禁；失败抛 `StructureContractError`，需求账本记录未验证 |
| `assemble_closed_boundary` | `cad_repetition_acceptance`、旧兼容调用者 | 是（齿形重复性） | Phase 4 只返回 `polygons[0]`，证据不传播；P4-R 新增 `measure_closed_boundary` 作为证据路径 |
| `verify_path_relations` | `cad_construction_interpreter` 路径关系校验 | 是 | 未认证曲线关系直接抛 `curve_precision_unverified` |
| `classify_profile` | 语义分派、意图路由、候选排序 | 否（不是数学验收） | 返回 `precision.is_acceptance_evidence=False`；`buffer(0)` 仅诊断修复 |
| `measure_geometry` | 语义验收、尺寸/形状测量 | 是 | 精确复合尺寸改用 `exact_bounds`，不再由 64 段预览决定 |
| `outline_points_with_evidence` | `cad_requirement_binding._outline_binding`、`cad_semantic_acceptance` | 是 | 轮廓点未认证时 `_record_unverified`，不冒充通过 |

#### 14.1.2 审计发现与实际影响

1. `curve_preview_is_acceptance_evidence=False` 在原实现中只是声明。`self_intersection_count` 包含预览自交，但 `path_self_intersection_count` 把非复合曲线排除，`ok` 只消费后者。实际影响不是“预览导致误拒”，而是**真实闭合样条自交被 `ok=True` 错误接受**；冻结基线之外新增的 `test_spline_diagnostics_preserve_points_and_do_not_override_explicit_degree` 失败即由该错误接受触发。
2. `check_drawing_feasibility` 的 `printing_length` 与 `calculate_geometry_bounds` 曾读取显示预览；本轮分别改为 `measure_exact_composite` 与 `cad_construction.construction_geometry_bounds`，精确复合尺寸不再受预览影响。
3. `assemble_closed_boundary` 成功路径只返回 `polygons[0]`，`verification` 只在失败 details；`cad_repetition_acceptance` 只拿到 Polygon，无法知道误差等级。该问题在 14.2 修复。
4. `sample_exact_composite` 的 `samples_per_curve=512` 被 `max(2, min(500, ...))` 钳制为 500，返回 501 点 / 500 段；固定 500 段对大半径圆弧的弦高约 `0.3046 mm`，不满足本轮 `0.05 mm` 的测量目标，不能标记为 certified 或 bounded。
5. `exact_shape_points` 默认 64 段、`cad_semantic_dispatch._outline_points` 与 `cad_structure_contract._points` 曾把该采样轮廓直接用于精确复合分类/结构判断；`classify_profile` 的 `poly.buffer(0)` 仍可间接影响分类结果。该问题在 14.4 修复。

#### 14.1.3 四级验收区分

| 等级 | 含义 | 典型来源 | 能否作为正式验收证据 |
|---|---|---|---|
| `exact` / `exact_vertices` | 精确成员或精确顶点，误差为 0 | 直线端点、普通 polyline 顶点、精确复合的成员参数与 `exact_bounds` | 是，限其声明范围 |
| `bounded_measurement` | 有明确上界的测量，误差界随结果一起传播 | 圆弧解析弦高、Bezier/B-spline 二阶导弦高界、认证精确成员采样 | 是，但只能支持误差界覆盖的结论；近切触小于 `topology_uncertainty_mm` 时不认证 |
| `sampled_diagnostic` | 固定参数采样，无误差上界 | 64 段显示预览、`sample_exact_composite(512)` 兼容路径 | 否，只用于诊断、意图路由、候选排序 |
| `unsupported` / `unverified` | 类型不支持或证据不足 | 自由曲线进入直线多边形、认证预算失败、缺误差界 | 否；用户要求该属性时必须 fail-closed，未要求时不得新增无理由拒绝 |

`precision.field_evidence` 对每个拓扑字段给出 `exact` / `sampled` / `fail_closed` 以及 `acceptance` 布尔值；`precision.ok_semantics` 明确 `ok=True` 是“未发现阻塞证据”的拒绝门，不是对未证明曲线拓扑的证书。

### 14.2 P4-R02：成功路径的精度证据传播

`cad_path_relation_acceptance` 新增：

- `ClosedBoundaryMeasurement`：携带 `polygon`、`verification`、`precision`、`geometry_ids`、`tolerance_mm`、`certified`、`verification_level` 与 `evidence()`；
- `measure_closed_boundary(geometries, tolerance_mm=0.5)`：成功路径返回完整测量证据；
- `assemble_closed_boundary`：保留原签名并只返回 `.polygon`，避免破坏旧调用者；
- `_boundary_points_mm_with_evidence`：返回点与证据；`_boundary_points_mm` 仅作旧标签兼容包装（`arc_chord_tessellation` → `bounded_arc_tessellation`，`certified_exact_member_sampling` → `bounded_exact_member_sampling`）。

消费侧：

- `cad_repetition_acceptance` 齿形分支改用 `measure_closed_boundary`；`certified=False` 抛 `StructureContractError("tooth_boundary_precision")`，不再用未认证 Polygon 做正式重复性验收；
- 径向容差从 `0.5 mm` 扣减 `position_error_bound_mm`，齿顶角宽再扣减由位置误差传播出的角度误差，齿根半径同样扣减；旋转关系改为齿顶起始角重复认证，Shapely 离散 Hausdorff 只作诊断，测量 Polygon 只用于面积/边界计算，原始 CAD 几何仍是身份与变换的权威；
- `agent_skills` 的 `precision.field_evidence` 与 `cad_repetition_acceptance` 的 check 均写入 `precision`；
- `verify_path_relations` 对未认证的精确复合/圆弧直接抛 `curve_precision_unverified`，错误 details 带 `precision`，不再“测了就算通过”。

对直线、圆弧、精确复合与无法认证的曲线分别验证成功、失败与证据不足路径：直线返回 `exact_vertices`；圆弧与精确复合返回 `bounded_measurement`；认证预算失败或类型不支持返回 `unsupported` / `unverified` 并按调用场景 fail-closed；显示预览永不进入 `certified=True`。

### 14.3 P4-R03：固定采样与有界误差

#### 14.3.1 固定采样的真实行为

`sample_exact_composite` 仍是预览兼容 API：

- `samples_per_curve` 被钳制到 `[2, 500]`；调用 512 实际为 500 段；
- 无按几何参数或验收容差推导的误差上界；
- 因此 `exact_shape_points_with_evidence` 在不传 `max_chord_error_mm` 时把它标为 `fixed_parameter_sampling`、`certified=False`、`verification_level=sampled_diagnostic`、`acceptance_scope=classification_only`；
- 该路径不得作为精确拓扑的单独验收证据。

#### 14.3.2 认证采样的误差界

新增 `CERTIFIED_SAMPLE_PIECE_CAP=20000`、`SamplingBudgetExceeded`、`sample_exact_segment_certified`、`sample_exact_composite_certified`。

- 直线：端点精确，位置/长度/面积误差均为 0。
- 圆弧：设半径 \(R\)、扫角 \(\Delta\)、分段数 \(n\)，弦高上界
  \[
  h \le R\left(1-\cos\frac{\Delta}{2n}\right),
  \]
  长度误差上界
  \[
  e_L \le \frac{R\Delta^3}{24n^2},
  \]
  面积误差上界
  \[
  e_A \le \frac{R^2\Delta^3}{12n^2}.
  \]
- Bezier：用二阶差分上界 \(M=n(n-1)\max|\Delta^2P|\)，弦高 \(h\le M/(8n^2)\)；长度与面积误差返回 `None`，不伪造上界。
- B-spline：用 `derivative(2).c` 控制点范数乘参数跨度平方作为二阶导上界，弦高同样用 \(M/(8n^2)\)；长度与面积误差返回 `None`。
- 分段数超过 20000 抛 `SamplingBudgetExceeded`，不得静默降级。
- 证据字段包含 `certified`、`exact_length`、`exact_area`、`chord_height_bound_mm`、`length_error_bound_mm`、`area_error_bound_mm2`、`topology_uncertainty_mm`、`scope`。

数值稳定性收口：原实现用 `acos(1 - h/R)` 求圆弧弦步长，当 `h/R` 小于约 `1e-16` 时 `1 - h/R` 舍入为 1，步长变为 0 并触发除零，而不是按预算失败关闭。现改为等价恒等式 `step = 4·asin(√(h/(2R)))`，认证采样在步长下溢时抛 `SamplingBudgetExceeded`，闭合边界剖分在同类下溢时抛 `TopologyPrecisionError`，两者都不再可能静默生成错误段数。新增 `test_certified_sampling_budget_is_explicit` 以 `R=1e9 mm`、`tol=1e-9 mm` 锁定“超预算显式失败”而非崩溃或降级。

明确区分：弦高或位置误差、长度误差、面积误差、相交/包含关系的不确定性分别报告。弦高界不能证明长度或面积结论；对 Bezier/B-spline 没有长度/面积上界时，对应字段为 `None`，不能读取为 0。

#### 14.3.3 实测结果

| 场景 | 结果 |
|---|---|
| `R=1e9 mm`、`sweep=1°`、`tol=0.05 mm`，认证采样 | 873 段；弦高上界 `0.04996159042036652 mm`；长度误差上界 `0.00029066475481883574 mm`；面积误差上界 `581329.5096376716 mm²`；`certified=True` |
| 同一圆弧走 `sample_exact_composite(512)` | 501 点 / 500 段；按 500 段计算弦高约 `0.3046 mm`，无认证上界 |
| 同一圆弧走 `sample_exact_composite_certified` | 874 点 / 873 段；`members[0].piece_count=873` |
| 单位圆精确复合（两条 180° 弧） | 认证采样 316 点；位置误差 `0.04941877859143684 mm`；长度误差 `0.10350330035350844 mm`；精确面积 `3141592.653589793 mm²` |
| 圆 `R=1000 mm` 的 `measure_closed_boundary` | 315 段；位置误差 `0.04973304405697654 mm`；长度误差 `0.10416150728243828 mm`；面积误差 `208.32301456487656 mm²`；`certified=True`，`verification_level=bounded_measurement` |
| 两圆半径 1000 mm、圆心距 2000.01 mm（间隙 0.01 mm） | 单边界位置误差约 `0.0497 mm` > 间隙；关系不可认证 |

### 14.4 P4-R04：精确成员采样的语义消费

- `cad_semantic_dispatch._outline_points_with_evidence`：精确复合使用 `exact_shape_points_with_evidence(max_chord_error_mm=0.05)`；`_closed_outline_with_evidence` 的面积排序使用 `exact_composite_facts.area_mm2`，不再用采样面积排序。
- `cad_semantic_dispatch._closed_outline_with_evidence`：精确复合面积只写 `area_certified=True`、`area_error_bound_mm2=0.0`、`area_scope="area_only"`，不再用面积认证覆盖采样点 `certified`；普通多边形同样改为 `area_certified`；返回 `selection_scope="area_only"`。`heart_features` 仅在采样点 `certified=True` 且 `position_error_bound_mm` 非空时启用特征内缩，内缩量为 `bound / min(width,height)`。
- `cad_structure_contract._points_with_evidence`：精确复合认证采样并返回 `position_error_bound_mm`；普通 polyline 标 `exact`；爱心命名组件缺误差界或未认证时抛 `heart_shape_precision`，通过时返回 `shape_evidence`。
- `cad_geometric_predicates.outline_points_with_evidence`：精确复合认证采样；`measure_geometry` 用 `exact_bounds` 覆盖 `bounds` / `width_mm` / `height_mm` / `center_mm`，`precision.bounds_method=exact_member_extents`；`heart_outline_measure` 仅在 `feature_status` 以 `verified` 开头时返回 `verified`，否则 `failed` / `unverified`。
- `cad_requirement_binding._outline_binding`：轮廓点证据未认证时 `_record_unverified` 并返回“轮廓点的测量精度无法认证，不能作为正式验收证据”；`bounds` 使用 `exact_bounds`。
- `cad_semantic_acceptance`：单几何目标返回 `(points, outline_precision)`，`entry.outline_precision` 随语义验收结果传播。
- `classify_profile`：`precision.is_acceptance_evidence=False`、`purpose=intent_routing_and_candidate_ranking_only`、`validity_repair=buffer_0_diagnostic_only`；保留启发式分类能力，但分类成功不再被读作用户尺寸/形状要求已验证。
- `cad_structure_contract._frame` 仍用采样点识别矩形，但其结果只用于框架/方向候选；精确复合的正式尺寸改由 `exact_bounds` 决定，采样不进入尺寸验收。

### 14.5 新增独立测试

`backend/tests/test_cad_phase4r_precision.py`：17 tests，使用独立数学规格，不读取正式保留集与 Oracle。覆盖：

1. 大半径固定采样误差增大，认证采样给出解析上界；
2. 小间隙/近切触不可认证；
3. 弦高满足但长度/面积误差仍需单独报告；
4. 精确成员正确、预览数据错误；
5. 预览正确、精确成员自交；
6. 曲线拓扑不可认证时不产生虚假已验证证据；
7. 用户未要求拓扑属性时不新增无意义拒绝；
8. 正确圆、圆弧、精确复合不非预期回退；
9. 真实文生 CAD 生产入口与正式交付门禁；
10. 文修 CAD 非目标对象保护与来源身份保持；
11. 极端容差触发采样预算时显式失败，不除零、不静默降级；
12. Bezier 只证明弦高/位置上界，长度与面积误差保持 `None`。

另有一个显式混淆矩阵测试，统计正确接受、正确拒绝、错误接受、误拒与能力限制；拒绝不被自动计为成功。新增的 `test_high_resolution_confirmed_curve_self_intersection_fails_closed` 锁定“64 段仅诊断、2048 段复核确认后才拒绝”的行为，避免以采样诊断一票否决所有曲线，也避免真实自交被放行。

### 14.6 回归结果

| 套件 | 结果 |
|---|---|
| Phase 4-R 新测试 | `17 passed`（2.18s） |
| Phase 4 原 27 项 + path relation + repetition + 新 17 项 | `70 passed`（3.01s） |
| semantic + repetition | `90 passed` |
| semantic + requirement binding | `96 passed` |
| requirement proof 系列 | `91 passed` |
| 42 文件 CAD 门禁（Phase 4-R 初次交付） | `723 passed / 8 skipped / 0 failed`（171.34s） |
| 43 文件 CAD 门禁（含 7 项消费端测试） | `730 passed / 8 skipped / 0 failed`（198.77s） |
| 消费端定向组合（consumer + path + repetition） | `32 passed` |
| 消费端 + semantic + requirement binding + proof | `155 passed`（第 7 项测试加入前）；consumer + semantic `86 passed`（加入后） |
| B4 + B4-R 原生（最终代码 HEAD） | `49 passed`（41.15s） |
| 旧 PlaneGCS/SolveSpace（最终代码 HEAD） | `71 passed / 1 skipped`（64.48s） |
| D1/B3（最终代码 HEAD） | `36 passed`（59.26s） |
| 全量离线回归（最终代码 HEAD） | `9 failed / 2523 passed / 36 skipped / 62 subtests passed`（676.60s） |

冻结对照仍为 `9 failed / 2499 passed / 36 skipped / 62 subtests passed`。Phase 4-R 初次交付新增 17 项、消费端复核新增 7 项，共 `+24 passed`，与 `2499 → 2523` 一致；失败 node id 集合与冻结的 9 项逐项比较后完全一致，`new_failures=0`、`missing_expected_failures=0`、`failure_set=IDENTICAL_FAILURE_SET`。没有降低容差、削弱断言、隐藏回归或新增跳过；36 项 skip 与冻结基线一致。证据为 `phase4r_consumer_full3.txt` / `.xml` 与 `baseline_fail.txt` / `final_fail.txt` 的差集比较。

### 14.7 当前仍不支持的精确曲线能力

1. 未实现通用精确曲线布尔、曲线偏移、曲线面积并集；
2. OCP 未激活，D1/B3 仍是精确曲线成员的权威来源；
3. Bezier/B-spline 只有弦高/位置上界，没有经过证明的长度/面积上界，对应字段返回 `None`；
4. 认证采样受 `CERTIFIED_SAMPLE_PIECE_CAP=20000` 限制，超预算抛 `SamplingBudgetExceeded`，不静默降级；
5. 预览曲线自交的 2048 段复核仍是采样拒绝，不是精确证明；`confirmed_curve_self_intersection_count` 明确 `acceptance=False`、`rejection=True`；
6. 小于 `topology_uncertainty_mm` 的间隙、相切、包含关系不认证；
7. `classify_profile` 的 `buffer(0)` 仅诊断，不修改图纸；
8. `mirror_symmetry` 现在使用均匀采样加 1-Lipschitz 余量给出连续 Hausdorff 上界；旧的 `_segment_set_hausdorff` 五点采样函数保留但无生产调用，离散值只可作为诊断；
9. 大图纸性能/空间索引未做基准。

### 14.8 合并前五项精度消费端复核

主控裁决为 `PHASE4_ARCHITECTURE_ACCEPTED / PRECISION_CONSUMER_CHECK_REQUIRED / CONDITIONAL_MERGE_AUTHORIZED / MODEL_FROZEN / DEPLOY_NO_GO`。本轮没有新增底层几何能力，只审计正式生产消费者，并修复已经确认会把“证据不足”误判为“通过”的接受路径。审计顺序是：先只读追踪生产调用链，再执行最小独立数学测试，最后才改代码。

| 检查项 | 审计结论 | 最小修复 | 独立证据 |
|---|---|---|---|
| 1. 齿顶角宽的位置→角度传播 | 原齿形分支把角宽固定为 `.05°`，没有消费采样位置误差；旋转重复关系把 Shapely 离散 `hausdorff_distance` 当作正式通过依据，并用 `max(0.0, .5 - 2*bound)` 把预算不足压成零 | 新增 `_angular_error_bound_deg`：两个采样方向的误差上界为 `2b`，角度上界取 `2*asin(min(1, 2b/(R-2b)))`，`R<=2b` 返回 180° 并失败；齿顶角容差改为 `.05 - angular_margin`，预算耗尽抛 `tooth_boundary_precision_budget` / `tooth_angle_precision_budget`；旋转关系改为按 `360/count` 检查相邻齿顶起始角重复，Shapely 值只保留为 `discrete_hausdorff_mm` 诊断字段，标注 `hausdorff_role=diagnostic_only_not_continuous_bound` | 测试 1、2；0.2 mm 位置界下 15.01° 齿宽失败，0.5 mm 位置界因预算耗尽失败；旋转 check 的 `method=tooth_start_angle_repetition`，不再以离散 Hausdorff 作为通过条件 |
| 2. 旋转重复 / 离散 Hausdorff | 离散 Hausdorff 不是连续集合距离的上界，不能无条件支撑正式验收；同一问题也存在于 `mirror_symmetry` 的五点采样 | 旋转关系改用角度重复认证（见第 1 项）。`_segment_set_hausdorff_bounds` 先用五点采样得到下界，若下界已超容差直接失败；否则按 `delta=2*(tolerance-lower)-1e-12` 均匀采样，利用距离函数 1-Lipschitz 性质返回 `max_sampled + delta/2` 作为连续上界；采样预算 250,000 次，超预算返回 `upper=None` / `unverified`。旧 `_segment_set_hausdorff` 保留但已无生产调用 | 测试 5：`mirror_symmetry` 返回 `uniform_sampling_with_lipschitz_margin`，`max_error_mm <= .5`；预算不足或离散值超容差均不返回 `verified` |
| 3. 闭合边界端点吸附 | `measure_closed_boundary` 会把 `<= tolerance` 的端点吸附到已有节点，但原实现不记录位移；直线/普通折线仍写 `position_error_bound_mm=0.0`、`verification_level="exact"`；关系检查用固定 `.0005 m` 阈值，没有扣减双方误差 | 记录每个端点吸附位移，聚合 `position_error_bound_mm = max(采样位置界) + max(吸附位移)`，`topology_uncertainty_mm` 同样计入吸附；存在吸附时 `length_error_bound_mm`、`area_error_bound_mm2` 返回 `None`，`verification_level` 不得为 `exact`；新增 `position_certified`、`length_certified`、`area_certified`，`certified` 明确只表示位置认证；`position_known` 防御任一 item 缺位置界时不得 `certified=True`。`verify_path_relations` 的端点连接、外圆连接、不超出外圆、经过圆心、小圆与分割线间隙全部扣减双方位置/拓扑误差，预算不足直接失败 | 测试 3、4：0.2 mm 吸附必须进入位置界，且长度界为 `None`、等级不为 `exact`；双方各 0.6 mm 位置界时端点连接预算不足必须抛“精度预算” |
| 4. 曲线近切触、相交、间隙、包含 | 原关系判定使用固定阈值，没有把双方误差和适用范围带入判定；只在报告里声明不确定性不足以避免错误接受 | `verify_path_relations` 的每个关系比较都使用双方 `position_error_bound_mm` 与 `topology_uncertainty_mm`；结果 `precision` 输出位置界、拓扑不确定度（mm/m）并声明“关系比较使用双方误差”；小于 `topology_uncertainty_mm` 的间隙不认证；精确曲线未认证时返回 `unverified/unsupported`，不冒充通过 | 测试 4 及既有 path relation 套件；43 文件 CAD 门禁 `730 passed`；没有把未认证曲线关系计为成功 |
| 5. `certified=True` 的语义范围 | `_closed_outline_with_evidence` 对精确复合轮廓写 `certified=True` 表示精确面积，并通过 `{**evidence, **selection}` 覆盖采样证据的 `certified`，可能被下游误读为所有几何/拓扑/长度/面积属性均已认证；拒绝的精确复合面积仍可能写 `area_certified=True` | 精确复合面积改写 `area_certified=True`、`area_error_bound_mm2=0.0`、`area_scope="area_only"`，不再写总 `certified=True`；最终 `certified` 来自采样点证据；`facts.status != "accepted"` 时 `area_certified=False`、`area_error_bound_mm2=None`、`verification_level="unsupported"`；普通多边形同样改为 `area_certified`；返回增加 `selection_scope="area_only"`。爱心特征要求 `outline_evidence["certified"] is True` 且位置界非空；`cad_structure_contract`、`cad_semantic_acceptance`、`cad_requirement_binding` 的镜像/闭合/尺寸判定均扣减位置界，预算不足返回 `unverified` 或显式失败 | 测试 6、7：拒绝的精确复合面积必须 `area_certified=False`、长度/面积界为 `None`；面积认证不得覆盖点认证，`selection_scope="area_only"`；consumer + semantic `86 passed` |

极端误差预算检查：原先 `max(0, tolerance-error_bound)` 的写法已在齿形、爱心、路径关系、轮廓尺寸/对称/闭合等生产判定中移除。预算不足以覆盖误差上界时，代码走显式异常或 `unverified`，不再把剩余容差压成 0 后接受“恰好相等”的离散值。

`certified=True` 的剩余语义已按消费者拆分：位置认证看 `position_certified` / 位置界，长度认证看 `length_certified` 且长度界非空，面积认证看 `area_certified` 且面积界非空；采样点证据的 `certified` 不再被面积选择覆盖。未认证的长度、面积、拓扑关系继续返回 `None` / `unverified`，不要求本轮补齐通用精确曲线布尔、偏移或面积并集。

新增 `backend/tests/test_cad_phase4r_consumer_gate.py` 共 7 tests，已加入 `.github/workflows/release-test-01-regression.yml` 的 CAD 门禁列表。测试均为独立数学规格：15.01° 齿宽在 0.2 mm 位置界下必须失败、0.5 mm 必须耗尽预算；旋转关系必须使用角度重复且 Hausdorff 仅诊断；0.2 mm 端点吸附必须计入闭合边界；双方 0.6 mm 位置界必须拒绝端点连接；镜像对称必须返回连续上界；拒绝的精确复合面积不得认证；面积认证不得覆盖点认证。

> 14.8 第 1、2 项中“以齿顶起始角间隔作为旋转重复关系”的结论已被 14.9 取代。该角度条件仍保留为补充检查，但不再决定完整齿形是否具有旋转重复性。

### 14.9 旋转重复语义与共同中心收口

主控裁决为 `PRECISION_CONSUMER_REVIEW_PARTIAL_PASS / ROTATIONAL_SEMANTICS_REGRESSION_RISK / MERGE_HOLD / MODEL_FROZEN / DEPLOY_NO_GO`。14.8 的大部分消费端修复被接受；本轮只收口两项：完整轮廓旋转重复关系被缩减为齿顶起始角间隔，以及测量质心误差被未证明地当作不超过位置误差。未重开底层几何研发，未新增第二套距离算法，未激活 OCP，未改变默认求解器或 graph flag。

**独立数学反例（8 齿，真实生产入口）**

几何为外径 2000 mm、齿根圆 1500 mm、每齿齿顶角宽 15°、齿顶起始角间隔 45°，相邻齿根半径交替 750 mm / 870 mm；闭合、中心对称、无自交。修复前后均通过 `verify_repetition_requirements` 生产入口，不 mock 验收结论。

| 阶段 | 结果 | 关键测量 |
|---|---|---|
| 修复前 | `ACCEPTED partial`，旋转 check `status=passed` | `method=tooth_start_angle_repetition`；8 个起始角间隔均为 45°；离散 Shapely Hausdorff `120.04431497083407 mm` 仅诊断 |
| 修复后 | `REJECTED`，抛 `重复结构验收失败：齿形完整轮廓旋转重复关系` | `method=full_outline_continuous_hausdorff_rotation`；连续下界 `120.04431497083404 mm`；剩余预算 `0.4107575002243955 mm`；`hausdorff_bound_method=sampled_lower_exceeds_tolerance` |

修复前的结果证明：齿顶起始角等距是必要条件但不充分；该反例的局部齿根相差 120 mm，却因所有齿顶起始角都等距而被接受。

**最小修复**

1. 齿形分支仍先由 `measure_closed_boundary` 取得认证 Polygon 和位置误差界，再执行外径、齿顶宽、齿根圆和数量检查。
2. 完整闭合外环拆成 segment 集合，绕共同中心按 `360/齿数` 旋转，直接调用现有 `_segment_set_hausdorff_bounds` 做双向连续 Hausdorff 上界比较；没有新增第二套重复距离算法。采样间距、1-Lipschitz 余量和 250,000 次采样上限沿用现有实现。
3. 齿顶起始角等距改名为“齿顶起始角等距（补充）”，只作为独立补充检查；完整轮廓旋转 check 名称为“齿形旋转重复关系”，方法标记为 `full_outline_continuous_hausdorff_rotation`，不再输出离散 Hausdorff 作为通过条件。
4. 预算不足时返回整体 `status=unverified` 与 `unknown_requirements`，不标记完整要求 `passed`；连续下界已超预算时抛明确失败；连续上界无法在采样预算内取得时同样返回 `unverified`。

**共同中心的权威分级**

主控明确两点：轮廓位置误差上界不能直接推出凸包顶点均值误差上界；解析圆弧中心存在非零离散度时，也不能无条件声明它们具有完全相同的精确中心。因此 `tooth_boundary_requirements` 只解析“齿轮中心 / 齿形中心 / 共同中心 (x,y)”，不把普通“圆心 (x,y)”当作齿形中心，并按证据等级输出：

| 等级 | `center_source` | `center_status` | `center_error_bound_mm` | 语义 |
|---|---|---|---|---|
| 用户显式指定 | `user_specified_center` | `user_specified` | `0.0` | 用户给出的中心，作为精确约束 |
| 已证明的解析共同中心 | `outer_arc_centers_exact` | `proven_analytic_common_center` | `0.0` | 至少两个外径圆弧，圆心离散度 \(s\le10^{-9}\) mm |
| 测量候选中心（圆弧均值） | `outer_arc_centers_mean_candidate` | `candidate_measured_center` | `None` | 圆弧中心存在非零离散度，只作为待验证候选 |
| 测量候选中心（凸包顶点均值） | `outer_tip_vertex_mean_candidate` | `candidate_measured_center` | `None` | 无可用解析圆弧；不声明其偏离真实中心的误差界 |

候选中心只作为当前旋转假设的精确参考点，用于认证完整轮廓绕该点的旋转关系及相关径向尺寸；报告和测量字段均不得把它写成已证明的理论中心。候选中心偏离理论中心的误差不进入距离传播，距离传播量取
\[
E=2b
\]
其中 \(b\) 为轮廓位置界，覆盖测量轮廓与旋转后轮廓两侧的位置误差。中心不额外进入 \(E\)，也不冒充真实理论中心。径向容差保持 \(0.5-2b\)，旋转预算为 \(B_{rot}=0.5-E\)；\(B_{rot}<0\) 时在径向检查阶段返回 `radial_precision_budget_exhausted`。

**三态距离判定**

设真实容差 \(\varepsilon=0.5\) mm、合并传播量 \(E\)、连续距离下界 \(L\)、上界 \(U\)：

- \(U+E\le\varepsilon\)：`verified`；
- \(L-E>\varepsilon\)：`failed`；
- 其他情形：`unverified`。

`hausdorff_upper_bound_mm=None` 不再自动抛失败。只有 \(L-E>\varepsilon\) 才抛“齿形完整轮廓旋转重复关系”；上界不可得时返回 `unverified`，并按原因区分 `continuous_rotation_sampling_budget_exceeded` 与 `continuous_rotation_distance_unresolved`。测量字段新增 `center_status`、`propagation_error_mm`、`distance_epsilon_mm`、`three_state_verdict`、`three_state_rule`，保留 `center_error_bound_mm`、`remaining_budget_mm`、`hausdorff_lower_bound_mm`、`hausdorff_upper_bound_mm`、`hausdorff_bound_method`、`evaluation_count`。

齿顶角宽是补充检查，不取代完整轮廓。其角度余量按 \(2b\) 保守计算，并在测量中标记 `angular_margin_basis=outline_position_bound_plus_candidate_center_uncertainty`；这只是保守误差配额，不表示候选中心具有该误差界。角度容差仍为 \(0.05^\circ-\text{margin}\)，没有放宽原容差，15.03° 错误齿宽仍被拒绝。

**最小测试矩阵**

`backend/tests/test_cad_phase4r_rotational_semantics.py` 扩展为 9 tests，并同步消费端门禁中 2 项旧断言。

| 用例 | 几何 | 断言 |
|---|---|---|
| A | 8 齿、齿根均为 750 mm 的精确闭合折线轮廓 | 完整轮廓旋转 `verified`，连续下界小于 0.01 mm，上界加传播量不超过容差 |
| B | 主控反例：齿顶等角、齿根交替 750/870 mm | `failed`；连续下界 120.044 mm，\(L-E>\varepsilon\) |
| C | 齿顶与最小齿根均相同，仅一侧齿根增加 900 mm 径向凸点 | `failed`，拒绝原因为完整轮廓旋转关系 |
| D | 精确折线轮廓配 0.05 mm 有界测量证据 | `verified`；候选中心不冒充理论中心，`center_error_bound_mm=None` |
| E | 同一轮廓配 0.26 mm 位置界 | `unverified`、`radial_precision_budget_exhausted`，不产生错误接受 |
| F | 原有合法齿形镜像对称 | 镜像对称仍 `verified`，无回退 |
| G | 0.52 mm 齿侧偏差 + 0.1 mm 传播 | 落入 \(L-E\le\varepsilon<U+E\) 的中间带，返回 `unverified`、`continuous_rotation_distance_unresolved`，不判 `failed` |
| H | 用户显式写“齿轮中心 (0,0)” | `center_source=user_specified_center`、`center_status=user_specified`、误差界 0 |
| I | 外径圆弧中心存在 ±0.02 mm 非零离散度 | 只标 `outer_arc_centers_mean_candidate` / `candidate_measured_center`，不声称精确共同中心 |

**回归与门禁**

| 项 | 结果 |
|---|---|
| 定向组合（解释器 1 + 重复验收 + 消费端 7 + 旋转 9） | `28 passed / 0 failed`，19.50s |
| 旋转语义单套件 | `9 passed`，5.85s |
| 44 文件 CAD 门禁（新增 9 tests） | `739 passed / 8 skipped / 0 failed`，223.80s |
| B4 + B4-R 原生 | `49 passed`，43.88s |
| 旧 PlaneGCS/SolveSpace（graph off，原生二进制可用） | `71 passed / 1 skipped`，71.55s |
| D1/B3 精确曲线 | `36 passed`，64.60s |
| 全量离线回归 | 见 14.11 |
| 冻结失败集合 | 9 项 node id 与基线逐项一致，`new_failures=0`，`missing_expected_failures=0` |

没有修复、跳过、降低容差或削弱冻结失败断言。完整旋转语义、原 0.5 mm 容差和 9 齿反例拒绝行为均未退化。

### 14.10 上一轮（08e75de）最终 HEAD、Tree、Diff 与 CI

| 项 | 值 |
|---|---|
| 固定 main | `89f2e9a360f9b24d26d9d9a869f8c92e5b50d0da` |
| 固定 main tree | `81c0b359e944c4d7a6cd890de3bc168b9069cdae` |
| 上一轮候选 HEAD | `17264148c8b07e11d6790c602abebce4832a6863` |
| 上一轮候选 tree | `65517572ff79c235bbfd50397dcacf6337af5c8d` |
| 本轮代码 HEAD | `08e75de15b5e1d7282c5ed28e2919a1690e761fd` |
| 本轮代码 tree | `9fda65bc3d0c84503fce189e606c11299d876c7a` |
| 相对上一轮候选的最小 diff | 17 个文件，`+1,496/−41`；生产代码 1 个文件 `+133/−27`，测试 2 个文件 `+191/−14`，工作流 `+1`，证据 14 个文件；无临时脚本进入提交 |
| 本轮 CI | run #101 `https://github.com/CYG66/xikao1_-app/actions/runs/46591660047`，HEAD `08e75de`，`completed/success`，约 4m04s，9/9 job 成功 |
| CAD 门禁 job | `https://github.com/CYG66/xikao1_-app/actions/runs/46591660047/job/142450932638` |
| 原生门禁 job | `https://github.com/CYG66/xikao1_-app/actions/runs/46591660047/job/142450932646` |
| 离线回归 job | `https://github.com/CYG66/xikao1_-app/actions/runs/46591660047/job/142450932649` |
| 报告 diff job | `https://github.com/CYG66/xikao1_-app/actions/runs/46591660047/job/142452181531` |
| 最终状态 | `ROTATIONAL_SEMANTICS_RESTORED / PRECISION_CONSUMER_VERIFIED / WAIT_MASTER_FINAL_APPROVAL / MODEL_FROZEN / DEPLOY_NO_GO` |

保持 Draft PR #23，不转 Ready，不合并，不修改 main，不启动 Phase 5，不切换默认后端，不启用默认 graph flag，不激活 OCP，不调用真实大模型，不接触独立保留集及 Oracle。

### 14.11 证据口径最终收口（Phase 4 冻结前）

主控裁决为 `ROTATIONAL_SEMANTICS_ACCEPTED / PHASE4_CONDITIONAL_FINAL_APPROVAL / CORE_E2E_OFFLINE_NEXT / MODEL_FROZEN / DEPLOY_NO_GO`。本轮不再启动新的底层研发，只收口共同中心权威分级和三态距离判定。

**共同中心**：删除“轮廓位置误差上界可推出凸包顶点均值误差上界”的论证；候选中心不再声明 `center_error_bound_mm`。用户显式中心、已证明解析共同中心、测量候选中心三类的字段值和语义见 14.9 表格。候选中心直接作为旋转假设的参考点，旋转传播量固定为 \(E=2b\)，不把候选中心偏离理论中心的误差混入 \(E\)，也不把它写成理论中心。

**三态距离**：`U+E<=ε` 为 `verified`，`L-E>ε` 为 `failed`，其余为 `unverified`。`hausdorff_upper_bound_mm=None` 不再自动失败；只有下界扣减传播量后仍超容差才抛完整轮廓旋转失败。8 齿交替齿根反例仍被拒绝；0.52 mm 齿侧偏差加 0.1 mm 传播落入中间带，返回 `unverified` 而非 `failed`。

**测试与门禁**：

| 项 | 结果 |
|---|---|
| 定向组合 | `28 passed / 0 failed`，19.50s |
| 旋转语义 A–I | `9 passed`，5.85s |
| 44 文件 CAD 门禁 | `739 passed / 8 skipped / 0 failed`，223.80s，JUnit tests=747 |
| B4 + B4-R 原生 | `49 passed`，43.88s |
| 旧 PlaneGCS/SolveSpace（graph off） | `71 passed / 1 skipped`，71.55s |
| D1/B3 精确曲线 | `36 passed`，64.60s |
| 全量离线回归 | `9 failed / 2532 passed / 36 skipped / 62 subtests passed`，751.32s，JUnit tests=2639 |
| 冻结失败集合 | 9 项 node id 与 `phase4r_rot_baseline_fail.txt` `Compare-Object` 无差异，`IDENTICAL_FAILURE_SET`，`new_failures=0`、`missing_expected_failures=0` |
| 通过数变化 | 由冻结 `2529` 增至 `2532`，与旋转测试由 6 项增至 9 项一致 |

没有修复、跳过、降低容差或削弱冻结失败断言；完整旋转语义和原 0.5 mm 容差保持不变。最终提交、CI、合并与 main 验证记录见 14.12。

### 14.12 最终提交与合并前 CI

| 项 | 值 |
|---|---|
| 正式 main（未修改） | `89f2e9a360f9b24d26d9d9a869f8c92e5b50d0da`，tree `81c0b359e944c4d7a6cd890de3bc168b9069cdae` |
| 最终代码与测试 HEAD | `ea6482aa72f4c7a07d295b09ec41a3050c252d8d` |
| 最终代码与测试 tree | `ae555a9243acabe9b8d0cb99b024ed8cae9acfd4` |
| 相对上一轮候选的 diff | 18 files，`+483/−261`；生产代码 1 file，测试 2 files，报告/证据 15 files；无临时脚本进入提交 |
| CI run | `https://github.com/CYG66/xikao1_-app/actions/runs/46610106632`，HEAD `ea6482a`，`completed/success`，9/9 job 成功 |
| CAD 门禁 job | `142513092562` |
| 原生门禁 job | `142513092465` |
| 离线回归 job | `142513092432` |
| 报告 diff job | `142514268900` |
| 合并方式 | 正常 merge commit；禁止 squash、rebase、force push、直接修改 main |
| 合并前核对 | base 仍为 `89f2e9a`；候选 HEAD/tree/CI 与本节一致；无新增错误接受或明显回归 |
| 合并后关闭状态 | `PHASE4_INTEGRATED / TOPOLOGY_PRECISION_CLOSED_WITH_LIMITS / MODEL_FROZEN / DEPLOY_NO_GO` |

本节文档提交只更新报告与证据，不改变生产代码 tree；该 docs-only 提交的 CI 结果与合并后 main 验证记录写入同步清单第 74 节。

