# CAD-CORE-PRODUCTION-CLOSE-01 最终报告

## 0. 结论

| 维度 | 结论 |
| --- | --- |
| D1 曲线求值统一 | `CURVE_EVALUATION_UNIFIED`：生产内三处重复 Bezier/B-spline 求值收敛到一个认证入口；旧预览毫米→米转换保持。 |
| B3 精确复合曲线核心 | `EXACT_COMPOSITE_AUTHORITY_CLOSED`：`exact_composite` 是唯一权威几何，`vertices` 仅为派生预览缓存；平移、旋转、等比缩放、镜像、复制与阵列同时更新实际成员。 |
| R01 精确成员/预览一致性 | `CLOSED`：自由轮廓布局、约束平移/旋转/缩放、增量编辑和复制阵列不再只改预览；非等比曲线缩放、曲线 offset、精确实体自动转向明确拒绝且不保存不一致版本。 |
| R02 权威测量与结构校验 | `CLOSED`：面积、边界、G0/G1/C1 从当前精确成员重算；空成员、非有限参数、缺失连接和结构不完整被拒绝；Bezier/spline 极值区分导数根与保守控制包络。 |
| R03 身份与持久化 | `CLOSED`：副本获得独立 `geometry_id`/`logical_object_id` 与来源映射；真实 `CreativeProjectStore` 新实例重载后仍可再编辑；DXF 逐成员导出并核验数量与参数。 |
| R04 回归与证据 | `PASS`：27 项新增测试全过，两个测试文件纳入远端 CAD 门禁，全量离线回归无新增失败，证据哈希口径修正。 |
| OCP 原生 worker | `NOT_ACTIVATED`：主控确认不构成本轮合并阻塞；许可证/分发审查未完成，不进入核心启动路径。 |
| 总体 | `D1_B3_INTEGRATED / EXACT_GEOMETRY_AUTHORITY_CLOSED / B4_READY / MODEL_FROZEN / DEPLOY_NO_GO`。 |

本轮没有真实模型请求、没有读取 API Key、没有部署、没有重跑正式保留集；B4 未切换默认约束求解后端。

## 1. 范围与提交

从 PR20 合并后的 `main`（`4fe6c3cd4f758cab82cdc891cde6bcc33108a8f5`，tree `37f123a6b1a448355b8ac8566ac8ef4d87897c45`）建立独立分支 `core/cad-production-migration-01`。

| 阶段 | 提交 | 变更规模 |
| --- | --- | --- |
| D1 | `450e5798e2c95e2a57648a4fc2b279585f911990` | 5 文件，+330 / -82 |
| B3 | `6a2535fd3a97e12b3e193fbe47e486381e8c19af` | 7 文件，+975 / -5 |
| CLOSE-01 代码 | `ee7f254e5a79e61d7ba7ac36a25bbd30edb08978` | 8 文件，+1045 / -109 |
| 证据 | PR HEAD（证据提交） | 证据包目录，未改生产代码 |

CLOSE-01 代码 HEAD tree 为 `7daa20272105a6d3d925c2056b34710a2e467df9`。D1、B3、CLOSE-01 分提交，可独立检出、独立回退。D1 已在 detached worktree 中单独运行其 6 个测试，`6 passed`，不依赖 B3 文件。

## 2. D1：统一成熟曲线求值

### 2.1 认证入口

新增 `backend/app/cad_curve_evaluation.py`，这是本轮唯一新增的生产曲线求值入口，不构成新的曲线框架。

支持范围：

- 普通、非有理 Bezier：任意控制点数量，de Casteljau 求值。
- 非周期、clamped、显式非降节点向量的 B-spline：使用 `scipy.interpolate.BSpline`，参数区间归一化到 `[0, 1]`。
- 提供 `bezier_point`、`bspline_point`、`sample_bezier`、`sample_bspline`、`clamped_uniform_knots`。

拒绝范围与错误码：

| 错误码 | 条件 |
| --- | --- |
| `invalid_control_point` / `non_finite_control_point` | 控制点缺失、非二维、非有限 |
| `invalid_degree` | 次数小于 1 或不小于控制点数 |
| `invalid_knots` | 节点长度不等于 `n + degree + 1`、非有限、递减 |
| `degenerate_knots` | 参数区间为空 |
| `non_clamped_knots` | 两端重数不满足 clamped |
| `invalid_parameter` | 参数非有限 |

