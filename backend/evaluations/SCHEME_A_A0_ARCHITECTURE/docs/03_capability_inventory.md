# 03 已有 CAD 通用工具能力目录

## 1. 口径

本目录只记录在 `main = 8ab7bae` 中真实存在、可被生产代码调用的能力。每项标注：

- **源码**：模块和函数/类；
- **生产调用者**：真实调用路径；
- **输入 / 输出**；
- **单位与精度**；
- **测试**：直接或间接覆盖的测试文件；
- **状态**：`existing_production` / `existing_but_not_wrapped` / `test_only` / `design_only`；
- **限制**；
- **可工具化**：是否适合注册为 Agent 工具。

**重要：** “存在函数”不等于“已经是 Agent 工具”。本目录中的工具 ID 是设计映射，运行时的 `tool_registry` 尚未实现。

## 2. 总览

| 类别 | 已有能力 | 主要缺口 |
|---|---|---|
| 权威场景查询 | 项目/版本/对象/选区/几何/历史/来源映射 | 无统一只读工具 API；查询逻辑散落在 HTTP 上下文和 store |
| 通用几何构造 | 14 类构造原语、模板、DXF 导入导出 | 无 NURBS/有理曲线、无通用布尔、无 trim/fillet/chamfer |
| 通用几何编辑 | 10 类操作 + 链式编辑 + 预检/预览 | `align` 受限；无 trim/fillet/chamfer；专项 `add_constrained` |
| 参数与约束 | builtin / SolveSpace / PlaneGCS；6 类约束；连通分量整草图 | 缺 angle / coincident / tangent / symmetric 原生约束 |
| 独立数学测量 | bounds/area/radius/closure/symmetry/Hausdorff/relations/repetition/coverage | 测量分散；无统一 `measure.*` 工具；部分证明依赖采样 |
| 版本与事务 | 原子写入、回执、回读哈希、回滚、版本合同 | 无通用 rollback 工具；部分 revision 函数无直接测试 |
| 曲线数学 | Bezier/B-spline 求值、采样、精确复合成员求值 | 无 NURBS 有理形式；精度声明需在 A1 统一 |

## 3. 权威场景查询

| 能力 | 源码 | 现有调用者 | 输入 → 输出 | 权威数据 | 状态 | 限制 | 工具 ID（设计） |
|---|---|---|---|---|---|---|---|
| 获取项目 | `creative_projects.py:1372 get_creative_project_store`、`:199 CreativeProjectStore.get` | HTTP 上下文、提交、编辑 | `project_id` → 深拷贝项目 | 项目库 | existing_production | 只按 ID，不做权限过滤 | `scene.get_project` |
| 列出项目 | `creative_projects.py:204 list` | 项目列表 API | limit/status/conversation → 摘要列表 | 项目库 | existing_production | 需要 owner/conversation 过滤 | `scene.list_projects` |
| 获取版本 | `CreativeProjectStore.get` + `variants[]` | 选区绑定、编辑、可见性 | `project_id, variant_id` → variant | 项目库 | existing_production | 无独立函数 | `scene.get_variant` |
| 选区校验 | `agent_http_service.py:1119-1198` | 同步/流式上下文 | project/variant/geometry_ids/object_ids → 绑定或错误 | 项目库 + 请求 | existing_production | 与路由耦合 | `scene.validate_selection` |
| 目标解析 | `cad_target_resolver.py:488 resolve_cad_target` | `incremental_cad.py:1859 _resolve_edit_selector`、`:2157 _edit_candidate_geometries` | target_spec + geometries + previous + selection → resolved/clarification | 当前 variant | existing_production | 规则化；属性/相对选择器仍在执行器 | `scene.resolve_target` |
| 逻辑对象库存 | `cad_atomic_requirement_proof.py:422 build_inventory` | 原子证明 | logical_objects → inventory | variant | existing_production | 依赖对象身份质量 | `scene.get_object_inventory` |
| 需求账本 | `cad_requirement_ledger.py:8 project_requirement_ledger` | 项目创建、提交、编辑 | original + followups + previous → ledger | 项目需求 | existing_production | 需求条款解析仍是规则 | `scene.get_requirement_ledger` |
| 生成上下文 | `cad_project_candidates.py:547 candidate_generation_context` | 候选生成 | 项目/版本/选区 → 上下文 | 项目库 | existing_production | 需要确认实际调用者 | `scene.get_generation_context` |
| 会话记忆 | `conversation_memory` | HTTP 上下文 | conversation_id + history → memory | 会话存储 | existing_production | 与项目绑定分离 | `—（并入 scene snapshot）` |

