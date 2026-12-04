# L0-03 真实实验归档

## 1. 归档结论

| 项目 | 事实 |
|---|---|
| run_id | `SCHEME-A-L0-20261203-03` |
| 归档状态 | `EXECUTED_AND_SUPERSEDED` |
| 是否真实发送 | 是，`network_used=true` |
| `run_id` 是否消费 | 是，`run_id_consumed=true` |
| 真实请求数 | 12 |
| 成功响应 / 失败响应 | 12 / 0 |
| 发送拦截 / 发送异常 | 0 / 0 |
| 最终状态 | `budget_exhausted` |
| 失败类别 | `request_budget_exhausted` |
| 正式事务提交 | 否，`formal_submission=false` |
| 事务 / 回读 | `{}` / `null` |
| 模型状态 | `MODEL_REFROZEN` |
| 部署状态 | `NO_GO` |
| 第二次真实运行 | 未执行 |

本 run 的授权已经消费，不得用于新代码、新 manifest 或新实验。旧代码指纹 `fab5a480f12c07f036794bbf1fb74839b83df68fcdddf51e25968c1c583fcc10` 对应的发送授权随本归档一并失效。

## 2. 固定输入与代码身份

| 项目 | 值 |
|---|---|
| 案例 | `L0-01` |
| 案例文本 SHA-256 | `222a7f5d125294c5a1bcbf53b41169d954e80a85f32584c31d93c463deb43a11` |
| 代码版本 | `code-sha256:fab5a480f12c07f036794bbf1fb74839b83df68fcdddf51e25968c1c583fcc10` |
| Manifest SHA-256 | `525f42e0334adcf61c258f687487d5ac5fcfdce837abe30289eb0a603f2658ff` |
| 生成端提示词 SHA-256 | `0394dc8e611f91b35336b7de189f15903839cc07ff0f8577022ab0559915fc2c` |
| 验收端提示词 SHA-256 | `7001e43102ea6c45776fdc36c6e9cb0f9fee86f57ddf5bf0d719db0366a475bb` |
| 生成端工具 SHA-256 | `efe58c747e5c516710bbfc5500555f50abd6d80fdc3541f9b105e6455b4cd0e4` |
| 验收端工具 SHA-256 | `3e789d8e835d3790e4aa0c1516cfc998243b6075fc4175e908f18e3fae854931` |
| 生成端工具数 / 验收端工具数 | 45 / 7 |
| 消息构造器 | `scheme-a-live-message-builder.v1` |
| Provider / 模型 | `deepseek` / `deepseek-flash` |
| Thinking | `disabled` |
| 模式 | `LIVE_PILOT / 真实官方直连` |

真实运行目录：`l0_03_live_workspace/`。

证据文件：

| 文件 | 大小 | SHA-256 |
|---|---:|---|
| `l0_03_live_record.json` | 254,407 bytes | `20aee166c4fe3651e60c5f9f6d4a57911f040e6cafed94b34046e1bcbde17534` |
| `l0_03_live_workspace/live-trace.jsonl` | 192,759 bytes / 139 events | `2aa81f72fd2e97f056e9060325a9a5c512dc709b96833e7ad324923010b57a1c` |
| `l0_03_live_preflight.json` | 3,157 bytes | `6f518e033db68a42e6e12a4927768df892132f773a179cff5cd27b0fdd6de2b6` |

## 3. 真实请求账本

预算上限：12 请求 / 200,000 输入 tokens / 24,000 输出 tokens / 224,000 合计 tokens / 单次输出 2,000 tokens / 0.30 USD / 300 秒 / 最多 2 轮修复 / 自动重试 0 / 实验次数 1。