周期曲线、有理权重样条、退化参数与未认证输入不进入该入口；调用方保留原路径或明确报告不支持。

### 2.2 新旧函数处置

| 位置 | 原实现 | 处置 |
| --- | --- | --- |
| `cad_construction._bezier_point` | 本地 de Casteljau | 删除算法体，保留同名薄包装，转调认证入口 |
| `cad_construction._bspline_point` | 本地 B-spline 求值 | 删除算法体，保留同名薄包装，转调认证入口 |
| `cad_construction` 的局部节点向量构造 | 重复 clamped 节点逻辑 | 统一由 `clamped_uniform_knots` 提供 |
| `cad_topology_safety._eval_bezier` | 本地 de Casteljau | 改为调用认证入口 |
| `cad_topology_safety._bspline_point` | 本地 B-spline 求值 | 删除算法体，改为调用认证入口 |
| `cad_topology_safety._clamped_uniform_knots` | 本地节点构造 | 删除，统一入口提供 |
| `cad_topology_safety._split_bezier` | 拓扑分割辅助 | 保留；不属于求值重复 |
| `drawing_store._sample_spline` | 单一样条采样路径 | 增加认证子集分支；非周期、权重全 1、节点为空或长度正确且非降时走 `sample_bspline`，否则旧路径 |

未删除外部坐标转换。`drawing_store` 的 `UNIT_CONVERSION_FACTOR = 1000` 保持不变：`_valid_points` 仍把毫米除以 1000，认证分支直接对米值采样，不二次换算。测试 `test_preview_keeps_millimetre_to_metre_conversion` 固定该兼容行为。

### 2.3 证据

`results/evidence.json` 的 `curve_evaluation`：

- 三次 Bezier 在 7 个参数点与旧 de Casteljau 对照，`max_abs_error = 0.0`。两者是同一算法的等价实现，该结果证明迁移未改变数学定义，不构成独立精度上界证明。
- 三次 clamped B-spline 的节点向量与端点值被固化；端点插值由测试 `test_clamped_knot_vector_shape_and_endpoint_interpolation` 对照 SciPy 校验。
- 线性 B-spline 在节点处取精确分段值；非 clamped、坏长度、非有限控制点、NaN 参数均被拒绝。

D1 测试 6 项全部通过。生产预览对照、历史冻结回归由完整 CAD 门禁覆盖。

## 3. B3：精确复合曲线

### 3.1 权威表示

`AddCompositePathStep` 的输出仍是兼容的 `type: "polyline"` 外壳，但新增：

- `geometry_id`：稳定几何身份。
- `precision: "exact_subgeometry"`。
- `exact_composite`：权威持久化几何。
- `vertices`：保留为预览，不再作为几何真值。

`exact_composite` schema 为 `cad.exact-composite.v1`，`authority = "exact_subgeometry"`，包含：

- `geometry_id`、`logical_object_id`、`assembly_id`、`source_step_id`、`output_ref`。
- `closed`、`units = "mm"`、`connection_tolerance_mm`、`tangent_tolerance_deg`。
- 有序 `segments`：每段含 `member_index`、`parameter_interval`、`source_step_id`、`output_ref`。
- `junctions`：相邻关节与闭合首尾关节，含 `gap_mm`、`tangent_angle_deg`、`g0`、`g1`、`c1`、`closing_joint`。
- `preview`：`representation = "polyline"`、`vertex_count`、`authoritative = false`。

这不是第二份权威几何：`exact_composite` 是唯一权威，`vertices` 和 `preview` 明确非权威。历史多段线不迁移、不重新解释。

### 3.2 段类型与语义

| 段类型 | 保存内容 |
| --- | --- |
| `line` | 起点、终点（mm） |
| `arc` | 圆心、半径、`start_angle`、`end_angle`、`sweep_deg`、`clockwise`、`full_circle`；由 `composite_arc_spec` 统一有向扫角 |
| `bezier` | 控制点、`degree` |
| `spline` | 控制点、`degree`、`knots`、`rational = false`、`periodic = false` |

圆弧方向边界由 `composite_arc_spec` 统一：逆时针跨零、顺时针优弧/小弧、整周均保留真实有向扫角，不退化为无方向折线。

