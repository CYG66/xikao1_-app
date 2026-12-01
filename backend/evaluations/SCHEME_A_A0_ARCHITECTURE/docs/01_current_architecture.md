# 01 当前实际生产架构与调用链

## 1. 范围与方法

本文件只描述 `main = 8ab7bae` 的真实源码路径，不描述 PR #24 或 PR #13 的未合并内容。行号以该提交为准。

审计从真实 HTTP 入口开始，沿函数调用向下追踪到几何执行、验收、持久化和可见性门禁。未把“同名函数存在”当作“生产已接入”。

## 2. 入口层

### 2.1 HTTP 入口

| 入口 | 源码位置 | 说明 |
|---|---|---|
| `agent_chat` | `backend/app/routers/agent.py:289` | 同步入口 |
| `agent_chat_stream` | `backend/app/routers/agent.py:335` | 流式入口 |

两个入口都进入 `agent_http_service`。同步路径调用 `agent_chat`（`agent_http_service.py:742`），流式路径调用 `agent_chat_stream`（`:1635`）。

### 2.2 同步路径

```
routers/agent.py:289 agent_chat
  → agent_http_service.py:742 agent_chat
    → :1107 _prepare_agent_chat_context
      → :1532 _agent_chat
        → robot_agent.chat
          → agent_service.py:1001 chat
            → :1026 _chat_impl
              → :2719 _run_advanced_cad_pipeline
                → :7016 _formal_cad_construction
                  → cad_construction_interpreter.py:747 interpret_construction_request
                    → cad_construction.py:696 execute_construction_plan
                    → 内嵌 source/semantic/path/repetition 验收
                → cad_construction_commit.py:78 commit_construction_interpretation
    → :207 _bind_and_filter_candidate_visibility
    → :702 _finalize_run_result
```

### 2.3 流式路径

```
routers/agent.py:335 agent_chat_stream
  → agent_http_service.py:1635 agent_chat_stream
    → _prepare_run_step / _agent_chat_stream_events
    → 复用 _prepare_agent_chat_context 的同一快照
    → 复用 robot_agent.chat 的同一 CAD 管线
```

`_prepare_agent_chat_context` 的文档字符串明确要求同步与流式“必须从同一快照解析历史、记忆、follow-up、路由和知识”（`:1108-1113`）。`_run_advanced_cad_pipeline` 也声明同步与流式必须使用同一顺序（`agent_service.py:2727-2731`）。

**缺口：** CORE-E2E 只覆盖同步路径，流式入口没有同口径的离线证据。A1 必须把两条入口纳入同一契约测试。

## 3. 路由层

### 3.1 第一层：`route_intent`

`agent_service.py:5895-6111`。

- 先处理设计确认（`:5899-5918`）；
- 计算 `readiness_check`、`mission_action`、`printer_domain`、`localization_domain`、`explicit_status_query`、`drawing_capacity_query`、`cad_object_edit`；
- 用关键词顺序决定 `diagnosis` / `mission_control` / `motion_control` / `drawing_design` / `printer_control` / `localization_control` / `status_query` / `stop` / `conversation`；
- `drawing_design` 的 operation 再由关键词决定：修改词表 → `modify`；容量/可行性 → `inspect`；对比 → `compare`；导出 → `export`；否则 `create`（`:6003-6023`）。

这是一次纯文本分类，不读取项目、选区、几何或工具能力。

### 3.2 第二层：`resolve_intent`

`agent_service.py:6211-6430`。实际顺序：

1. `route_intent` 得到初始 route，`decision_source=rules`；
2. `_constrained_addition_followup_route`；
3. `parse_incremental_edit_chain`；
4. 创建词表 + `local_creation_objects` + 通用形状词/尺寸化绘图；
5. `parse_incremental_edit`；
6. 设计确认 follow-up；
7. 基础模式矩形/多边形/圆形运动；
8. demo / affirmative / 圆形参数 follow-up；
9. 相对模板追加；
10. 布局 follow-up；
11. 严格 CAD 修改解释器（如果 route 已是 `drawing_design/modify`）；
12. `_route_needs_model_review`；
13. 物理动作混合安全澄清；
14. 本地模式/未配置 → `rules_fallback`；
15. 结构化模型复核 → `_merge_route_review`。

大量分支是提前 `return`。模型只在第 12 步之后才可能被调用。

### 3.3 第三层：HTTP 上下文覆写

`agent_http_service.py:1107-1465`。

- 校验 project / variant / selection 绑定（`:1119-1198`）；
- `continuation` / `_resolve_cad_followup` 恢复多轮上下文（`:1292-1294`）；
- 调用 `route_intent` 或 `resolve_intent`（`:1300-1304`）；
- **覆写 A：** `bound_project_id + drawing_selection + project.variants` → 强制 `drawing_design/modify`、`decision_source=bound_project_edit`（`:1324-1340`）；
- **覆写 B：** 同一函数用 `parse_incremental_edit` 和 `parse_incremental_edit_chain` 再改 `decision_source` 为 `incremental_cad_edit` / `incremental_cad_edit_chain`（`:1400-1435`）；
- 生成 `execution_context` 冻结快照（`:1446-1490`）。

