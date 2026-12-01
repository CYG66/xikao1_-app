# 09 确定性交付门禁设计

## 1. 定位

交付门禁是**唯一**可以把候选图纸变成正式交付的组件。它是确定性程序，不是模型。

职责：

- 校验需求覆盖；
- 校验证据身份与版本；
- 校验数学误差；
- 校验未知义务；
- 校验非目标对象保护；
- 根据证据作出正式裁决；
- 调用现有事务提交；
- 写入不可变交付回执。

不负责：

- 生成几何；
- 修改候选；
- 解释用户语义；
- 调整容差；
- 授权物理设备。

## 2. 输入

| 输入 | 来源 | 是否可信 |
|---|---|---|
| `task_contract` | 生成端 | 仅作对照，不作为唯一需求来源 |
| `candidate_artifact` | 生成端 | 几何只读，声明不可信 |
| `acceptance_report` | 验收端 | 证据可信，结论需复核 |
| `source_text` + 有效历史 | 会话 | 权威 |
| `scene_snapshot` | 项目存储 | 权威只读 |
| `tool_registry` | 注册表 | 权威 |
| `commit_receipt` | 事务 | 写入后生成 |

**原则：** 门禁自己重新检查，不直接采信 `acceptance_report.verdict`。

## 3. 总体流程

```text
候选 + 验收报告 + 任务契约 + 权威场景
        │
        ▼
[D0 冻结候选] 计算 candidate_geometry_hash，拒绝后续修改
        │
        ▼
[D1 身份与版本] task / candidate / base variant / requirement revision
        │
        ▼
[D2 覆盖完整性] Clause Ledger 区间、mandatory 数、生成/验收需求差集
        │
        ▼
[D3 证据有效性] evidence_id、input/output hash、candidate hash、时间
        │
        ▼
[D4 数学与容差] 逐条重算 |measured-expected| <= tolerance；容差未放宽
        │
        ▼
[D5 非目标保护] untouched hash、删除白名单、新增覆盖
        │
        ▼
[D6 未知义务] unsupported / unverified / ambiguous / out_of_scope
        │
        ▼
[D7 裁决] deliver / reject / incomplete / conflict / blocked
        │
        ▼
[D8 提交] commit_construction_interpretation
        │
        ▼
[D9 回读] geometry_evidence_hash 必须一致
        │
        ▼
[D10 可见性] 只有 deliver 的候选才可被 _bind_and_filter_candidate_visibility 放出
        │
        ▼
[D11 回执] append-only delivery receipt
```

## 4. 检查项

### D01 权限与域

| 检查 | 失败码 |
|---|---|
| principal 是 `gate` | `permission_denied` |
| `authorization_domain` 已拆分 | `domain_not_split` |
| 物理动作未混入 CAD 提交 | `physical_action_in_cad` |
| 未调用生成/验收专属工具 | `gate_tool_violation` |

### D02 身份与版本

| 检查 | 失败码 |
|---|---|
| `task_id` 存在且未关闭 | `task_not_found` |
| `candidate_id` 唯一 | `duplicate_candidate` |
| `base_variant_id` / `base_geometry_hash` 与项目一致 | `stale_base` |
| `requirement_revision` 与当前账本一致 | `stale_requirements` |
| `candidate_geometry_hash` 与验收报告一致 | `candidate_mismatch` |
| 项目状态允许提交 | `project_not_ready` |

### D03 需求覆盖

| 检查 | 失败码 |
|---|---|
| Clause Ledger 区间无重叠、无遗漏 | `coverage_gap` |
| 每个 `requirement` / `constraint` 片段有 requirement_id | `unbound_clause` |
| 每个 mandatory 需求有证据 | `missing_evidence` |
| 生成端与验收端需求 ID 差集已处置 | `requirement_set_mismatch` |
| `coverage.total` 等于 mandatory 数 | `coverage_count_mismatch` |
| 覆盖审计无未处理新增 | `audit_unresolved` |

**规则：**

- 生成端 Task Contract 中的需求，验收端没有 → `coverage_gap`；
- 验收端有、生成端没有 → 以验收端为准，必须补测；
- 两边都没有但原文片段存在 → `coverage_gap`；
- 需求 ID 采用内容派生，不能由模型自由编造。

### D04 证据有效性

每条证据必须满足：

1. `evidence_id` 在本次任务中唯一；
2. `tool_id` 属于 `measure.*`，且 `agent_access` 包含 `verifier`；
3. `candidate_geometry_hash` 等于当前候选；
4. `input_hash` 等于被测量对象规范化哈希；
5. `output_hash` 等于测量结果规范化哈希；
6. `authority == backend_measured_geometry`；
7. `measured_at` 在任务开始之后；
8. 证据未过期、未被标记 superseded。

失败码：`invalid_evidence` / `stale_evidence` / `foreign_evidence` / `untrusted_authority`。

### D05 数学与容差

