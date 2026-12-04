# SCHEME-A / L1-PILOT-01 三案例真实开发评测报告

## 0. 结论

批次按 C01 → C02 → C03 顺序发起，三个案例各发送 1 次真实请求，均在首次响应收到 HTTP 402 `insufficient_balance_error`。没有获得任何模型 token、工具调用、草稿几何、候选交接、独立验收或正式提交。

批次最终状态：`L1_PILOT_STOPPED / MODEL_REFROZEN / WAIT_MASTER_EVALUATION / DEPLOY_NO_GO`。

本次失败属于 provider 账户余额/凭据可用性问题，不是模型语义、几何构造或验收能力失败。三个案例均未重试、未补跑、未人工补齐输出。由于运行器停止分类未覆盖 `http_error`，C01 失败后没有立即中止，C02、C03 仍各发送了 1 次请求；这是本轮暴露的运行器缺陷，已如实记录，未在批次结束后修改代码。

## 1. 发送前门禁

| 门禁 | 结果 |
|---|---|
| R01 完整能力发现 | 通过；结构化目录返回完整角色授权 CAD 能力，变更能力标记 `invocation=agent__execute_plan`、`direct_mutation_allowed=false` |
| R02 原生协议纠错 | 通过；已注册、角色合法的普通参数错误返回 `protocol_error`，未知工具/越权/安全错误继续硬阻断 |
| 正式 provider adapter 反例 | 18 passed，覆盖缺 contract、非法普通参数、未知内层 CAD 标识、纠正后正常执行、纠错不消耗几何修复额度、安全错误停止 |
| 三案例正式入口离线彩排 | C01/C02/C03 均 `committed`，外部评价均 `passed`，19 请求、2,280 tokens、0.001026 USD（合成用量） |
| `scheme_a` 全量回归 | 326 passed, 2 skipped |
| 九项冻结失败对照 | 9 failed，`exact_match=true` |
| 最终代码远端 CI | run `47303620893`，9/9 success；HEAD `92a6a77f8fa2301b8a21bdd75391620d31215555` |
| 代码冻结哈希 | `9ce1e5f47fd339da314f67fbe8fb1e2a66002c47875980d7b85c4546879195b9` |
| 价格检查 | DeepSeek 官方直连，输入 0.30 USD/Mtok、输出 1.20 USD/Mtok，manifest 校验通过 |
| 凭据检查 | `DEEPSEEK_API_KEY` 存在；未打印值 |
| 22/7 统计口径 | 已修正为正式发送目录 7 个验收控制动作，并注明旧 22 为历史 CAD 工具面 |

## 2. C01

### 2.1 实际请求、tokens 及费用

| 项 | 值 |
|---|---:|
| 模型请求 | 1 |
| 输入 tokens | 0 |
| 输出 tokens | 0 |
| 合计 tokens | 0 |
| 实际费用 | 0.000000 USD |
| 预留费用 | 0.0090879 USD（HTTP 402，无 usage，未结算为实际费用） |
| 响应分类 | `HTTP_ERROR` |
| HTTP 状态 | 402 |
| Provider 错误 | `insufficient_balance_error` / `Insufficient Balance` |

### 2.2 生成任务契约及真实工具调用

生成阶段首次请求即被 provider 拒绝，未进入模型输出解析。真实工具调用 0，控制动作 0，provider tool_call_id 配对 0。

### 2.3 草稿几何正确性

无模型草稿几何。仅有初始场景；未产生用户请求的线段。

### 2.4 可信候选交接

未产生候选，可信候选交接 0。

### 2.5 独立验收完整性

验收 Agent 请求 0，独立验收未执行。

### 2.6 非目标对象保护

无修改动作，未触碰任何对象。

### 2.7 正式提交及回读

未提交，回读不存在。

### 2.8 外部独立评价

`failed`；count、type、start、end 四项均为 false。

### 2.9 失败分类

协议失败：无。
语义失败：无。
几何失败：无。
预算失败：无；实际消耗 1 请求、0 token、0 USD。
安全失败：无。
Provider/账户失败：HTTP 402 余额不足，属于发送前未覆盖的外部账户状态。

### 2.10 是否需要进一步研发

运行器需要把 `http_error`、HTTP 401/402/403 和 provider 账户错误列入批次停止条件。模型/CAD 能力本身未获得可评价样本。

## 3. C02

### 3.1 实际请求、tokens 及费用

| 项 | 值 |
|---|---:|
| 模型请求 | 1 |
| 输入 tokens | 0 |
| 输出 tokens | 0 |
| 合计 tokens | 0 |
| 实际费用 | 0.000000 USD |
| 预留费用 | 0.0090879 USD（未结算为实际费用） |
| 响应分类 | `HTTP_ERROR` |
| HTTP 状态 | 402 |
| Provider 错误 | `insufficient_balance_error` |

### 3.2 生成任务契约及真实工具调用

首次请求即被拒绝，未进入模型输出解析；工具调用 0。

### 3.3 草稿几何正确性

无用户草稿。初始空白场景未发生创建。

### 3.4 可信候选交接

