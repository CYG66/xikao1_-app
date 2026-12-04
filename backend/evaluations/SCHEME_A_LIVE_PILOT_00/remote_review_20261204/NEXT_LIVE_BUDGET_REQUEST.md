# 第五次 L0 真实实验预算申请（未授权）

## 1. 申请状态

- 申请状态：`NEXT_LIVE_AUTHORIZATION_PENDING`
- `run_id`：`SCHEME-A-L0-20261204-05`
- `real_send_authorized`：`false`
- `send_enabled`：`false`
- 真实模型调用：`0`
- 本文件不是发送授权；未取得主控新的显式授权前不得发送。

## 2. 固定身份

| 项 | 值 |
|---|---|
| 案例 | `L0-01` |
| 模型 | `deepseek-flash` |
| thinking | disabled |
| provider | DeepSeek 官方直连 |
| 代码提交 | `d795030bb592fd3577afbafc6044734a6cd93626` |
| tree | `2839aafe58883729cf0cdd8434facce70d69cdf2` |
| 代码组合 SHA-256 | `6f9a1d3e6fbf7372f65de69487524973746376c1981faf326e48480635701307` |
| 生成提示词 SHA-256 | `0394dc8e611f91b35336b7de189f15903839cc07ff0f8577022ab0559915fc2c` |
| 验收提示词 SHA-256 | `54e84a125fe7e55f322c9fb6c53a39055913a527e64e71693197e963f3113942` |
| 生成端工具 SHA-256 | `efe58c747e5c516710bbfc5500555f50abd6d80fdc3541f9b105e6455b4cd0e4` |
| 验收端工具 SHA-256 | `ef70d73ba7e060003629dbee94bccd276596caf640eacff4cdec4b707416dbd9` |
| 案例文本 SHA-256 | `222a7f5d125294c5a1bcbf53b41169d954e80a85f32584c31d93c463deb43a11` |

冻结 manifest：`authorization_manifest_05_pending.json`，SHA-256 `d34b434b9a986886e9f8fea40e76308138b32ab60bb207d27721e9bb140b09ec`。该 manifest 的身份已冻结，但 `BUDGET_WIRING_PENDING` 未关闭，不能直接发送。

## 3. 请求与阶段额度

| 项 | 额度 |
|---|---:|
| 共享真实请求总数 | 20 |
| 初始生成 | 8 |
| 初始验收 | 8 |
| 修复及复验 | 4 |
| 最多修复轮数 | 2 |
| 自动重试 | 0 |

修复池由 `repair_generation` 与 `repair_verification` 共用。每一轮修复至少需要 1 次生成和 1 次复验，因此 4 次修复池最多支持 2 轮修复。

## 4. 转移规则

1. 修复池 4 次锁定，不得转移给初始生成或初始验收。
2. 首次验收发送前，未使用的初始生成额度最多 2 次可转入初始验收。
3. 初始候选已建立后，未使用的初始验收额度可在修复开始前转入修复池。
4. 每次转移必须写入发送账本，包含来源阶段、目标阶段、数量、原因、转移前后余额。
5. 转移不得突破 20 次总请求、token 上限或 0.30 USD 费用硬上限。
6. 开始一轮修复前，修复池必须至少剩余 2 次；不足时直接 `budget_exhausted`，不得先发送修复生成再检查复验余额。

## 5. 发送前门禁

每次真实发送前必须同时满足：

1. 角色与阶段匹配：generator 只能使用初始生成或修复生成，verifier 只能使用初始验收或修复复验。
2. 阶段剩余额度大于 0。
3. 全局剩余请求大于 0。
4. 初始生成发送时，全局余额中至少保留 4 次修复池，不允许初始生成占满验收或修复资源。
5. 请求的保守 token 预留未超过阶段和全局 token 余额。
6. 累计确认费用加本次保守费用未超过 0.30 USD。
7. `automatic_retries=0`；失败不得自动重发。
8. 所有检查通过后才写入发送尝试，再调用 provider。

