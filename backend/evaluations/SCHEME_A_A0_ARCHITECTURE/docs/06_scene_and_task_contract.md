# 06 权威场景与任务契约设计

## 1. 目标

定义生成 Agent、验收 Agent 和交付门禁共同读取的权威数据契约。目标是消除三类歧义：

1. **对象是谁**：项目、版本、图元、逻辑对象、选区；
2. **要求是什么**：哪一段原文、哪个条款、哪个值、哪个容差；
3. **证据属于哪个版本**：测量是否针对当前候选，是否过期。

契约不建立第二套几何模型。几何仍使用 `CadGeometry`，对象仍使用 `logical_objects` / `topology`，版本仍使用 `geometry_evidence_hash`。

## 2. 标识符

| 标识 | 格式 | 稳定性 | 说明 |
|---|---|---|---|
| `task_id` | `task:<uuid>` | 单次请求 | 每次用户请求新建，不复用 |
| `source_turn_id` | `turn:<conversation_id>:<ordinal>` | 会话内稳定 | 当前请求可用 `request:<task_id>` |
| `clause_id` | `clause:<sha256(source_turn_id + start + end + normalized_text)[:16]>` | 原文不变则稳定 | 条款级身份 |
| `requirement_id` | `req:<clause_id>` 或 `req:<clause_id>:<ordinal>` | 条款不变则稳定 | 一条原文可拆成多个义务 |
| `requirement_revision` | `sha256(canonical_json(ledger))` | 账本变更则变化 | 复用 `project_requirement_state` / `revision_sha256` |
| `candidate_id` | `<variant_id>` 或 `cand:<task_id>:<n>` | 提交前临时，提交后稳定 | 未提交候选不得冒用 variant ID |
| `geometry_hash` | `geometry_evidence_hash(geometries)` | 几何变更则变化 | 复用现有函数 |
| `evidence_id` | `ev:<sha256(tool_id + input_hash + output_hash + task_id + measured_at)[:24]>` | 一次测量一个 | 不允许复用旧证据 |
| `acceptance_id` | `acc:<task_id>:<candidate_hash_prefix>` | 候选+任务 | 一次验收一个 |
| `tool_registry_version` | `cad-tools:<semver>` | 注册表变更则变化 | 证据必须记录 |

**规则：**

- 生成 Agent 不得创建或改写 `source_turn_id` / `clause_id`；
- 验收 Agent 不得创建或改写 `candidate_id` / `geometry_hash`；
- 门禁只接受与当前 `candidate_geometry_hash` 和 `requirement_revision` 匹配的证据；
- 过期证据返回 `stale_evidence`，不得“重新解释后复用”。

## 3. `cad.scene-snapshot.v1`

### 3.1 Schema

```json
{
  "schema": "cad.scene-snapshot.v1",
  "task_id": "task:...",
  "conversation_id": "...",
  "captured_at": "2026-12-01T00:00:00Z",
  "units": "mm",
  "project": {
    "project_id": "...",
    "name": "...",
    "status": "ready_for_design",
    "original_prompt": "...",
    "requirements": {},
    "requirement_revision": "sha256:...",
    "source_drawing": null,
    "variant_count": 1
  },
  "variant": {
    "variant_id": "...",
    "parent_variant_id": null,
    "geometry_hash": "sha256:...",
    "geometries": [],
    "logical_objects": [],
    "topology": {"schema_version": "cad.topology.v1", "shared_geometries": [], "relations": []},
    "acceptance_summary": {},
    "construction_record": {}
  },
  "selection": {
    "scope": "geometry",
    "geometry_ids": [1, 2],
    "object_ids": []
  },
  "history": [
    {"source_turn_id": "turn:...:1", "role": "user", "text": "...", "is_effective": true}
  ],
  "pending_edit": null,
  "capabilities": {
    "tool_registry_version": "cad-tools:0.1.0-draft",
    "supported_operations": ["translate", "rotate", "scale"],
    "unsupported_operations": ["trim", "fillet", "chamfer", "boolean"]
  }
}
```

### 3.2 约束

- `project` / `variant` 必须是同一项目、同一版本的快照；
- `selection.geometry_ids` 必须全部存在于 `variant.geometries`；
- `selection.object_ids` 必须全部存在于 `variant.logical_objects`；
- `history` 只包含对当前任务有效的轮次；被撤回/覆盖的轮次标记 `is_effective=false`，不能静默删除；
- `capabilities.unsupported_operations` 是权威能力边界，生成 Agent 不得假设未列出的操作可用；
- 场景快照只读，生成 Agent 不能修改。

