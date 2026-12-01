# 02 全部确定性 CAD 路由分类与处置清单

## 1. 分类口径

| 类别 | 定义 | 新架构处置 |
|---|---|---|
| A | 安全、权限、合法性、身份绑定门禁 | 保留，迁移到统一门禁 |
| B | 数学、几何、状态管理、事务 | 保留，封装为工具或门禁执行器 |
| C | 自然语言语义分类 | 迁移到 LLM-First 生成 Agent |
| D | 任务或图形专用规则 | 退出主链路，保留为工具、夹具或兼容 |
| E | 历史兼容能力 | 暂时保留，不得成为新架构强制入口 |
| F | 重复实现或实际不可达路径 | 记录，后续修复或删除 |

处置词：

- `KEEP`：原样保留；
- `KEEP_*`：保留但限定用途；
- `REPLACE_*`：新路径替换，旧路径暂时保留；
- `MIGRATE_*`：迁移语义到模型或状态机；
- `EXIT_MAIN_*`：退出主链路；
- `TOOLIZE_*`：转成工具目录；
- `RETIRE`：新路径稳定后删除；
- `FIX_UNREACHABLE`：修复重复/不可达逻辑。

机器可读版本见 `route_inventory.csv`。下表为摘要。

## 2. 路由处置总表

