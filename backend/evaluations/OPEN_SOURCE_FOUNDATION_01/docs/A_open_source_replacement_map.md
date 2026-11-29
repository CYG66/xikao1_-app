# A 线：现有自研实现与开源替换映射表

- 基线：`origin/main c02d2a47b90d5d147f4fb2a3cbca983a9062cbf9`
- 核查范围：任务书点名的 21 个模块，AST 函数级盘点 + 关键调用路径人工阅读
- 原则：不新建第二套后端适配框架；优先复用现有 `cad_constraint_solver.py` 边界
- 说明：下表是**替换建议**，不是已经完成的生产替换。标记“完整替换”仅指该函数体可由成熟库实现承担，仍需通过生产回归与独立证明
- 兼容成本：L=仅导入/参数适配；M=需要 IR/对象转换；H=涉及持久化、拓扑、ABI 或编辑语义
- 风险：L=局部可回退；M=需要对照测试；H=可能改变几何语义或分发方式

## 1. 约束求解与原生子进程

| 现有模块 | 具体自研函数 | 现有能力 | 可替代开源接口 | 兼容成本 | 替换风险 | 建议 |
| --- | --- | --- | --- | --- | --- | --- |
| `cad_constraint_solver.py` | `solve_geometric_constraints` | 统一约束求解入口，选择 builtin/PlaneGCS/SolveSpace，求解后独立残差校验 | 保留为适配边界；内部调用 PlaneGCS `Sketch.solve` | L | L | 保留自研（适配层） |
| `cad_constraint_solver.py` | `_run_native_solver` | 原生后端独立子进程、超时和错误隔离 | 保留；子进程内改用 `planegcs_backend.solve_sketch` | M | M | 局部复用 |
| `cad_constraint_solver.py` | `_verify_native_scope` / `_constraint_residual` | 求解后按项目口径复核约束残差 | 不能用 `SolveStatus.Success` 替代；保留 | L | L | 保留自研 |
| `cad_constraint_solver.py` | `_apply_constraint` / `_translate` / `_rotate` / `_scale` | builtin 顺序几何变换 | 无直接等价物；作为无原生依赖回退保留 | L | L | 保留自研 |
| `native_constraint_worker.py` | `_planegcs_pair` | 每条约束创建一个局部 `Sketch`，只注册 target/reference | `planegcs.Sketch.add_point/add_line/add_circle/add_arc` + 一次 `solve()` | M | M | 完整替换（B 线已验证整草图方案） |
| `native_constraint_worker.py` | `_solvespace_pair` | SolveSpace 逐对求解子进程 | `slvs` 对应 API；本轮未做整草图实验 | H | H | 暂缓替换 |
| `native_constraint_worker.py` | `run` / `main` | 子进程 JSON 协议 | 保留协议，替换内部求解体 | L | L | 局部复用 |
| `cad_sketch_graph.py` | `build_sketch_graph` | 从构造计划建立草图依赖图 | `networkx.DiGraph/MultiGraph` 做连通分量、环、依赖排序 | L | L | 局部复用 |
| `cad_sketch_graph.py` | `evaluate_sketch_graph_candidates` / `_candidate_score` | 候选评分与筛选 | 保留业务评分；图遍历用 NetworkX | M | L | 保留自研（评分）+ 局部复用（图） |

## 2. 构造、曲线与预览

