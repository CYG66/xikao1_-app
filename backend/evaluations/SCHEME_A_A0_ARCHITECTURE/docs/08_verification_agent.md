# 08 独立验收 Agent 架构设计

## 1. 定位

验收 Agent 的职责不是“看图觉得对不对”，而是：

> 独立读取用户原文、有效历史和权威场景，提取验收义务，绑定目标对象，调用数学测量工具，输出逐条可追溯的验收结论。

它不负责：

- 修改候选图纸；
- 生成或补全几何；
- 降低容差；
- 覆盖确定性数学失败；
- 直接授权交付；
- 把生成端的完成声明当作证据。

## 2. 独立性要求

### 2.1 上下文隔离

验收 Agent 的上下文只包含：

- 用户原文（当前轮 + 有效历史）；
- 权威场景快照（项目、版本、几何、对象、选区）；
- 候选几何（只读）；
- 工具目录中的测量工具；
- 自己的义务账本和测量结果。

**不包含：**

- 生成 Agent 的 `IntentFrame`；
- 生成 Agent 的 `PlanGraph`；
- 生成 Agent 的 `producer_claims`；
- 生成 Agent 的 `precheck`；
- 上一轮 `acceptance_summary` 的通过结论；
- 门禁内部实现细节。

### 2.2 任务上下文隔离

生成与验收使用不同的 `task_context`：

```text
generation_context: user_text + scene + tools + intent + plan + observations
verification_context: user_text + effective_history + scene + candidate + measurement_tools
```

两边可以共享只读的 `scene_snapshot` 和 `tool_registry`，但不能共享可变的推理状态。

### 2.3 证据隔离

- 验收 Agent 只能使用自己调用测量工具产生的 `evidence_id`；
- 生成端的 `evidence_id` 只能作为交叉参考，不能作为验收依据；
- 每条证据必须绑定当前 `candidate_geometry_hash`；
- 过期证据 → `stale_evidence`。

## 3. 总体流程

```text
用户原文 + 有效历史 + 权威场景 + 候选几何
        │
        ▼
[V0 确定性预检]
  候选完整性、版本哈希、只读权限、能力边界
        │
        ▼
[V1 独立义务提取]
  Clause Ledger：逐段分类 + Requirement Ledger
        │
        ▼
[V2 覆盖审计]
  独立第二遍，只读原文和 Clause Ledger，找遗漏
        │
        ▼
[V3 目标绑定]
  每个义务绑定 object_id / geometry_id；不唯一 → 澄清/无法验收
        │
        ▼
[V4 证据计划]
  requirement → measurement tool + 参数 + 期望值 + 容差
        │
        ▼
[V5 执行官方测量]
  只读工具，产生 evidence
        │
        ▼
[V6 判定与诊断]
  verified / failed / unverified / unsupported / not_applicable
        │
        ▼
Acceptance Report（只读，交门禁）
```

## 4. V1：独立义务提取

### 4.1 Clause Ledger

先把原文切成**可覆盖的片段**，再对每段分类。切片是确定性的，语义分类是模型的。

切片规则：

1. 按段落、换行、`。`、`；`、`！`、`？` 切分；
2. 长句可按 `，` 切分，但必须保留字符区间；
3. 每个片段记录 `start` / `end` / `text`；
4. 所有片段必须**无重叠、无遗漏**地覆盖原文非空白字符；
5. 片段不改变原文，不做同义改写。

Clause Ledger Schema：

```json
{
  "schema": "cad.clause-ledger.v1",
  "source_text_hash": "sha256:...",
  "clauses": [
    {
      "clause_id": "clause:...",
      "start": 0,
      "end": 12,
      "text": "新建一个直径20毫米的圆",
      "disposition": "requirement",
      "requirement_ids": ["req:..."]
    }
  ],
  "coverage": {
    "total_chars": 34,
    "covered_chars": 34,
    "gaps": [],
    "overlaps": []
  }
}
```

`disposition` 取值：

| 值 | 含义 |
|---|---|
| `requirement` | 对几何/属性/关系的硬性要求 |
| `constraint` | 约束条件（相切、平行、对称等） |
| `context` | 背景说明，不构成验收义务 |
| `meta` | 对流程/格式的说明 |
| `ambiguous` | 语义不清，需要澄清 |
| `out_of_scope` | 物理执行、设备动作等非 CAD 义务 |
| `unsupported` | CAD 能力不支持 |

