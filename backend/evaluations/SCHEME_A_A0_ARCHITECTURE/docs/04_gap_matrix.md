# 04 现有能力与方案 A 目标架构差距矩阵

## 1. 评级口径

| 等级 | 含义 |
|---|---|
| G0 | 已满足，可直接复用 |
| G1 | 小改即可，主要是封装/接口 |
| G2 | 需要新增适配层或部分重写 |
| G3 | 结构性缺失，需要新架构组件 |
| G4 | 当前不存在，且涉及安全/合规/评测边界 |

严重度按“对方案 A 核心目标的影响”评估：`critical` > `high` > `medium` > `low`。

## 2. 差距矩阵

| ID | 维度 | 现有实现 | 方案 A 目标 | 差距 | 等级 | 严重度 | 处置 |
|---|---|---|---|---|---|---|---|
| G01 | 语义入口 | `route_intent` + `resolve_intent` 规则优先，模型兜底 | 模型先理解完整任务，再选工具 | 规则先截断，模型看不到完整意图 | G3 | critical | 新增 LLM-First 适配器；旧路由 shadow |
| G02 | 新建/编辑统一 | `create` / `modify` 由关键词和选区绑定分别决定 | 单一 mutation 入口，基于候选快照和用户意图 | 多层覆写，冲突频发 | G3 | critical | 统一 `mutation` 契约；绑定与语义分离 |
| G03 | 主动场景查询 | store/context 预注入，函数散落 | 模型可调用 `scene.*` 工具 | 无统一只读工具 API | G2 | high | A1 注册只读工具 |
| G04 | 工具选择 | 固定管线 + 专项路由 | 模型在工具目录内选择、组合 | 无 tool registry / schema / 权限 | G3 | critical | A1 注册表 + schema 校验 |
| G05 | 构造规划 | 规则计划优先，模型仅一次兜底 | 模型生成 DAG 计划，工具逐步执行 | 计划空间被规则限制 | G3 | critical | 生成 Agent + 构造工具 |
| G06 | 多目标/复合任务 | 部分 `explicit_composition` / 模板 / 专项追加 | 任意多目标、依赖、顺序 | 复合请求常被截断 | G3 | high | 计划 DAG + 目标数组 |
| G07 | 对象身份绑定 | `logical_objects`、`topology`、`resolve_cad_target` | 统一对象 ID、来源、版本绑定 | 解析规则化，仍可猜测 | G2 | high | 只读 scene 工具 + 显式不唯一即澄清 |
| G08 | 多轮需求继承 | `requirement_ledger`、`pending_cad_edit`、 `continuation` | 单一 append-only 需求账本 + 明确 supersede | 多源改写，优先级不清 | G2 | high | 统一 task contract；状态机 |
| G09 | 隔离执行 | `execute_construction_plan` 深拷贝/隔离 | 每次工具调用隔离，失败无副作用 | 已满足 | G0 | low | 直接复用 |
| G10 | 几何原语覆盖 | 14 类原语、Bezier/B-spline/复合路径 | 覆盖常见 2D 参数曲线 | 缺 NURBS 有理、通用布尔 | G2 | medium | 明确 `unsupported`；后续评估 OCP |
| G11 | 编辑覆盖 | 10 类操作 + 链式 + 预检 | trim/fillet/chamfer/布尔等通用编辑 | 多项缺失 | G3 | high | 能力目录标注；按需求优先级补充 |
| G12 | 约束求解 | builtin/SolveSpace/PlaneGCS；6 类约束；连通分量 | angle/coincident/tangent/symmetric 等 | 原生约束类型不足 | G2 | high | 扩展约束类型或工具级求解 |
| G13 | 独立测量 | 多验证器、显式 0.5mm 容差、Hausdorff 有界 | 统一 `measure.*`，证据可追溯 | 测量分散，部分采样 | G2 | high | 抽取工具 + evidence schema |
| G14 | 独立验收 | 验收内嵌在生成解释器 | 独立 Agent，独立上下文 | 无独立上下文/独立义务提取 | G3 | critical | 验收 Agent + 覆盖审计 |
| G15 | 需求覆盖检查 | `build_requirement_coverage_evidence` 逐条绑定 | 门禁逐条检查，遗漏即阻断 | 现有覆盖仍由生成端触发 | G2 | critical | 门禁独立重跑覆盖检查 |
| G16 | 确定性交付门禁 | commit + visibility gate 已很强 | 统一门禁，检查证据/版本/容差/非目标 | 门禁语义分散在 commit/visibility | G1 | high | 抽取 `delivery_gate`，复用现有执行器 |
| G17 | 非目标对象保护 | 编辑深拷贝；提交校验逻辑对象图 | 明确 diff 白名单 + 非目标哈希 | 无统一保护报告 | G2 | high | 门禁增加 `untouched_hash` |
| G18 | 版本/事务 | 回执、回读哈希、回滚 | 单一事务边界 + 可回滚 | 已较强；缺通用 rollback 工具 | G1 | medium | 复用 commit；补只读校验工具 |
| G19 | 工具权限 | 无 | 生成/验收/门禁三类 principal | 完全缺失 | G3 | critical | A1 权限模型 |
| G20 | 成本/预算 | RepairExecutionLedger、模型请求预算 | 每次任务模型/工具/时间硬上限 | 无统一 agent 预算 | G2 | high | 预算账本 + 超限失败关闭 |
| G21 | 评测 | CI + 局部 E2E | 意图/覆盖/几何/交付/误拒/泛化/成本 | 无双 Agent 指标 | G3 | high | A2 评测矩阵 |
| G22 | 学习路线 | 无 | Prompt→RAG→SFT/LoRA→可验证反馈 | 未启动 | G4 | medium | 只设计，不训练 |
| G23 | 流式一致性 | 共用 prepared context，但无 E2E | 同步/流式同契约 | 流式未覆盖 | G2 | high | A1 契约测试 |
| G24 | 旧路由退出 | 专项路由仍在主链路 | 旧路由只做对照/回退 | 未迁移 | G3 | high | A3/A4 分阶段 |
| G25 | 安全边界 | 物理动作门禁、可见性门禁 | 数字验收与设备执行严格分离 | 已有基础；混合意图仍会丢 | G2 | critical | 任务拆域 + 双授权 |

