# Phase 4 生产拓扑能力迁移最终报告

任务编号：`CAD-CORE-PRODUCTION-CLOSE-01 / PHASE-4`  
研发分支：`core/cad-phase4-topology`  
固定基线：`89f2e9a360f9b24d26d9d9a869f8c92e5b50d0da`，tree `81c0b359e944c4d7a6cd890de3bc168b9069cdae`  
报告状态：`PHASE4_CODE_READY / TOPOLOGY_OFFLINE_VERIFIED / MODEL_FROZEN / WAIT_MASTER_REVIEW / DEPLOY_NO_GO`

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
| 4.2 圆弧不使用多边形近似作为精确判断依据 | 条件关闭 | 精确复合与圆弧接触走 `exact_composite_facts` → `analyze_composite_segments`；`exact_polygon_facts` 对 arc/circle 直接拒绝；`assemble_closed_boundary` 的圆弧结果显式标记 `bounded_arc_tessellation`，精确复合标记 `bounded_exact_member_sampling`，只作有界容差测量，不宣称精确几何验收（残余限制见 9.1） |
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
| `cad_geometric_predicates._segment_set_hausdorff` | 五点采样 | 本轮不迁移；Shapely 默认 Hausdorff 与连续段集不等价 |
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
5. `cad_geometric_predicates._segment_set_hausdorff` 仍是五点采样，不是连续段集 Hausdorff；Shapely 默认 Hausdorff 也不等价，本轮未迁移。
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
