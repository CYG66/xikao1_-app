# A3/A4 合法动作完整映射表

本表来自已提交的 `agent_control.action_mapping()`，完整机器可读版本见 `r02_action_mapping.json`，完整 JSON Schema 见 `r02_control_tool_schema.json`。

## 1. 生成端 A3（8 个控制动作）

| 动作 | provider 函数 | 参数结构（必填加 *） | 状态条件 | 终止 | 观察 | 预算 | 权限 |
|---|---|---|---|---|---|---|---|
| `query_scene` | `agent__query_scene` | `selected_object_ids?: string[]` | 任意生成轮 | 否 | 是 | agent_action | read_only_control |
| `query_tools` | `agent__query_tools` | `tool_ids?: string[]` | 任意生成轮 | 否 | 是 | agent_action | read_only_control |
| `execute_plan` | `agent__execute_plan` | `tasks*: object[]` | output_candidate 之前 | 否 | 是 | cad_tool_calls_per_inner_call | cad_workspace_write_via_registry |
| `output_candidate` | `agent__output_candidate` | `task_kind?: query/no_change/modify/delete_all`，`reason?: string` | 已有真实 CAD 执行或读观察；无未解决失败或剩余任务；确定性完成门禁仍裁决 | 是 | 否 | agent_action | request_generation_finish_only |
| `regenerate_candidate` | `agent__regenerate_candidate` | `reason*: string` | 单次允许的重新生成之前 | 否 | 否 | agent_action | request_regeneration_only |
| `clarify` | `agent__clarify` | `message*: string` | 任意生成轮 | 是 | 否 | agent_action | request_user_clarification |
| `unsupported` | `agent__unsupported` | `reason*: string` | 任意生成轮 | 是 | 否 | agent_action | report_unsupported |
| `failure` | `agent__failure` | `reason*: string` | 任意生成轮 | 是 | 否 | agent_action | report_failure |

生成端 `tool_calls` 不是控制动作，而是 CAD 原生调用批次的既有内部伪动作；它继续复用 A2 CAD registry，不新增 `agent.tool_calls`。原生 CAD 函数可以完整表达的操作不重复包装。

## 2. 验收端 A4（7 个控制动作）

| 动作 | provider 函数 | 参数结构（必填加 *） | 状态条件 | 终止 | 观察 | 预算 | 权限 |
|---|---|---|---|---|---|---|---|
| `query` | `agent__query` | `queries*: object[]` | 任意验收轮，且不超过 query 预算 | 否 | 是 | agent_action_plus_query_budget | read_only_control |
| `acceptance_plan` | `agent__acceptance_plan` | `obligations*: object[]` | 尚未接受验收计划 | 否 | 否 | agent_action | plan_only_no_measurement_authority |
| `measure` | `agent__measure` | `measurements*: object[]` | 已有验收计划；测量预算内 | 否 | 是 | measurement_budget | read_only_measurement_via_registry |
| `coverage_review` | `agent__coverage_review` | `units*: object[]`，`uncovered?: string[]` | 已有验收计划 | 否 | 否 | agent_action | review_only_no_verdict |
| `finish` | `agent__finish` | `reason?: string` | 已有验收计划；无未执行的混合测量；确定性门禁仍裁决 | 是 | 否 | agent_action | request_verification_finish_only |
| `clarify` | `agent__clarify` | `message*: string` | 任意验收轮 | 是 | 否 | agent_action | request_user_clarification |
| `failure` | `agent__failure` | `reason*: string` | 任意验收轮 | 是 | 否 | agent_action | report_failure |

验收端 `measure.*`、`scene.get` 等只读原生函数仍可直接调用；`agent.measure` 是可选控制包装。`constraint.verify` 仍在验收 CAD 层，但任何变更类 CAD 工具不出现在验收 provider 目录。

## 3. 权限层与调用边界

| 边界 | 规则 |
|---|---|
| CAD 层 | A2 registry 原有工具；生成端允许构造/编辑/测量/场景读取；验收端只读 |
| 控制层 | `agent__*`；只做阶段请求、查询、计划、覆盖复核、澄清、失败报告 |
| 事务权限 | 控制层不进入 `transaction.*`，不能直接调用 registry 写操作 |
| 角色隔离 | 生成端控制工具不暴露给验收端，反之亦然；跨角色调用被 allowlist 拒绝 |
| 未知工具 | 不在 `provider_name_to_tool_id` 或 `allowed_tools` 时拒绝；不做模糊匹配 |
| 裸名称 | `output_candidate` 未注册；只接受显式 `agent__output_candidate` |
| 参数覆盖 | 控制参数 schema 为 closed object；不接受 `action` 字段覆盖 canonical action |
| 混合批次 | 同一轮 control + CAD 整批拒绝，不执行任何一侧，不静默忽略 |
| 终止语义 | `output_candidate` / `finish` 只请求结束；`completed` / `verified` 仍由确定性门禁裁决 |

## 4. 参数 schema 冻结

控制目录 SHA-256：

- generator：`fd37d378577465af8d34eb7c3679dd9ee29d81a9de402028a78f9f3679b062c3`
- verifier：`8f9370253a812a94b11e4c12b407baf38a126e21b4cd330582829cdf36503f15`

完整 provider schema SHA-256：

- generator：`efe58c747e5c516710bbfc5500555f50abd6d80fdc3541f9b105e6455b4cd0e4`
- verifier：`a68c5144eb9f6a84ef6cf73f5fb2940fbc54ef1155156504c4c4dade6e62b3ee`

CAD-only 目录 SHA-256：

- generator：`7893f20344b0b2bfdb86db7c1552601d0bb3edb8c5846c4aca8e0e4738e5fe24`
- verifier：`e524d45ce0b49d1d3448ef6a58791531392996e51a525ddbaf213aa67d359cf2`

## 5. 内部动作与 provider 名称

所有控制动作同时保留内部 id 与 provider 名称：

| 内部 id | provider 名称 |
|---|---|
| `agent.query_scene` | `agent__query_scene` |
| `agent.query_tools` | `agent__query_tools` |
| `agent.execute_plan` | `agent__execute_plan` |
| `agent.output_candidate` | `agent__output_candidate` |
| `agent.regenerate_candidate` | `agent__regenerate_candidate` |
| `agent.clarify` | `agent__clarify` |
| `agent.unsupported` | `agent__unsupported` |
| `agent.failure` | `agent__failure` |
| `agent.query` | `agent__query` |
| `agent.acceptance_plan` | `agent__acceptance_plan` |
| `agent.measure` | `agent__measure` |
| `agent.coverage_review` | `agent__coverage_review` |
| `agent.finish` | `agent__finish` |

同名 `clarify` / `failure` 在两个角色中分别注册，provider schema 和允许角色由角色目录决定。