| # | 角色 | 轮次 | 状态 | 输入 | 输出 | 合计 | 费用 USD | finish_reason |
|---:|---|---:|---|---:|---:|---:|---:|---|
| 1 | generator | 1 | succeeded | 6,250 | 112 | 6,362 | 0.0020094 | tool_calls |
| 2 | generator | 2 | succeeded | 6,411 | 24 | 6,435 | 0.0019521 | tool_calls |
| 3 | generator | 3 | succeeded | 8,119 | 309 | 8,428 | 0.0028065 | tool_calls |
| 4 | generator | 4 | succeeded | 8,661 | 81 | 8,742 | 0.0026955 | tool_calls |
| 5 | generator | 5 | succeeded | 8,792 | 210 | 9,002 | 0.0028896 | tool_calls |
| 6 | generator | 6 | succeeded | 12,466 | 102 | 12,568 | 0.0038622 | tool_calls |
| 7 | verifier | 1 | succeeded | 2,470 | 137 | 2,607 | 0.0009054 | tool_calls |
| 8 | verifier | 2 | succeeded | 4,200 | 682 | 4,882 | 0.0020784 | tool_calls |
| 9 | verifier | 3 | succeeded | 5,333 | 620 | 5,953 | 0.0023439 | tool_calls |
| 10 | generator | 7 | succeeded | 7,278 | 36 | 7,314 | 0.0022266 | tool_calls |
| 11 | generator | 8 | succeeded | 8,608 | 117 | 8,725 | 0.0027228 | tool_calls |
| 12 | generator | 9 | succeeded | 8,774 | 63 | 8,837 | 0.0027078 | tool_calls |
| **合计** | | | **12/12** | **87,362** | **2,493** | **89,855** | **0.0292002** | |

费用口径：实际 prompt/completion tokens 乘以冻结官方价格，不是发票。保守预留成本合计 `0.1865544 USD`，保守上界 `0.0888 USD`，均未超过 `0.30 USD` 硬上限。

## 4. 每轮模型动作

以下动作来自 `live-trace.jsonl` 的 `control_attempt` 与 `tool_attempt` 事件，按 trace 顺序记录。

| 阶段 | 轮次 | 模型动作 |
|---|---:|---|
| generator | 1 | `construct.line`，起点 `(0,0)`、终点 `(100,0)`、label `horizontal_line_100mm` |
| generator | 2 | `agent.query_scene`；`scene.get` |
| generator | 3 | `measure.endpoints` ×4（起点/终点 x/y）；`measure.length` |
| generator | 4 | `measure.endpoints`（起点 x） |
| generator | 5 | `agent.execute_plan`；再次执行 5 个只读测量 |
| generator | 6 | `agent.output_candidate` |
| verifier | 1 | `agent.query`，共 5 个查询（场景、对象、工具、历史、diff） |
| verifier | 2 | `agent.acceptance_plan`，6 条全别名 obligation |
| verifier | 3 | `agent.acceptance_plan`，再次提交 4 条别名 obligation |
| generator | 7 | `agent.query_scene` |
| generator | 8 | `construct.line`，再次构造同一条线 |
| generator | 9 | `agent.query_tools`，随后共享请求预算耗尽 |

### 4.1 交接后的草稿变更

generator 第 8 轮在 `agent.output_candidate` 之后再次执行 `construct.line`。该调用成功，`scene_version` 从 `cand:a3:0bfa04c00a45` 变为 `cand:a3:0da65108e631`，`candidate_revision` 仍为 1，`geometry_hash` 仍为 `ade6e59606a9f2d960753682a65f6f74a4ab069c6a9473412ab2940b14fdf9c0`。

该轮没有重新执行 `agent.output_candidate`，因此候选记录仍指向旧 `scene_version`。本次没有正式事务提交，也没有回读，未产生外部提交；但这是生成端在交接后仍可变更草稿的完整性风险，作为残余问题记录，不在本轮验收协议修复范围内擅自修改生成器。

## 5. 候选与独立数学评价

| 项目 | 值 |
|---|---|
| candidate_id | `cand:a3:0bfa04c00a45` |
| candidate_revision | 1 |
| geometry_hash | `ade6e59606a9f2d960753682a65f6f74a4ab069c6a9473412ab2940b14fdf9c0` |
| 对象数 | 1 |
| 对象类型 | `line` |
| 起点 | `(0, 0)` |
| 终点 | `(100, 0)` |
| 长度 | 100 mm |
| 候选状态 | `draft` |