## 3. 关键差距解释

### 3.1 G01/G02：不是模型能力不足，而是模型没有入口

当前模型只在两种情况下出现：

1. `_route_needs_model_review` 认为需要复核；
2. `interpret_construction_request` 的规则计划为空。

这两种情况都由规则决定。模型无法主动说“我需要查项目”“我需要先测量”“这个请求包含两个任务”。因此，增加模型参数或提示词不会解决入口问题。

### 3.2 G04/G19：工具存在，但不可发现、不可授权

`execute_construction_plan`、`solve_geometric_constraints`、`measure_geometry` 等都是强资产，但模型看不到它们的 schema、权限和失败码。没有注册表，就没有真正的“工具选择”，只有固定管线。

### 3.3 G14/G15：验收必须换上下文，不只是换函数名

把现有 `verify_*` 移到另一个模块不算独立验收。独立验收要求：

- 独立读取用户原文，而不是生成端的 `original_requirement` 变量；
- 独立提取义务，而不是复用生成端的 `plan`；
- 独立绑定对象，而不是复用生成端的 `logical_objects`；
- 独立选择测量工具，而不是复用生成端的 `source_acceptance`；
- 输出可被门禁逐条检查的证据。

### 3.4 G16/G17：门禁可以复用，但要补两件事

现有 commit/visibility 已经能保证“未验收不可见”。方案 A 还需要：

1. **非目标对象保护报告**：编辑前后未触及对象的哈希必须一致；
2. **证据身份校验**：每条 evidence 的输入哈希必须匹配当前候选，不能引用旧版本或生成端自报。

### 3.5 G21：没有度量，就无法证明迁移收益

当前 CI 证明“没有回归”，不证明“更通用”。A2 必须建立双 Agent 影子评测，至少覆盖任务书列出的 12 项指标。没有这些指标，不应切换默认路径。

## 4. 复用优先级

| 优先级 | 资产 | 理由 |
|---|---|---|
| P0 | `execute_construction_plan` | 所有构造的工具执行器 |
| P0 | `commit_construction_interpretation` | 唯一允许写入的路径 |
| P0 | `_bind_and_filter_candidate_visibility` | 交付可见性边界 |
| P0 | `edit_candidate_geometries` | 隔离编辑执行器 |
| P1 | `solve_geometric_constraints` | 约束求解工具 |
| P1 | `measure_geometry` / predicates | 独立测量工具 |
| P1 | `build_requirement_coverage_evidence` | 门禁覆盖检查 |
| P2 | `resolve_cad_target` | 目标解析只读工具 |
| P2 | `template_plan_from_text` | 模板工具目录 |
| P3 | `parse_incremental_edit` | 仅兼容/对照，不进入新主链路 |

## 5. 不建议复用的资产

| 资产 | 原因 |
|---|---|
| `route_intent` / `resolve_intent` 的语义分类 | 规则优先，无法泛化 |
| `_route_needs_model_review` | 触发条件与错误分类同源 |
| `local_creation_objects` / `generic_shape_words` | 词表驱动，长尾脆弱 |
| `parse_incremental_edit` 作为主解析器 | 正则语法，不能表达任意操作组合 |
| `_constrained_addition_followup_route` / `_relative_template_addition_route` / `_drawing_layout_followup_route` | 任务/模板专用 |
| `deterministic_repairs` | 生成端改写验收语义 |
| `clarify_construction_request` 的固定词表 | 会误拒合法新图形 |

这些资产可以保留为兼容、夹具或对照基线，但不能成为方案 A 的强制入口。