### 3.3 生成/验收的可见字段

| 字段 | 生成 Agent | 验收 Agent |
|---|---|---|
| `project.original_prompt` | 可见 | 可见 |
| `project.requirements` | 可见当前任务 | 可见 |
| `variant.geometries` | 可见（工作副本） | 可见（只读） |
| `variant.acceptance_summary` | **不可见** | 可见（仅作历史，不作为证据） |
| `variant.construction_record` | 可见（生成记录） | 可见（不得作为验收依据） |
| `selection` | 可见 | 可见 |
| `history` | 可见有效轮次 | 可见原文和有效轮次 |
| `capabilities` | 可见 | 可见 |

**关键：** 生成 Agent 不应看到上一轮 `acceptance_summary`，否则会把“上次通过”当作本轮前提。验收 Agent 可以看到，但只能作为历史状态，不能替代本轮测量。

## 4. `cad.task-contract.v1`

### 4.1 Schema

```json
{
  "schema": "cad.task-contract.v1",
  "task_id": "task:...",
  "mode": "create",
  "authorization_domain": "cad_only",
  "source_binding": {
    "primary_turn_id": "turn:...:1",
    "effective_turn_ids": ["turn:...:1"],
    "requirement_revision": "sha256:..."
  },
  "targets": [
    {
      "target_id": "target:1",
      "object_ids": [],
      "geometry_ids": [],
      "selector": null,
      "binding_status": "resolved"
    }
  ],
  "requirements": [
    {
      "requirement_id": "req:...",
      "source_turn_id": "turn:...:1",
      "source_span": {"start": 0, "end": 12},
      "source_text": "直径20毫米",
      "kind": "dimension",
      "field": "diameter",
      "operator": "eq",
      "value": 20.0,
      "unit": "mm",
      "tolerance": {"value": 0.5, "unit": "mm", "source": "default"},
      "mandatory": true,
      "status": "pending"
    }
  ],
  "constraints": [],
  "expected_outputs": {
    "geometry_types": ["circle"],
    "logical_object_count": 1,
    "closed": null
  },
  "unresolved": [],
  "budget": {
    "max_model_requests": 4,
    "max_tool_calls": 24,
    "max_repair_rounds": 2,
    "deadline_ms": 90000
  }
}
```

### 4.2 `mode`

| mode | 含义 | 典型操作 |
|---|---|---|
| `create` | 新建图纸/项目 | 构造计划 |
| `edit` | 修改现有候选 | 目标解析 + 编辑 |
| `create_and_edit` | 先创建再编辑 | 构造 + 编辑 |
| `inspect` | 查询/检查 | 只读测量 |
| `export` | 导出 | 只读 + DXF |
| `unsupported` | 能力不支持 | 返回明确失败码 |

**规则：** `create` 与 `edit` 不再是两个路由家族，而是同一 mutation 契约的两种基线状态。编辑必须有 `base_variant_id` + `base_geometry_hash`；创建可以没有基线，但不能继承旧选区。

### 4.3 `authorization_domain`

| 值 | 含义 |
|---|---|
| `cad_only` | 只生成/编辑图纸，不触发设备 |
| `cad_plus_physical` | 同时包含 CAD 和物理执行，必须拆成两个任务 |
| `physical_only` | 只执行设备动作，不由 CAD Agent 处理 |

**规则：** `cad_plus_physical` 不能在生成 Agent 内合并执行。生成端只处理 CAD 部分，物理部分交给独立授权域；两边都需要各自的确认。

### 4.4 需求状态

| 状态 | 含义 |
|---|---|
| `pending` | 已提取，未验证 |
| `verified` | 有当前候选的测量证据 |
| `failed` | 有证据且不满足 |
| `unverified` | 无法证明 |
| `unsupported` | 能力不支持 |
| `not_applicable` | 经验证不适用于当前对象 |

**规则：** 生成 Agent 只能把需求标为 `pending` / `unsupported`，不能标 `verified` / `failed`。`verified` / `failed` 只能由验收 Agent 写入。

## 5. `cad.candidate-artifact.v1`

### 5.1 Schema

