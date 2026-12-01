# A0-ARCHITECTURE-TRANSITION-AUDIT 总报告

## 0. 文档状态

| 项目 | 值 |
|---|---|
| 任务 | A0-ARCHITECTURE-TRANSITION-AUDIT |
| 方向 | 方案 A：LLM-First 生成 Agent + 独立验收 Agent + 统一 CAD 工具平台 + 成熟数学内核 + 确定性证据交付门禁 |
| 审计基线 | `main` = `8ab7baebb855b9588b7d5d57acfe458e5f34ed50`（PR #23 merge commit） |
| 审计分支 | `scheme-a/a0-architecture-audit` |
| 本分支 HEAD | 审计当时为 `8ab7baebb855b9588b7d5d57acfe458e5f34ed50`；审计内容提交为 `364cbe6`，最终归档说明提交与合并记录见文末第 12 节和 PR 正文 |
| 生产默认路径 | 未切换 |
| 生产代码 | 未修改 |
| 真实模型 | 未调用 |
| 部署 | 未部署 |
| 结论状态 | `SCHEME_A_DIRECTION_LOCKED / LEGACY_ARCHITECTURE_AUDITED / TOOL_INVENTORY_READY / DUAL_AGENT_MIGRATION_PLAN_READY / MODEL_FROZEN / WAIT_MASTER_REVIEW / DEPLOY_NO_GO` |

## 1. 结论

本轮以真实 `main` 为基线完成了源码级审计、只读路由探针和已有能力盘点。审计结论是：**现有系统不是“缺少模型”，而是模型被放在规则门控之后，且生成与验收共享同一解释上下文。** 继续增加关键词、正则和专项形状分支，会放大而不是缩小这一结构性问题。

方案 A 的迁移有明确的复用基础：14 类构造原语、10 类编辑操作、6 类原生约束、独立几何测量、原子候选写入、版本回执和可见性门禁已经存在。缺口集中在四个位置：**语义入口、工具注册与权限、独立验收上下文、生成/验收之间的确定性交付门禁**。

本轮不建议直接重写生产入口。建议按 A1→A4 渐进迁移，先做只读工具封装和影子双 Agent，再在独立配置下验证，最后由主控授权切换默认路径。

## 2. 基线核验

| 项目 | 实际结果 | 证据 |
|---|---|---|
| 正式 `main` | `8ab7baebb855b9588b7d5d57acfe458e5f34ed50` | `git fetch origin --prune`；`git log --parents -1` |
| `main` 父提交 | `89f2e9a360f9b24d26d9d9a869f8c92e5b50d0da`、`4173eafbd6f1a1e23f8de532b41171b5ffefc8f3` | 同上 |
| `main` tree | `e492c16422f5426ebc78cbc28bd39fdbe457acd8` | 同上 |
| PR #23 | 已合并，构成正式 `main` | GitHub API |
| PR #24 | open / draft / mergeable，2 commits，14 files，`+1015`，head `core/cad-e2e-offline-01` | GitHub API |
| PR #13 | open / draft，17 commits，36 files，`+7234/−144`，旧集成草稿 | GitHub API；不进入 A0 基线 |
| PR #1 | open，非 Draft，与本轮无关 | GitHub API |
| `main` CI | 9/9 success（run `46611989662`） | GitHub Actions |
| 同步清单 | 第 74 节记录 Phase 4 合并，第 75 节记录 CORE-E2E 审计 | 实际同步清单 |
| 同步清单路径冲突 | 偏好路径不存在，实际清单在恢复目录；`SYNC_LIST_PATH_CONFLICT` 仍 OPEN | 文件存在性检查 |

**基线判断：** Phase 4 已完成合并，A0 以 `8ab7bae` 为唯一正式基线，不保留旧合并门禁，也不把 PR #24 或 PR #13 的内容当作已进入 `main`。

## 3. 核心审计结论

### 3.1 生产链路是“规则优先，模型兜底”

`resolve_intent` 的文档字符串直接写明 `Use rules first and review only ambiguous routes`（`agent_service.py:6217`）。`interpret_construction_request` 也明确写着 `Production keeps rule-first mode`（`cad_construction_interpreter.py:926-927`）。模型不是在理解完整需求，而是在规则判定“需要复核”或规则无法解析计划时才被调用。

这带来三个结构性后果：

