# SCHEME-A / AGENT-RELIABILITY-01 交付报告

## 1. 结论与边界

- 基线：正式 main `9dd48d0853423c3eece837a9797013d2093a2b6b`；工作分支 `scheme-a/live-pilot-00-send-gate`；PR #32 保持 Draft，未合并。
- L0-04 已按主控裁决关闭：`L0_04_CLOSED_FAILED / AGENT_RELIABILITY_REWORK_REQUIRED / MODEL_REFROZEN / DEPLOY_NO_GO`。
- 本轮真实模型调用 **0 次**：未读取凭据、未发送请求、未产生费用、未复用已消费 `run_id`。
- 未重构 CAD 几何内核，未新增专用生成器或 L0-01 特殊规则，未修改旧生产默认入口、默认求解器或 graph flag。
- 最终状态：`AGENT_RELIABILITY_READY / SOURCE_RESOLUTION_VERIFIED / TASK_STATE_VERIFIED / FAILURE_ROUTING_VERIFIED / PHASE_BUDGET_VERIFIED / OFFLINE_DEVELOPMENT_CASES_VERIFIED / MODEL_FROZEN / WAIT_MASTER_REVIEW / DEPLOY_NO_GO`。

## 2. 实际源码问题分析

L0-04 暴露的是四个相互独立的生产缺陷，而不是单题补丁问题：

1. **来源定位责任错位**：模型被要求直接给出字符偏移；两次计划共 7 条义务的 `text_span` 全部错误，系统只能反复返回 `SOURCE_SPAN_MISMATCH`，无法把“语义引用正确、偏移错误”与“原文虚构”区分开。
2. **重复构造无幂等**：生成端第 1、3、5 轮各执行一次 `construct.line`，得到 3 条完全重合的 `(0,0)→(100,0)` 直线；服务端签发 `geometry_count=3`，模型仍声称“只创建这一条”。
3. **验收失败被当成几何失败**：旧链路没有 A–G 分流，验收协议错误会消耗修复预算并触发重新生成，可信候选无法在相同 revision/hash 上纠正。
4. **预算只有全局上限**：12 次共享请求没有阶段额度，生成端可占满验收和复验资源；同时“模型请求次数”和“Agent 阶段轮次”没有分离。
5. **外部评价器单对象守卫**：旧 v1 对 3 个对象直接返回 `not_evaluable`，无法分别报告单实体、对象基数、场景整体、提交与回读。

## 3. 最小生产 Diff

| 文件 | 变更 |
|---|---|
| `backend/app/scheme_a/source_resolution.py` | 新增统一 `cad.source-binding.v1` 解析器：精确匹配、服务端派生 span、唯一/多处/不存在/越界四类结果、消息身份与哈希绑定 |
| `backend/app/scheme_a/task_state.py` | 新增 `cad.a3-task-state.v1`：canonical 参数签名、用户多重性、重复构造检测、真实对象身份、跨轮 no-progress |
| `backend/app/scheme_a/failure_routing.py` | 新增 `cad.a5-failure-routing.v1`：A–G 分类与路由矩阵 |
| `backend/app/scheme_a/acceptance.py` | 新增 property 能力审计、对象基数/类型/身份/场景成员校验；`geometry_count` 精确作用域 |
| `backend/app/scheme_a/a4_verifier.py` | 计划构建改用统一 resolver；删除旧切片比对；coverage review 共用同一来源机制 |
| `backend/app/scheme_a/a3_generator.py` | 接入 task ledger；直接 tool call 与 `execute_plan` 共用幂等；完成前一致性检查；跨轮进展判断 |
| `backend/app/scheme_a/a5_orchestrator.py` | 接入 A–G 分流、同候选验收重试、阶段预算、failure matrix 与 verification retry 证据 |
| `backend/app/scheme_a/a5_budget.py` | 新增四阶段额度、阶段角色匹配、repair reserve、阶段发送计数 |
| `backend/app/scheme_a/live_provider.py` / `live_runtime.py` | 将 stage 透传到真实发送门禁 |
| `backend/evaluations/SCHEME_A_LIVE_PILOT_00/run_l0_live_04.py` | 外部评价器 v2；离线彩排使用只读派生 manifest，不修改历史归档；离线不清零真实 run_id 语义 |
| `backend/tests/scheme_a/test_agent_reliability_01.py` | 15 项离线验证 |
| `backend/tests/scheme_a/test_offline_development_cases.py` | 6 个公开开发案例 |
| `backend/tests/scheme_a/test_formal_entry_rehearsal.py` | 正式入口离线彩排 |