`g0` 使用连接容差；`g1` 使用两端一阶导矢夹角；`c1` 要求 `g1` 成立且两端一阶导矢向量差在相对 `1e-6` 内。这里的 `c1` 是参数化 C1，不是“曲率相等”；`g1` 也不等于 `c1`。闭合路径的最后一个关节显式带 `closing_joint = true`，检查末段终点回到首段起点。

### 3.3 精确测量

`measure_exact_composite` 完全从精确成员计算，不读取预览折线：

- 直线：解析长度与 Green 积分。
- 圆弧：`r * |sweep|` 与解析 Green 积分。
- Bezier / B-spline：对参数速度积分求长度，对 `x dy - y dx` 求 signed area。
- 闭合间隙：末段终点到首段起点。
- 汇总 `g0/g1/c1`、段数、段类型、`source = "exact_segments"`。

`results/evidence.json` 的半圆 + 直径闭合轮廓（半径 10 mm）：

| 指标 | 精确值 | 期望值 |
| --- | --- | --- |
| 长度 | `51.41592653589793 mm` | `10π + 20 = 51.41592653589793 mm` |
| 面积 | `157.07963267948966 mm²` | `100π / 2 = 157.07963267948966 mm²` |
| 闭合间隙 | `0.0 mm` | `0.0 mm` |
| 段类型 | `["arc", "line"]` | 原生成员 |
| 预览顶点数 | `33` | 仅预览，非权威 |

误差为 0（双精度下逐位一致）。这说明该案例的精确成员测量路径成立，不外推到所有退化输入。

### 3.4 全链路适配

| 消费者 | 变更 |
| --- | --- |
| `cad_construction.AddCompositePathStep` | 生成 `geometry_id`、`precision`、`exact_composite`；`vertices` 标记预览；模型 dump 使用 `exclude_none=True`，避免可选字段污染旧输出 |
| `tooling.CadGeometryBase` / `CadPolyline` | 增加可选 `geometry_id`、`precision`、`exact_composite`，兼容 Pydantic `extra=forbid` |
| `cad_geometric_predicates.measure_geometry` | 对带 `exact_composite` 的折线追加 `exact_length_mm`、`exact_signed_area_mm2`、`exact_area_mm2`、`exact_segment_kinds`、`exact_closure_gap_mm`、`exact_junction_g0/g1/c1`、`measurement_source = "exact_segments"`；原预览测量字段保留 |
| `cad_import.export_dxf` | 带 `exact_composite` 的折线逐成员导出，不再把预览折线写成第二份曲线 |
| `incremental_cad` | `_points` 纳入精确段起点/终点/圆心/控制点；`_bounds` 纳入精确圆弧包围盒；旋转刷新起止角与 `sweep_deg`/`clockwise`；缩放半径；镜像反射起止角、方向与整周标记；签名纳入精确点 |

DXF 映射：

- `line` → `LINE`
- 逆时针 `arc` → `ARC`
- 顺时针 `arc` → 带 bulge 的 `LWPOLYLINE`，保留方向
- 整周 `arc` → `CIRCLE`，并发出“起止角不保留”警告
- `bezier` / `spline` → 开放 `SPLINE`；Bezier 自动补 `[0]*n + [1]*n` 节点

每个成员导出后统一设置图层；整周成员也经过该赋值，不存在漏设图层的分支。

### 3.5 编辑与身份

- `geometry_id` 在构造时生成，保存与独立重载后保持。
- 旋转、缩放、镜像只修改被授权对象的精确段；其他对象保持不变。
- 精确圆弧的方向、整周属性、起止角在变换后刷新，不退化为折线。
- 编辑保护由 `test_edit_only_changes_authorised_object_and_exact_arc` 验证。
- 复制、镜像副本、偏移副本和矩形/环形阵列副本使用现有数字图元 ID 与逻辑对象 ID 规则。精确副本新增独立 `geometry_id`，并在 `source_geometry_id` / `source_logical_object_id` 记录来源；不建立第二套身份体系。
- 修改副本不改变原对象，由 `test_duplicate_exact_path_gets_independent_authority_identity` 验证。
- 原始 JSON 测试已明确改名为 `test_schema_round_trip_preserves_exact_identity`，只证明 schema 往返；真实 `CreativeProjectStore` 保存、新实例重载、再编辑由 HTTP 闭环测试覆盖。