**结论：** 场景查询能力存在，但没有统一的只读接口，也没有 `scene.*` 权限。生成 Agent 目前无法“主动查询”，只能依赖路由上下文预先塞入。

## 4. 通用几何构造

### 4.1 执行器

`cad_construction.py:696 execute_construction_plan`：

- 输入：`CadConstructionPlan`（`schema=cad.construction-plan.v1`，`units=m|mm`，`steps[]`，`assertions[]`）；
- 输出：`geometries`（内部毫米）、`logical_objects`、`topology`、`curve_quality`、`constraint_solve`、`assertions`、`feasibility`、`symbol_table`；
- 隔离：在独立工作状态执行，失败不返回部分几何；
- 精度：内部毫米；构造连接容差默认 `1e-6`，切向容差默认 `1°`（`cad_construction.py:333-335`）；
- 测试：`test_arc_semantics_close_02.py`、`test_arc_semantics_production.py`、`test_c_round11_r04_retention.py` 等；
- 状态：`existing_production`。

### 4.2 原语

| op | 源码 | 输入要点 | 输出 | 限制 |
|---|---|---|---|---|
| `add_line` | `cad_construction.py` `AddLineStep` / `_execute_step` | start, end | line | 无 |
| `add_polyline` | `AddPolylineStep` | vertices, closed | polyline | 2–500 点 |
| `add_rectangle` | `AddRectangleStep` | origin, width, height | 4 条线/闭合折线 | 轴对齐 |
| `add_centered_rectangle` | `AddCenteredRectangleStep` | center, width, height | 同上 | 轴对齐 |
| `add_circle` | `AddCircleStep` | center, radius | circle | 半径 >0 |
| `add_arc` | `AddArcStep` | center, radius, start/end angle, clockwise | arc | 方向语义严格；支持 legacy |
| `add_ellipse` | `AddEllipseStep` | center, major_axis, ratio, start/end | ellipse | ratio ≤1 |
| `add_bezier` | `AddBezierStep` | control points / segments | bezier 采样或精确复合 | 精度取决于采样/精确模式 |
| `add_spline` | `AddSplineStep` | degree, control points, closed, periodic | spline | degree 1–5，2–100 点 |
| `add_composite_path` | `AddCompositePathStep` | segments, connection tolerance, tangent tolerance | polyline + `exact_composite` | 需显式 C0/C1 |
| `add_rotational_path` | `AddRotationalPathStep` | base segment, count, period, direction | 多条 arc/line | 方向与周期约束强 |
| `add_parametric_curve` | `AddParametricCurveStep` | expression/params | 采样折线 | 表达式安全边界需确认 |
| `rectangular_array` | `RectangularArrayStep` | rows, cols, spacing | 复制图元 | 仅矩形阵列 |
| `add_template` | `AddTemplateStep` | template id, width/height, quantity, placement | 模板几何 | 仅已注册模板 |

模板目录：`agent_skills.py:437-508 DRAWING_TEMPLATE_SKILLS`，当前有 `parking`、`parking_lot`、`basketball`、`badminton`。

### 4.3 导入导出

| 能力 | 源码 | 状态 | 限制 |
|---|---|---|---|
| DXF 解析 | `parse_dxf` | existing_production | 只覆盖已支持实体；弧方向需按统一语义 |
| DXF 导出 | `export_dxf` | existing_production | 依赖内部 IR；文本/样条支持有限 |
| 构造计划 JSON Schema | `cad_construction.py:942 construction_plan_json_schema` | existing_production | 可作为工具 schema 基础 |
| 几何 bounds/area | `cad_construction.py:947/954` | existing_production | 仅几何级，不是需求级测量 |

## 5. 通用几何编辑