## 6. 逐轮保守 token 预留

单次响应上限 2,000 tokens。初始生成与初始验收每轮按 16,000 输入预留，修复与复验每轮按 24,000 输入预留。

| 轮次 | 阶段 | 角色 | 输入预留 | 输出预留 | 本轮合计 | 累计预留 |
|---:|---|---|---:|---:|---:|---:|
| 1 | initial_generation | generator | 16,000 | 2,000 | 18,000 | 18,000 |
| 2 | initial_generation | generator | 16,000 | 2,000 | 18,000 | 36,000 |
| 3 | initial_generation | generator | 16,000 | 2,000 | 18,000 | 54,000 |
| 4 | initial_generation | generator | 16,000 | 2,000 | 18,000 | 72,000 |
| 5 | initial_generation | generator | 16,000 | 2,000 | 18,000 | 90,000 |
| 6 | initial_generation | generator | 16,000 | 2,000 | 18,000 | 108,000 |
| 7 | initial_generation | generator | 16,000 | 2,000 | 18,000 | 126,000 |
| 8 | initial_generation | generator | 16,000 | 2,000 | 18,000 | 144,000 |
| 9 | initial_verification | verifier | 16,000 | 2,000 | 18,000 | 162,000 |
| 10 | initial_verification | verifier | 16,000 | 2,000 | 18,000 | 180,000 |
| 11 | initial_verification | verifier | 16,000 | 2,000 | 18,000 | 198,000 |
| 12 | initial_verification | verifier | 16,000 | 2,000 | 18,000 | 216,000 |
| 13 | initial_verification | verifier | 16,000 | 2,000 | 18,000 | 234,000 |
| 14 | initial_verification | verifier | 16,000 | 2,000 | 18,000 | 252,000 |
| 15 | initial_verification | verifier | 16,000 | 2,000 | 18,000 | 270,000 |
| 16 | initial_verification | verifier | 16,000 | 2,000 | 18,000 | 288,000 |
| 17 | repair_generation | generator | 24,000 | 2,000 | 26,000 | 314,000 |
| 18 | repair_generation | generator | 24,000 | 2,000 | 26,000 | 340,000 |
| 19 | repair_verification | verifier | 24,000 | 2,000 | 26,000 | 366,000 |
| 20 | repair_verification | verifier | 24,000 | 2,000 | 26,000 | 392,000 |

## 7. Token 与费用上限

| 项 | 上限 |
|---|---:|
| 输入 tokens | 400,000 |
| 输出 tokens | 40,000 |
| 合计 tokens | 440,000 |
| 20 轮保守预留 | 392,000 |
| 预留后 token 余量 | 48,000 |
| 保守费用 | 0.1536 USD |
| 费用硬上限 | 0.30 USD |
| 费用余量 | 0.1464 USD |

保守费用计算：

`352000 × 0.30 / 1e6 + 40000 × 1.20 / 1e6 = 0.1056 + 0.048 = 0.1536 USD`

## 8. 历史账本

历史不清零、不覆盖、不复用：

- 01–04 真实发送：29 次
- 确认 tokens：213,427
- 确认费用：`0.0692103 USD`
- 保留风险敞口：`0.0144711 USD`
- 已知费用加风险：`0.0836814 USD`
- `SCHEME-A-L0-20261203-04` 已消费，不得复用

## 9. 未关闭阻塞

1. `REMOTE_CI_PENDING`：GitHub 443 当前不可达，固定提交尚无远端 CI。
2. `BUDGET_WIRING_PENDING`：正式 runner 仍固定 12 次请求；20/8/8/4 需要下一轮预算接线并通过离线彩排后才能强制执行。
3. `MASTER_AUTHORIZATION_MISSING`：未获得新的显式 L0 授权。

## 10. 申请结论

`NEXT_LIVE_AUTHORIZATION_PENDING`。可以提交主控审阅，但不得真实发送。