这里存在三个独立的 `route` 写入者：服务分类、请求绑定、编辑解析。

### 3.4 第四层：CAD 管线内再判定

`_run_advanced_cad_pipeline`（`agent_service.py:2719-2794`）：

1. `_with_edit_domain`；
2. `parse_relative_additions` 的“添加/增加”分支；
3. 确定性 `scale all` 分支；
4. `_structured_cad_edit_fallback`；
5. `_apply_cad_edit_commands`；
6. `_formal_cad_construction`。

其中 `_formal_cad_construction` 只在 `route.name == drawing_design` 且 `operation == create` 时继续（`:7025`）。编辑请求一旦被路由成 `modify`，就不会进入通用构造；反之，创建请求也不会进入候选编辑。

### 3.5 路由的权威冲突

| 位置 | 写入内容 | 冲突风险 |
|---|---|---|
| `route_intent` | family / operation / stage / confidence | 关键词误判；高置信度错误不触发复核 |
| `resolve_intent` | 覆盖 family / operation / `decision_source` | 专项分支提前返回 |
| `_prepare_agent_chat_context` | 强制 modify；覆盖 `resolved_edit` | 新建请求被选区绑成编辑 |
| `parse_incremental_edit` | 覆盖为 `incremental_cad_edit` | “增加/裁剪/挪一下”被误当编辑或创建 |
| `_run_advanced_cad_pipeline` | `edit_domain`、fallback、decision_source | 同一消息多次改判 |
| `_merge_route_review` | 模型复核后的最终覆盖 | 规则初判仍是锚点 |

`_merge_route_review`（`:10511-10618`）允许模型改判非物理意图，但禁止模型改掉确定性物理动作。这个安全边界应保留；问题不是“模型能否改判”，而是“模型是否有机会看到完整任务”。

## 4. 构造链路

### 4.1 入口条件

`_formal_cad_construction`（`agent_service.py:7016-7784`）负责模板、规则和结构化模型的统一创建。它先处理：

- 项目绑定；
- 澄清 follow-up 合并到持久化需求；
- 设计确认门；
- 坐标已定义的创建请求；
- 模板识别；
- 最终调用 `interpret_construction_request`。

### 4.2 解释器

`interpret_construction_request`（`cad_construction_interpreter.py:747-1401`）的真实顺序：

1. 提取 `original_prompt` 与 contract snapshot；
2. `requirement_contract` 检查尺寸冲突；
3. `coordinate_scale` 检查坐标单位；
4. `semantic_requirements`、`reference_contract`、`explicit_composition`、`object_inventory_sidecar`；
5. 多对象命名组件尺寸校验；
6. `explicit_dimensions` / 缺失尺寸澄清；
7. 模板计划 `template_plan_from_text`；
8. 规则计划 `parse_rule_construction_plan`；
9. **规则计划为空时才允许一次结构化模型调用**（`:945-953`）；
10. 模型输出 grounded 检查、source ref 检查；
11. `execute_construction_plan` 隔离试算；
12. 结构、尺寸、语义、路径、重复、投影、stroke 等验收；
13. `build_requirement_coverage_evidence` + `bind_construction_coverage`；
14. `construction_acceptance_summary` 汇总；
15. 若失败，进入修复判定和少量 `deterministic_repairs`。

### 4.3 试算执行

`execute_construction_plan`（`cad_construction.py:696-944`）：

- 在隔离工作状态中执行步骤；
- 失败不返回部分几何；
- 执行后做逻辑对象图校验、断言、可行性和布局诊断；
- 输出内部统一为毫米；
- `plan.units` 只描述输入单位，不会在提交时重复缩放（`cad_construction_commit.py:173-180`）。

构造原语包括：`AddLineStep`、`AddPolylineStep`、`AddRectangleStep`、`AddCenteredRectangleStep`、`AddCircleStep`、`AddArcStep`、`AddEllipseStep`、`AddBezierStep`、`AddSplineStep`、`AddCompositePathStep`、`AddRotationalPathStep`、`AddParametricCurveStep`、`RectangularArrayStep`、`AddTemplateStep`。

## 5. 编辑链路

### 5.1 解析

- `parse_incremental_edit`（`incremental_cad.py:540-1025`）：单步正则解析；
- `parse_incremental_edit_chain`（`cad_edit_chain.py:32-65`）：2–8 步链式解析；
- `parse_constrained_addition`（`incremental_cad.py:1028-1061`）：矩形上下相连且外顶点在圆上的专项解析。

### 5.2 执行

`edit_candidate_geometries`（`incremental_cad.py:2114-2154`）在 `deepcopy(source)` 上执行，失败返回 `(None, error)`。支持：

