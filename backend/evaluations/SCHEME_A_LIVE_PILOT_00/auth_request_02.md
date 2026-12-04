# SCHEME-A 第二次 L0 真实校准授权申请

## 1. 申请状态

**主控已于 2026-12-03 授予单次条件授权；当前仍禁止默认发送。**

- 申请 run_id：`SCHEME-A-L0-20261203-02`
- 授权状态：`AUTHORIZED_SINGLE_RUN_CONDITIONAL`
- `real_send_authorized=true`
- `send_enabled=false`（仅允许本次隔离实验进程内开启）
- 默认发送门禁：`SCHEME_A_LIVE_SEND=off`
- 在 `SCHEME_A_LIVE_SEND=off` 时，runner 在读取凭据、构造 transport、打开 socket 之前即拒绝。

本文件记录授权申请与主控授权。授权仅覆盖 `SCHEME-A-L0-20261203-02` 一次运行，不覆盖 01、L1 或 L2。

## 2. 实验对象不变

| 项目 | 值 |
|---|---|
| 案例 | `L0-01` |
| 原始自然语言 | 不变 |
| 几何规格 | 不变 |
| 工具能力 | 不变 |
| 验收标准 | 不变 |
| 模型 | `deepseek-flash` |
| thinking | `{"type":"disabled"}` |
| 供应商 | DeepSeek 官方直连 |

首次实验的中断不构成修改任务内容的理由，本申请不改变案例、提示词语义、工具集合或验收口径。

## 3. 预算申请

| 项目 | 上限 |
|---|---:|
| 真实请求 | 8 |
| 输入 tokens | 100000 |
| 输出 tokens | 20000 |
| 合计 tokens | 120000 |
| 费用 | 0.30 USD |
| 墙钟时间 | 300 秒 |
| 最多修复轮 | 2 |
| 自动重试 | 0 |
| 实验次数 | 1 |

## 4. 与首次实验的差异

仅包含 R01 响应协议与诊断的最小生产修复：

1. 原生 `assistant.tool_calls` 原样回放，保留 provider `tool_call_id`。
2. 每个工具调用按 provider call id 顺序追加独立 `tool` 观察；不再伪造 assistant JSON 或裸 `tool` 消息。
3. 响应先分类为 `HTTP_ERROR / PROVIDER_API_ERROR / RESPONSE_SCHEMA_INVALID / RESPONSE_MODEL_MISSING / RESPONSE_MODEL_MISMATCH / USAGE_MISSING / USAGE_INVALID / OUTPUT_REJECTED / VALID_RESPONSE`，再做模型身份判断。
4. 不可信响应不释放预算、不作为可结算费用；未知 usage 保留风险预留并停止实验。
5. A5 在真实发送时立即计数；失败不会抹掉已发生的请求。
6. 新增严格 Chat Completion 消息协议离线彩排与反例测试。

未修改：CAD 工具、几何内核、默认入口、默认求解器、graph flag、冻结失败断言、保留集、Oracle。

## 5. 首次实验成本必须保留

| 项目 | 值 |
|---|---:|
| 首次 run_id | `SCHEME-A-L0-20261203-01`（已消费，禁止复用） |
| 真实发送次数 | 2 |
| 已确认 tokens | 5273 |
| 已确认费用 | 0.001680 USD |
| 保留风险预留 | 0.0144711 USD |
| 已知费用 + 风险 | 0.0161511 USD |
| 是否清零 | 否 |

第二次实验的累计成本必须包含上述首次实验金额。历史 ledger 与 record 不得修改，只能以勘误说明补正统计口径。

## 6. 前置条件

- [x] 主控明确授予 `SCHEME-A-L0-20261203-02` 的 L0 单次授权
- [x] 确认 `authorization_manifest_02.json` 的 code/tools/prompt SHA 与最终代码一致
- [x] 确认 02 workspace 为全新目录，且不存在 02 record
- [x] 确认 `SCHEME_A_LIVE_SEND` 仅在预检通过后短暂置为开启
- [x] 确认无自动重试，最多一次实验
- [x] 确认首次实验 2 次请求和风险预留仍在项目累计账本中

## 7. 执行结果

`L0_CALIBRATION_FAILED / RUN_CONSUMED / MODEL_REFROZEN / DEPLOY_NO_GO`

凭据注入后预检通过，唯一一次 `SCHEME-A-L0-20261203-02` 已真实执行并结束：

| 项目 | 结果 |
|---|---:|
| 真实发送 | 3 |
| 成功响应 | 2 |
| 失败响应 | 1 |
| 输入 tokens | 21114 |
| 输出 tokens | 464 |
| 已确认 tokens | 21578 |
| 已确认费用 | 0.006891 USD |
| 未释放风险预留 | 0 USD |
| 候选 | 无 |
| 事务 / 回读 | 无 |
| 独立数学评价 | 未执行（无候选） |
| 01 + 02 累计发送 | 5 |
| 01 + 02 累计 tokens | 26851 |
| 01 + 02 累计确认费用 | 0.008571 USD |
| 01 + 02 累计风险 | 0.0144711 USD |
| 01 + 02 已知费用 + 风险 | 0.0230421 USD |

三轮响应均为 HTTP 200、`deepseek-flash`、可信 usage。第 1、2 轮为合法原生
`tool_calls`；第 3 轮模型发起原生工具调用 `output_candidate`，该名称是 A3 内部终止动作，
不在冻结的 37 项 CAD 工具目录内，被 `LiveModelAdapter` 以
`tool_not_allowlisted:output_candidate` 拒绝，实验立即停止。

R01 的消息协议修复已在真实请求中得到验证：第 2 轮请求携带第 1 轮原生 assistant
`tool_calls` 与配对观察，供应商正常返回，无协议错误、无模型身份错误、无 usage 未知。

run_id 已消费，不允许复用；发送开关已关闭；不开展第三次实验；不进入 L1/L2；
不合并 PR #32。
