# SCHEME-A / L0-03 最终集成收口与完整彩排报告

- 运行标识：`SCHEME-A-L0-20261203-03`
- 案例：`L0-01`
- 分支：`scheme-a/live-pilot-00-send-gate`
- Draft PR：#32（base `9dd48d0`，未合并）
- 正式 main 基线：`9dd48d0853423c3eece837a9797013d2093a2b6b`
- 起始代码：`53108e8198543da59d201ceeb367ac39bd9279a4`
- 起始证据：`2348ce591459577bad47181a8bee45792e1b8cd2`
- 代码组合 SHA：`fab5a480f12c07f036794bbf1fb74839b83df68fcdddf51e25968c1c583fcc10`

## 1. 结论先行

本轮完成了主控要求的“最小接口收口 + 同一正式入口完整离线彩排”，但**没有完成真实 L0-03 发送**。原因不是代码或契约，而是当前执行环境没有 `DEEPSEEK_API_KEY`。真实入口在创建运行工作区、构造网络 transport、打开 socket 之前即被凭据预检阻断，`run_id` 未消费，真实请求为 0。

因此本轮状态为：

`L0_03_CONTRACT_CLOSED / FULL_OFFLINE_REHEARSAL_COMMITTED / REAL_RUN_BLOCKED_ON_CREDENTIAL / MODEL_REFROZEN / DEPLOY_NO_GO`

不得声称本轮真实模型链路已通过，也不得把离线合成请求计入真实消耗。

## 2. 验收端契约收口

### 2.1 已确认的原缺口

旧验收端直接把 A2 的 22 项工具暴露给模型。其中 15 项直接函数调用在公开 schema 中没有 `requirement_id`，但旧 `LiveModelAdapter._verifier_tool_action()` 强制消费该字段：

- `constraint.verify`
- 13 个 `measure.*`
- `scene.get`

R02 假模型直接提供了公开 schema 未声明的 `requirement_id`，所以“测试通过”不能证明真实接口契约正确。该反例已逐项写入 `l0_03_tool_contract_audit.json`。

### 2.2 采用的最小方案

验收端模型可见目录不再保留任何独立 CAD 或 measurement 函数，只保留 7 个控制工具：

- `agent__query`
- `agent__acceptance_plan`
- `agent__measure`
- `agent__coverage_review`
- `agent__finish`
- `agent__clarify`
- `agent__failure`

角色分工：

- 场景查询：统一走 `agent__query`
- 验收测量：统一走 `agent__measure`
- 内层 `tool_id` / `arguments`：由 A2 registry 按真实工具 schema 校验
- 验收端 CAD 可见目录：0 项

因此 `requirement_id` 只出现在 `agent__measure` 已声明的外层参数中，再由适配层放进实际测量调用；不再要求模型提供未声明字段。

### 2.3 审计结果

| 项 | 结果 |
|---|---|
| 基线可见目录 | 45 生成端 / 22 验收端 |
| 当前可见目录 | 45 生成端（37 CAD + 8 control）/ 7 验收端（0 CAD + 7 control） |
| 基线契约反例 | 15 项，均已记录 |
| 当前公开 required 是否全部声明 | 是 |
| 当前已暴露工具是否全部可调度 | 是 |
| 未消费的已声明参数 | 生成端 0，验收端 0 |
| 验收端独立 measurement surface | 空 |

说明：审计的 `all_exposed_dispatchable` 覆盖 45 个生成端 + 7 个验收端模型可见工具。内部 15 个只读 descriptor 仍保留给 `agent__query(kind="tools")` 返回能力信息，标记为 `model_callable=false`、`call_via="agent__measure"`，不再作为模型直接入口。

## 3. 正式入口与共享 trace

`run_l0_live_03.py` 是同一个正式入口：

- 真实模式：构造带凭据的 `DeepSeekLiveAdapter`
- 离线模式：只替换网络传输，A5/A3/A4/预算/CAD/证据/事务/回读均保持真实
- 启动前校验：manifest 的代码 SHA、case SHA、提示词 SHA、45/7 工具 SHA 与 ID、message builder、thinking、价格、预算
- `real_send_authorized` 必须为 true
- 真实模式缺少凭据时只写 blocked preflight，不创建 workspace