### 3.6 R01/R02 收口

统一更新顺序为：先更新实际精确成员，再从成员生成预览，重算连接诊断，最后更新测量与导出。

- `cad_construction._apply_free_outline_layout` 对精确复合使用实际成员的质心、边界和等比缩放；非等比宽高拉伸、精确自动转向明确拒绝。
- `cad_construction._translate_geometry`、矩形阵列克隆和 `cad_constraint_solver` / `incremental_cad` 的平移、旋转、等比缩放、镜像同时更新精确成员并刷新预览与 junction 缓存。
- `cad_selected_operations` 的 offset 对精确复合直接拒绝，不把预览多边形当作新精确几何；复制/阵列副本调用统一身份分配。
- `_closed_geometry_area` 与 `_bounds` 优先使用精确成员；精确面积和边界不可靠时抛出 `invalid_exact_geometry`，不回退采样值冒充精确测量。
- `measure_exact_composite` 强制结构校验，随后按当前成员重算 G0/G1/C1 并写回 `junctions`；不再信任历史 pass 字段。空成员、缺失 junction、非有限参数、非法圆弧和未实际闭合的 `closed=True` 均被拒绝。
- `_tangent` 的 B-spline 归一化参数导数修正为 `d/dt = span * d/du`；`_endpoint` 通过 BSpline 参数端点求值。
- Bezier/B-spline 边界优先由 `PPoly` 导数根求实际极值并标记 `derivative_roots`；数值失败才回退控制多边形保守包络并标记 `conservative_control_hull`，不把采样结果冒充精确测量。
- 圆弧边界继续复用 `ArcSpec`/`arc_bounds`；闭合属性与实际闭合分开验证。

未支持能力保持明确边界：含曲线精确复合的非等比缩放返回不支持；精确复合 offset 返回不支持；精确实体自动转向返回不支持。拒绝路径不保存新版本，原对象不变。

### 3.7 B3.3 OCP 边界

本轮 **没有** 落地 Python 3.12 OCP 原生 worker。理由与事实：

- 精确长度、面积、闭合与连接诊断已由精确成员和 SciPy/解析积分完成，未发现必须绕经 OCP 的运算；任务书明确“若现有精确子图元及成熟数学库已经足以完成某项功能，不强制绕经 OCP”。
- OCP wheel 的许可证与分发审查未完成；按约束不得进入核心启动路径、不得正式分发或部署。
- 不把 `BRepCheck_Analyzer.IsValid` 当作需求全部满足的证明；相关 POC 限制继续保留。

因此 B3.3 记为 `NOT_ACTIVATED / PARTIAL`，不宣称原生 worker 已交付。后续若出现 OCP-only 的平面几何需求，再按独立 3.12 worker、超时、异常、身份映射的边界接入。

## 4. 独立验收矩阵

新增 `test_cad_curve_evaluation_production.py`（6 项）与 `test_cad_exact_composite_acceptance.py`（21 项），合计 `27 passed`。验收使用合成数学任务，不读取私有保留集 Oracle。

