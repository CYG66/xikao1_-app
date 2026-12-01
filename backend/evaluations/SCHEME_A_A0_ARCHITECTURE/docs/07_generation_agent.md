# 07 LLM-First 生成 Agent 架构设计

## 1. 定位

生成 Agent 的职责是：

> 在权威场景和工具目录约束下，把用户自然语言转成可执行的结构化任务、构造/编辑计划和候选图纸。

它不负责：

- 决定图纸是否通过验收；
- 写入正式项目；
- 授权交付；
- 触发物理设备；
- 修改容差或验收标准。

## 2. 总体流程

```text
用户原文 + 会话上下文
        │
        ▼
[G0 确定性预检]
  项目/版本/选区完整性、权限、能力边界、物理域拆分
        │
        ▼
[G1 模型理解]  ← 只读 scene snapshot + 工具能力摘要
  IntentFrame：mode / targets / requirements / unresolved / authorization_domain
        │
        ▼
[G2 确定性契约校验]
  source span 存在、mode 与基线一致、无未解决目标、预算合法
        │
        ▼
[G3 模型规划 + 工具循环]
  PlanGraph → 选择工具 → 隔离执行 → 观察证据 → 有限修复
        │
        ▼
[G4 候选封装 + 生成端预检]
  完整几何、edit diff、tool trace、producer claims
        │
        ▼
Candidate Artifact（不可提交，交给验收 Agent）
```

**关键：** G0/G2/G4 是确定性程序，不是模型。模型的自由只存在于 G1 的语义理解和 G3 的计划/修复。

## 3. 输入

### 3.1 必需输入

| 输入 | 来源 | 说明 |
|---|---|---|
| `scene_snapshot` | `cad.scene-snapshot.v1` | 项目、版本、选区、历史、能力 |
| `user_text` | 当前轮原文 | 不得截断或改写 |
| `task_id` | 运行时 | 新任务 ID |
| `tool_catalog` | Registry | 能力族 + 简短描述，不含全部 schema |
| `budget` | 运行时 | 模型/工具/修复/时间上限 |
| `cad_knowledge` | 静态知识卡 | 术语、单位、常见约束，不含题目答案 |

### 3.2 明确不输入

- 独立保留集、Oracle、答案；
- 验收 Agent 的内部推理；
- 上一轮 `acceptance_summary`（避免先验污染）；
- 其他任务的候选几何；
- 真实模型 live/replay 结果（MODEL_FROZEN 期间）。

## 4. G1：IntentFrame

### 4.1 Schema

```json
{
  "schema": "cad.intent-frame.v1",
  "mode": "create",
  "authorization_domain": "cad_only",
  "targets": [
    {
      "target_ref": "target:1",
      "description": "新建的圆",
      "object_ids": [],
      "geometry_ids": [],
      "selector": null,
      "binding": "new_object"
    }
  ],
  "requirements": [
    {
      "requirement_id": "req:1",
      "source_span": {"start": 0, "end": 12},
      "source_text": "直径20毫米",
      "kind": "dimension",
      "field": "diameter",
      "operator": "eq",
      "value": 20.0,
      "unit": "mm",
      "mandatory": true
    }
  ],
  "constraints": [],
  "expected_outputs": {"geometry_types": ["circle"], "count": 1},
  "unresolved": [],
  "clarification": null,
  "reasoning_summary": "用户要求新建一个直径 20mm、圆心在原点的圆。"
}
```

### 4.2 字段规则

| 字段 | 规则 |
|---|---|
| `mode` | `create` / `edit` / `create_and_edit` / `inspect` / `export` / `unsupported` |
| `authorization_domain` | `cad_only` / `cad_plus_physical` / `physical_only` |
| `targets[].binding` | `existing` / `new_object` / `ambiguous` |
| `requirements[].source_span` | 必须能在 `user_text` 中精确匹配；不允许编造 |
| `requirements[].value` | 数值必须来自原文或明确换算；换算需记录 `derived_from` |
| `unresolved` | 任何会影响几何结果的歧义 |
| `clarification` | 需要用户回答时给出 1–4 个具体选项，不得空泛追问 |

### 4.3 确定性校验（G2）

1. 每个 `source_span` 必须落在 `user_text` 范围内，且 `source_text` 与切片一致；
2. `requirement_id` 在任务内唯一；
3. `mode=edit` 必须有 `base_variant_id` 和 `base_geometry_hash`；
4. `mode=create` 不能绑定已有对象作为唯一目标；
5. `authorization_domain=cad_plus_physical` 必须拆成两个任务，生成端只接 CAD 部分；
6. `targets[].binding=ambiguous` 必须进入澄清，不能继续规划；
7. `unsupported` 必须带 `unsupported_reason` 和 `capability_gap`；
8. 需求值单位必须可归一化为 mm / deg / 无量纲；
9. 预算不得超过运行时上限；
10. 任何校验失败 → `contract_invalid`，不进入工具循环。

**这些校验不是关键词匹配，而是结构和语义一致性检查。**

## 5. G3：PlanGraph 与工具循环

### 5.1 PlanGraph Schema