| 现有模块 | 具体自研函数 | 现有能力 | 可替代开源接口 | 兼容成本 | 替换风险 | 建议 |
| --- | --- | --- | --- | --- | --- | --- |
| `cad_construction.py` | `_bezier_point` | Bernstein/de Casteljau 求值 | `scipy.interpolate.BSpline`（Bezier 转 clamped B-spline） | L | L | 完整替换底层求值 |
| `cad_construction.py` | `_bspline_point` / `_clamped_uniform_knots` | 均匀 clamped B-spline 求值 | `scipy.interpolate.BSpline`；`scipy.interpolate.BPoly` 可用于分段多项式 | L | L | 完整替换底层求值 |
| `cad_construction.py` | `_sample_composite_path` / `_sample_composite_segment` | 复合路径统一采样为 polyline | 预览可用 SciPy 自适应采样；精确几何改用 OCP `Geom_TrimmedCurve`/`MakeWire` | H | H | 局部复用（预览）+ 精确路径替换 |
| `cad_construction.py` | `_maximum_composite_sampling_error` | 采样弦误差估计 | SciPy 求值 + 多探针/曲率上界；不能只用中点 | M | M | 局部复用 |
| `cad_construction.py` | `_composite_continuity` / `_segment_tangent` / `_vector_angle_degrees` | G0/G1 连续性 | OCP `GeomLProp_CLProps` 切线/曲率 + 项目语义判定 | M | M | 局部复用（测量）+ 保留自研（验收） |
| `cad_construction.py` | `AddCompositePathStep` 的 polyline 输出 | 复合路径持久化为采样折线 | 方案 A：精确子图元 + 逻辑对象聚合；方案 B：OCP Edge/Wire | H | H | 建议方案 A 做持久化，方案 B 做几何运算；不得把采样折线当精确曲线 |
| `arc_semantics.py` | `ArcSpec`、`resolve_arc`、`arc_bounds`、`angle_on_arc`、`arc_sweep_for_topology`、`rotate_arc_spec`、`reflect_arc_spec` | 圆弧方向/优劣弧/角度契约 | OCP `Geom_Circle`/`Geom_TrimmedCurve` 只提供几何；方向契约必须保留 | L | L | 保留自研（必须保留的语义层） |
| `drawing_store.py` | `_sample_spline` / `_basis_values` / `_clamped_knots` | 预览用 B-spline 采样 | `scipy.interpolate.BSpline` | L | L | 完整替换底层采样 |
| `drawing_store.py` | `_sample_circle` / `_sample_arc` / `_sample_ellipse` | 预览采样 | OCP 精确求值或 SciPy；预览允许采样 | M | L | 局部复用 |
| `drawing_store.py` | `_point` 的 `UNIT_CONVERSION_FACTOR=1000` | 预览坐标单位换算 | 不替换；必须统一 mm/m 口径 | L | M | 保留自研（单位契约） |
| `cad_topology_safety.py` | `_eval_bezier` / `_bspline_point` / `_spline_pieces` | 第二套曲线求值与分段 | `scipy.interpolate.BSpline` + `derivative()`；OCP `Geom_BSplineCurve` | M | M | 局部复用，消除重复求值 |
| `cad_topology_safety.py` | `arc_chord_height` / `arc_chord_count_for_tolerance` / `spline_residual_bound` | 曲线离散误差上界 | SciPy 自适应采样 + 解析曲率上界；OCP 可给精确弧长/包围盒 | M | M | 局部复用 |
| `cad_topology_safety.py` | `analyze_composite_segments` / `_search_pair` / `_analyze_self` | 自交、邻近、拓扑安全检查 | OCP `BRepAlgoAPI_Check`/`BRepAlgoAPI_Section` 做候选；项目语义层保留 | H | H | 局部复用（候选检测）+ 保留自研（判定） |
| `cad_geometric_predicates.py` | `measure_geometry` / `outline_points` / `_segment_set_hausdorff` | 面积、周长、Hausdorff 等语义测量 | `shapely.geometry.Polygon`、`shapely.hausdorff_distance`、`shapely.ops` | M | M | 局部复用（直线多边形）；圆弧/样条用 OCP |
| `cad_geometric_predicates.py` | `closure_measure` / `mirror_symmetry` / `heart_outline_measure` | 闭合、对称、形状语义验收 | Shapely 可做几何候选；最终语义必须保留 | H | H | 保留自研（验收） |
| `cad_parametric.py` | `expression` / `construction_expression_errors` | 参数表达式 DSL 与错误 | 保留；无开源等价物 | L | L | 保留自研 |
| `cad_parametric.py` | `sample_curve` | 参数曲线采样 | SciPy `BSpline`/`BPoly`；OCP 精确求值 | M | M | 局部复用 |
| `cad_parametric.py` | `verify_polar_requirements` | 极坐标需求证明 | 保留；不得用采样替代 | L | L | 保留自研 |
| `cad_curve_fit_acceptance.py` | `verify_astroid` / `verify_cardioid` / `residual` | 曲线拟合独立数学验收 | 保留为独立 oracle；不与生产共享同一实现 | L | L | 保留自研（独立验收） |

## 3. 残差、编辑与对象身份

| 现有模块 | 具体自研函数 | 现有能力 | 可替代开源接口 | 兼容成本 | 替换风险 | 建议 |
| --- | --- | --- | --- | --- | --- | --- |
| `construction_quality.py` | `analyze_construction_quality` | 构造质量与轮廓诊断 | 几何测量可用 Shapely/OCP；判定保留 | M | M | 保留自研（判定）+ 局部复用（测量） |
| `cad_residual_repair.py` | `build_residual_vector` / `collect_construction_error_residuals` / `collect_source_acceptance_residuals` | 残差采集与统一记录 | 保留；这是 P3 的核心证据链 | L | L | 保留自研 |
| `cad_residual_repair.py` | `repair_feedback` / `evaluate_residual_progress` / `repair_budget_state` | 修复决策、进度、预算 | 数值子问题可交 `scipy.optimize.least_squares`；决策保留 | M | M | 局部复用（优化器）+ 保留自研（决策） |
| `cad_selected_operations.py` | `apply_selected_operation` | 选中对象操作与范围 | 几何运算用 OCP；选择/权限保留 | H | H | 局部复用 |
| `incremental_cad.py` | `parse_incremental_edit` / `resolve_incremental_correction` / `_apply_constraint_edit` | 自然语言增量编辑解析 | 保留；无开源等价物 | L | L | 保留自研 |
| `incremental_cad.py` | `_resize_selected_geometry` / `edit_candidate_geometries` / `_edit_candidate_geometries` | 编辑候选生成与范围保护 | 精确重建用 OCP；候选/保护保留 | H | H | 局部复用（几何）+ 保留自研（保护） |
| `logical_topology.py` | `build_logical_object_diff` / `validate_logical_object_continuity` / `evolve_logical_graph_for_edit` | 逻辑对象图、身份连续性、编辑范围 | `networkx` 做图遍历/环检测/影响范围；身份契约保留 | M | M | 局部复用（图算法）+ 保留自研（身份） |
| `logical_topology.py` | `_validate_spatial_relation` / `_contains` / `_overlap` | 空间关系校验 | Shapely `contains/intersects`；拓扑语义保留 | M | M | 局部复用 |
| `geometry_identity.py` | `normalize_geometry_identity` / `validate_identity_continuity` | 稳定图元身份 | 保留；不能用 OCCT TShape/索引替代 | L | L | 保留自研（必须保留） |