| # | 要求 | 覆盖测试 | 结果 |
| --- | --- | --- | --- |
| 1 | 直线 + 圆弧精确复合 | `test_exact_line_and_arc_composite_keeps_native_members` | PASS |
| 2 | 顺逆时针、跨零、大弧、整周 | `test_arc_direction_wrap_major_minor_and_full_circle` | PASS |
| 3 | Bezier + 直线混合 | `test_bezier_and_line_mixed_path_preserves_bezier_degree` | PASS |
| 4 | 非周期原生 B-spline | `test_non_periodic_clamped_spline_path` | PASS |
| 5 | 开放 / 闭合 | `test_open_and_closed_path_flags_survive_measurement` | PASS |
| 6 | 内外边界 | `test_inner_and_outer_boundary_orientation_controls_signed_area` | PASS |
| 7 | 正确连接、错误连接、自交、重叠 | `test_wrong_connection_self_intersection_and_overlap_are_rejected` | PASS |
| 8 | G1 成立但 C1 不成立 | `test_tangent_continuity_does_not_imply_c1_continuity` | PASS |
| 9 | 闭合末段与首段错误连接 | `test_closed_path_last_to_first_wrong_connection_is_rejected` | PASS |
| 10 | Schema 往返身份保持 | `test_schema_round_trip_preserves_exact_identity` | PASS |
| 11 | DXF 往返实际曲线类型、数量与参数 | `test_dxf_round_trip_keeps_actual_curve_types` | PASS |
| 12 | 编辑只改授权对象 | `test_edit_only_changes_authorised_object_and_exact_arc` | PASS |
| 13 | 真实 `/api/agent/chat` 受控 Mock 生成、验收、编辑、保存、新实例重载、再编辑 | `test_controlled_mock_http_generation_and_edit_keep_exact_composite` | PASS |
| 14 | 精确复合自由轮廓定位与等比尺寸调整 | `test_free_outline_layout_scales_exact_members_and_preview_together` | PASS |
| 15 | 非等比精确拉伸明确拒绝且原计划不变 | `test_non_uniform_exact_layout_is_rejected_without_mutating_source` | PASS |
| 16 | 精确复合 offset 明确拒绝且原对象不变 | `test_exact_composite_offset_is_explicitly_rejected_and_unchanged` | PASS |
| 17 | 复制副本独立身份、来源映射、原对象隔离 | `test_duplicate_exact_path_gets_independent_authority_identity` | PASS |
| 18 | 约束平移同时覆盖精确成员与预览 | `test_constraint_translation_moves_exact_members_and_preview_together` | PASS |
| 19 | junction 重算、空成员/损坏/非有限结构拒绝 | `test_measurement_recomputes_junctions_and_rejects_broken_structures` | PASS |
| 20 | Bezier 边界使用导数根而非控制包络 | `test_exact_bounds_use_derivative_roots_not_control_hull` | PASS |
| 21 | B-spline 归一化导数参数跨度修正 | `test_spline_normalized_tangent_uses_parameter_span` | PASS |

补充说明：

- 受控 Mock 只提供冻结的结构化计划和必要意图，不返回验收结论；生成、编辑、保存、重载均通过真实 HTTP 入口与真实 `CreativeProjectStore`。
- Mock 来源改为“新建一个宽20毫米、高10毫米的闭合精确半圆轮廓”，明确包含尺寸与闭合要求；结构化计划仍由冻结输入提供，不宣称模型自然语言理解已独立证明。
- 现有 `cad_source_acceptance` / `cad_requirement_binding` 只认 `type == "arc"/"circle"` 或矩形 polyline，不能为复合路径中的 arc 成员生成独立 claim；本轮没有放宽验收或伪造 claim。这是明确的未支持边界。
- `test_schema_round_trip_preserves_exact_identity` 只证明 Pydantic schema 往返；真实项目重载不在该测试中冒充完成。

## 5. 门禁与回归

### 5.1 新增测试

`results/new_tests.txt`：`27 passed, 8 warnings in 249.29s (0:04:09)`。

### 5.2 完整 CAD 门禁

按 `.github/workflows/release-test-01-regression.yml` 的 37 个文件列表执行，`-m "not manual_field"`：

`results/cad_gate.txt`：`671 passed, 8 warnings in 803.49s (0:13:23)`。

### 5.3 全量离线回归

`results/regression_full.txt`：

```
9 failed, 2452 passed, 7 skipped, 8 warnings, 62 subtests passed in 2891.84s (0:48:11)
```

冻结基线为 `9 failed / 2425 passed / 7 skipped / 62 subtests passed`。通过数增加 27，正好等于本轮新增的两个测试文件；失败集合与基线逐项一致：

```
tests/test_c_round8_caller_wiring.py::test_A1_single_heart_uses_backend_binding_and_heart_channel
tests/test_c_round8_caller_wiring.py::test_A9_reconstructed_single_heart_fixture_is_not_history_replay
tests/test_c_round9_g1_summary_guard.py::test_A1_and_A9_heart_fixtures_still_not_accepted
tests/test_cad_construction.py::test_parametric_sampling_accounts_for_final_layout_amplification
tests/test_cad_final_source_contract.py::test_upper_bound_not_equality_and_local_size_not_whole_size
tests/test_cad_final_source_contract.py::test_multi_object_single_subject_size_is_not_measured_as_overall
tests/test_cad_final_source_contract.py::test_explicit_overall_size_still_measures_all_objects
tests/test_integration_m2m3_defaults.py::test_missing_environment_variables_default_to_off
tests/test_integration_m2m3_defaults.py::test_flags_are_independent
```