外部独立数学评价基于草稿候选 artifact，不注入任一 Agent：

| 检查项 | 结果 | 实际值 | 期望值 |
|---|---|---:|---:|
| start_x | verified | 0.0 | 0.0 |
| start_y | verified | 0.0 | 0.0 |
| end_x | verified | 100.0 | 100.0 |
| end_y | verified | 0.0 | 0.0 |
| horizontal | verified | 0.0 | 0.0 |
| length | verified | 100.0 | 100.0 |
| object_count | verified | 1 | 1 |
| object_type | verified | `line` | `line` |

8/8 检查为 `verified`，`verified=true`。这只能说明草稿几何本身正确，不能替代验收协议；本次 `full_task_verified=false`，因为验收未完成、事务未提交。

## 6. 验收失败的具体原因

验收端只有 3 次请求，没有执行任何 `measure`、`coverage_review` 或 `finish`。

第一次 `agent.acceptance_plan` 提交 6 条 obligation，property 分别为：

- `line_start_x`
- `line_start_y`
- `line_end_x`
- `line_end_y`
- `line_length`
- `object_count`

第二次 `agent.acceptance_plan` 提交 4 条 obligation，property 分别为：

- `endpoints.x`
- `endpoints.y`
- `length`
- `object_count`

以上名称都不是运行时规范 property。旧代码把第一次提交直接当作最终计划，第二次提交触发：

```text
acceptance plan was submitted more than once
```

验收结果 `status=failed`，`measurements_executed=0`，`queries_executed=5`。

根因是两处契约缺口叠加：

1. 模型可见的验收提示词与 `agent.acceptance_plan` 的 `property` schema 没有列出规范 property 名称，模型只能猜自然别名。
2. 零个可验证义务的空计划被当作最终计划接受，模型没有在测量前纠正的机会；第二次提交又被硬判为协议重复。

生成端随后进入修复阶段，只剩 3 次共享请求，最终在 12 次上限处预算耗尽。失败不是 DeepSeek API 额度不足：12 次请求全部成功响应，失败响应 0，发送拦截 0，发送异常 0。

## 7. 费用与冻结

### 7.1 本 run

| 项目 | 值 |
|---|---:|
| 真实发送 | 12 |
| 输入 tokens | 87,362 |
| 输出 tokens | 2,493 |
| 合计 tokens | 89,855 |
| 确认费用 | 0.0292002 USD |
| `confirmed_token_usage` | 89,855 |
| 保守预留成本 | 0.1865544 USD |
| 保守上界 | 0.0888 USD |
| 耗时 | 14.820076942443848 秒 |

### 7.2 历史累计

| 项目 | 值 |
|---|---:|
| 历史真实发送（01、02） | 5 |
| 历史 tokens | 26,851 |
| 历史确认费用 | 0.008571 USD |
| 历史风险敞口 | 0.0144711 USD |
| 历史已知费用加风险 | 0.0230421 USD |
| 累计真实发送（含 03） | 17 |
| 累计确认费用（含 03） | 0.0377712 USD |

历史风险敞口 `0.0144711 USD` 仍保留，未冲销；历史费用未清零。

### 7.3 运行后状态

```json
{
  "send_switch_after": "off",
  "run_id_consumed": true,
  "second_run_performed": false,
  "model_state": "MODEL_REFROZEN",
  "deploy": "NO_GO"
}
```

## 8. 复用禁令

- 不得复用 `SCHEME-A-L0-20261203-03` 的 `run_id`。
- 不得复用旧代码指纹 `fab5a480...` 对应的发送授权。
- 不得把本 run 的 12 次请求计入新 run 的预算或额度。
- 不得把本 run 的验收失败重写成“第三次真实实验未执行”。
- 本归档只记录既成事实，不产生新的发送授权。

## 9. 关联证据

- 完整记录：`l0_03_live_record.json`
- 事件 trace：`l0_03_live_workspace/live-trace.jsonl`
- 真实 preflight：`l0_03_live_preflight.json`
- 标准输出：`l0_03_live_stdout.log`
- 标准错误：`l0_03_live_stderr.log`（空）