## 4. 新旧调用链对照

### 4.1 来源绑定

- **旧**：模型输出 `source_text + text_span` → `_span_text` 切片 → 与 `source_text` 比较 → 不等即 `SOURCE_SPAN_MISMATCH` → 计划拒绝。
- **新**：模型只输出原文引用与语义义务 → `resolve_source(quote, user_text, history, source_kind, occurrence)` 精确枚举所有出现位置 → 唯一匹配时服务端派生 `text_span`；多处匹配返回候选并要求 `source_occurrence`；不存在直接拒绝；模型 span 仅作诊断，`model_span_used=false`。
- 绑定同时记录 `source_kind/source_index/message_id/message_sha256/quote_sha256/text_span/authority`，避免把历史来源绑定到当前用户消息。
- 语义覆盖检查仍独立执行：**来源匹配不等于语义完整**。

反例：

| 反例 | 结果 |
|---|---|
| 唯一中文引用“半径五毫米” | 服务端给出精确 span，`authority=server_exact_match` |
| 同一用户文本出现两次 | `SOURCE_AMBIGUOUS`，返回两个候选及上下文，必须给 `occurrence` |
| 中英混合并跨历史重复 | 先按 occurrence 消歧；历史引用返回 `history:<index>:<hash>` 身份 |
| 伪造 `source_text` | `SOURCE_NOT_AUTHORITATIVE`，不做模糊匹配 |
| 模型给出错误 span | 仅记录 `model_span_agrees=false`，不覆盖服务端定位 |
| 无 occurrence 或越界 | `SOURCE_OCCURRENCE_INVALID` / `SOURCE_OCCURRENCE_OUT_OF_RANGE` |

### 4.2 属性能力审计

`PROPERTY_CAPABILITY` 明确对象基数、允许类型、参数和测量能力：

- `radius_mm` / `diameter_mm`：1 个 circle/arc。
- `length_mm`：1 个 line/polyline。
- `distance_mm`：2 个，但当前标记 `supported=false`，因为 `measure.distance` 不是已认证的双对象契约。
- `angle_deg`：2 个 line，参数 `first_geometry_id+second_geometry_id`；**单直线方向角不是同一义务**。
- `geometry_count`：`min=0, max=None`，参数 `scene_count_or_selected_count`；选中对象计数与全场景计数严格区分。
- `constraint_residual`：标记不支持，`constraint_id` 不在 planner 契约内。
- 校验返回 `PROPERTY_UNSUPPORTED`、`OBJECT_CARDINALITY_MISMATCH`、`OBJECT_IDENTITY_DUPLICATED`、`OBJECT_NOT_IN_SCENE`、`OBJECT_TYPE_MISMATCH`、`GEOMETRY_EXISTS_EXPECTED_INVALID`；名称在规范集合内不再自动等于可验证。

### 4.3 任务状态与幂等

- `operation_signature` 递归归一化参数，剔除 `label`、`provider_call_id`、`call_id`，浮点保留 9 位。
- `requested_multiplicity` 只从用户文本提取“两个/三条/相同/复制/阵列/再画/identical/duplicate/copy/array/repeat/overlap”，中文数量词必须绑定量词。
- 重复构造命中时返回 `duplicate_detected`、`DUPLICATE_CONSTRUCTION`、`existing_object_ids`、`existing_task_ids`、`allowed_by_user_count`、`observed_count`；**不执行、不新增、不删除**。
- 不按几何坐标去重；用户明确要求的多个相同/重合对象全部保留；`revision` 变化不自动等于有效进展。
- 直接 tool call 与 `execute_plan` 共用同一 ledger 和同一签名策略；不同调用 ID 不能绕过重复识别。
- 完成前一致性检查只对“构造意图”和“数量+量词+形状”生效，返回 `AIM_OBJECT_CARDINALITY_MISMATCH`；模型声称完成不能覆盖场景事实。

### 4.4 验收失败分流