```json
{
  "schema": "cad.candidate-artifact.v1",
  "task_id": "task:...",
  "candidate_id": "cand:task:...:1",
  "base": {
    "project_id": "...",
    "variant_id": "...",
    "geometry_hash": "sha256:..."
  },
  "geometries": [],
  "logical_objects": [],
  "topology": {"schema_version": "cad.topology.v1", "shared_geometries": [], "relations": []},
  "edit_diff": {
    "added_geometry_ids": [],
    "modified_geometry_ids": [],
    "deleted_geometry_ids": [],
    "untouched_geometry_hash": "sha256:..."
  },
  "tool_trace": [
    {"call_id": "call_01", "tool_id": "construct.execute_plan", "status": "ok", "evidence_id": "ev:..."}
  ],
  "producer_claims": [
    {"requirement_id": "req:...", "claim": "likely_satisfied", "confidence": 0.8}
  ],
  "unresolved": [],
  "created_at": "2026-12-01T00:00:00Z"
}
```

### 5.2 约束

- 候选必须带 `base`，编辑必须带 `base.variant_id` 和 `base.geometry_hash`；
- `geometries` 必须是完整候选，不是增量；
- `edit_diff.untouched_geometry_hash` 用于非目标对象保护；
- `producer_claims` 只是生成端声明，**不是验收证据**；
- 候选不得包含 `acceptance_summary.status=passed` 或 `verified=true`；
- 候选不可变：验收和门禁只能读，不能改。

## 6. `cad.acceptance-report.v1`

### 6.1 Schema

```json
{
  "schema": "cad.acceptance-report.v1",
  "acceptance_id": "acc:...",
  "task_id": "task:...",
  "candidate_id": "cand:...",
  "candidate_geometry_hash": "sha256:...",
  "requirement_revision": "sha256:...",
  "requirements": [
    {
      "requirement_id": "req:...",
      "source_text": "直径20毫米",
      "target_object_id": "object:circle:1",
      "status": "verified",
      "measured_value": 20.0,
      "unit": "mm",
      "tolerance": 0.5,
      "evidence_ids": ["ev:..."],
      "reason": null
    }
  ],
  "coverage": {
    "total": 1,
    "verified": 1,
    "failed": 0,
    "unverified": 0,
    "unsupported": 0,
    "missing": 0
  },
  "verdict": "pass",
  "verifier_version": "cad-verifier:0.1.0",
  "tool_registry_version": "cad-tools:0.1.0-draft",
  "created_at": "2026-12-01T00:00:00Z"
}
```

### 6.2 `verdict`

| 值 | 条件 |
|---|---|
| `pass` | 所有 mandatory 需求 `verified`，无 failed/unverified/unsupported/missing |
| `fail` | 至少一个 mandatory 需求 `failed` |
| `incomplete` | 至少一个 mandatory 需求 `unverified` / `unsupported` / `missing`，且无 failed |

**规则：**

- `pass` 不接受“生产者声明”；
- `fail` 必须带证据；
- `incomplete` 不能降级为 `pass`；
- 容差必须来自 task contract 或默认 0.5mm，不能由验收 Agent 调整；
- `coverage.total` 必须等于 task contract 中 mandatory 需求数。

## 7. `cad.evidence.v1`

```json
{
  "schema": "cad.evidence.v1",
  "evidence_id": "ev:...",
  "requirement_id": "req:...",
  "candidate_id": "cand:...",
  "candidate_geometry_hash": "sha256:...",
  "tool_id": "measure.geometry",
  "tool_version": "0.1.0",
  "input_hash": "sha256:...",
  "output_hash": "sha256:...",
  "measured_value": 20.0,
  "expected_value": 20.0,
  "unit": "mm",
  "tolerance": 0.5,
  "method": "circle_radius_exact",
  "authority": "backend_measured_geometry",
  "measured_at": "2026-12-01T00:00:00Z"
}
```

**规则：**

- `input_hash` 必须覆盖被测量几何和目标对象的规范化表示；
- `output_hash` 必须覆盖测量结果；
- `candidate_geometry_hash` 必须等于当前候选；
- `authority` 只能是 `backend_measured_geometry`；
- 模型生成的 `measured_value` 不被采信；
- 证据一旦写入不可修改，只能新增。

## 8. 一个最小示例

用户原文：

> 新建一个直径20毫米的圆，圆心在(0,0)，坐标单位为毫米。

### 8.1 Task Contract