```text
delta = abs(measured - expected)
if delta > tolerance: fail
if evidence.tolerance > contract.tolerance: tolerance_relaxed
if contract.tolerance > policy.max_tolerance: tolerance_policy_violation
```

- 容差只能等于或严于合同；
- 模型自报的容差无效；
- 证据中的 `tolerance` 必须与合同一致；
- 浮点比较使用 `math.isclose` / 固定 epsilon，不得用字符串比较；
- 方向性要求（角度方向、顺逆时针）单独检查，不做绝对值；
- 计数、拓扑、闭合、对称分别使用对应谓词，不统一用长度容差。

失败码：`measurement_out_of_tolerance` / `tolerance_relaxed` / `tolerance_policy_violation`。

### D06 非目标对象保护

编辑候选必须提供：

```json
{
  "base_geometry_hash": "sha256:...",
  "untouched_geometry_hash": "sha256:...",
  "added_geometry_ids": [],
  "modified_geometry_ids": [],
  "deleted_geometry_ids": []
}
```

检查：

1. 未在 `modified/deleted` 中的对象，哈希必须与基线一致；
2. `deleted_geometry_ids` 必须被用户明确要求删除，否则 `unrequested_delete`；
3. `added_geometry_ids` 必须被需求覆盖，或属于模板/构造的必要组成；
4. 逻辑对象/拓扑不得引用已删除几何；
5. 非目标对象的图层、属性不得变化。

失败码：`non_target_modified` / `unrequested_delete` / `unrequested_geometry` / `topology_dangling_ref`。

### D07 未知义务

| 状态 | 门禁行为 |
|---|---|
| `unverified` | 阻断，`incomplete` |
| `unsupported` | 阻断，`incomplete` |
| `ambiguous` | 阻断，要求澄清 |
| `out_of_scope` | CAD 可单独裁决，记录 `handoff_required` |
| `not_applicable` | 需有理由，允许继续 |

失败码：`unverified_requirement` / `unsupported_requirement` / `ambiguous_requirement` / `missing_target`。

### D08 候选完整性

- 几何 ID 唯一；
- 几何类型在支持列表；
- 坐标/单位已归一化为毫米；
- 逻辑对象引用有效；
- 拓扑引用有效；
- 没有 `NaN` / `Inf`；
- 没有零长度线、零半径圆（除非显式允许）；
- 构造记录与几何一致。

失败码：`invalid_geometry` / `dangling_reference` / `non_finite_value` / `degenerate_geometry`。

### D09 声明与证据分离

- `producer_claims` 不得进入裁决；
- `precheck_passed` 不得当成 `verified`；
- 生成端 `evidence_id` 不得直接复用；
- 验收端 `verdict` 必须能被门禁逐条复算；
- 任何“模型说通过”不作为证据。

失败码：`producer_claim_used_as_evidence` / `unverifiable_verdict`。

## 5. 裁决

### 5.1 裁决类型

| 裁决 | 含义 | 是否写项目 |
|---|---|---|
| `deliver` | 全部检查通过，且提交成功 | 是 |
| `reject` | 至少一个 mandatory 需求失败 | 否 |
| `incomplete` | 存在未证明/不支持/歧义义务 | 否 |
| `conflict` | 版本/身份/基线冲突 | 否 |
| `blocked` | 权限、域、策略、工具违规 | 否 |

### 5.2 优先级

```text
blocked > conflict > reject > incomplete > deliver
```

- 任何 `blocked` 立即终止，不继续测量；
- `conflict` 不做写入；
- `reject` 保留证据，供修复；
- `incomplete` 允许生成端在预算内补证据，但不能直接交付；
- 只有全部通过才 `deliver`。

### 5.3 决策 Schema

```json
{
  "schema": "cad.delivery-decision.v1",
  "decision_id": "dd:...",
  "task_id": "task:...",
  "candidate_id": "cand:...",
  "candidate_geometry_hash": "sha256:...",
  "requirement_revision": "sha256:...",
  "verdict": "deliver",
  "checks": [
    {"check_id": "D03", "status": "pass", "details": {}},
    {"check_id": "D05", "status": "pass", "details": {}}
  ],
  "blocking_findings": [],
  "handoff_required": [],
  "commit_receipt": null,
  "created_at": "2026-12-01T00:00:00Z"
}
```

## 6. 提交

### 6.1 提交前

1. 重新读取项目，确认 `base_geometry_hash` 未变；
2. 重新计算候选哈希；
3. 确认 `decision.verdict == deliver`；
4. 确认没有 `blocking_findings`；
5. 确认预算未超。

### 6.2 提交调用

复用 `commit_construction_interpretation`：

- 只接受 `ready` 且有确定性验证证据的候选；
- 在隔离状态执行；
- 失败不写部分结果；
- 项目创建失败回滚删除；
- 已有项目失败不删除。

### 6.3 提交后