**规则：**

- `requirement` / `constraint` 必须至少产生一个 `requirement_id`；
- `ambiguous` 必须带 `clarification_question`；
- `out_of_scope` 必须带 `handoff_domain`；
- `unsupported` 必须带 `capability_gap`；
- 任何片段没有 `disposition` → `coverage_gap`，不能通过。

### 4.2 Requirement Ledger

```json
{
  "schema": "cad.requirement-ledger.v1",
  "task_id": "task:...",
  "requirements": [
    {
      "requirement_id": "req:...",
      "source_clause_id": "clause:...",
      "source_text": "直径20毫米",
      "kind": "dimension",
      "field": "diameter",
      "operator": "eq",
      "expected": {"value": 20.0, "unit": "mm"},
      "tolerance": {"value": 0.5, "unit": "mm", "source": "default"},
      "mandatory": true,
      "target_ref": "target:1",
      "measurement_hint": "measure.geometry"
    }
  ]
}
```

### 4.3 需求类型

| kind | 示例 | 测量方式 |
|---|---|---|
| `dimension` | 直径 20mm、宽 3m | 几何属性/包围盒 |
| `position` | 圆心在 (0,0) | 坐标读取 |
| `count` | 8 个圆 | 对象计数 |
| `topology` | 闭合、连通、相切 | `measure.closure` / `measure.path_relations` |
| `relation` | 平行、垂直、同心、对称 | 关系验证器 |
| `pattern` | 均匀分布、阵列 | `measure.repetition` |
| `preservation` | 其他对象不变 | 非目标哈希 |
| `export` | 导出 DXF | 导出结果存在性 |
| `unit` | 坐标单位为毫米 | 单位归一化检查 |
| `style` | 图层/线型/文字 | 属性读取 |
| `negative` | 不要新建图纸 | 基线/项目状态检查 |

**未知 kind** → `unsupported`，不得猜测测量方式。

## 5. V2：覆盖审计（防遗漏）

仅靠验收 Agent 自称“全部覆盖”不可信。增加一个**独立第二遍**：

### 5.1 输入

- 用户原文；
- Clause Ledger（只含片段和 disposition，不含主验收的测量结论）；
- 能力边界。

### 5.2 输出

```json
{
  "schema": "cad.coverage-audit.v1",
  "additional_requirements": [
    {
      "source_clause_id": "clause:...",
      "source_text": "...",
      "kind": "relation",
      "reason": "主验收未提取该关系"
    }
  ],
  "suspicious_clauses": [
    {"clause_id": "clause:...", "reason": "被标为 context，但包含数值约束"}
  ],
  "audit_verdict": "complete"
}
```

### 5.3 规则

- 审计只看原文和片段分类，不看主验收的 `verified` 结论，避免被锚定；
- 发现新义务 → 合并进 Requirement Ledger，重新执行测量；
- 发现片段分类可疑 → 降级为 `ambiguous`，要求澄清或标 `unverified`；
- `audit_verdict` 只能是 `complete` / `additional_found` / `needs_clarification`；
- 审计本身也受预算约束（默认 1 次模型请求）。

### 5.4 门禁侧的独立覆盖检查

门禁不信任 `audit_verdict`，还要做确定性检查：

1. Clause Ledger 的区间并集必须覆盖原文非空白字符，且无重叠；
2. 每个 `requirement` / `constraint` 片段至少有一个 `requirement_id`；
3. 每个 mandatory requirement 必须有当前候选的证据；
4. Requirement Ledger 的 `source_text` 必须能在原文中定位；
5. 比较生成端 Task Contract 与验收端 Requirement Ledger 的 `requirement_id` 集合：
   - 生成端有、验收端无 → `coverage_gap`；
   - 验收端有、生成端无 → 以验收端为准，补测；
6. 任何 `ambiguous` / `unsupported` / `out_of_scope` 未处置 → 不能 `pass`。

## 6. V3：目标绑定

### 6.1 绑定规则