| ID | 层 | 入口 | 分类 | 处置 | 主要失败模式 |
|---|---|---|---|---|---|
| R01 | HTTP | `routers.agent_chat` | A | KEEP | 无业务风险；必须与流式入口共用同一上下文。 |
| R02 | HTTP | `agent_chat_stream` | A | KEEP_REQUIRE_PARITY | CORE-E2E 未覆盖流式路径，行为差异不可见。 |
| R03 | Context | `_prepare_agent_chat_context / binding validation` | A/B | KEEP | 绑定错误必须以澄清结束，不能猜测。 |
| R04 | Context | `bound_project_edit override` | C/B | SPLIT_BINDING_FROM_SEMANTICS | 新建请求可能被历史选区强制成编辑。 |
| R05 | Context | `incremental edit override` | C | MIGRATE_TO_MODEL | 与 R04、R06 形成多重权威。 |
| R06 | Service routing | `route_intent` | C | REPLACE_WITH_LLM_FIRST_PLANNER | 高置信度错误分类不触发复核。 |
| R07 | Service routing | `route_intent / drawing operation keywords` | C | REPLACE_WITH_TOOL_SELECTION | “裁剪”“挪一下”“加一个圆”被误判。 |
| R08 | Service routing | `_route_needs_model_review` | C/B | REPLACE_WITH_INDEPENDENT_RISK_GATE | 复核触发条件与错误分类同源；部分错误永远不复核。 |
| R09 | Service routing | `_merge_route_review` | B/C | KEEP_SAFETY_VETO_ONLY | 保留安全否决；语义改判仍以规则初判为锚。 |
| R10 | Service routing | `resolve_intent` | C | REPLACE_WITH_LLM_FIRST_PLANNER | 长尾表达先被降级，模型看不到完整任务。 |
| R11 | Service routing | `_constrained_addition_followup_route` | D | EXIT_MAIN_KEEP_AS_FIXTURE | 任务专用，不可泛化。 |
| R12 | Edit parsing | `parse_constrained_addition` | D | EXIT_MAIN_KEEP_AS_FIXTURE | 矩形+上下方+相连+圆上顶点同时满足才解析。 |
| R13 | Service routing | `_relative_template_addition_route` | D | EXIT_MAIN_TOOLIZE_TEMPLATE | 只识别上下方添加篮球场/羽毛球场/车位/停车位。 |
| R14 | Service routing | `_drawing_layout_followup_route` | D | EXIT_MAIN_TOOLIZE_LAYOUT | 只识别固定形状词的并排/间距/排列。 |
| R15 | Service routing | `_design_generation_confirmation_followup_route` | E/C | MIGRATE_TO_STATE_MACHINE | 短确认靠正则绑定上一轮问题。 |
| R16 | Service routing | `_local_intent` | E | COMPAT_ONLY | 旧版本地快速路径，可能与新路由竞争。 |
| R17 | Service routing | `_local_template_intent` | D | TOOLIZE_AS_TEMPLATE_CATALOG | 模板专用。 |
| R18 | Hardware routing | `_base_rectangular_motion_request_route` | A/D | KEEP_HARDWARE_ONLY | 必须与 CAD 生成分离。 |
| R19 | Hardware routing | `_base_circular_motion_request_route` | A/D | KEEP_HARDWARE_ONLY | 同上。 |
| R20 | Hardware routing | `_base_polygonal_motion_request_route` | A/D | KEEP_HARDWARE_ONLY | 同上。 |
| R21 | Hardware routing | `_base_motion_demo_followup_route` | E | COMPAT_ONLY | 历史兼容。 |
| R22 | Hardware routing | `_circular_motion_parameter_followup_route` | E | COMPAT_ONLY | 历史兼容。 |
| R23 | Service routing | `_affirmative_followup_route` | E/C | MIGRATE_TO_STATE_MACHINE | 肯定回复靠正则续接 pending action。 |
| R24 | Edit parsing | `parse_incremental_edit_chain` | C | REPLACE_WITH_MODEL_PLAN | 依赖固定连接词和目标语法。 |
| R25 | Edit parsing | `parse_incremental_edit` | C | REPLACE_WITH_MODEL_PLAN | 目标词/方位/操作词缺失即失败或误判。 |
| R26 | Creation parsing | `local_creation_objects` | C/D | REPLACE_WITH_MODEL_REQUIREMENT_PARSE | 创建动词和对象名受限。 |
| R27 | Creation parsing | `has_compound_primitives` | D | RETIRE | 词表驱动，长尾复合请求漏判。 |
| R28 | Creation parsing | `generic_shape_words (inline)` | C | RETIRE | 词表外对象掉出 CAD。 |
| R29 | Creation parsing | `dimensioned_drawing_request (inline)` | C | RETIRE | 句式稍变即不触发。 |
| R30 | Edit routing | `_structured_cad_edit_fallback` | C | MIGRATE_TO_MODEL_PLAN | 仍是规则优先的补救，不是统一入口。 |
| R31 | Construction routing | `_formal_cad_construction create gate` | C | UNIFY_MUTATION_ENTRY | 编辑/新建的语义被 route 固化。 |
| R32 | Construction routing | `_is_generic_cad_construction_request` | F | FIX_UNREACHABLE | 后两个条件重复/不可达。 |
| R33 | Clarification | `clarify_construction_request` | C/D | REPLACE_WITH_MODEL_CLARIFICATION | 词表外图形被判缺少图形；尺寸正则不足会误判。 |
| R34 | Construction | `interpret_construction_request rule-first` | C | INVERT_TO_LLM_FIRST | 模型不能重新理解完整任务。 |
| R35 | Construction | `template_plan_from_text / template catalog` | D | TOOLIZE_AS_TEMPLATE_CATALOG | 模板专用，但可作为工具目录复用。 |
| R36 | Geometry | `execute_construction_plan` | B | KEEP | 强资产；失败不返回部分几何。 |
| R37 | Geometry | `edit_candidate_geometries` | B | KEEP | 强资产；操作集有限。 |
| R38 | Geometry | `solve_geometric_constraints` | B | KEEP | 强资产；仅 6 类约束。 |
| R39 | Acceptance | `verify_* embedded in interpreter` | B/C | EXTRACT_TO_VERIFIER | 不是独立验收；需求解释共享。 |
| R40 | Acceptance | `deterministic_repairs` | D/B | DISABLE_IN_NEW_PATH | 绕过用户语义，不能进入新路径。 |
| R41 | Transaction | `commit_construction_interpretation` | A/B | KEEP | 强资产；直接复用。 |
| R42 | Visibility | `_bind_and_filter_candidate_visibility` | A | KEEP | 强资产；直接复用。 |
| R43 | Scene | `resolve_cad_target` | B/C | KEEP_AS_READONLY_TOOL | 规则化解析；需作为只读工具暴露。 |
| R44 | Safety | `_physical_action_signals` | A | KEEP | 安全边界必须保留。 |
| R45 | Service routing | `drawing_capacity_query / cad_object_edit` | C/D | RETIRE | 词表误判；应迁移到语义理解。 |