`translate`、`rotate`、`scale`、`resize`、`duplicate`、`mirror`、`offset`、`array`、`delete`、`retain`、`align`（单线段拒绝）、`add_constrained`（专项）。

`replay_cad_edit_chain`（`cad_edit_chain.py:68-122`）逐步执行并做 `build_cad_edit_preflight`，任一步失败即不返回链结果。

### 5.3 预检与预览

`build_cad_edit_plan`（`cad_edit_plan.py:68`）、`verify_cad_edit_plan`（`:304`）、`build_cad_edit_preview`（`cad_edit_preview.py:44`）、`validate_cad_edit_preview`（`:107`）构成编辑的独立预检层。`creative_projects.add_variant` 在持久化前再次校验 `edit_plan.verification.verified` 和 `edit_preview`。

## 6. 验收链路

验收不是单一函数，而是多个验证器的汇总：

| 验证器 | 位置 | 作用 |
|---|---|---|
| `verify_final_source_contract` | `cad_source_acceptance.py:104` | 最终来源合同、尺寸/对象绑定 |
| `verify_scoped_primitives` | `cad_source_acceptance.py:314` | 作用域图元验收 |
| `verify_semantic_requirements` | `cad_semantic_acceptance.py:647` | 语义要求（闭合、平滑、形状身份等） |
| `verify_repetition_requirements` | `cad_repetition_acceptance.py:109` | 重复、旋转、齿形、铺装 |
| `verify_path_relations` | `cad_path_relation_acceptance.py` | 路径关系、垂直臂等 |
| `verify_stroke_requirements` | `cad_stroke_acceptance.py` | 笔画/线宽类要求 |
| `verify_projection_requirements` | `cad_projection_acceptance.py` | 投影类要求 |
| `bind_construction_coverage` | `cad_requirement_binding.py:81` | 绑定逻辑对象和原子事实 |
| `bind_atomic_coverage` | `cad_atomic_requirement_proof.py:1989` | 原子证明绑定 |
| `build_requirement_coverage_evidence` | `cad_source_acceptance.py:1257` | 生成逐条覆盖证据 |
| `construction_acceptance_summary` | `cad_construction_interpreter.py:2796` | 汇总为 passed / review_required |

这些验证器全部在 `interpret_construction_request` 的同一个调用栈内运行，读取同一个 `original_requirement` 和同一个 `plan`。因此它们是“同上下文验收”，不是“独立验收”。

## 7. 持久化与可见性

### 7.1 提交

`commit_construction_interpretation`（`cad_construction_commit.py:78-300`）：

- 只接受 `status=ready` 的候选；
- 写入前刷新试算；
- `store.add_variant` 返回 `ok` 后，再以 `write_receipt` 做原子验收回写；
- 重新读取项目，逐候选比较 `geometry_evidence_hash`；
- 项目由本次创建且失败 → 删除项目；
- 已有项目失败 → 不删除。

### 7.2 可见性

`_bind_and_filter_candidate_visibility`（`agent_http_service.py:207-338`）：

- `candidate_is_accepted(variant)` 且 `acceptance_summary.status == passed`、`review_required != true`；
- run、project、variant 三者绑定；
- variant 必须属于当前项目；
- 候选创建时间不得早于 run（历史导航例外）；
- 未通过 → `draft_review` 或 `hidden`，清空预览和 `drawing_json`。

这是当前最强的确定性交付边界，方案 A 应原样复用。

## 8. 生产链路的权威数据

| 数据 | 权威来源 | 说明 |
|---|---|---|
| 项目/版本/对象 | `CreativeProjectStore` | `project_id`、`variant_id`、`logical_objects`、`topology` |
| 几何 | `variant.geometries` | `CadGeometry` 判别联合，内部毫米 |
| 需求 | `project.requirements` + `requirement_ledger` | 原文、follow-up、合同快照 |
| 选区 | 请求 envelope / `drawing_selection` | 必须在当前 variant 中存在 |
| 验收 | `variant.acceptance_summary` + `construction_record` | 由后端测量产生 |
| 版本证据 | `geometry_evidence_hash`、`write_receipt` | 提交和回读绑定 |
| 运行绑定 | `agent_runs` | `run_id`、`project_id`、`source_variant_id` |

## 9. 审计结论

1. 当前生产链路的核心不是模型，而是多层规则和固定管线。
2. 模型只在“规则无法解析”或“规则认为需要复核”时进入，且不能重新定义任务。
3. 同一条消息会被至少四层路由覆写，导致新建/编辑冲突和上下文覆盖。
4. 生成与验收共享同一解释上下文，验收不具备独立性。
5. 事务提交和可见性门禁是成熟资产，应复用而不是重写。
6. 工具能力丰富但未注册，模型无法查询、选择和组合。
7. 流式入口未进入 CORE-E2E 证据，迁移前必须补齐。
