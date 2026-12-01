# 自然语言CAD后端主体与保留边界

日期：2026-11-26。依据本地阶段一至七审读与外部最终任务依据、能力地图、重复分类。范围为新目录backend，不改旧xikao/backend。

本文件明确后续整合目标，不声称现有代码已经全按目标执行。本轮不改生产代码、不删文件、不重新审读全库、不运行模型或设备。

## 当前源码调用核对

应用户要求，对新目录当前源码定点核对，主体并非仅根据旧报告或函数名选定：

- `routers/agent.py:284–310` 的chat/stream入口实际委托agent_http_service。
- `agent_service.py:678、2507` 同步与流式均调用 `_run_advanced_cad_pipeline`；其2252–2324行先按路由分派编辑，再进入 `_formal_cad_construction`，未处理时才返回None继续其他路径。
- 生成入口6427行，6862行调用 `commit_construction_interpretation`；commit第102–145行重执行已有计划并调用 `persist_candidate_variant`。这条链在当前源码有实际调用点。
- 编辑分派2326–2350行有7个现存handler，包括单次编辑、链式编辑、约束添加、相对添加和布局。不能把单次编辑误当全部编辑链。单次8311行执行、8458行预检、8540行保存；链式8696行重放、8706行预检，均使用现有主体组件。
- `_deterministic_design_confirmation` 在3854–3867行是明确的legacy adapter，内部返回正式生成入口。保留旧名字不等于还有第二套独立生产生成器。
- `cad_sketch_graph.py:118` 调用现有execute_construction_plan，不是另一套执行器。
- 独立文件编辑、provider工具调用、候选生成兼容分支仍存在。当前主体是主要CAD生成/候选编辑内核，不意味着所有入口已经只剩这一条路径；不能整文件删除仍被主体使用的cad_project_candidates、agent_skills等模块。

这是当前源码的静态调用核对，不是本轮运行HTTP端到端验证。后续迁移应沿现存调用修复和收敛，不把目标架构误写成已经完成的运行事实。

## 主体定义

主体是：带项目与版本上下文的自然语言请求，经已有生成/编辑适配，编译为可验证合同，执行确定性二维几何，对照原始要求独立验收，保存合格候选并回读交付。

主体应支持新建、编辑、澄清、有限修复、确认、恢复、历史导航与无变化保留。不能为了只留一条最短代码路径而删除上述必要状态。

### 生成主链

HTTP请求/冻结上下文 → agent_service._formal_cad_construction → cad_construction_interpreter → cad_construction执行/试算 → 来源覆盖与独立实测 → cad_construction_commit → 现有候选写入/版本存储 → 回读、资格与身份核查 → 对外响应。

规则、模板、模型与条件性SketchGraph恢复是解释/候选计划入口，必须回到现有执行和验收链；不能各自直接制造正式passed或绕过保存门槛。

### 编辑主链

HTTP请求/父候选上下文 → 已有规则或模型解释 → cad_edit_intent/cad_edit_contract → 目标解析与身份绑定 → incremental_cad/cad_selected_operations或既有链式重放 → cad_edit_gate及关系独立验收 → 对象拓扑演化、cad_revision → 现有候选保存与回读 → 统一响应。

单步和链式编辑分别保留合同；链式当前只承诺已支持操作，不新建另一编辑引擎。确认、恢复、导航、no-op按操作类型使用已有生命周期和证据，不无条件要求创建新版本。

## 核心职责与保留模块