1. 规则一旦给出高置信度错误分类，模型没有机会纠正；
2. 规则无法解析的长尾表达，先被降级为澄清或 `conversation`，而不是交给模型规划；
3. 模型输出仍要服从规则构造的 `route` 锚点，不能重新定义任务。

### 3.2 同一条消息会被多层路由反复覆写

真实顺序不是单次分类，而是至少四层：

1. `route_intent` / `resolve_intent` 做家族和操作分类；
2. `_prepare_agent_chat_context` 在“已有项目 + 图纸选区 + 项目含 variants”时强制改为 `drawing_design/modify`（`agent_http_service.py:1324-1340`）；
3. 同一函数再用 `parse_incremental_edit` 和 `parse_incremental_edit_chain` 覆写为 `incremental_cad_edit` / `incremental_cad_edit_chain`（`:1400-1435`）；
4. `_run_advanced_cad_pipeline` 再按 `edit_domain`、`decision_source` 进行第三轮编辑判定和 fallback（`agent_service.py:2719-2794`）。

这解释了“新建/编辑冲突”“历史上下文覆盖”“复杂请求被降级”为什么会在不同层重复出现：不是单点 bug，而是多个权威同时写 `route`。

### 3.3 模型复核本身也被关键词规则门控

`_route_needs_model_review`（`agent_service.py:6142-6165`）在以下情况直接返回 `False`：矩形/长方形/正方形/篮球场/羽毛球场/停车位/车位、文本不超过 80 字、无物理动作。其余情况才按低置信度、多个信号、指代词、长文本或连接词决定是否复核。

更关键的是，复核触发条件与错误分类来自同一套 `_intent_signals` 和 `route_intent`。例如：

- “在图上加一个圆，但不要新建图纸”被 `route_intent` 判为 `drawing_design/create`（命中“图纸”“图形”），置信度 0.9，长度短，单信号，不触发复核；
- “把选中的线段裁剪掉超出外框的部分”被同一规则判为 `drawing_design/create`（命中“线段”“外框”，但“裁剪”不在 modify 词表），同样不触发复核；
- “把图形挪一下，往左一点”被判为 `drawing_design/create`（`图形` 命中家族，“挪动”未命中，`挪一下` 也不在 modify 词表）。

因此，**模型复核不是独立的安全网，而是规则系统的一个可选分支**。

### 3.4 创建入口存在明确词表缺口

`route_intent` 的 CAD 家族关键词是“优化、方案、图纸、图形、线段、边界、cad、标线、设计、扩大、放大、缩小、矩形、长方形、正方形、篮球场、羽毛球场、停车位、车位、椭圆、圆形”（`:5977-5985`）。它不包含“生成”“新建”“画”“创建”等通用创建动词，也不包含“圆”“线”“齿轮”等对象名。

`local_creation_objects`（`cad_creation_intent.py:24-51`）只截取第一个顶层标点前、以“生成/创建/新建/绘制/画出/画/设计”开头的短句，再按“和/与/及”切分。它不把“新建一个直径 20 毫米的圆”中的“新建”与“画”视为等价入口，也不识别词表外的对象。

结果是：同一语义换一个动词或对象名，就可能从 `drawing_design/create` 掉到 `conversation/query`。这是“陌生表达泛化”的直接障碍，不应通过继续扩词表解决。

### 3.5 编辑能力是“正则解析 + 固定操作集”

`parse_incremental_edit`（`incremental_cad.py:540-1025`）是大型正则解析器，依赖目标词、序号、方位、整体/候选、操作词等固定语法。`parse_incremental_edit_chain`（`cad_edit_chain.py:32-65`）只在出现“先/再/然后/随后/接着/并”且能切成 2–8 个可解析子句时才工作。

现有执行操作包括 `translate`、`rotate`、`scale`、`resize`、`duplicate`、`mirror`、`offset`、`array`、`delete`、`retain`，以及一个高度受限的 `add_constrained`。`align` 对单线段会拒绝。`trim`、`fillet`、`chamfer` 和通用布尔运算没有发现生产实现。

这意味着：**“没解析出来”和“不支持”经常被混为一谈**。方案 A 必须把两者分开：解析失败交给模型规划，能力缺失返回 `unsupported`，不能用澄清或创建来掩盖。

### 3.6 存在任务专用、模板专用的专项分支

