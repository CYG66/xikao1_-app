# 第三次 L0 授权申请（未授权，等待主控）

## 1. 申请状态

- 申请状态：`L0_THIRD_RUN_READY / WAIT_MASTER_NEW_L0_AUTHORIZATION`
- 当前真实发送授权：`false`
- 当前 send 开关：`false`
- 当前状态：`MODEL_REFROZEN / DEPLOY_NO_GO`
- 本文件不是发送授权；未获得主控新的显式授权前不得发送。

## 2. 运行参数

| 项 | 值 |
|---|---|
| 建议 run_id | `SCHEME-A-L0-20261203-03` |
| 案例 | `L0-01` |
| 模型 | `deepseek-flash` |
| thinking | disabled |
| provider | `https://api.deepseek.com` |
| request_limit | 8 |
| input_tokens | 100000 |
| output_tokens | 20000 |
| max_total_tokens | 120000 |
| cost_usd | 0.30 |
| wall_seconds | 300 |
| max_repairs | 2 |
| automatic_retries | 0 |

## 3. 冻结代码

- 代码提交：`53108e8198543da59d201ceeb367ac39bd9279a4`
- 代码 tree：`45f56b2a798b5b44e1e3feed93004a4a883c5899`
- 代码文件组合 SHA-256：`21b7cd02628a9353951647a208a778e4d64d96da9e5a17704e30f5945196d951`
- 生成提示词 SHA-256：`0394dc8e611f91b35336b7de189f15903839cc07ff0f8577022ab0559915fc2c`
- 验收提示词 SHA-256：`b583f43e6e17033259d0244043f4f8b1c6f2aff9b5d2b3c55ffc2739bb55bd36`
- CAD generator tools SHA-256：`7893f20344b0b2bfdb86db7c1552601d0bb3edb8c5846c4aca8e0e4738e5fe24`
- CAD verifier tools SHA-256：`e524d45ce0b49d1d3448ef6a58791531392996e51a525ddbaf213aa67d359cf2`
- Control generator SHA-256：`fd37d378577465af8d34eb7c3679dd9ee29d81a9de402028a78f9f3679b062c3`
- Control verifier SHA-256：`8f9370253a812a94b11e4c12b407baf38a126e21b4cd330582829cdf36503f15`
- 完整 provider schema generator SHA-256：`efe58c747e5c516710bbfc5500555f50abd6d80fdc3541f9b105e6455b4cd0e4`
- 完整 provider schema verifier SHA-256：`a68c5144eb9f6a84ef6cf73f5fb2940fbc54ef1155156504c4c4dade6e62b3ee`
- message builder：`scheme-a-live-message-builder.v1`

## 4. 前置门禁

发送前必须全部满足：

1. 主控显式授权本次 run_id，且旧 run_id 不复用；
2. `authorization_manifest_03.json` 的 `real_send_authorized` 被新的主控授权文件替换，但本文件保持只读；
3. 远端 CI 对最终证据 HEAD 为 success；
4. 模型身份仍为精确 `deepseek-flash`；
5. provider 目录仍为 45 个 generator / 22 个 verifier 函数（含控制层）；
6. 预算、价格、案例 pin 未变化；
7. 预检确认没有 API key 落盘、没有历史 01/02 回写；
8. 真实发送前再次冻结发送时 HEAD 与 manifest 一致。

## 5. 费用边界

历史累计：

- 真实发送：5 次（01: 2；02: 3）
- 已确认 tokens：26,851
- 已确认费用：0.008571 USD
- 未知费用风险：0.0144711 USD
- 已知费用及风险合计：0.0230421 USD

第三次预算：

- 最大保守费用：100000 × 0.30/1e6 + 20000 × 1.20/1e6 = 0.054 USD
- 授权上限：0.30 USD
- 累计口径：`0.0230421 + 第三次实际费用`，不重置历史成本。

## 6. 申请结论

`L0_THIRD_RUN_READY`，但 `real_send_authorized=false`。等待主控新的 L0 授权；在此之前不发送、不创建候选、不提交事务。
