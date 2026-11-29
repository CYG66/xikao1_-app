# 自研函数处置清单（建议，不代表已删除）

- 依据：A 线函数级盘点 + B/C/D 实测
- 状态：`REPLACE`=底层实现可替换；`DELETE_AFTER_REPLACE`=替换验收后删除；`KEEP`=保留自研；`DEFER`=暂缓
- **本轮没有删除任何生产函数，`main` 未修改**

## 1. 约束求解

| 模块 | 函数 | 处置 | 理由/前置条件 |
| --- | --- | --- | --- |
| `cad_constraint_solver.py` | `solve_geometric_constraints` | KEEP | 唯一适配边界，负责后端选择与独立校验 |
| `cad_constraint_solver.py` | `_run_native_solver` | KEEP | 子进程/超时/ABI 隔离；内部可换整草图 |
| `cad_constraint_solver.py` | `_verify_native_scope` | KEEP | 独立需求证明，不得交给求解器 |
| `cad_constraint_solver.py` | `_constraint_residual` | KEEP | 独立残差口径 |
| `cad_constraint_solver.py` | `_apply_constraint` | KEEP | builtin 回退路径 |
| `native_constraint_worker.py` | `_planegcs_pair` | REPLACE → DELETE_AFTER_REPLACE | B 线整草图已验证；保留子进程协议 |
| `native_constraint_worker.py` | `_solvespace_pair` | DEFER | 未做整草图实验；许可证风险 |
| `native_constraint_worker.py` | `run` / `main` | KEEP | JSON 协议与隔离边界 |
| `cad_sketch_graph.py` | `build_sketch_graph` | KEEP + 局部 NetworkX | 图结构/评分是业务语义 |
| `cad_sketch_graph.py` | `evaluate_sketch_graph_candidates` | KEEP | 候选评分不可由开源替代 |

## 2. 曲线与复合路径

| 模块 | 函数 | 处置 | 理由/前置条件 |
| --- | --- | --- | --- |
| `cad_construction.py` | `_bezier_point` | REPLACE → DELETE_AFTER_REPLACE | D 线误差 3.55e-15；替换为 SciPy |
| `cad_construction.py` | `_bspline_point` | REPLACE → DELETE_AFTER_REPLACE | D 线误差 3.55e-15 |
| `cad_construction.py` | `_clamped_uniform_knots` | REPLACE → DELETE_AFTER_REPLACE | 由 SciPy 构造替代 |
| `cad_construction.py` | `_sample_composite_path` / `_sample_composite_segment` | KEEP（仅预览） | 精确几何必须另存子图元；不得作为持久化唯一表示 |
| `cad_construction.py` | `_maximum_composite_sampling_error` | KEEP + 改多探针 | 单点弦误差会假通过 |
| `cad_construction.py` | `_composite_continuity` | KEEP | G0/G1/C1 是项目语义 |
| `drawing_store.py` | `_sample_spline` | REPLACE → DELETE_AFTER_REPLACE | D 线统一单位后误差 1.78e-15 |
| `drawing_store.py` | `_basis_values` / `_clamped_knots` | REPLACE → DELETE_AFTER_REPLACE | 与 SciPy 重复 |
| `drawing_store.py` | `_sample_circle` / `_sample_arc` / `_sample_ellipse` | KEEP（预览） | 预览允许采样；精确测量走 OCP |
| `drawing_store.py` | `UNIT_CONVERSION_FACTOR=1000` | KEEP（但显式单位） | 预览单位口径必须统一，禁止隐式 |
| `cad_topology_safety.py` | `_eval_bezier` / `_bspline_point` / `_spline_pieces` | REPLACE → DELETE_AFTER_REPLACE | 第三套重复求值 |
| `cad_topology_safety.py` | `arc_chord_height` / `spline_residual_bound` | KEEP + SciPy 辅助 | 误差上界是验收逻辑 |
| `cad_topology_safety.py` | `analyze_composite_segments` | KEEP | 自交/邻近语义判定 |
| `cad_curve_fit_acceptance.py` | `verify_astroid` / `verify_cardioid` / `residual` | KEEP | 独立 oracle，禁止替换成生产同一实现 |
| `arc_semantics.py` | `ArcSpec` / `resolve_arc` / `arc_bounds` / `angle_on_arc` / `rotate_arc_spec` / `reflect_arc_spec` | KEEP | 方向/优劣弧契约，OCP 不提供 |