生成与验收使用同一个持久化 `ExecutionTrace`。入口显式创建 trace，并传给两个 `LiveModelAdapter`。trace 区分：

1. 发送前预检
2. 预算预留
3. 实际发送
4. 响应结算
5. 模型动作执行
6. 候选草稿与交接
7. 事务提交
8. 保存后回读

被预算门禁提前拒绝的请求记录为 `send_blocked`，发生在 ledger 发送尝试之前，不计入真实发送。

## 4. 预算同步

| 项 | 值 |
|---|---|
| 最大真实请求 | 12 |
| 最大输入 token | 200000 |
| 最大输出 token | 24000 |
| 最大合计 token | 224000 |
| 单次输出最大 | 2000 |
| 费用硬上限 | 0.30 USD |
| 输入预算单价 | 0.30 USD/MTok |
| 输出预算单价 | 1.20 USD/MTok |
| 全局时间 | 300 秒 |
| 最大修复轮次 | 2 |
| 自动重试 | 0 |
| 实验次数 | 1 |

同步范围：`authorization_manifest_03.json`、`LivePilotPolicy`、`DualAgentBudget`、`BudgetLimits`、正式启动入口。生成、验收、修复共享同一全局预算。

保守成本上界：

\[
200000 \times 0.30/10^6 + 24000 \times 1.20/10^6 = 0.0888\ \text{USD}
\]

低于 0.30 USD 授权上限。

## 5. 同一正式入口的完整离线彩排

### 5.1 结果

| 项 | 结果 |
|---|---|
| 状态 | `committed` |
| 正式提交 | true |
| 合成发送 | 8（生成 4 / 验收 4） |
| 控制执行 | 7 |
| 工具执行 | 8 |
| trace 事件 | 98 |
| `send_preflights` | 8 |
| `budget_reservations` | 8 |
| `send_attempts` | 8 |
| `responses_settled` | 8 |
| `requests_sent` | 8 |
| `send_blocks` | 0 |
| `send_exceptions` | 0 |
| provider call 配对 | 8 组，全部有尝试、执行、观察 |
| 失败分类 | `none` |

8 组 provider call 配对使用 `call-2` 至 `call-9`，每组都有独立的观察事件；早先“多轮复用 `call-0` 导致 summary 只显示 1 组配对”的问题已修正，修复方式是为合成传输生成进程内唯一 call id，同时把测试断言改为校验“原生 ID 被原样保留”，不再硬编码某个固定 ID。

### 5.2 11 步链路

1. 原生场景查询 `agent__query_scene`
2. 工具目录查询 `agent__query_tools`
3. 通用 CAD 构造 `construct__line`
4. 原生 `agent__output_candidate`
5. 可信候选交接 `candidate_handoff`
6. 独立验收计划 `agent__acceptance_plan`
7. 必要测量 `agent__measure`
8. 覆盖复核 `agent__coverage_review`
9. `agent__finish`
10. 真实事务提交 `transaction_commit`
11. 保存后回读 `readback_verified`

外部独立数学评价在事务回读之后执行，不注入生成或验收模型。

### 5.3 合成压力数据

| 项 | 值 |
|---|---|
| 输入 token | 42,620 |
| 输出 token | 8,160 |
| 合计 | 50,780 |
| 实际成本估算 | 0.022578 USD |
| 逐请求保守预留合计 | 0.1108452 USD |

这些数据全部标记为合成压力测试，不是真实模型消耗。单次请求的保守预留在 0.0067–0.0185 USD 之间，逐请求预留之和大于总保守上界，是因为每个请求都独立按自身输入上界预留；它不是“单次请求上界”的重复计算错误。

### 5.4 候选与回读

- `candidate_ref`：`candref:P29Cl5s3ZueLilhBxhuXByhe4cw6uS5ZzFkEVlSPnsg`
- `variant_id`：`43cc196a-8a9e-4936-9b42-801a6231baf3`
- `geometry_hash`：`ade6e59606a9f2d960753682a65f6f74a4ab069c6a9473412ab2940b14fdf9c0`
- 回读：`ok=true`
- 验收：`passed`
- 逻辑校验：`verified`
- 几何对象数：1