以下分支不应成为新架构的主链路：

- `_relative_template_addition_route`（`agent_service.py:10281-10311`）：只识别“上下方 + 添加/增加/各加/各放 + 篮球场/羽毛球场/车位/停车位”的组合；
- `_drawing_layout_followup_route`（`:8242-8279`）：只服务模板布局和固定形状词；
- `_constrained_addition_followup_route`（`:7955-7996`）与 `parse_constrained_addition`（`incremental_cad.py:1028-1061`）：要求“矩形/长方形 + 上下方 + 相连 + 圆上两个顶点”同时成立；
- `_base_rectangular_motion_request_route` / `_base_circular_motion_request_route` / `_base_polygonal_motion_request_route`（`:7908-8075`）：基础模式下用形状关键词推导运动演示。

这些分支今天可能有测试价值，但它们的泛化价值有限。方案 A 的处置不是立即删除，而是**退出主链路、保留为兼容或评测夹具**。

### 3.7 生成与验收共享同一解释上下文

`interpret_construction_request` 在一次调用里完成规则解析、模型兜底、试算执行、结构校验、来源验收、原子证明绑定和修复判定（`cad_construction_interpreter.py:747-1401`）。验收函数读取的是同一个 `original_requirement`、同一份 `plan` 和同一份 `trial_result`。

这不是独立验收。它有三个风险：

1. 生成端对需求的作用域解释会直接成为验收端的输入；
2. 验收端的 `unknown_requirements` 可能被生成端后续的修复逻辑“消化”；
3. 解释器内部存在多处 `deterministic_repairs`（`:1436-1518`），会在不重新询问用户的情况下替换模型断言或圆弧方向。即使这些修复最终重跑了验收，它们仍然是生成端对验收语义的改写。

方案 A 要求验收 Agent 独立读取用户原文和候选几何，不能把生成端的 `acceptance_summary` 当作证据。

### 3.8 交付门禁是现有系统最强的资产

`commit_construction_interpretation`（`cad_construction_commit.py:78-300`）已经具备方案 A 可以直接复用的确定性事务特征：

- 只接受 `status=ready` 且通过确定性验证的候选；
- 写入前重新执行 `execute_construction_plan`；
- 写入后重新读取项目并比较 `geometry_evidence_hash`；
- 项目创建失败会 `store.delete` 回滚；
- 已有项目失败不删除，只拒绝本次写入；
- 返回 `write_receipt`，候选验收状态必须通过 `update_variant_acceptance_with_receipt` 原子回写。

`_bind_and_filter_candidate_visibility`（`agent_http_service.py:207-338`）再把“候选可见”与“验收通过 + 当前 run 绑定”绑定在一起。未通过时降级为 `draft_review` 或 `hidden`，并清空 `preview_paths` / `drawing_json` / `variants`。

**方案 A 不应重建这套事务层，而应把它变成交付门禁的执行器。**

### 3.9 工具资产丰富，但没有统一注册与权限模型

AST 扫描得到 1,219 个顶层函数，其中 762 个位于 CAD/Agent 相关模块。已确认可复用的能力覆盖六大类，但没有任何机器可读的 `tool_id`、`input_schema`、`permission_scope`、`precision_contract` 或 `failure_codes` 注册表。

当前“工具”是 Python 函数、路由分支和 provider tool 的混合体。模型无法查询能力边界，也无法在统一权限下选择工具。方案 A 的第一项工程工作应是**注册表与只读封装**，不是重写几何内核。

### 3.10 当前评测不能证明方案 A 的收益

现有 CI 能证明测试通过，CORE-E2E 能证明部分生产链路可离线复现，但没有：

- 独立需求覆盖率；
- 错误接受率 / 误拒率；
- 陌生表达和陌生操作组合的泛化指标；
- 双 Agent 的影子对照；
- 工具调用次数、模型请求次数、延迟和成本的统一账本。

因此 A0 只设计评测，不宣称方案 A 已有效。

## 4. 十二项交付物索引

