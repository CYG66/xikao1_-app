# 原生控制接口正反例与双 Agent 离线彩排

## 1. 覆盖方式

`backend/tests/scheme_a/test_live_control_protocol_r02.py` 共 13 个测试函数，覆盖主控要求的 15 类场景。所有 provider 交互均由 `_ScriptedTransport` 返回严格 OpenAI 形状的原生 `tool_calls`，不访问网络、不读取 API key、不产生费用。

## 2. 正例

| # | 场景 | 测试 | 实际经过的控制接口 | 结果 |
|---|---|---|---|---|
| 1 | 正式原生控制工具请求 output_candidate | `test_native_control_happy_path_rehearsal` | `agent__query_scene` → `construct__line` → `agent__output_candidate`；`agent__acceptance_plan` → `agent__measure` + 原生 `measure.*`/`scene__get` → `agent__coverage_review` → `agent__finish` | `committed`，`formal_submission=true`；8 次模型请求，6 次控制执行，11 个 provider call 全部配对并有观察 |
| 2 | 生成端主动 clarify | `test_generator_clarify_via_native_control` | `agent__clarify` | `needs_clarification`，未生成候选 |
| 3 | 验收端原生提交 acceptance_plan | `test_native_control_happy_path_rehearsal` | `agent__acceptance_plan` | 计划被 A4 接受，进入测量 |
| 4 | 真实测量后 coverage_review | `test_native_control_happy_path_rehearsal` | `agent__measure` + 原生测量 → `agent__coverage_review` | 覆盖复核被记录，随后 finish |
| 5 | finish 后由确定性门禁裁决 | `test_native_control_happy_path_rehearsal` | `agent__finish` | 不是模型直接 `verified`；由 A4/A5 门禁提交，最终 `committed` |
| 6 | 多轮 provider tool_call_id 完整配对 | `test_native_control_happy_path_rehearsal` | 全部 11 个 call | 每个 call 均有 attempt/execution/observation；无重复 id |
| 7 | 第三轮异常时前两轮记录仍可读 | `test_third_turn_exception_keeps_first_two_turn_events` | 第 1 轮 `agent__query_scene`，第 2 轮 `construct__line`，第 3 轮未知工具 | 前两轮事件保留；第 3 轮记录 `model_exception`；`tool_executions=2` |
| 8 | 已构造候选但验收异常不提交 | `test_candidate_built_but_verifier_exception_does_not_commit` | 生成候选后验收异常 | 无正式提交，事务为空 |

## 3. 反例

| # | 场景 | 测试 | 拒绝点 | 结果 |
|---|---|---|---|---|
| 1 | 未创建几何请求 output_candidate | `test_no_geometry_output_candidate_is_rejected_as_incomplete` | A3 `_assess_completion()` | 返回 incomplete / 无候选，不提交 |
| 2 | 存在失败操作时请求 output_candidate | `test_failed_tool_then_output_candidate_remains_incomplete` | A3 未解决失败检查 | 仍 incomplete，不提交 |
| 3 | 验收端调用生成专属控制工具 | `test_verifier_role_cannot_call_generator_control` | verifier provider allowlist | `tool_not_allowlisted` 类拒绝，无副作用 |
| 4 | 未知工具 | `test_unknown_and_bare_control_names_are_not_allowlisted` | `parse_structured_output()` | 未知工具与裸 `output_candidate` 均被拒绝 |
| 5 | 控制 + CAD 混合 | `test_mixed_control_and_cad_batch_is_rejected_without_side_effects` | adapter `_to_action()` + A3/A4 批次门禁 | `MIXED_CONTROL_AND_CAD`，不执行任何 CAD/测量 |
| 6 | 模型身份不一致 | `test_model_identity_mismatch_is_classified_and_stops` | `classify_response()` | `RESPONSE_MODEL_MISMATCH`，停止 |
| 7 | 请求预算绕过 | `test_generation_request_budget_is_not_bypassed` | `LiveUsageLedger` / A5 budget | `max_model_requests=1` 时只发送 1 次 |

## 4. 严格 schema 与角色目录

- 控制工具 schema 为 closed object：`additionalProperties=false`；仅 CAD 内层 `arguments` 放开。
- 控制参数不接受 `action`，模型不能覆盖内部 canonical action。
- 生成端目录不包含 `agent__acceptance_plan`、`agent__measure`、`agent__coverage_review`、`agent__finish`、`agent__query`。
- 验收端目录不包含任何生成端控制工具，也不包含 `construct.*` / `edit.*` 变更类 CAD 工具。
- `test_control_schema_is_closed_and_role_scoped` 与 `test_catalogs_separate_cad_and_control_layers` 直接断言两层目录、角色隔离与 schema 闭合。

## 5. 离线统计

- 定向测试：13 passed。
- 完整 `backend/tests/scheme_a`：260 passed / 2 skipped。
- 九项冻结失败：9 failed / 0 passed，node-id 与冻结集完全一致。
- 真实发送：0；未读取 provider 凭据；未产生费用。

## 6. 异常退出留痕

`r02_capture_trace.py` 在同一 A5 → A3/A4 → adapter → CAD 路径上构造“两轮成功 + 第三轮未知工具”的异常退出，并写出：

- `r02_exception_trace.jsonl`：16 个事件，逐事件 `run_id/case_id/agent_role/turn/event_type/provider_request_id/provider_tool_call_id/action/tool_id/arguments_sha256/status/...`；
- `r02_exception_trace_summary.json`：3 次模型请求、2 次成功、1 次失败、2 次 CAD 执行、1 次候选变更、2 个 provider call 配对；
- `r02_exception_result.json`：`status=failed`、`formal_submission=false`、事务 null、回读 null、A5 统计与 trace 一致；
- `r02_exception_draft_snapshot.json`：异常退出时真实草稿候选快照，`candidate_state=draft`、`committed=false`、`geometry_count=1`；
- `r02_exception_projects_snapshot.json`：项目存储快照，`variants=[]`，证明未提交正式版本。

该彩排证明：异常退出时已发生事件、候选工作区快照和统计均保留；未验收候选不提交。

## 7. 已知边界

- `tool_attempts` / `tool_executions` 统计 CAD 工具调用；控制调用单独由 `control_attempts` / `control_executions` 统计，报告与 manifest 均明确口径。
- 第三轮未知工具在 provider 解析阶段被拒绝，尚未进入 CAD `_invoke()`，因此不计入 `tool_rejections`；它在 trace 中以 `model_exception` 和 `OUTPUT_REJECTED` 保留。
- 历史 02 的 provider `tool_call_id` 未逐条落盘；R02 只新增勘误，不回写历史记录。
