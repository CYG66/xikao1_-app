# 首次 L0 实验统计勘误（只增不改）

## 1. 被勘误对象

| 对象 | 值 |
|---|---|
| run_id | `SCHEME-A-L0-20261203-01` |
| 状态 | 已关闭、失败、run_id 已消费 |
| live ledger | `l0_live_workspace_SCHEME-A-L0-20261203-01/live-ledger.jsonl` |
| ledger SHA-256 | `24e153d66ac9ff24641233675573e01c62e46c86f9e2f1de4d2017bd397d31f2` |
| live record | `l0_live_record.json` |
| record SHA-256 | `abdf2d0dc0cc0be046c5fb1717ca7a9eb22e5e331b4262c6784522ce33ee393b` |

`l0_live_record.json`、`live-ledger.jsonl`、`l0_live_preflight.json` 和第一次
`authorization_manifest.json` 均保持原样，本勘误不修改任何历史字节。

## 2. 差异

首次实验的 A5 `global_usage` 记录：

```text
model_requests = 1
model_send_attempts = 1
```

但 live ledger 有两条 `request_started`：

1. `live-90b4d78b084742af854c3c8a90317b44`，turn-1，成功；
2. `live-5604abec2b3f455298df2ed735e28bfd`，turn-2，HTTP/provider 响应在 usage 结算前被拒，`response_model_mismatch`。

因此实际发送次数是 **2**，不是 1。第 2 次请求在旧 A5 聚合中没有被计为发送，原因是旧逻辑只在
成功结算路径递增计数；该请求的预算预留也没有进入 A5 的未知 usage 统计。

## 3. 权威口径（以 `request_started` 为准）

| 指标 | 值 |
|---|---:|
| reserved_requests | 1 |
| actual_send_attempts | 2 |
| settled_requests | 1 |
| successful_responses | 1 |
| failed_responses | 1 |
| generator_requests | 2 |
| verifier_requests | 0 |
| usage_known_requests | 1 |
| usage_unknown_requests | 1 |
| confirmed_token_usage | 5273 |
| confirmed_cost_estimate | 0.001680 USD |
| retained_risk_exposure | 0.0144711 USD |
| all_usage_available | false |

已知费用 + 保留风险 = **0.0161511 USD**。其中 0.001680 USD 是第 1 次响应的可确认费用；
0.0144711 USD 是第 2 次请求未结算的最坏情况预留，不能当作已发生账单，也不能释放。

## 4. 项目累计成本处理

- 首次实验的 2 次请求必须计入项目累计实验成本。
- 0.001680 USD 作为已确认费用保留。
- 0.0144711 USD 作为 retained risk 保留，直到主控以供应商账单或新的可信 usage 证据处置。
- 第二次实验不得清零、覆盖或以“新 run”为由重置上述金额。
- 本勘误只用于报告与对账，不修改历史 JSONL/JSON。

## 5. 可复现证据

- `r01_reconcile_accounting.py`：只读 ledger 与 record，重算上述指标。
- `r01_live_accounting_reconciliation.json`：机器可读对账结果，`verdict=RECONCILED_WITH_HISTORICAL_DELTA`。
- `historical_record_modified=false`。

## 6. 未确认事项

首次实验第 2 次响应的真实 HTTP status、provider error code、error type、finish_reason 和原始
响应顶层字段未保存。因此本勘误只确认“实际发送 2 次、usage 未知、风险预留 0.0144711 USD”，
不声称已确认第 2 次一定是 HTTP 400 消息协议错误。该根因需由新的、已授权的 02 run 以脱敏诊断字段验证。