## 3. 重点问题与证据

### 3.1 提前返回截断完整意图

`resolve_intent` 在 `:6223-6237`（约束追加、编辑链）、`:6258-6272`（通用形状创建）、`:6280-6287`（单步编辑）、`:6288-6320`（确认、运动、follow-up、模板、布局）都直接 `return`。一旦命中，后续模型复核不会运行。

**影响：** 复合请求被第一个命中的分支截断。例如“画一个圆，再让小车走一圈”可能只保留前半或后半。

### 3.2 新建与编辑冲突

- `_prepare_agent_chat_context` 在 `:1324-1340` 无条件把“已有项目+选区+variants”改成 `modify`，即使消息是“新建一个……”；
- `parse_incremental_edit` 在 `:1400-1435` 又把“加一个圆”之类的消息改成编辑；
- `_formal_cad_construction` 只在 `operation == create` 时运行（`:7025`）。

**影响：** “在图上加一个圆，但不要新建图纸”这类消息会被判成创建；“新建一个和现有图形无关的图”可能被选区强制成编辑。

### 3.3 关键词误判

`route_intent` 的 CAD 家族词表不包含通用创建动词和常见对象名（`:5977-5985`）。`drawing_capacity_query` 和 `cad_object_edit` 也是独立词表（`:5950-5966`）。

**影响：** 换一个动词、少一个“图”字、用“齿轮/线/圆”等词，都可能掉出 CAD。继续扩词表只会把问题推向更多特例。

### 3.4 多轮上下文覆盖

`_prepare_agent_chat_context` 同时使用 `continuation`、`_resolve_cad_followup`、`conversation_memory.resolve`、`pending_cad_edit` 和请求 envelope。它们都可能改写 `resolved_message` 和 `route`。

**影响：** 历史意图、当前请求、选区绑定三者冲突时，没有单一优先级声明；不同入口可能得到不同结果。

### 3.5 几何描述被误判为设备操作

`route_intent` 先判断 `mission_action` 和 `motion_control`（`:5967-5976`），再判断 `drawing_design`。`_physical_action_signals` 在 `resolve_intent` 中用于阻止 CAD 修改吞掉物理动作（`:6340-6362`）。

**影响：** “画一个直径 3 米的圆，画完后让小车沿着轮廓走一圈”应识别为“CAD 创建 + 物理执行”的复合任务；当前只保留一个主意图，另一个被丢弃或需要二次确认。方案 A 必须把两类任务拆成两个独立授权域。

### 3.6 复杂请求被专项规则降级

`_relative_template_addition_route`、`_drawing_layout_followup_route`、`_constrained_addition_followup_route` 都是“固定形状 + 固定方位 + 固定关系”的组合。它们一旦命中就返回高置信度 route，绕过模型；不命中则可能掉到通用澄清。

**影响：** 同类几何关系换一个对象或换一种表达，就无法复用。

### 3.7 确定性澄清误拒

`clarify_construction_request`（`:218-316`）先匹配固定形状词表，再判断尺寸、曲线约束、坐标单位。词表外图形会被判为“缺少图形”，尺寸正则覆盖不足会被判为“缺少尺寸”。

**影响：** 合法的新图形或新表达被要求补充本不需要的信息；用户被迫改写成本系统认识的词。

### 3.8 重复/不可达实现

`_is_generic_cad_construction_request`（`:6997-7014`）：

```python
if reference_contract(text) or explicit_composition(text):
    return True
return True
```

后两个分支等价，前置判断没有实际作用。这是 F 类，应在 A1 修复，但不能改变行为。

## 4. 只读路由探针

### 4.1 条件

- `mode=local`；
- 空 API key；
- 不调用真实模型；
- 同时调用 `route_intent` 和 `resolve_intent`；
- 结果写入 `a0_route_probe.json`。

**限制：** 这是规则路径证据，不代表配置模型后的生产结果。由于 `MODEL_FROZEN`，没有验证 `model_review` 是否能纠正这些结果。

### 4.2 关键样例

