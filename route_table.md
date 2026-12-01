| ID | 层 | 入口 | 分类 | 处置 | 主要失败模式 |
|---|---|---|---|---|---|
| R01 | HTTP | `routers.agent_chat` | A | KEEP | 无业务风险；必须与流式入口共用同一上下文。 |
| R02 | HTTP | `agent_chat_stream` | A | KEEP_REQUIRE_PARITY | CORE-E2E 未覆盖流式路径，行为差异不可见。 |
| R03 | Context | `_prepare_agent_chat_context / binding validation` | A/B | KEEP | 绑定错误必须以澄清结束，不能猜测。 |
| R04 | Context | `bound_project_edit override` | C/B | SPLIT_BINDING_FROM_SEMANTICS | 新建请求可能被历史选区强制成编辑。 |
| R05 | Context | `incremental edit override` | C | MIGRATE_TO_MODEL | 与 R04、R06 形成多重权威。 |
| R06 | Service routing | `route_intent` | C | REPLACE_WITH_LLM_FIRST_PLANNER | 高置信度错误分类不触发复核。 |
| R07 | Service routing | `route_intent / drawing operation keywords` | C | REPLACE_WITH_TOOL_SELECTION | '裁剪'、'挪一下'、'加一个圆' 被误判。 |
| R08 | Service routing | `_route_needs_model_review` | C/B | REPLACE_WITH_INDEPENDENT_RISK_GATE | 复核触发条件与错误分类同源；部分错误永远不复核。 |
| R09 | Service routing | `_merge_route_review` | B/C | KEEP_SAFETY_VETO_ONLY | 保留安全否决；语义改判仍以规则初判为锚。 |
| R10 | Service routing | `resolve_intent` | C | REPLACE_WITH_LLM_FIRST_PLANNER | 长尾表达先被降级，模型看不到完整任务。 |
| R11 | Service routing | `_constrained_addition_followup_route` | D | EXIT_MAIN_KEEP_AS_FIXTURE | 任务专用，不可泛化。 |
| R12 | Edit parsing | `parse_constrained_addition` | D | EXIT_MAIN_KEEP_AS_FIXTURE | 专项几何组合硬编码。 |
| R13 | Service routing | `_relative_template_addition_route` | D | EXIT_MAIN_TOOLIZE_TEMPLATE | 模板专用。 |
| R14 | Service routing | `_drawing_layout_followup_route` | D | EXIT_MAIN_TOOLIZE_LAYOUT | 模板专用，且依赖历史形状词。 |
| R15 | Service routing | `_design_generation_confirmation_followup_route` | E/C | MIGRATE_TO_STATE_MACHINE | 应变成结构化会话状态，不应靠正则。 |
| R16 | Service routing | `_local_intent` | E | COMPAT_ONLY | 历史兼容入口，可能与新路由竞争。 |
| R17 | Service routing | `_local_template_intent` | D | TOOLIZE_AS_TEMPLATE_CATALOG | 模板专用。 |
| R18 | Hardware routing | `_base_rectangular_motion_request_route` | A/D | KEEP_HARDWARE_ONLY | 必须与 CAD 生成分离；不得由几何描述触发设备。 |
| R19 | Hardware routing | `_base_circular_motion_request_route` | A/D | KEEP_HARDWARE_ONLY | 同上。 |
| R20 | Hardware routing | `_base_polygonal_motion_request_route` | A/D | KEEP_HARDWARE_ONLY | 同上。 |
| R21 | Hardware routing | `_base_motion_demo_followup_route` | E | COMPAT_ONLY | 历史兼容。 |
| R22 | Hardware routing | `_circular_motion_parameter_followup_route` | E | COMPAT_ONLY | 历史兼容。 |
| R23 | Service routing | `_affirmative_followup_route` | E/C | MIGRATE_TO_STATE_MACHINE | 应迁移为结构化会话状态。 |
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