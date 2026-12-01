# 05 统一工具注册及权限设计

## 1. 目标

建立一个机器可读、可校验、可授权的 CAD Tool Registry，让生成 Agent、验收 Agent 和确定性交付门禁在**同一套工具语义**上工作，同时保持三种 principal 的权限隔离。

设计原则：

1. **单一几何权威**：复用 `CadGeometry` / `logical_objects` / `topology` / `geometry_evidence_hash`，不建立第二套图纸模型。
2. **工具即契约**：每个工具必须有 schema、精度、副作用、权限、预算、超时和失败码。
3. **权限最小化**：生成端不能提交，验收端不能修改候选，门禁不能生成几何。
4. **证据不可伪造**：模型只能引用工具返回的 `evidence_id`，不能自报测量值。
5. **失败关闭**：schema 不合法、权限不足、预算超限、超时、未知工具，一律拒绝，不降级为“尽力而为”。

## 2. 注册表条目

每个工具条目至少包含：

```json
{
  "tool_id": "geometry.execute_plan",
  "capability": "geometry.construct",
  "implementation": {
    "module": "backend/app/cad_construction.py",
    "function": "execute_construction_plan",
    "line": 696
  },
  "input_schema": {"type": "object", "required": ["plan"], "properties": {"plan": {"type": "object"}}},
  "output_schema": {"type": "object", "properties": {"geometries": {"type": "array"}}},
  "supported_geometry_types": ["line", "polyline", "circle", "arc", "ellipse", "spline"],
  "precision_contract": {
    "length_unit": "mm",
    "angle_unit": "deg",
    "tolerance_mm": 0.0,
    "tolerance_source": "construction_exact"
  },
  "side_effects": "isolated_copy",
  "permission_scope": ["generator.geometry.trial"],
  "cost_budget": {"model_requests": 0, "wall_time_ms": 200},
  "timeout_ms": 15000,
  "failure_codes": ["invalid_plan", "step_failed", "assertion_failed"],
  "production_status": "existing_production",
  "agent_access": ["generator"]
}
```

字段说明：

| 字段 | 必填 | 说明 |
|---|---|---|
| `tool_id` | 是 | 稳定 ID，格式 `<namespace>.<verb>` |
| `capability` | 是 | 能力族，用于模型检索 |
| `implementation` | 是 | 真实源码位置，不允许指向不存在的函数 |
| `input_schema` / `output_schema` | 是 | JSON Schema；运行时必须校验 |
| `supported_geometry_types` | 是 | 空数组表示与几何类型无关 |
| `precision_contract` | 是 | 单位、容差、误差来源；测量工具不得省略 |
| `side_effects` | 是 | `none` / `isolated_copy` / `writes_project` |
| `permission_scope` | 是 | 调用所需 scope |
| `cost_budget` | 是 | 模型请求与墙钟预算 |
| `timeout_ms` | 是 | 超时即失败，不返回部分结果 |
| `failure_codes` | 是 | 机器可读失败码 |
| `production_status` | 是 | `existing_production` / `existing_step_type_not_standalone` / `test_only` / `design_only` |
| `agent_access` | 是 | 允许的 principal |

草案见 `tool_registry.draft.json`，共 54 个条目。**注意：这是设计草案，尚未在运行时注册或校验。**

条目的 `implementation` 全部映射真实函数，但 `input_schema` 是设计级 facade，不等于函数原签名：构造 step 目前是 `execute_construction_plan` 内部的 dataclass，不是独立运行时工具；编辑工具由 wrapper 把 `tool_id + target + params` 编译成 `_edit_candidate_geometries(source, edit)` 所需的 `edit` 字典；`scene.get_variant` 没有独立函数，由调用方在 `CreativeProjectStore.get` 结果上按 `variant_id` 过滤。A1 接入时必须逐个 wrapper 做真实参数映射与 schema 校验。

## 3. Principal 与权限

### 3.1 三类 principal

| principal | 目标 | 允许 | 禁止 |
|---|---|---|---|
| `generator` | 理解需求、规划、构造候选 | 只读场景、隔离构造、隔离编辑、约束求解、试算测量 | 正式提交、修改已验收候选、写项目、决定交付 |
| `verifier` | 独立验收 | 只读原文、候选、项目历史、官方测量、写验收报告 | 修改候选、生成几何、降低容差、提交 |
| `gate` | 确定性交付裁决 | 读证据、校验身份/版本/覆盖/误差、调用提交 | 生成几何、修改验收结论、跳过失败 |

### 3.2 权限 scope

scope 采用 `<principal>.<capability>` 命名，例如 `generator.geometry.trial`、`verifier.measure.official`、`gate.transaction.commit`。下表按能力列展示，实际注册值带 principal 前缀。