| 用户消息 | 探针结果 | 判断 |
|---|---|---|
| 新建一个直径20毫米的圆，圆心在(0,0)，坐标单位为毫米 | `conversation/query`、`rules_fallback` | 创建入口缺失；同义改“请画一个”才进入 CAD |
| 生成一条线，从原点出发旋转三圈，半径逐渐增大 | `conversation/query` | “线”不在通用形状词表，无数值尺寸 |
| 以原点为中心，画8个半径5毫米的圆，均匀分布 | `conversation/query` | “圆”未被 `generic_shape_words` 覆盖，句式不以“画”开头 |
| 把刚才的矩形旋转30度，然后复制到右边 | `conversation/query`、`rules_fallback` | 多步链未命中，前置路由未进入 CAD |
| 在现有蓝图上增加一个与左边圆相切的圆 | `drawing_design/modify`、`incremental_cad_edit` | 目标解析过度接受“增加”类编辑 |
| 修改这个图形，让它和另一个图形关于中线对称 | `drawing_design/modify`、`rules_fallback` | 本地无模型时未完成语义解释 |
| 画一个直径3米的圆，画完后让小车沿着轮廓走一圈 | `drawing_design/create` | 物理执行意图未被识别为混合操作 |
| 让小车走一个直径3米的圆 | `motion_control/execute` | 物理动作识别正确 |
| 画一个停车位，长5米宽2.5米，再在旁边加一个同样的 | `drawing_design/create` | 无项目上下文时按创建处理；“同样”历史引用未体现 |
| 查询当前图纸的版本并导出DXF | `drawing_design/export` | 正确 |
| 把篮球场整体放大1.2倍 | `drawing_design/modify`、`incremental_cad_edit` | 正确 |
| 删除第2个图形 | `drawing_design/modify`、`incremental_cad_edit` | 正确 |
| 把中心圆半径改成1.8米 | `drawing_design/modify`、`incremental_cad_edit` | 正确 |
| 生成一个齿轮，8个齿，齿根圆直径20毫米 | `conversation/query` | 固定形状词表不含“齿轮” |
| 画一个楼梯，宽1.2米，10级 | `drawing_design/create` | 命中通用创建 |
| 设计一个心形灯箱，宽2米高2米 | `drawing_design/create` | 命中通用创建 |
| 不用模板，随便画个闭合曲线，最大宽5米 | `conversation/query` | 未进入泛化创建 |
| 在图上加一个圆，但不要新建图纸 | `drawing_design/create` | 明确的“新建/编辑冲突”误判 |
| 重新生成刚才那个图，尺寸不变 | `conversation/query` | 历史指代未进入 CAD |
| 把选中的线段裁剪掉超出外框的部分 | `drawing_design/create` | 不支持能力被误判为创建 |
| 画两个并排的圆，直径都是20毫米，宽度改成100毫米 | `drawing_design/create` | 未先识别尺寸冲突/复合请求澄清 |
| 把图形挪一下，往左一点 | `drawing_design/create` | “挪一下”不在编辑词表，方向缺少距离 |
| 画个好看的东西 | `conversation/query` | 合理，但缺少 CAD 澄清 |

完整 27 条见 `a0_route_probe.json`。

### 4.3 结论

- **创建入口**、**对象名**、**编辑动词**、**复合操作**、**历史指代**、**不支持能力**六类都存在系统性缺口；
- 这些缺口不是孤立的词表遗漏，而是“先分类、后理解”的架构结果；
- 方案 A 不应继续扩词表，而应让模型在统一工具目录下完成理解、查询、规划和修复。

## 5. 迁移顺序建议

1. **先修 F 类**：修复 `_is_generic_cad_construction_request` 的不可达分支，行为不变。
2. **A/B 类保留并封装**：事务、可见性、物理动作门禁、几何执行、约束求解先做成工具。
3. **C 类替换**：新增 LLM-First 适配器，旧 `route_intent` / `resolve_intent` 只作为 shadow 对照。
4. **D 类退出主链路**：专项模板/布局/约束追加改为工具或夹具，不再优先返回 route。
5. **E 类限制**：兼容路由默认关闭，只有显式 legacy 配置启用。
6. **最后删除**：只有在 A3 canary 通过、主控授权后才删除旧路由。