| # | 交付物 | 文档 |
|---|---|---|
| 1 | 当前实际生产架构与调用链 | `01_current_architecture.md` |
| 2 | 全部确定性 CAD 路由分类与处置清单 | `02_route_classification.md`、`route_inventory.csv` |
| 3 | 已有 CAD 通用工具能力目录 | `03_capability_inventory.md`、`tool_registry.draft.json` |
| 4 | 现有能力与方案 A 差距矩阵 | `04_gap_matrix.md` |
| 5 | 统一工具注册及权限设计 | `05_tool_registry_and_permissions.md` |
| 6 | 权威场景与任务契约设计 | `06_scene_and_task_contract.md` |
| 7 | LLM-First 生成 Agent 架构设计 | `07_generation_agent.md` |
| 8 | 独立验收 Agent 架构设计 | `08_verification_agent.md` |
| 9 | 确定性交付门禁设计 | `09_delivery_gate.md` |
| 10 | 渐进迁移、兼容及回退方案 | `10_migration_rollback.md` |
| 11 | 后续阶段研发路线与验收条件 | `11_roadmap_acceptance.md` |
| 12 | 原有研发任务关闭、延期及继续保留清单 | `12_task_disposition.md` |

辅助证据：

- `route_inventory.csv`：路由处置的机器可读清单；
- `tool_registry.draft.json`：工具注册草案，共 54 个条目，所有条目标注 `existing_production` / `existing_step_type_not_standalone` / `design_only`，不表示已接入 Agent；
- `evidence_index.md`：源码证据、探针结果与限制说明。

## 5. 目标架构摘要

```
用户原文 + 权威场景 + 有效历史
        │
        ▼
┌──────────────────────────────┐
│ 生成 Agent（独立上下文）      │
│ 理解 → 查询 → 计划 → 工具调用 │
│ → 隔离试算 → 观察 → 有限修复  │
└──────────────┬───────────────┘
               │ candidate_artifact（只含候选和生产者声明）
               ▼
┌──────────────────────────────┐
│ 独立验收 Agent（独立上下文）  │
│ 原文 → 独立义务 → 对象绑定    │
│ → 测量工具 → 证据 → 覆盖审计  │
└──────────────┬───────────────┘
               │ acceptance_report（只含证据和状态）
               ▼
┌──────────────────────────────┐
│ 确定性交付门禁                │
│ 身份/版本/覆盖/误差/非目标保护│
│ → deliver / draft / reject    │
└──────────────┬───────────────┘
               │
               ▼
        事务提交 + 回执 + 可见性
```

关键约束：

- 生成 Agent 只读场景、隔离构造/编辑、试算测量，**不得直接提交**；
- 验收 Agent 只读原文、候选和项目历史，**不得修改候选、不得降低容差**；
- 只有交付门禁可以调用 `transaction.commit`；
- 所有数学证据必须来自真实工具执行，模型只能引用 `evidence_id`；
- 不支持能力返回 `unsupported`，无法证明返回 `unverified`，不得用“看起来正确”替代测量。

## 6. 本轮明确不做的事

- 不删除任何旧路由；
- 不切换默认模型入口；
- 不修改生产代码；
- 不新增按题目定制的生成器；
- 不调用真实大模型；
- 不运行 live/replay/worker；
- 不激活 OCP；
- 不切换默认求解器；
- 不改变默认 graph flag；
- 不启动 SQLite Phase 5；
- 不接触独立保留集、Oracle 或答案；
- 不降低任何验收容差；
- 不修改冻结失败断言；
- 不直接修改 `main`；
- 不自行合并任何新架构相关 PR。

## 7. 风险登记

| 风险 | 可能性 | 影响 | 缓解 |
|---|---|---|---|
| 模型在长尾表达上生成不可执行计划 | 高 | 中 | 工具 schema 校验 + 隔离试算 + `unsupported` 返回 |
| 验收 Agent 遗漏原文义务 | 中 | 高 | 独立义务提取 + 第二遍覆盖审计 + 门禁逐条检查 |
| 生成端通过“修复”改写用户语义 | 中 | 高 | 禁止生成端修改验收义务；修复只改候选，不改需求 |
| 双 Agent 成本和延迟上升 | 高 | 中 | 预算硬上限、工具缓存、只对 CAD 任务启用 |
| 旧路由与新路径同时写 `route` | 高 | 高 | 单一入口适配器；旧路由只读对照，不参与新路径决策 |
| 影子评测泄漏保留集 | 低 | 极高 | 保留集隔离；开发集与保留集物理分离；访问审计 |
| 事务写入后回读不一致 | 低 | 高 | 复用现有 commit 的哈希回读和回执 |
| 迁移期出现双写 | 中 | 高 | 影子模式禁止提交；canary 只走单一提交路径 |