```text
requirement.target_ref
  ├─ 明确 object_id → 校验存在
  ├─ 明确 geometry_id → 校验存在
  ├─ 描述性引用 → scene.resolve_target
  │     ├─ 唯一 → 绑定
  │     ├─ 多个 → ambiguous_requirement_target
  │     └─ 零个 → missing_target
  └─ 无目标（全局要求）→ 适用于全部相关对象
```

### 6.2 禁止

- 不允许多个候选时默认选第一个；
- 不允许用“最近的/中间的/最大的”作为隐式规则而不读取几何；
- 不允许把生成端的 `logical_objects` 直接当作验收对象，必须独立校验；
- 不允许目标绑定失败时仍然给 `verified`。

## 7. V4：证据计划

每个义务生成一个证据节点：

```json
{
  "evidence_plan_id": "ep:...",
  "requirement_id": "req:...",
  "tool_id": "measure.geometry",
  "args": {"geometry_id": 1},
  "expected": {"value": 20.0, "unit": "mm"},
  "tolerance": {"value": 0.5, "unit": "mm"},
  "method": "circle_radius_exact",
  "mandatory": true
}
```

规则：

- 工具必须属于 `measure.*`，且 `agent_access` 包含 `verifier`；
- 参数只能引用只读场景/候选；
- 期望值来自 Requirement Ledger；
- 容差来自原文或默认策略，不能由模型调整；
- 每个 mandatory 义务至少一个证据节点；
- 一个证据节点只能服务一个义务（可复用测量结果，但证据 ID 必须独立绑定）。

## 8. V5：执行官方测量

### 8.1 执行约束

- 只调用 `measure.*`；
- 工具在只读快照上执行；
- 不调用 `construct.*` / `edit.*` / `transaction.*`；
- 测量结果由工具返回，模型不得自行计算最终值；
- 每次测量记录 `input_hash` / `output_hash` / `candidate_geometry_hash`。

### 8.2 容差策略

| 类型 | 默认容差 | 来源 |
|---|---|---|
| 长度 | 0.5 mm | `DEFAULT_TOLERANCE_MM` |
| 角度 | 0.5° | 通用角度 |
| 圆弧端点角 | 0.001° | 现有 source acceptance |
| 比例 | 0.001 | 相对误差 |
| 计数 | 0 | 精确 |
| 闭合间隙 | 0.5 mm | 长度容差 |
| 对称/Hausdorff | 0.5 mm | 长度容差 |

**规则：**

- 原文显式容差优先；
- 原文未给容差 → 默认；
- 验收 Agent 不得放宽容差；
- 放宽容差 → `tolerance_relaxed`，直接 fail；
- 收紧容差可以，但必须记录理由。

### 8.3 测量方法

| 需求 | 工具 | 说明 |
|---|---|---|
| 半径/直径 | `measure.geometry` | 直接读取圆属性 |
| 宽高/包围盒 | `measure.rectangle` | 轴对齐/旋转矩形 |
| 对称 | `measure.symmetry` | Hausdorff 上下界 |
| 闭合 | `measure.closure` | 间隙 + 角点 |
| 路径关系 | `measure.path_relations` | 相切/连续/相交 |
| 重复/阵列 | `measure.repetition` | 数量、间距、旋转重复 |
| 覆盖 | `measure.requirement_coverage` | 仅作交叉检查，不作为唯一依据 |
| 文本 | 属性读取 | 不支持 → `unsupported` |
| 面积 | `measure.geometry` | 解析面积 |
| 曲率 | 曲线采样 | 必须声明误差界 |

## 9. V6：判定

### 9.1 单条判定

```text
expected, measured, tolerance
  ├─ |measured - expected| <= tolerance → verified
  ├─ |measured - expected| > tolerance → failed
  ├─ 无法测量/工具不支持 → unverified / unsupported
  └─ 目标不存在 → missing
```

### 9.2 总体判定

| verdict | 条件 |
|---|---|
| `pass` | 所有 mandatory 需求 `verified`；无 `failed` / `unverified` / `unsupported` / `missing`；Clause Ledger 覆盖完整；覆盖审计无新增未处理义务 |
| `fail` | 至少一个 mandatory 需求 `failed` |
| `incomplete` | 至少一个 mandatory 需求 `unverified` / `unsupported` / `missing`，且无 `failed` |