| 能力 | 源码 | 输入 → 输出 | 精度/单位 | 测试 | 限制 | 工具 ID |
|---|---|---|---|---|---|---|
| 单步编辑执行 | `incremental_cad.py:2114 edit_candidate_geometries` | source + edit → new geometries / error | 毫米 | 多个编辑测试 | 操作集固定 | `dit.apply` |
| 平移 | `incremental_cad.py:301/457/950` | target, dx/dy 或方向距离 | 毫米 | 编辑测试 | 屏幕方向需转换 | `dit.translate` |
| 旋转 | `:328/463/775` | target, angle, center | 度 | 编辑测试 | 方向依赖坐标系 | `dit.rotate` |
| 缩放 | `:345/480/788` | target, factor / dimensions | 比例 | 编辑测试 | 整体/单对象语义 | `dit.scale` |
| 改尺寸 | `:474/1021` | target, width/height | 毫米 | 编辑测试 | 仅矩形/可识别对象 | `dit.resize` |
| 复制 | `:803` | target, offset/count | 毫米 | 编辑测试 | 复制身份需绑定 | `dit.duplicate` |
| 镜像 | `:896` | target, axis | 毫米/度 | 编辑测试 | 轴定义需明确 | `dit.mirror` |
| 偏移 | `:907` | target, distance | 毫米 | 编辑测试 | 仅闭合/可偏移对象 | `dit.offset` |
| 阵列 | `:924-939` | target, rows/cols/spacing | 毫米 | 编辑测试 | 矩形阵列 | `dit.array` |
| 删除 | `:755` | target | — | 编辑测试 | 不能删除非目标 | `dit.delete` |
| 保留 | `:748/762` | target | — | 编辑测试 | 不能保留不存在的对象 | `dit.retain` |
| 对齐 | `:823` | target, reference | 毫米 | 编辑测试 | 单线段拒绝 | `dit.align` |
| 链式编辑 | `cad_edit_chain.py:68 replay_cad_edit_chain` | source + chain → new geometries + evidence | 毫米 | `test_cad_edit_chain.py` | 2–8 步；任一步失败全链失败 | `dit.chain` |
| 编辑计划 | `cad_edit_plan.py:68 build_cad_edit_plan`、`:304 verify_cad_edit_plan` | command + source → plan/verification | 毫米 | 编辑测试 | 计划与执行需同源 | `dit.plan / dit.verify_plan` |
| 编辑预览 | `cad_edit_preview.py:44/107` | source + target + command → preview/validation | 毫米 | `test_cad_edit_preview.py` | 预览不是验收 | `dit.preview / dit.validate_preview` |
| 专项约束追加 | `incremental_cad.py:1028 parse_constrained_addition`、`:1064 add_symmetric_rectangles_on_circle` | 固定矩形+外圆 → 新矩形 | 毫米 | 相关测试 | 任务专用，不进入通用工具 | 不注册为通用工具 |

**明确未发现：** `trim`、`fillet`、`chamfer`、通用布尔（union/subtract/intersect）。这些必须返回 `unsupported`，不能用“创建”或“编辑”兜底。

## 6. 参数与约束求解

`cad_constraint_solver.py:125 solve_geometric_constraints`：

- 输入：`geometries`、`symbol_table`、`constraints[]`、`unit_scale`、`backend=auto|builtin|solvespace|planegcs`；
- 输出：求解后的几何副本 + `ConstraintSolveReport`（后端、残差、降级、失败码）；
- 隔离：在 `deepcopy` 上求解；
- 生产调用者：`cad_construction.py:866`；
- 测试：`test_acceptance_boundaries.py`、`test_cad_b4_constraint_graph.py`、`test_cad_b4r_constraint_semantics.py`、`test_cad_p0_trust_boundary.py`；
- 状态：`existing_production`。

### 6.1 原生约束类型

| 约束 | builtin | PlaneGCS | SolveSpace | 说明 |
|---|---|---|---|---|
| `concentric` | 是 | 是 | 是 | 同心 |
| `parallel` | 是 | 是 | 是 | 平行 |
| `perpendicular` | 是 | 是 | 是 | 垂直 |
| `equal_radius` | 是 | 是 | 是 | 等半径 |
| `equal_size` | 是 | 混合回退 | 混合回退 | 边界尺寸相等，非原生 |
| `center_distance` | 是 | 是 | 是 | 中心距 |