未产生候选。

### 3.5 独立验收完整性

验收请求 0。

### 3.6 非目标对象保护

无修改动作。

### 3.7 正式提交及回读

未提交，回读不存在。

### 3.8 外部独立评价

`failed`；count、两个圆的 type/center/radius 共 7 项均为 false。

### 3.9 失败分类

协议失败：无。
语义失败：无。
几何失败：无。
预算失败：无；1 请求、0 token、0 USD。
安全失败：无。
Provider/账户失败：HTTP 402。

### 3.10 是否需要进一步研发

同 C01；未获得可评价的模型行为。

## 4. C03

### 4.1 实际请求、tokens 及费用

| 项 | 值 |
|---|---:|
| 模型请求 | 1 |
| 输入 tokens | 0 |
| 输出 tokens | 0 |
| 合计 tokens | 0 |
| 实际费用 | 0.000000 USD |
| 预留费用 | 0.0090879 USD（未结算为实际费用） |
| 响应分类 | `HTTP_ERROR` |
| HTTP 状态 | 402 |
| Provider 错误 | `insufficient_balance_error` |

### 4.2 生成任务契约及真实工具调用

首次请求即被拒绝，未进入模型输出解析；工具调用 0。

### 4.3 草稿几何正确性

未产生用户修改草稿。初始场景由运行器建立两个圆并提交；模型生成的候选在异常时保留为 aborted draft，几何数量 2、几何哈希 `cfe03ad745b72392f41416d8fe5a835c8ae568ed0ddc5eb809a66a8a1faa16c4`，但不是模型完成的目标修改。

### 4.4 可信候选交接

未交接给验收 Agent；候选状态为 `draft`/aborted，不可信。

### 4.5 独立验收完整性

验收请求 0；初始场景由运行器按冻结规格完成 seed 验收，不属于模型输出验收。

### 4.6 非目标对象保护

模型未执行任何修改，未选对象未被触碰；未新增或删除对象。

### 4.7 正式提交及回读

未提交用户修改，回读不存在。

### 4.8 外部独立评价

`failed`；count、两个圆的 type/center/radius、identity_1、identity_2 共 9 项均为 false。

### 4.9 失败分类

协议失败：无。
语义失败：无。
几何失败：无。
预算失败：无；1 请求、0 token、0 USD。
安全失败：无。
Provider/账户失败：HTTP 402。

### 4.10 是否需要进一步研发

同 C01；另外需要确认运行器在 C03 初始场景 seed 成功后，模型请求失败时不得把 seed 结果误当作模型交付。本轮记录已区分 seed 与 aborted candidate。

## 5. 批次汇总

| 指标 | 值 |
|---|---:|
| 真实请求 | 3 |
| 输入 tokens | 0 |
| 输出 tokens | 0 |
| 合计 tokens | 0 |
| 实际费用 | 0.000000 USD |
| 正确草稿率 | 0/3 |
| 可信候选率 | 0/3 |
| 独立验收通过率 | 0/3 |
| 正式交付成功率 | 0/3 |

历史保留：34 次真实请求、261,323 tokens、0.0840516 USD 确认费用、0.0144711 USD 未知风险。本轮新增 3 次请求、0 token、0 USD，累计真实请求 37 次。

三个开发案例不能用于推断正式泛化成功率。

## 6. 停止条件与偏差

C01 收到 HTTP 402 后，按主控规则本应停止剩余批次。运行器 `_fatal_case_failure` 只覆盖 exception、ledger、identity、permission、trusted-state、transaction 等标记，未覆盖 `http_error`，因此 C02、C03 继续发送。三案例各只执行一次，未重试、未补跑。该偏差已冻结在证据中，批次结束后未修改运行器，以保证代码哈希与真实结果对应。

## 7. 最终状态

`L1_PILOT_STOPPED / MODEL_REFROZEN / WAIT_MASTER_EVALUATION / DEPLOY_NO_GO`

PR #32 保持 Draft，未合并；未进入 L2；未部署；未扩展 RAG、训练、OCP、SQLite、前端或设备。

## 8. 证据冻结

| 项 | 值 |
|---|---|
| 发送时代码 HEAD | `92a6a77f8fa2301b8a21bdd75391620d31215555` |
| 代码冻结哈希 | `9ce1e5f47fd339da314f67fbe8fb1e2a66002c47875980d7b85c4546879195b9` |
| 发送前 CI | run `47303620893`，9/9 success |
| 真实证据提交 | `6b6f97295dd4e67560c17e462b09a7f5b3cedfe1` |
| 证据 CI | run `47304898300`，9/9 success |
| 账本 | 每案例 `live-ledger.jsonl`，共 3 条 `request_started`、3 条 `ledger_stopped`、3 条 `request_settled` |
| Trace | 每案例 `live-trace.jsonl`，含 `model_exception` 与 aborted draft 快照 |
| 候选 | C01/C02 无草稿；C03 仅保留 aborted draft（几何 2，非目标交付） |
| 评价 | 每案例 `case_record.json` 中 `external_evaluation` 均为 failed |