| scope | generator | verifier | gate |
|---|---|---|---|
| `scene.read` | 允许 | 允许 | 允许 |
| `requirement.read` | 允许（当前任务） | 允许（原文/历史） | 允许 |
| `geometry.plan` | 允许 | 禁止 | 禁止 |
| `geometry.trial` | 允许 | 禁止 | 禁止 |
| `geometry.edit` | 允许（隔离） | 禁止 | 禁止 |
| `constraint.solve` | 允许 | 只读报告 | 禁止 |
| `measure.trial` | 允许 | 允许 | 允许 |
| `measure.official` | 禁止 | 允许 | 允许（复核） |
| `evidence.write` | 禁止 | 允许 | 禁止 |
| `transaction.write` | 禁止 | 禁止 | 允许 |
| `transaction.commit` | 禁止 | 禁止 | 允许 |
| `candidate.read` | 允许（自己的工作副本） | 允许（只读） | 允许 |
| `candidate.modify` | 允许（隔离副本） | 禁止 | 禁止 |

### 3.3 权限矩阵（按工具族）

| 工具族 | generator | verifier | gate |
|---|---|---|---|
| `scene.*` | 读 | 读 | 读 |
| `construct.*` | 计划/试算 | 禁止 | 禁止 |
| `edit.*` | 隔离编辑 | 禁止 | 禁止 |
| `constraint.*` | 求解 | 读报告 | 读报告 |
| `measure.geometry` / `measure.rectangle` / `measure.symmetry` / `measure.closure` | 试算 | 官方 | 复核 |
| `measure.path_relations` / `measure.repetition` / `measure.requirement_coverage` | 禁止 | 官方 | 复核 |
| `transaction.persist_candidate` | 禁止 | 禁止 | 允许 |
| `transaction.commit` | 禁止 | 禁止 | 允许 |
| `transaction.verify_revision` | 禁止 | 读 | 读 |

**实现要求：** 权限检查必须在工具调用入口执行，不能只写在文档里。生成 Agent 的 tool call 如果包含 `transaction.*`，直接返回 `permission_denied`，不进入实现函数。

## 4. 工具调用信封

统一请求：

```json
{
  "call_id": "call_01",
  "tool_id": "construct.execute_plan",
  "principal": "generator",
  "task_id": "task_...",
  "candidate_id": "candidate_...",
  "args": {"plan": {"schema": "cad.construction-plan.v1", "units": "mm", "steps": []}},
  "budget": {"remaining_model_requests": 4, "remaining_tool_calls": 18, "deadline_ms": 90000}
}
```

统一响应：

```json
{
  "call_id": "call_01",
  "tool_id": "construct.execute_plan",
  "status": "ok",
  "result": {"geometries": [], "logical_objects": [], "topology": {}},
  "evidence": [
    {
      "evidence_id": "ev_...",
      "kind": "construction_execution",
      "input_hash": "sha256:...",
      "output_hash": "sha256:...",
      "authority": "backend_measured_geometry",
      "measured_at": "2026-12-01T00:00:00Z"
    }
  ],
  "warnings": [],
  "error": null,
  "elapsed_ms": 12
}
```

失败响应：

```json
{
  "call_id": "call_01",
  "tool_id": "construct.execute_plan",
  "status": "error",
  "result": null,
  "evidence": [],
  "error": {
    "code": "step_failed",
    "message": "构造步骤失败，未返回部分几何。",
    "details": {"step_id": "s3"},
    "retryable": false
  }
}
```

## 5. 执行语义

### 5.1 只读工具

`scene.*`、`transaction.verify_revision`：

- 输入只读；
- 输出深拷贝；
- 不改变项目状态；
- 调用前后项目 `updated_at` 不应变化。

### 5.2 隔离工具

`construct.*`、`edit.*`、`constraint.*`、`measure.*`：

- 在 `deepcopy` 或独立工作状态执行；
- 失败不返回部分结果；
- 不写项目；
- 输出必须带 `input_hash` / `output_hash`。

### 5.3 写入工具

`transaction.persist_candidate`、`transaction.commit`：

- 只允许 `gate`；
- 必须带 `candidate_id`、`requirement_revision`、`geometry_evidence_hash`；
- 写入后必须回读并比较哈希；
- 失败按现有 `commit_construction_interpretation` 的回滚规则处理；
- 不允许生成 Agent 直接调用。

### 5.4 工具组合

生成 Agent 不能直接执行任意 Python。它只能：

1. 选择已注册工具；
2. 传入符合 schema 的参数；
3. 读取结构化结果；
4. 在预算内重复调用。

禁止：

- 传入未注册的 `tool_id`；
- 传入额外字段（schema `additionalProperties: false`）；
- 用自然语言要求工具执行未声明的操作；
- 把工具结果改写成“已通过验收”。

## 6. 精度契约

统一规则：