**规则：**

- `pass` 不接受生成端声明；
- `fail` 必须带证据和差值；
- `incomplete` 不能降级为 `pass`；
- 非 mandatory 需求失败不阻断，但必须记录；
- `out_of_scope` 不计入 CAD 验收，但门禁记录 `handoff_required`。

### 9.3 诊断

失败诊断只描述事实：

```json
{
  "requirement_id": "req:...",
  "status": "failed",
  "expected": 20.0,
  "measured": 19.0,
  "delta": -1.0,
  "unit": "mm",
  "tolerance": 0.5,
  "evidence_ids": ["ev:..."],
  "message": "直径测量值 19.0mm，低于期望 20.0mm，超出 0.5mm 容差。"
}
```

**禁止：**

- 输出“把半径改成 9.5 就好了”这类直接改图指令；
- 输出未经测量的“看起来对称”；
- 用自然语言覆盖 `failed` 状态。

## 10. 不可验收与不支持

| 情况 | 状态 | 门禁行为 |
|---|---|---|
| 能力目录没有对应工具 | `unsupported` | 阻断 pass |
| 工具存在但当前几何类型不支持 | `unsupported` | 阻断 pass |
| 目标不唯一 | `ambiguous_requirement_target` | 要求澄清/阻断 |
| 目标不存在 | `missing` | 阻断 pass |
| 证据过期 | `stale_evidence` | 阻断 pass |
| 容差被放宽 | `tolerance_relaxed` | 直接 fail |
| 物理执行要求 | `out_of_scope` | CAD 可单独验收，但整体交付需物理授权 |

## 11. 权限

| 操作 | verifier |
|---|---|
| `scene.*` 只读 | 允许 |
| `measure.*` 官方 | 允许 |
| `evidence.write` | 允许 |
| `construct.*` | 禁止 |
| `edit.*` | 禁止 |
| `transaction.*` | 禁止 |
| 修改候选 | 禁止 |
| 修改容差 | 禁止 |
| 直接授权交付 | 禁止 |

## 12. 伪代码

```python
def verify(task_id, source_text, history, scene, candidate):
    precheck = verify_preflight(scene, candidate)
    if not precheck.ok:
        return incomplete(precheck.code)

    clauses = deterministic_clause_split(source_text)
    ledger = model.extract_requirements(
        source_text=source_text,
        clauses=clauses,
        scene=scene,
        schema=REQUIREMENT_LEDGER_SCHEMA,
    )
    assert_clause_coverage(ledger, source_text)

    audit = model.audit_coverage(
        source_text=source_text,
        clauses=clauses,
        capabilities=registry.capabilities(),
        schema=COVERAGE_AUDIT_SCHEMA,
    )
    ledger = merge_additional(ledger, audit.additional_requirements)
    if audit.audit_verdict == "needs_clarification":
        return incomplete("needs_clarification", audit.suspicious_clauses)

    bind_targets(ledger, scene, candidate)

    plans = build_evidence_plan(ledger, registry)
    evidence = []
    for plan in plans:
        result = execute_readonly(plan, principal="verifier")
        evidence.append(result.evidence)

    report = judge(ledger, evidence, candidate)
    report.coverage = deterministic_coverage_check(ledger, source_text)
    return report
```

## 13. 验收条件（A2）

1. 验收 Agent 上下文不含生成端 `IntentFrame` / `PlanGraph` / `producer_claims`；
2. 原文每个非空白字符都被 Clause Ledger 覆盖，无重叠；
3. 覆盖审计能发现主验收遗漏的条款（构造泄漏测试）；
4. 目标不唯一时不得 `verified`；
5. 证据哈希必须匹配当前候选；
6. 容差不得被放宽；
7. `unsupported` 不得判 `pass`；
8. 测量值必须来自工具，模型自报值被忽略；
9. 生成端 `precheck_passed` 不影响验收；
10. 同一候选重复验收结果一致（确定性测量部分）；
11. 物理要求被标 `out_of_scope`，不进入 CAD pass；
12. 测试全部使用 fixture，不调用真实模型。