结论：`IDENTICAL_FAILURE_SET`，新增失败 0；未宣称全绿。完整报告见 `results/failure_diff.txt`。

环境说明：首次全量运行使用 UTF-8 模式，`icacls` 输出的本地化字节被按 UTF-8 解码，造成 `test_auth_token_private_file.py` 两项 `UnicodeDecodeError`。使用系统本地编码重跑该文件为 `4 passed`；上表的 9 失败运行使用 `PYTHONUTF8=0`、`PYTHONIOENCODING=gbk`，两项 ACL 测试包含在全量运行内并通过。该问题属于运行环境编码，不是本轮生产变更。

### 5.4 同一冻结计划的新旧生产几何对照

同一份冻结计划（半径 10 mm 半圆 + 直径，闭合），分别在 base `4fe6c3c` 与 HEAD `6a2535f` 的真实 `execute_construction_plan` 上执行：

| 指标 | base | HEAD |
| --- | --- | --- |
| 输出类型 | `polyline` | `polyline`（兼容外壳） |
| 预览顶点数 | 33 | 33 |
| 预览坐标最大差异 | — | `0.0` |
| `exact_composite` | 无 | 有，`precision = exact_subgeometry` |
| `geometry_id` | 无 | `composite:path` |

结论：旧预览几何逐位不变，新能力是在同一输出上增加权威精确表示，不是替换或重采样旧几何。原始输出见 `results/frozen_plan_base.json`、`results/frozen_plan_head.json` 与 `results/frozen_plan_comparison.json`。

## 6. 未完成与风险

1. **OCP worker 未落地**：B3.3 为 PARTIAL；无 Python 3.12 原生 worker、无超时/异常/身份映射实现。许可证与分发审查未完成。主控已确认不构成本轮合并阻塞，但不得进入核心启动路径或正式部署。
2. **精确复合的独立源码 claim 仍受限**：`cad_source_acceptance` 不能为复合路径中的 arc 成员生成独立 arc/circle claim，能力边界如实保留，未放宽、未伪造。
3. **`type = "polyline"` 兼容外壳**：主控已批准该兼容外壳；`exact_composite` 是唯一权威几何，`vertices` 是派生预览缓存。
4. **C1 的参数化定义**：当前 C1 使用归一化参数下的一阶导矢向量相等；不同参数速度的几何光滑曲线会被判为非 C1。这是严格定义，不是缺陷，但消费方需理解。
5. **B-spline 认证范围窄**：只支持非周期、clamped、显式非降节点；周期、有理权重、退化参数仍走旧路径。
6. **精确曲线非等比缩放与 offset**：含 arc/Bezier/spline 的精确复合明确拒绝非等比缩放和等距偏移；精确实体自动转向明确拒绝。后续如需要，须单独设计精确算法，不能回退预览折线。
7. **DXF 信息损失**：整周圆弧导出为 CIRCLE 时无法保留起止角与有向路径；DXF 不能表达的逻辑身份不在文件中，仅保存在项目 JSON。轨迹、参数、身份三种“无损”必须分开表述。
8. **B4 未启动**：默认约束求解后端未切换；PlaneGCS 逐对对照、连通分量、圆弧端点/单位、有限线段/圆弧相切、内外切、固定实体保护、全局退化、冲突诊断、编辑后约束保持率、严格 JSON 非有限值拒绝均未解决。
9. **同步清单路径冲突**：偏好路径不存在，只能写实际恢复工作区清单；`SYNC_LIST_PATH_CONFLICT` 仍 OPEN。

## 7. 纪律声明

- 未修改 `main`；D1/B3/CLOSE-01 在独立分支分提交。
- 未删除已验收能力；未针对具体测试题写专用生成器；未降低几何验收标准；未删除独立证明或编辑保护。
- 未把采样折线冒充精确曲线；`vertices` 明确为派生预览缓存。
- 未使用私有保留集 Oracle；未读 API Key；未调用真实模型；未部署；未重跑正式保留集。
- 未通过改断言、跳过测试、放宽容差制造通过。
- 不支持的操作明确拒绝，且不保存新版本。

## 8. 交付状态

```
D1_B3_INTEGRATED
EXACT_GEOMETRY_AUTHORITY_CLOSED
B4_READY
MODEL_FROZEN
DEPLOY_NO_GO
```