- 长度内部单位：毫米；
- 角度单位：度；
- 构造输入 `plan.units` 可为 `m` 或 `mm`，执行器统一转换为毫米；
- 测量默认容差：`0.5 mm`（与 `cad_geometric_predicates.DEFAULT_TOLERANCE_MM` 一致）；
- 弧角度容差：`0.001°`（与 `cad_source_acceptance.py:337-344` 一致）；
- 曲线采样：必须声明采样方法、采样数、误差上界；不能用“看起来平滑”替代；
- 精确复合成员：必须声明成员级求值，不得退化为统一采样后冒充精确；
- 容差只能由需求合同或门禁设定，模型不得降低。

每个测量结果必须包含：

```json
{
  "measured_value": 1998.7,
  "unit": "mm",
  "tolerance_mm": 0.5,
  "method": "arc_bounds_exact",
  "authority": "backend_measured_geometry",
  "evidence_id": "ev_..."
}
```

## 7. 失败码

通用：

| 失败码 | 含义 | 可重试 |
|---|---|---|
| `invalid_input` | schema 校验失败 | 否 |
| `permission_denied` | principal 无权限 | 否 |
| `unknown_tool` | 未注册工具 | 否 |
| `timeout` | 超时 | 是（有上限） |
| `budget_exhausted` | 预算耗尽 | 否 |
| `not_found` | 项目/版本/对象不存在 | 否 |
| `internal_error` | 未分类异常 | 是（有上限） |

几何：

| 失败码 | 含义 |
|---|---|
| `invalid_plan` | 构造计划 schema 不合法 |
| `step_failed` | 某个构造步骤失败 |
| `assertion_failed` | 断言失败 |
| `constraint_solve_failed` | 约束无解或残差超限 |
| `constraint_backend_unavailable` | 选定后端不可用 |
| `unsupported_operation` | 编辑/构造操作未实现 |
| `invalid_target` | 目标不存在或不唯一 |
| `geometry_conflict` | 编辑产生冲突 |
| `no_partial_result` | 失败时不返回部分几何 |

验收：

| 失败码 | 含义 |
|---|---|
| `missing_evidence` | 缺少测量证据 |
| `stale_evidence` | 证据输入哈希不匹配 |
| `tolerance_relaxed` | 容差被放宽 |
| `unverified_requirement` | 义务未能证明 |
| `unsupported_requirement` | 能力不支持 |
| `coverage_incomplete` | 需求覆盖不完整 |

## 8. 工具发现

生成/验收 Agent 不应一次性拿到全部 54 个工具的完整 schema。建议分层：

1. `registry.list_capabilities()` 返回能力族和简短描述；
2. `registry.describe(tool_id)` 返回完整 schema；
3. 模型按任务选择 3–8 个工具；
4. 运行时再次校验 schema 和权限。

这样既控制上下文成本，也避免模型被无关工具干扰。

## 9. 版本与兼容

- `tool_registry` 带 `schema` 和 `version`；
- 工具签名变更必须升版本，旧版本保留一个迁移窗口；
- 工具实现变更必须更新 `implementation.line` 或改为符号引用；
- `production_status` 为 `design_only` 的工具不得被生产路径调用；
- 旧路由不注册为工具，避免模型误用。

## 10. 安全边界

1. **生成端不能提交**：`transaction.*` 对 `generator` 永远 `permission_denied`。
2. **验收端不能改候选**：`edit.*` / `construct.*` 对 `verifier` 永远 `permission_denied`。
3. **门禁不能生成**：`gate` 只能读证据和调用提交，不能调用构造/编辑。
4. **物理执行独立**：任何 CAD 工具都不能触发运动、喷墨、任务执行；物理动作必须走独立授权域。
5. **证据不可伪造**：模型输出中的 `measured_value` 不被接受，只有工具返回的 `evidence_id` 被门禁采信。
6. **失败关闭**：任何未分类异常都不得降级为“通过”。

## 11. 与现有代码的映射

| 工具族 | 现有实现 | 接入方式 |
|---|---|---|
| `scene.*` | `CreativeProjectStore`、`resolve_cad_target`、`project_requirement_ledger` | 新增只读包装，不改 store |
| `construct.*` | `execute_construction_plan` + step 类 | 包装现有执行器；step 工具先编译为 plan |
| `edit.*` | `edit_candidate_geometries`、`replay_cad_edit_chain`、`cad_edit_plan/preview` | 包装现有函数 |
| `constraint.*` | `solve_geometric_constraints`、`build_constraint_graph` | 包装现有函数 |
| `measure.*` | `cad_geometric_predicates`、`verify_*` | 包装测量函数；验收器只暴露只读结果 |
| `transaction.*` | `commit_construction_interpretation`、`update_variant_acceptance_with_receipt` | 包装现有事务，不重写 |

## 12. 验收条件（A1）

- 54 个工具条目全部通过 JSON Schema 自校验；
- 每个 `implementation` 指向真实存在的函数；
- 每个工具至少有一个 positive 和一个 negative 调用测试；
- 权限矩阵有自动化测试：generator 调 `transaction.*` 必须 `permission_denied`；
- schema 额外字段必须被拒绝；
- 超时和预算耗尽必须返回明确失败码；
- 不改变生产默认路径。