| 类型 | 含义 | 路由 | 是否重生成几何 |
|---|---|---|---|
| A | 验收协议错误 | `retry_acceptance_same_candidate` | 否 |
| B | 义务未完整提取 | 同上 | 否 |
| C | 测量调用错误 | 同上 | 否 |
| D | 可信证据证明候选错误 | `targeted_geometry_repair` | 是，定向修复 |
| E | 用户意图歧义 | `stop_for_clarification` | 否 |
| F | 能力不足 | `stop_unsupported` | 否 |
| G | 预算或安全门禁 | `stop_budget_or_safety` | 否 |

- A/B/C 最多同一候选重试 **1 次**，revision 和 geometry hash 必须不变；第二次仍失败返回 `acceptance_protocol_failed`。
- 判定顺序优先 G、E、F、受保护对象、A、C、B、D，未知失败兜底 A，绝不自动重生成几何。
- 修复后重新签发候选身份和证据，不复用旧 revision 证据；全局 `max_repairs` 仍为 2。
- 生成端交接后原可信候选快照不可变；新修复工作区与候选身份明确区分。

### 4.5 阶段预算

- 唯一共享真实发送账本；阶段额度在实际 `admit_request` 前检查。
- 区分 `agent_rounds`、`model_requests`、`model_send_attempts`、生成端/验收端角色请求、初始生成、初始验收、修复生成、修复复验。
- 初始生成不得占用修复/复验储备；修复前检查后续复验余量，不足则明确 `budget_exhausted`。
- 正式入口阶段证据：`initial_generation=4`、`initial_verification=5`、`stage_limits={initial_generation:8, initial_verification:8, repair:4}`、`agent_rounds=2`、`model_send_attempts=9`。
- 全局 token 保守预留与费用硬门禁保持有效；离线建议额度为 20/8/8/4，下一次真实实验预算另行裁决。

### 4.6 外部评价器 v2

`cad.l0-independent-math-evaluation.v2` 分别输出：

- `single_entity_geometry`：首实体类型、起点、终点、水平、长度逐项检查。
- `object_cardinality`：明确 `zero_objects` / `multiple_objects` / ok；完全重合的多个原生实体不合并。
- `scene_overall`：只有首实体正确且 `count==1` 才 verified。
- `submission`：`formal_submission` 与 `transaction.ok`；未提交为 `not_submitted`。
- `readback_consistency`：`readback.ok` 且 hash 与 transaction 一致；未提交为 `not_applicable`。
- 额外对象逐项生成 `extra_object_N` 检查；v1 历史结果保留，仅新增 v2 诊断。

## 5. 离线验证

### 5.1 15 项验证

`backend/tests/scheme_a/test_agent_reliability_01.py`：**15 passed**。

1. 中文唯一引用自动定位。
2. 中英混合、重复引用及历史来源消歧。
3. 伪造 `source_text` 被拒绝。
4. 验收覆盖复核使用同一来源机制。
5. 不支持的属性或对象绑定不能通过。
6. 重复操作不无故新增对象。
7. 用户明确要求的多个相同对象被保留。
8. 直接工具调用与 `execute_plan` 重复任务处理一致。
9. 验收协议错误不触发几何修复。
10. 可信几何失败触发定向修复。
11. 正确候选在验收失败后保持原 hash。
12. 生成端不能占满验收阶段额度。
13. 角色真实发送次数与阶段执行次数正确区分。
14. 多对象错误候选得到明确失败评价。
15. 证据、版本及事务门禁保持有效。

### 5.2 六个公开开发案例

`backend/tests/scheme_a/test_offline_development_cases.py`：**6 passed**。

| 案例 | 覆盖 | 结果 |
|---|---|---|
| 单对象构造 | 单直线，长度/端点 | 通过 |
| 多个独立对象 | 半径 5 与 8 的两个圆 | 通过，count=2 |
| 合法重复/重合对象 | 两个完全重合圆 | 通过，count=2，未误去重 |
| 多步操作与重复提交 | 两次 `execute_plan` 提交同一构造 | 通过，count=1，返回 duplicate |
| 连续修改与非目标保护 | 第一个圆连续平移两次 | 通过，对象 1 移动到 x=5，对象 2 保持 x=20 |
| 验收计划错误后的原候选保护 | 错误计划 → 诊断 → 同候选修正 → 提交 | 通过，1 个 candidate_ref，hash 不变 |

这些是开发验证，不宣称是独立泛化测试；未接触正式保留集或独立 Oracle。

### 5.3 正式入口离线彩排

入口：`backend/evaluations/SCHEME_A_LIVE_PILOT_00/run_l0_live_04.py::main(offline=True)`。