## 8. 审计方法与限制

**方法：**

1. 读取真实 `main`、相关 Draft PR、同步清单和 CI；
2. 用 AST 扫描生成函数清单，记录模块、行号、调用者和测试文件；
3. 对生产入口做只读源码追踪，确认实际调用顺序；
4. 在 `mode=local`、空 API key、无真实模型调用下，对 27 条消息运行 `route_intent` / `resolve_intent` 探针；
5. 对关键能力读取源码确认输入、输出、单位和失败路径；
6. 对每项能力标注 `existing_production` / `test_only` / `design_only`，不把 POC 写成已上线。

**限制：**

- 路由探针只反映本地规则路径，不代表配置真实模型后的生产结果；
- `MODEL_FROZEN` 下未验证 `model_review` 能否纠正规则误判；
- `agent_chat_stream` 流式入口未被 CORE-E2E 覆盖；
- PR #13 的具体接线未逐行审计，只确认它不是当前基线；
- 同步清单偏好路径仍不存在，路径冲突未关闭；
- 工具注册表是设计草案，未做运行时 schema 校验；
- 未运行生产测试；A0 已提交、推送并创建 Draft PR，远端 CI 仅运行仓库既有回归工作流，相关状态以 PR 正文和文末第 12 节为准；
- 已运行 A0 包一致性校验 `a0_validate_package.py`，结果为 `A0_PACKAGE_VALID`（14 份文档、54 个工具条目、45 条路由、27 条探针）。

## 9. 交付验证

| 检查 | 方法 | 结果 |
|---|---|---|
| 文档完整性 | 14 份文档存在且非空 | 通过 |
| 工具注册表 | 必填字段、唯一 ID、schema、权限、状态、实现映射 | 通过，54 个条目 |
| 路由清单 | CSV 45 行、route_id 唯一、关键字段非空 | 通过 |
| 路由探针 | 27 条、关键缺陷用例结果未漂移 | 通过 |
| 过度声明 | 扫描过度声明措辞 | 通过 |

校验脚本：`a0_validate_package.py`。输出：`A0_PACKAGE_VALID`。

**未执行：** 生产测试、真实模型调用；审计当时未执行 CI、提交、推送、PR，以上均为历史快照。归档后已提交、推送、创建 Draft PR 并运行仓库既有 CI。

## 10. 需要主控裁决的事项

1. **PR 归属**：A0 是独立 Draft PR，还是并入 PR #24？本报告默认独立分支，避免污染 CORE-E2E 的离线证据。
2. **工具注册表落地范围**：A1 是否只做只读包装和 schema 校验，还是同时接入生成 Agent 的试调用？
3. **验收 Agent 的模型边界**：验收义务提取是否允许使用模型？如果允许，必须配置第二遍确定性覆盖审计。
4. **默认入口切换条件**：A3 canary 的流量比例、回滚阈值和主控授权点。
5. **旧路由处置时点**：专项模板路由和 `parse_incremental_edit` 何时退出主链路，需在主控批准 A3 后决定。

## 11. 最终状态

```text
SCHEME_A_DIRECTION_LOCKED
LEGACY_ARCHITECTURE_AUDITED
TOOL_INVENTORY_READY
DUAL_AGENT_MIGRATION_PLAN_READY
MODEL_FROZEN
WAIT_MASTER_REVIEW
DEPLOY_NO_GO
```

## 12. 最终归档说明

本节记录归档完成后的实际状态，不覆盖前文第 0～11 节的历史快照。

- 审计内容提交：`364cbe6`，tree `3049b5a`；本说明提交后 PR #25 HEAD 会继续前进，最终合并 commit 以 PR 正文为准。
- 归档包只含文档、清单、审计脚本与审计输出，不含 `backend/app` 源码快照；生产代码 diff 为 0。
- 未运行生产测试；远端 CI 为仓库既有的 9 个回归 job，用于归档一致性检查，不构成生产验收。
- 真实模型调用为 0，`MODEL_FROZEN` 保持不变；实验性能力仍未接入生产默认路径。
- 前文“未执行 CI、提交、推送、PR”的描述属于审计当时的事实，不代表最终归档状态。