| 核心职责 | 当前主体实现 | 后续整合决定 |
|---|---|---|
| 请求、上下文与生命周期 | routers/agent.py、agent_http_service.py、conversation_memory.py、task_store.py；agent_service的相关编排 | 保留；统一同步/流式/确认/恢复的上下文传递，服务层逐步只编排，不再各写判定与几何算法 |
| 模型请求与传输 | model_request_gateway.py、deepseek_transport.py、structured_usage.py及已有provider适配 | 保留公共准入/传输/记录；不同provider协议保留；旧内联生命周期重复逻辑迁移后清理 |
| 要求与解释 | cad_requirement_contract.py、cad_requirement_ledger.py、cad_construction_interpreter.py、cad_edit_interpreter.py、cad_edit_intent.py | 保留；单位、对象、参数及来源片段共享事实；规则/模型入口统一合同，不互相替代 |
| 单位和引用 | cad_length_units.py、cad_plan_references.py、cad_target_resolver.py、cad_candidate_state.py、logical_topology.py | 保留；构造引用与跨版本对象引用分域；统一目标冲突和空间解析策略，不新增对象仓库 |
| 确定性构造 | cad_construction.py、cad_parametric.py、cad_sketch_graph.py及现有模板适配 | 现有IR为构造执行主体；SketchGraph产出计划后复用执行器；不再新增按语料编号生成的算法 |
| 确定性编辑 | incremental_cad.py、cad_selected_operations.py、cad_edit_contract.py、cad_edit_chain.py | 保留并收敛重复操作算法；实例/图元/对象范围与枢轴语义分别保留 |
| 几何事实与约束 | cad_geometry_measurements.py、cad_precision.py、cad_constraint_solver.py、cad_object_constraints.py、cad_validation_evidence.py | 保留；真实边界、显示边界、语义区域边界显式区分；缓存仅复用相同完整输入证据 |
| 独立验收与预检 | cad_source_acceptance.py及现有领域验收/来源覆盖；cad_edit_gate.py、cad_assertions.py、cad_edit_relation_acceptance.py、cad_edit_plan.py、cad_edit_preview.py | 保留；执行重放和独立数学/关系验收不互相替代，来源覆盖不能因几何非空自动通过 |
| 有限修复 | cad_generation_recovery.py、cad_local_repair.py、cad_plan_component_repair.py、cad_plan_recovery.py等既有组件 | 保留现有层次；统一授权、受保护字段与跨层尝试记录，修复后回到完整验收，不新增重试层 |
| 正式保存与对象演化 | cad_construction_commit.py、cad_candidate_orchestrator.py、creative_projects.py、cad_revision.py、logical_topology.py、database.py | 保留；通过已有writer/事务保存；更新对象范围和共享映射，写后独立回读，不再从多个入口拼接保存证据 |
| 对外资格和结果 | cad_candidate_state.py、agent_response_builder.py、agent_http_service.py已有finalizer与visibility | 同一证据使用共同资格权威；保留呈现、操作结果、可见性各自输出，不压成一个bool；相同ID还需相同作用域与几何身份 |

以上为职责边界，不是立即把表内每行合并为单文件，也不是已证明所有模块无缺陷。主体内部的单位、测量、状态和执行错误仍需修复。

## 配套模块：保留但不混入核心交付判定

- agent_plan_models/runtime/orchestrator与事件存储：运行编排和恢复记录，verified不替代CAD来源验收；本阶段不删除。
- agent_skills/tooling与策略：已有能力的注册和适配；修正注册/分发差异，不能整文件删除，模板等仍被构造主体使用。
- cad_import、image_drawing_import、routers/drawings、drawing_store、drawing_versions：文件互操作与独立图纸域；保留现有能力，后续复用事实和事务，不把文件版本与项目候选强合并。
- creative_workflow、spatial_partition、ros_adapter、mission_*、遥测等：交付后的规划执行扩展；不在本轮自然语言主体整合中删除或改造设备链，正式启用前解决对应问题。
- native_constraint_worker与原生后端：可选约束适配，保留隔离与fallback，不能当成整体草图同时求解的证明。
- tests、evaluations、manual工具：分别组织自动回归、离线评测、历史材料和可能调用模型的脚本；独立oracle不能与生产判定合并，脚本不自动运行。
- LibreDWG等vendor：依赖代码，不是待去重应用主体，不修改自动生成代理。

## 待迁移或清理的边界

1. 真正没有调用且不承担外部兼容的旧辅助函数，可在实施任务内确认引用后清理，例如审读标记的旧整体缩放、旧复制恢复等候选；目前不是批准删除名单。
2. 实例/选区重复几何操作、候选共同资格、散落单位词法和重复目标策略优先收敛到现有正确实现；先迁移调用并验证错误路径，再退役旧分支。
3. 旧兼容生成入口先改成现有主体的适配，不因函数名称或图形分支相似直接删除；已是薄适配或公共hash/测量包装的不重复合并。
4. 历史shadow、评测版本、语料报告和replay分离标注用途，保留可追溯证据；不能为目录整洁删除历史结果或改变旧口径。

## 主体的五项不可削弱条件

1. 原文要求绑定到具体对象、参数、方向、单位和来源记录。
2. 目标绑定项目/父候选/实际几何，冲突不能静默猜测。
3. 固定用户参数和非目标内容受保护，有限修复有明确范围。
4. 验收独立核对实际几何、关系和来源覆盖，不能只相信模型或执行器自身声明。
5. 正式状态与真实保存、回读、版本身份一致；缺失证据只能草稿、澄清或拒绝，不伪造通过。

## 后续首项实施

围绕cad_candidate_state、response builder和HTTP finalizer统一资格与响应权威；先分清新建、编辑、失败、no-op和历史导航的操作作用域，再修项目/版本/几何身份。实施时验证相关入口和正负对照，不另开全库审计，不先大规模删代码。
