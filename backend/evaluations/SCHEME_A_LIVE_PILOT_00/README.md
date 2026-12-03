# SCHEME-A / LIVE-PILOT-00-SEND-GATE

本目录只包含真实实验的准备物，不代表任何真实调用授权。

## 当前状态

- `SCHEME_A_LIVE_SEND` 默认 `off`。即使环境中存在 `DEEPSEEK_API_KEY`，默认路径也不会读取密钥、构造 transport 或打开 socket。
- LIVE 适配器构造的 transport 禁用内部重试；任何重试必须重新进入适配器并消耗新的请求额度，避免隐藏重试绕过账本。
- 本轮真实模型调用：0。
- 本轮真实网络请求：0。
- `MODEL_FROZEN`、`DEPLOY_NO_GO` 保持不变。
- L2（20 个正式评测案例）未实现，须另行冻结模型、提示词、预算和评分规则。

## 离线验证结果

- `test_live_pilot_gate.py`：16 passed。
- `test_live_pilot_cases.py`：5 passed。
- LIVE 定向合计：21 passed。
- LIVE 分支完整 `tests/scheme_a`：213 passed / 2 skipped（194 项合并后 main 基线 + 21 项 LIVE，另 2 skipped）。
- 真实模型调用：0；真实网络请求：0。
- `zero_network_evidence.json` 记录默认 `off`、进程内存在合成 key、transport open 调用 0、账本记录 0。

## 交付内容

| 文件 | 内容 |
| --- | --- |
| `cases/l0_cases.json` | 1 个独立 L0 接口校准案例及完整需求/数学规格 |
| `cases/l1_cases.json` | 5 个独立 L1 开发案例，覆盖原语组合、既有编辑、相对关系、多轮历史与不支持能力 |
| `live_pilot_plan.json` | L0/L1 预算、发送门禁、usage 账本字段与冻结状态 |
| `scoring.json` | 独立评分口径与分母规则 |
| `auth_request.md` | 提交主控批准的真实实验授权清单 |
| `freeze_manifest.json` | provider、模型、提示词、工具、代码版本的冻结方案与禁止项 |
| `zero_network_evidence.json` | 默认 off 下零真实网络请求的运行证据 |

对应实现与测试：

- `backend/app/scheme_a/live_provider.py`
- `backend/tests/scheme_a/test_live_pilot_gate.py`
- `backend/tests/scheme_a/test_live_pilot_cases.py`

## 真实发送前的 12 项门禁

1. 显式实验授权。
2. 固定 `run_id`。
3. 固定 provider 与模型 ID。
4. 固定代码版本。
5. 固定提示词 SHA-256。
6. 固定工具 schema SHA-256。
7. 案例在授权清单内。
8. 剩余请求额度大于 0。
9. 剩余输入 token 足以覆盖请求硬上界。
10. 剩余输出 token 足以覆盖最大输出预留。
11. 剩余费用足以覆盖最坏情况预留。
12. 剩余全局执行时间大于 0。

任一条件缺失，`LiveUsageLedger` 在凭据读取和 transport 构造之前拒绝请求。

## 预算

| 层级 | 案例 | 请求 | 输入 token | 输出 token | 费用 |
| --- | --- | --- | --- | --- | --- |
| L0 | L0-01 | 8 | 100,000 | 20,000 | 0.30 USD |
| L1 | L1-01～L1-05 | 40 | 500,000 | 80,000 | 1.00 USD |

以上均为准备方案，不是调用授权。L1 每案例最多 2 轮修复。

## Usage 与费用

请求开始即写入 append-only JSONL（含 `fsync`），记录 `request_id`、Agent 角色、案例、上下文、provider、模型、提示词/工具哈希、token、缓存 token、费用依据、实际或估算费用、耗时与终止状态。成功响应若缺失 usage、usage 非法或 total 不一致，账本立即停止，后续请求全部拒绝；缺失 usage 不记为 0。

## 评分

完整几何正确率、正式交付正确率、错误接受率、需求遗漏率、正确澄清率、正确拒绝率、正确终止率、首轮成功率、修复成功率，以及请求/token/费用/延迟分别统计。`L1-05` 属于预期澄清/拒绝案例，不进入正式交付率分母。模型自己声称的 `verified` 不作为实验真值，最终以独立数学规格和人工复核为准。

## 隔离边界

真实实验只能使用临时隔离项目和开发数据库；不得操作已有用户正式项目或生产数据库。真实模型授权不等于生产部署授权。用户数据、密钥、环境配置和设备全部隔离。

## 已知限制

- 全局执行时间门禁只阻止新请求，尚未实现已发送请求的硬中断/取消；本轮如实保留该限制。
- 模型正式 ID、提示词文本、工具 schema 哈希和价格口径尚未冻结，必须由主控在真实发送前逐项批准。
- 真实请求授权为 0，本轮没有执行任何 provider 调用。
- L2 正式泛化实验未实现。

## 运行离线验证

```powershell
$env:PYTHONPATH = "<repo>\backend"
python -m pytest tests/scheme_a/test_live_pilot_gate.py tests/scheme_a/test_live_pilot_cases.py -q
```

这些测试全部使用假 transport 与合成响应，不发出网络请求。