结果：`committed`、`network_used=false`、`run_id_consumed=false`、`formal_submission=true`、`external_verified=true`、9 次合成请求。

`rehearsal_acceptance_protocol` 全项为 true：

- 首次非规范计划进入 pending 并返回诊断；
- 首次计划未被接受；
- 修正计划被接受；
- 测量前计划已锁定；
- 执行 6 次测量；
- 覆盖复核完成；
- 事务提交、回读一致、全任务验证通过。

证据文件：`l0_04_rehearsal_record.json`、`l0_04_rehearsal_preflight.json`、`l0_04_rehearsal_workspace/live-trace.jsonl`、`live-ledger.jsonl`、`projects.json`。

### 5.4 反例保留

- 伪造原文：`SOURCE_NOT_AUTHORITATIVE`，无模糊匹配。
- 重复构造：`DUPLICATE_CONSTRUCTION`，`executed=false`，真实对象数不隐藏。
- A 类失败：`failure_type=A`、`regenerate_geometry=false`、只重试验收。
- 多对象候选：评价器明确失败，不因结构合法判通过。

## 6. 回归与冻结失败对照

- `backend/tests/scheme_a`：**291 passed / 2 skipped**（29.06s）。
- `backend/tests` 全量：**9 failed / 2823 passed / 38 skipped / 62 subtests passed**（854.50s）。
- 9 个失败与既有冻结集合逐一相同：

1. `tests/test_c_round8_caller_wiring.py::test_A1_single_heart_uses_backend_binding_and_heart_channel`
2. `tests/test_c_round8_caller_wiring.py::test_A9_reconstructed_single_heart_fixture_is_not_history_replay`
3. `tests/test_c_round9_g1_summary_guard.py::test_A1_and_A9_heart_fixtures_still_not_accepted`
4. `tests/test_cad_construction.py::test_parametric_sampling_accounts_for_final_layout_amplification`
5. `tests/test_cad_final_source_contract.py::test_upper_bound_not_equality_and_local_size_not_whole_size`
6. `tests/test_cad_final_source_contract.py::test_multi_object_single_subject_size_is_not_measured_as_overall`
7. `tests/test_cad_final_source_contract.py::test_explicit_overall_size_still_measures_all_objects`
8. `tests/test_integration_m2m3_defaults.py::test_missing_environment_variables_default_to_off`
9. `tests/test_integration_m2m3_defaults.py::test_flags_are_independent`

- `compileall`：通过。
- 全仓回归未发现新增失败；集合与基线一致。

## 7. 下一次真实实验申请（不发送）

建议仅准备申请，不执行：

- 预算：全局 20 请求，初始生成最多 8、初始验收最多 8、修复及复验储备 4；阶段额度每次实际发送前检查。
- 前置：主控批准新授权 manifest；绑定本轮最终代码指纹；保留旧 L0-04 归档与已消费 `run_id`。
- 门禁：任何初始生成不得侵占修复/复验储备；A/B/C 不重生成；D 才允许定向修复；修复后重新签发候选与证据。
- 真实发送授权仍为 0：本报告不构成发送授权，`MODEL_REFROZEN`、`DEPLOY_NO_GO` 保持不变。

## 8. 交付状态

`AGENT_RELIABILITY_READY / SOURCE_RESOLUTION_VERIFIED / TASK_STATE_VERIFIED / FAILURE_ROUTING_VERIFIED / PHASE_BUDGET_VERIFIED / OFFLINE_DEVELOPMENT_CASES_VERIFIED / MODEL_FROZEN / WAIT_MASTER_REVIEW / DEPLOY_NO_GO`

PR #32 保持 Draft；未合并、未强推、未进入 L1/L2。

## 9. 提交、推送与远端 CI

- 代码与证据提交：`9c55c6c775aa494ab85f463ea9a6b3a70effd9f1`，tree `861f2666f013422c3bb05bfe078ebbb5f20fb45c`。
- 普通推送两次均失败：HTTPS 首次 `Recv failure: Connection was reset`，HTTP/1.1 重试 `Failed to connect to github.com:443 after 21070 ms`；SSH 无公钥，返回 `Permission denied (publickey)`。
- 未执行强制推送、未合并 PR #32；远端 CI 未触发，因此本轮无新 CI 结论。
- 本地提交完整保留；网络恢复后仅需普通推送该提交，不得改写历史。