### 6.2 约束图

`cad_constraint_graph.py:80 build_constraint_graph`：

- 用 union-find 构建连通分量；
- 分量 ID 由排序后的 geometry ID 派生，保证确定性；
- 仅 PlaneGCS 支持整草图图求解；SolveSpace 图模式显式报 `constraint_graph_backend_unsupported`，不会静默降级（`cad_constraint_solver.py:150-154`）；
- `available_constraint_backends`（`:101`）报告可用性。

### 6.3 缺口

任务书列出的 `angle`、`coincident`、`tangent`、`symmetric` 没有作为该求解器的原生约束类型出现。部分关系可由构造断言、路径关系验收、镜像测量间接覆盖，但不能宣称“约束求解器已支持”。

## 7. 独立数学测量

| 能力 | 源码 | 输入 → 输出 | 精度 | 测试 | 状态 | 限制 |
|---|---|---|---|---|---|---|
| 单图元测量 | `cad_geometric_predicates.py:96 measure_geometry` | geometry → kind/center/radius/bounds/长度等 | 毫米 | `test_arc_semantics_close_02.py`、`test_cad_phase4r_precision.py` | existing_production | 不读取“期望值” |
| 矩形测量 | `:236 rectangle_measure` | geometry → sides/对角线/轴对齐 | 毫米 | 相关测试 | existing_production | 仅矩形 |
| 镜像对称 | `:378 mirror_symmetry` | original + mirrored + axis → Hausdorff 上下界 | 毫米，默认 0.5 | `test_cad_phase4r_*` | existing_production | 采样下界 + 有界误差 |
| 闭合测量 | `:439 closure_measure` | outline → gaps/corners/closure | 毫米/度 | `test_cad_requirement_proof.py` | existing_production | 依赖轮廓点序 |
| 心形尖点 | `:565 heart_cusp_points` | heart outline → cusp points | 毫米 | 相关测试 | existing_production | 心形专用 |
| 角圆集合 | `:635 corner_circle_collection` | outline + circles → corner matches | 毫米，默认 0.5 | 相关测试 | existing_production | 四角/半径容差 |
| 路径关系 | `cad_path_relation_acceptance.py verify_path_relations` | text + geometries → checks | 毫米/度 | 路径关系测试 | existing_production | 语义解析规则化 |
| 命名关系 | `verify_named_relations` | text + geometries → checks | 毫米 | 关系测试 | existing_production | 关系词表 |
| 重复关系 | `cad_repetition_acceptance.py:109 verify_repetition_requirements` | text + geometries → checks | 毫米/度 | `test_cad_repetition_acceptance.py` | existing_production | 旋转/齿形/铺装专项 |
| 投影 | `cad_projection_acceptance.py verify_projection_requirements` | text + geometries → checks | 毫米 | 投影测试 | existing_production | 投影定义有限 |
| 笔画 | `cad_stroke_acceptance.py verify_stroke_requirements` | text + geometries → checks | 毫米 | 笔画测试 | existing_production | 笔画语义有限 |
| 需求覆盖 | `cad_source_acceptance.py:1257 build_requirement_coverage_evidence` | text + reports + geometries → clauses | 毫米 | `test_cad_requirement_coverage_evidence.py` | existing_production | 条款分割规则化 |
| 原子证明 | `cad_atomic_requirement_proof.py:1989 bind_atomic_coverage` | coverage + objects + plan + source → bound coverage | 毫米 | 间接（binding 测试） | existing_production | 无直接单测；依赖上游报告 |
| 通用条款证明 | `cad_atomic_requirement_proof.py:1703 prove_general_requirement_clause` | clause + objects + geometries → proof | 毫米 | 相关测试 | existing_production | 通用性有限 |

## 8. 版本与事务