## 4. 交换、持久化与知识检索

| 现有模块 | 具体自研函数 | 现有能力 | 可替代开源接口 | 兼容成本 | 替换风险 | 建议 |
| --- | --- | --- | --- | --- | --- | --- |
| `cad_import.py` | `parse_dxf` / `export_dxf` / `inspect_dxf_layers` | DXF 读写、图层检查 | `ezdxf` 已有集成，继续深化 | L | M | 局部复用（深化 ezdxf） |
| `cad_import.py` | `bulge_arc` | LWPOLYLINE bulge 转圆弧 | `ezdxf` bulge 解析 + 项目 `ArcSpec` | M | M | 局部复用 |
| `cad_import.py` | `convert_dwg_to_dxf` / `_resolve_converter` | DWG 外部转换 | 保留现有转换器路线；不自研 DWG 解析器 | H | H | 暂缓替换 |
| `agent_run_store.py` | `_save` / `_load` / `_append` | 运行记录全量 JSON 写入 | SQLite 增量表 + 事务；设计见 G3 | H | H | 暂缓替换（先设计/基线） |
| `database.py` | `_connect` / `_session` / `_initialize` / `save_project*` | SQLite 基础设施与项目持久化 | 保留；扩展运行记录表 | M | M | 保留自研 + 扩展 |
| `creative_projects.py` | `_save` / `_load` / `_merge` / `_clean_missing` | 项目/候选 JSON 持久化 | 保留项目版本语义；后续可落 SQLite | H | H | 暂缓替换 |
| `knowledge_retrieval.py` | `_chunk_file` / `_ensure_index` / `search` | 本地知识检索 | SQLite FTS5 + BM25；后续向量检索 | M | M | 暂缓替换（P1 低优先级） |

## 5. 统计与结论

按函数/入口计：

- 完整替换底层实现：`_bezier_point`、`_bspline_point`、`_clamped_uniform_knots`、`_sample_spline`、`_basis_values`、`_planegcs_pair` 等 6 类入口；实际函数体可删，但调用点保留。
- 局部复用开源算法：`_run_native_solver`、`_sample_composite_path`、`_maximum_composite_sampling_error`、`_composite_continuity`、`_eval_bezier`、`_spline_pieces`、`_segment_set_hausdorff`、`build_residual_vector` 的数值子问题、`logical_topology` 的图算法、`cad_import` 的 ezdxf 路径等。
- 保留自研：`ArcSpec` 方向契约、需求证明、残差决策、编辑范围、逻辑对象身份、候选门禁、自然语言解析、项目/版本状态机。
- 暂缓替换：SolveSpace 整草图、DWG 解析、`agent_run_store` SQLite 迁移、知识检索 FTS5/向量。

关键结论：

1. PlaneGCS 可以承担“整草图/连通分量联立求解”，但**必须**保留项目独立残差；B 线已经实测 PlaneGCS 会把“平行+垂直但无长度”压成零长度并返回 `success`，独立残差将其判为退化失败。
2. OCCT 可以承担精确曲线、Wire、面积、长度、包围盒、Section、距离、偏移、变换、圆角/倒角；但 `BRepCheck_Analyzer.IsValid` 不能直接当作“用户要求满足”。
3. SciPy 可以统一 Bezier/B-spline/NURBS 求值、导数、曲率、弧长和自适应采样；`drawing_store` 预览存在 1000 倍单位换算，必须统一口径。
4. Shapely 适合二维直线多边形和空间索引，不适合证明圆弧/样条精确要求；不能用多边形近似结果替代精确曲线验收。
5. 不建议新建第二套 `ConstraintGraph`/`GeometryAdapter` 框架；应复用 `cad_constraint_solver` 与 `logical_topology` 现有边界，只在 POC 目录验证。

## 6. 未覆盖/需后续核查

- `cad_construction.py` 的 `AddCompositePathStep` 生产替换尚未实施，只完成 POC 方案对照。
- `native_constraint_worker.py` 的 SolveSpace 整草图未验证。
- `cad_import.py` 的 SPLINE 节点/权重、Bezier 精确样条、BLOCK/INSERT、OCS/WCS 尚未逐项实测。
- `agent_run_store.py` 的 SQLite 增量写入只有设计，没有生产迁移。
- 所有“完整替换”建议都必须经过生产回归、独立数学验收和许可证复核后才能合入 `main`。