```json
{
  "schema": "cad.task-contract.v1",
  "task_id": "task:demo",
  "mode": "create",
  "authorization_domain": "cad_only",
  "targets": [{"target_id": "target:1", "binding_status": "new_object"}],
  "requirements": [
    {"requirement_id": "req:diameter", "kind": "dimension", "field": "diameter", "operator": "eq", "value": 20.0, "unit": "mm", "tolerance": {"value": 0.5, "unit": "mm", "source": "default"}, "mandatory": true, "status": "pending"},
    {"requirement_id": "req:center", "kind": "position", "field": "center", "operator": "eq", "value": [0, 0], "unit": "mm", "tolerance": {"value": 0.5, "unit": "mm", "source": "default"}, "mandatory": true, "status": "pending"},
    {"requirement_id": "req:units", "kind": "unit", "field": "coordinate_unit", "operator": "eq", "value": "mm", "mandatory": true, "status": "pending"}
  ],
  "expected_outputs": {"geometry_types": ["circle"], "logical_object_count": 1}
}
```

### 8.2 Candidate Artifact

```json
{
  "schema": "cad.candidate-artifact.v1",
  "task_id": "task:demo",
  "candidate_id": "cand:task:demo:1",
  "geometries": [
    {"id": 1, "type": "circle", "center": {"x": 0, "y": 0, "z": 0}, "radius": 10.0}
  ],
  "producer_claims": [
    {"requirement_id": "req:diameter", "claim": "likely_satisfied", "confidence": 0.99}
  ]
}
```

### 8.3 Acceptance Report

```json
{
  "schema": "cad.acceptance-report.v1",
  "acceptance_id": "acc:task:demo:abc123",
  "task_id": "task:demo",
  "candidate_id": "cand:task:demo:1",
  "candidate_geometry_hash": "sha256:...",
  "requirements": [
    {"requirement_id": "req:diameter", "status": "verified", "measured_value": 20.0, "unit": "mm", "tolerance": 0.5, "evidence_ids": ["ev:..."]},
    {"requirement_id": "req:center", "status": "verified", "measured_value": [0, 0], "unit": "mm", "tolerance": 0.5, "evidence_ids": ["ev:..."]},
    {"requirement_id": "req:units", "status": "verified", "measured_value": "mm", "evidence_ids": ["ev:..."]}
  ],
  "coverage": {"total": 3, "verified": 3, "failed": 0, "unverified": 0, "unsupported": 0, "missing": 0},
  "verdict": "pass"
}
```

**注意：** 这个例子只说明契约形状，不代表当前生产已经能走通。当前 `route_intent` 对“新建”入口仍可能判为 `conversation`（见 `02_route_classification.md` 的探针）。

## 9. 与现有结构的映射

| 契约字段 | 现有来源 | 处理 |
|---|---|---|
| `project.*` | `CreativeProjectStore.get` | 只读快照 |
| `variant.geometries` | `variant["geometries"]` | 内部毫米 |
| `variant.logical_objects` | `variant["logical_objects"]` | 复用 |
| `variant.topology` | `variant["topology"]` | 复用 |
| `geometry_hash` | `geometry_evidence_hash` | 复用 |
| `requirement_revision` | `project_requirement_state` / `revision_sha256` | 复用 |
| `selection` | `drawing_selection` | 只读校验 |
| `history` | conversation memory + history | 只保留有效轮次 |
| `capabilities` | 新注册表 | A1 新增 |
| `candidate_artifact` | 现有 candidate/trial_result | 适配，不新建几何模型 |
| `acceptance_report` | 现有 acceptance_summary 的超集 | A2 新增，保留旧字段兼容 |

## 10. 契约测试

A1 必须覆盖：

1. 项目/版本/选区不一致 → `binding_error`，不进入生成；
2. 选区包含不存在图元 → `stale_canvas_selection`；
3. 需求条款无 `requirement_id` → 门禁拒绝；
4. 证据 `candidate_geometry_hash` 不匹配 → `stale_evidence`；
5. 容差被模型调大 → `tolerance_relaxed`；
6. 候选包含 `acceptance_summary.status=passed` → schema 拒绝；
7. 生成 Agent 调用 `transaction.*` → `permission_denied`；
8. 验收 Agent 调用 `edit.*` → `permission_denied`；
9. `cad_plus_physical` 未拆分 → 任务拒绝；
10. `unsupported` 操作未被列为 capability → 返回 `unsupported`，不得构造。