## 3. 测量、残差、编辑

| 模块 | 函数 | 处置 | 理由/前置条件 |
| --- | --- | --- | --- |
| `cad_geometric_predicates.py` | `measure_geometry` / `outline_points` | KEEP + Shapely 局部 | 语义测量不能整体替换 |
| `cad_geometric_predicates.py` | `_segment_set_hausdorff` | REPLACE（直线多边形） | Shapely 精确欧氏 Hausdorff；曲线仍用 OCP |
| `cad_geometric_predicates.py` | `closure_measure` / `mirror_symmetry` | KEEP | 需求语义 |
| `cad_parametric.py` | `expression` / `construction_expression_errors` | KEEP | 参数 DSL |
| `cad_parametric.py` | `sample_curve` | REPLACE（数值子问题） | SciPy 求值；需求证明保留 |
| `cad_parametric.py` | `verify_polar_requirements` | KEEP | 独立证明 |
| `construction_quality.py` | `analyze_construction_quality` | KEEP | 质量判定 |
| `cad_residual_repair.py` | `build_residual_vector` / `collect_*_residuals` | KEEP | P3 证据链 |
| `cad_residual_repair.py` | `repair_feedback` / `evaluate_residual_progress` / `repair_budget_state` | KEEP | 修复决策/预算 |
| `cad_residual_repair.py` | 数值最小化子问题 | DEFER + SciPy | 本轮只做适用性矩阵 |
| `cad_selected_operations.py` | `apply_selected_operation` | KEEP | 选择/权限 |
| `incremental_cad.py` | `parse_incremental_edit` / `resolve_incremental_correction` / `_apply_constraint_edit` | KEEP | 自然语言编辑 |
| `incremental_cad.py` | `_resize_selected_geometry` / `edit_candidate_geometries` | KEEP + OCP 辅助 | 范围保护不能替换 |
| `logical_topology.py` | 图构建/差异/连续性/编辑演化 | KEEP + NetworkX 局部 | 身份契约是核心资产 |
| `geometry_identity.py` | `normalize_geometry_identity` / `validate_identity_continuity` | KEEP | 不得用 OCP/索引替代 |

## 4. 交换与持久化

| 模块 | 函数 | 处置 | 理由/前置条件 |
| --- | --- | --- | --- |
| `cad_import.py` | `parse_dxf` / `export_dxf` / `inspect_dxf_layers` | KEEP + ezdxf 深化 | 已有集成；不重写 |
| `cad_import.py` | `bulge_arc` | KEEP + ezdxf | bulge 语义需项目 ArcSpec |
| `cad_import.py` | `convert_dwg_to_dxf` | DEFER | 保持现有转换器 |
| `agent_run_store.py` | `_save` / `_load` / `_append` | DEFER → REPLACE | 全量 JSON 已知性能问题；先设计与基线 |
| `database.py` | `_connect` / `_session` / `_initialize` / 项目保存 | KEEP + 扩展 | SQLite 基础设施 |
| `creative_projects.py` | 项目/候选 JSON 持久化 | DEFER | 版本语义复杂，先不动 |
| `knowledge_retrieval.py` | `_chunk_file` / `_ensure_index` / `search` | DEFER | FTS5/BM25 后置 |

## 5. 汇总

- **REPLACE/DELETE_AFTER_REPLACE**：约 12 个重复求值/逐对求解入口；删除前必须完成生产接线、回归、独立验收。
- **KEEP**：身份、圆弧方向、需求证明、残差决策、编辑保护、候选门禁、自然语言解析等核心能力。
- **DEFER**：SolveSpace 整草图、DWG、运行记录 SQLite、知识检索、P3 全面重构。
- 任何“删除”都必须先证明替换后指标不下降，并且保留失败样本与回退路径。