外部数学评价的 8 项检查全部为 `verified`：起点 `(0,0)`、终点 `(100,0)`、水平、长度 100、对象数 1、类型 line。

## 6. 回归与冻结失败对照

| 检查 | 结果 |
|---|---|
| 定向 `test_live_l0_e2e.py` + `test_live_control_protocol_r02.py` | 18 passed |
| 完整 `backend/tests/scheme_a` | 260 passed / 2 skipped |
| 九项冻结失败对照 | 9 failed |
| 冻结失败 node-id | 与历史集合一致 |
| 失败文本 | 不声称逐字一致 |

九项失败是预期控制，不是回归缺陷。

## 7. 真实凭据预检

真实入口已实际执行一次预检：

- `status=blocked`
- `blocking_issue=provider_credential_missing`
- `real_request_sent=false`
- `run_id_consumed=false`
- 退出码 2
- 未创建真实 workspace
- 未写真实 ledger
- 未构造带凭据 transport
- 未打开 socket

当前 PowerShell 环境没有 `DEEPSEEK_API_KEY`。未搜索历史凭据，未把凭据写入文件、Git 或聊天记录。

## 8. 分项评价

| 评价项 | 离线彩排 | 真实 L0-03 |
|---|---|---|
| API 协议是否正常 | 合成响应严格校验公开 schema；未声明参数被拒绝 | 未发生（凭据阻断） |
| 模型控制动作是否正常 | 7 个控制动作全部执行并有观察 | 未发生 |
| 实际 CAD 候选是否正确 | line 候选几何与外部评价一致 | 未发生 |
| 独立验收是否真实发生 | 是，独立验收计划、测量、覆盖、finish 均执行 | 未发生 |
| 数学证据是否完整 | 8/8 checks verified | 未发生 |
| 正式事务及回读是否正确 | committed + readback ok | 未发生 |
| 外部独立评价是否通过 | 是 | 未发生 |

真实链路只能报告为“未验证”，不能把离线结论外推为真实模型能力结论。

## 9. 累计费用

| 项 | 值 |
|---|---|
| 01 + 02 真实发送 | 5 |
| 已确认 tokens | 26,851 |
| 已确认费用 | 0.008571 USD |
| 未知费用风险 | 0.0144711 USD |
| 已知费用 + 风险 | 0.0230421 USD |
| 本轮真实发送 | 0 |
| 本轮真实费用 | 0 |

历史费用未清零。

## 10. 冻结边界

- 不执行第四次 L0
- 不进入 L1/L2
- 不自行合并 PR #32
- 不重新开启 A0–A5
- 不扩展 CAD 内核
- 不启动 RAG、训练、OCP、SQLite Phase 5、前端或设备
- 不接触独立正式保留集
- 不动态放宽工具白名单
- 不注入独立数学答案
- 不自动重试

## 11. 明确阻塞项

唯一阻塞真实发送的事项是执行环境缺少有效 `DEEPSEEK_API_KEY`。在该凭据被安全注入当前执行环境后，可直接重跑同一正式入口；`run_id` 尚未消费，授权范围内的单次实验仍然有效。

同步清单路径冲突继续 OPEN：偏好路径不存在，本轮记录写入实际恢复工作区清单。

## 12. 远端同步状态

本轮代码与证据已形成本地收口提交。推送 `scheme-a/live-pilot-00-send-gate` 时 GitHub HTTPS 连接连续失败：

- `Recv failure: Connection was reset`
- `Failed to connect to github.com:443 after 21136 ms: Could not connect to server`

因此本轮没有新的远端 CI 结果，PR #32 仍保持 Draft 且未合并。不能把本地 260 passed / 2 skipped 冒充远端 CI 通过。网络恢复后需要推送本地提交并等待远端 CI；在 CI 通过前，真实发送授权不应被解释为已满足“远端 CI 满足既有要求”这一前置门禁。