| 能力 | 源码 | 输入 → 输出 | 状态 | 限制 |
|---|---|---|---|---|
| 原子提交 | `cad_construction_commit.py:78 commit_construction_interpretation` | interpretation + store + project/candidate metadata → commit result | existing_production | 单项目单候选；多候选仅评测 |
| 候选写入 | `cad_candidate_orchestrator.py:27 persist_candidate_variant` | project_id + geometries + evidence → `{ok, variant, write_receipt}` | existing_production | 需通过项目状态和逻辑对象图校验 |
| 验收回写 | `creative_projects.py:363 CreativeProjectStore.update_variant_acceptance_with_receipt` | project/variant/acceptance/record → updated candidate | existing_production | 必须带 receipt |
| 版本合同 | `cad_revision.py:17 build_cad_revision_contract` | project/variant → contract | existing_production | 无直接测试文件 |
| 版本校验 | `cad_revision.py:86 verify_cad_revision_state` | project/variant + expected → verification | existing_production | 无直接测试文件 |
| 规划版本校验 | `cad_revision.py:107 verify_variant_revision_for_planning` | variant + planning → verification | existing_production | 无直接测试文件 |
| 几何哈希 | `cad_candidate_state.py:7 geometry_evidence_hash` | geometries → sha256 | existing_production | 只覆盖几何，不覆盖需求 |
| 验收状态 | `cad_candidate_state.py:107 candidate_is_accepted`、`:120 authoritative_acceptance_summary` | variant → bool/summary | existing_production | 依赖 `acceptance_summary` 完整 |
| 版本符号绑定 | `cad_candidate_state.py bind_version_symbols` | construction_record + variant + project → symbols | existing_production | 需 plan/record 完整 |
| 回读校验 | `cad_construction_commit.py:266-283` | project + persisted variants → hash equality | existing_production | 失败即抛错 |
| 回滚 | `cad_construction_commit.py:284-289` | 本次创建的项目 → delete | existing_production | 已有项目不删除 |
| 可见性门禁 | `agent_http_service.py:207-338` | run + result → visible/draft/hidden | existing_production | 与 run 强绑定 |

## 9. 曲线数学

| 能力 | 源码 | 说明 |
|---|---|---|
| Bezier 求值 | `cad_curve_evaluation.py:110 bezier_point` | de Casteljau |
| B-spline 求值 | `:119 bspline_point` | clamped/uniform |
| Bezier 采样 | `:148 sample_bezier` | 固定采样 |
| B-spline 采样 | `:155 sample_bspline` | 固定采样 |
| 节点向量 | `clamped_uniform_knots` | clamped uniform |
| 精确复合成员 | `exact_composite` 求值 | 成员级精确，不转统一采样 |

**限制：** 没有发现 NURBS 有理形式、权重、周期样条的完整生产支持。A1 必须在 `precision_contract` 中显式声明采样误差和精确成员边界。

## 10. 资产评级

| 资产 | 评级 | 理由 |
|---|---|---|
| `execute_construction_plan` | 强 | 隔离、原子、失败不返回部分几何 |
| `commit_construction_interpretation` | 强 | 回读哈希、回执、回滚 |
| `_bind_and_filter_candidate_visibility` | 强 | 验收 + 绑定 + 清空不可见候选 |
| `edit_candidate_geometries` | 强 | 深拷贝、ID 唯一、失败无副作用 |
| `solve_geometric_constraints` | 中强 | 多后端、残差报告；约束类型少 |
| `measure_geometry` / predicates | 中强 | 独立测量、显式容差；部分采样 |
| `resolve_cad_target` | 中 | 规则化目标解析；可只读封装 |
| `interpret_construction_request` | 中 | 能力多但规则优先、验收内嵌；需拆分 |
| `parse_incremental_edit` | 弱到中 | 正则解析器，长尾脆弱 |
| 专项模板/布局/约束追加 | 弱 | 任务专用，不应进入主链路 |

## 11. 不是“已上线能力”的项

以下不能写成已上线：

- PR #24 的 CORE-E2E 审计工具和覆盖矩阵：仍是 Draft；
- PR #13 的 production HTTP / P3 wiring：旧 Draft，不在 `main`；
- OCP/OCCT 精确几何：实验线，未接入默认生产；
- SQLite Phase 5：未启动；
- NURBS 有理曲线：未发现生产实现；
- `trim` / `fillet` / `chamfer` / 布尔：未发现生产实现；
- 双 Agent：本报告的设计目标，不是现状。