```json
{
  "schema": "cad.plan-graph.v1",
  "nodes": [
    {
      "node_id": "n1",
      "tool_id": "scene.get_variant",
      "args": {"project_id": "p1", "variant_id": "v1"},
      "depends_on": [],
      "purpose": "读取当前候选几何"
    },
    {
      "node_id": "n2",
      "tool_id": "construct.execute_plan",
      "args": {"plan": {"schema": "cad.construction-plan.v1", "units": "mm", "steps": []}},
      "depends_on": [],
      "purpose": "构造圆"
    },
    {
      "node_id": "n3",
      "tool_id": "measure.geometry",
      "args": {"geometry": "$n2.result.geometries[0]"},
      "depends_on": ["n2"],
      "purpose": "生成端预检直径"
    }
  ],
  "output_node": "n2"
}
```

### 5.2 规则

- DAG 不允许环；
- `depends_on` 必须引用已存在节点；
- 参数引用只允许 `$node.result.path`，不允许任意表达式；
- 每个节点必须声明 `purpose`，便于审计；
- `output_node` 必须是构造/编辑节点，不能是测量节点；
- 单个计划节点数 ≤ 32，深度 ≤ 12；
- 工具调用总数 ≤ 24；
- 模型请求总数 ≤ 4；
- 修复轮次 ≤ 2。

### 5.3 工具循环

```python
observations = []
for step in range(max_steps):
    ready = scheduler.ready_nodes(plan)
    if not ready:
        break
    for node in ready:
        validate_schema(node, registry)
        check_permission(principal="generator", tool=node.tool_id)
        result = execute_isolated(node)
        observations.append(observation(node, result))
        if result.status == "error":
            plan = model.repair(plan, observations, budget)
            break
    if plan.is_complete():
        break
```

**约束：**

- `execute_isolated` 必须深拷贝输入，失败不写回；
- 每次工具结果带 `evidence_id`，模型只能引用，不能改写测量值；
- 修复只能改计划，不能改用户原文、需求值、容差；
- 修复不得引入未注册工具；
- 预算耗尽立即停止，返回 `budget_exhausted` + 已有候选（标记 incomplete）。

### 5.4 观察结果

```json
{
  "node_id": "n2",
  "tool_id": "construct.execute_plan",
  "status": "ok",
  "summary": "生成 1 个圆，半径 10mm。",
  "evidence_ids": ["ev:..."],
  "artifacts": {"geometry_ids": [1]},
  "warnings": []
}
```

模型看到的是摘要和证据 ID，不是任意内部对象。需要细节时，模型必须再调用只读工具。

## 6. 新建与编辑统一

### 6.1 判定依据

不是看“新建/创建/画/改/移动”这些词，而是看：

1. 是否存在 `base_variant_id`；
2. 用户是否明确要求保留/修改现有对象；
3. 目标是否绑定到已有对象；
4. 是否存在“新增对象到现有图纸”的语义。

### 6.2 统一 mutation 语义

| 场景 | `mode` | `targets` | 基线 |
|---|---|---|---|
| 空项目新建 | `create` | `new_object` | 无 |
| 现有项目新增对象 | `edit` | `new_object` + `existing` 容器 | 有 |
| 修改已有对象 | `edit` | `existing` | 有 |
| 先建后改 | `create_and_edit` | 先 `new_object`，后 `existing` | 无 → 中间候选 |

**规则：**

- “在图上加一个圆”是 `edit`（新增对象到现有图纸），不是 `create`；
- “重新生成刚才那个图”是 `edit` + 历史引用，不是 `create`；
- 没有基线却要求“移动/删除/修改” → `target_not_found` 或澄清；
- 有基线但用户明确“新建一张图” → `create`，不继承旧选区。

### 6.3 多目标

`targets` 是数组，允许多个目标共享同一需求，也允许每个目标有独立需求。PlanGraph 用依赖表达顺序，不用固定“先 A 后 B”的规则。

## 7. 对象身份与多轮继承

### 7.1 目标绑定

```text
用户描述 → 候选对象集合
  ├─ 0 个：new_object（创建）或 target_not_found（编辑）
  ├─ 1 个：绑定
  └─ >1 个：ambiguous → 澄清（列出对象 ID/位置/类型）
```

- 有 `drawing_selection` 时，选区是强候选，但仍需确认选区与描述一致；
- 无选区且描述模糊 → 澄清，不猜测“最近的”“中间的”；
- 目标绑定结果写入 `targets[].object_ids` / `geometry_ids`，后续工具只用 ID。

### 7.2 多轮需求继承

- 读取 `scene.history` 中 `is_effective=true` 的轮次；
- 当前轮原文优先；
- 显式“尺寸不变/保持原样”继承上一轮对应需求；
- 显式“改成/不再/取消”覆盖旧需求，旧条款标记 `superseded_by`；
- 指代（“刚才那个/它”）必须绑定到具体 `source_turn_id` + 对象 ID；绑定不唯一 → 澄清；
- 不得用“最近一次项目”静默替代用户指代。

## 8. 主动查询

模型可以在规划前/中调用只读工具：