1. 回读项目；
2. 比较 `geometry_evidence_hash`；
3. 不一致 → `readback_mismatch`，不放出可见性；
4. 写入 `commit_receipt`；
5. 将回执绑定到 `decision_id`；
6. 只有回执成功的候选才允许 `_bind_and_filter_candidate_visibility` 放出。

### 6.4 幂等

幂等键：

```text
task_id + candidate_geometry_hash + requirement_revision
```

重复提交返回同一 `decision_id` / `commit_receipt`，不重复创建 variant。

## 7. 回执

```json
{
  "schema": "cad.delivery-receipt.v1",
  "decision_id": "dd:...",
  "task_id": "task:...",
  "candidate_id": "cand:...",
  "project_id": "...",
  "variant_id": "...",
  "geometry_hash": "sha256:...",
  "requirement_revision": "sha256:...",
  "verdict": "deliver",
  "committed_at": "2026-12-01T00:00:00Z",
  "commit_status": "committed",
  "readback_status": "matched",
  "receipt_hash": "sha256:...",
  "previous_receipt_hash": "sha256:..."
}
```

- 回执 append-only；
- `previous_receipt_hash` 形成哈希链；
- 回执不可修改，只能新增；
- 审计日志单独保存，不写入用户图纸。

## 8. 可见性

复用 `_bind_and_filter_candidate_visibility`：

- 未验收候选不可见；
- `decision.verdict != deliver` 不可见；
- 提交回读失败不可见；
- 旧版本仍可按历史查看，但不能冒充当前交付；
- 可见性过滤在读取时执行，不依赖写入时的标记。

## 9. 回滚与失败

| 场景 | 行为 |
|---|---|
| 提交前失败 | 不写项目，候选保留为草稿 |
| 创建项目失败 | 删除新建项目（现有逻辑） |
| 已有项目写入失败 | 不删除项目，保留原版本 |
| 回读哈希不一致 | 不放出可见性，标记 `readback_mismatch` |
| 提交后才发现验收错误 | 不删除历史；新增 corrective candidate，旧回执标 `superseded_by` |
| 重复提交 | 幂等返回，不新增 variant |

**不承诺：** 对已发布版本做破坏性回滚。正确做法是追加修正候选并保留审计链。

## 10. 物理执行隔离

- `cad.delivery-decision` 只裁决数字图纸；
- 物理执行需要独立的 `physical.authorization`；
- CAD `deliver` 不蕴含设备可执行；
- 物理授权必须单独读取图纸版本、设备状态、安全门禁；
- 任何 CAD 工具不得触发运动/喷墨/任务执行；
- 混合请求必须拆成两个任务，两个回执独立。

失败码：`physical_authorization_missing` / `cad_receipt_not_physical_authorization`。

## 11. 审计日志

每次门禁运行记录：

```json
{
  "audit_id": "audit:...",
  "task_id": "task:...",
  "candidate_id": "cand:...",
  "started_at": "...",
  "finished_at": "...",
  "checks": [{"check_id": "D03", "status": "pass", "elapsed_ms": 2}],
  "verdict": "deliver",
  "tool_calls": 7,
  "model_requests": 0,
  "errors": []
}
```

审计日志不得包含用户隐私之外的内部提示词、密钥或保留集内容。

## 12. 伪代码

```python
def gate(task, candidate, acceptance, scene):
    freeze(candidate)
    checks = []
    checks.append(check_identity(task, candidate, scene))
    checks.append(check_coverage(task, acceptance, scene))
    checks.append(check_evidence(acceptance, candidate))
    checks.append(check_math(acceptance, task))
    checks.append(check_non_target(candidate, scene))
    checks.append(check_unknowns(acceptance))
    checks.append(check_candidate_integrity(candidate))

    if any(c.status == "blocked" for c in checks):
        return decision("blocked", checks)
    if any(c.status == "conflict" for c in checks):
        return decision("conflict", checks)
    if any(c.status == "reject" for c in checks):
        return decision("reject", checks)
    if any(c.status == "incomplete" for c in checks):
        return decision("incomplete", checks)

    receipt = commit(candidate)
    if not receipt.ok:
        return decision("blocked", checks, error=receipt.error)
    readback = reread_and_compare(receipt)
    if not readback.matched:
        return decision("blocked", checks, error="readback_mismatch")
    return decision("deliver", checks, receipt=receipt)
```

## 13. 验收条件（A2/A3）

1. 门禁不调用任何生成/编辑工具；
2. 生成端 `producer_claims` 不进入裁决；
3. 验收报告 `verdict` 被逐条复算；
4. 过期证据被拒绝；
5. 容差放宽被拒绝；
6. 非目标对象哈希变化被拒绝；
7. 未请求删除被拒绝；
8. `unsupported` 不能 `deliver`；
9. 提交后回读不一致不能放出可见性；
10. 重复提交幂等；
11. CAD `deliver` 不产生物理授权；
12. 所有失败都有机器可读失败码；
13. 回执哈希链可验证；
14. 测试覆盖 `deliver / reject / incomplete / conflict / blocked` 五种裁决。