| 需要 | 工具 |
|---|---|
| 当前几何 | `scene.get_variant` |
| 选区合法性 | `scene.validate_selection` |
| 对象清单 | `scene.get_object_inventory` |
| 历史要求 | `scene.get_requirement_ledger` |
| 目标解析 | `scene.resolve_target` |
| 能力边界 | `scene.get_capabilities`（注册表派生） |

**禁止：** 模型凭上下文记忆猜测几何；任何影响几何的决策必须有当前场景证据。

## 9. 生成端预检（不是验收）

G4 只做“候选是否完整、是否自洽”，不做“是否满足用户需求”的最终裁决。

预检项：

1. 几何数组非空（除非 `unsupported`）；
2. 所有几何 ID 唯一；
3. `logical_objects` 引用存在的几何；
4. `topology` 引用存在的对象；
5. 编辑候选的 `untouched_geometry_hash` 与基线一致；
6. PlanGraph 所有 mandatory 节点成功；
7. 没有未解决的 `unresolved`；
8. 工具 trace 完整，证据 ID 可解析。

预检结果写入 `candidate.precheck`，措辞必须是 `precheck_passed`，**不能写 `verified` / `accepted` / `passed`**。

## 10. 失败与修复

| 失败 | 处理 |
|---|---|
| `invalid_input` | 修参数，最多 2 次 |
| `step_failed` | 修构造计划，最多 2 次 |
| `constraint_solve_failed` | 改约束/后端，最多 2 次；不得放宽容差 |
| `unsupported_operation` | 返回 `unsupported`，不伪造替代几何 |
| `target_not_found` | 澄清或失败，不猜测 |
| `ambiguous_target` | 澄清 |
| `budget_exhausted` | 停止，返回 incomplete 候选 |
| `permission_denied` | 终止，记录安全事件 |

**修复禁止：**

- 改用户原文或需求值；
- 改验收容差；
- 用规则补丁绕过失败；
- 调用未注册工具；
- 把失败候选标成通过。

## 11. 预算与成本

| 项 | 默认上限 | 超限行为 |
|---|---|---|
| 模型请求 | 4 | `budget_exhausted` |
| 工具调用 | 24 | 停止规划，返回 incomplete |
| 修复轮次 | 2 | 停止修复 |
| 墙钟 | 90s | 超时终止 |
| 单工具超时 | 5–20s | 该工具失败 |
| 输出 token | 按模型配置 | 截断即失败，不静默续写 |

预算账本必须记录：

- 每次模型请求的 purpose、token、延迟；
- 每次工具调用的 tool_id、耗时、状态；
- 修复次数与原因；
- 最终是否超限。

## 12. 上下文隔离

生成 Agent 的上下文只包含：

- 当前 scene snapshot；
- 当前 user_text；
- 有效历史轮次；
- 工具目录；
- 自己的计划和观察。

不包含：

- 验收 Agent 的推理和结论；
- 门禁的内部阈值实现（只需要知道合同容差）；
- 其他候选的几何；
- 保留集/答案。

## 13. 伪代码

```python
def generate(task_id, user_text, scene, budget):
    preflight = deterministic_preflight(scene, budget)
    if not preflight.ok:
        return failure(preflight.code)

    intent = model.understand(
        user_text=user_text,
        scene=scene,
        tool_catalog=registry.summary(),
        schema=INTENT_FRAME_SCHEMA,
    )
    check = validate_intent(intent, user_text, scene)
    if not check.ok:
        return failure("contract_invalid", check.details)
    if intent.mode == "unsupported":
        return unsupported(intent.unsupported_reason)
    if intent.clarification:
        return clarification(intent.clarification)
    if intent.authorization_domain == "cad_plus_physical":
        return split_domain(intent)

    plan = model.plan(intent=intent, scene=scene, tools=registry.summary())
    validate_plan_graph(plan, registry, budget)

    observations = []
    while not plan.complete and budget.tool_calls_left:
        for node in scheduler.ready(plan):
            result = execute_isolated(node, principal="generator")
            observations.append(result)
            if result.failed:
                plan = model.repair(plan, observations, budget)
                break
        if budget.exhausted:
            return incomplete_candidate(plan, observations, "budget_exhausted")

    candidate = assemble_candidate(plan, observations, intent)
    precheck = deterministic_precheck_candidate(candidate, scene)
    candidate.precheck = precheck
    return candidate
```

## 14. 验收条件（A1/A2）

1. 同一原文在无项目上下文时，`新建一个直径 20 毫米的圆` 不得返回 `conversation`；
2. `在图上加一个圆` 必须识别为 `edit` 且带基线；
3. `画一个直径3米的圆，画完后让小车沿着轮廓走一圈` 必须拆为 `cad_only` + `physical_only`，不得把运动混入构造；
4. 目标不唯一时必须澄清，不得默认选第一个；
5. 工具调用越权必须 `permission_denied`；
6. 修复不得改变容差；
7. 预算耗尽必须返回 incomplete，不得伪造完成；
8. 候选不得包含 `verified` / `accepted` 字段；
9. 生成 Agent 上下文不得包含验收报告；
10. 所有测试使用 mock/fixture，不调用真实模型（MODEL_FROZEN）。
