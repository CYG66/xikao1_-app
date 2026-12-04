# R02-01 已确认动作协议缺口分析

## 1. 结论

第二次 L0（`SCHEME-A-L0-20261203-02`）的失败不是模型身份、HTTP、usage 或消息协议问题，而是 **A3 内部终止动作与 provider 原生 Function Calling 目录不一致**：

- 第 3 轮原生调用名为 `output_candidate`；
- provider 目录只暴露 A2 CAD registry 的 37 个工具；
- `parse_structured_output()` 最终执行 `tool_id not in allowed_tools`，因此返回 `tool_not_allowlisted:output_candidate`；
- A3 的 `_ALLOWED_ACTIONS` 允许 `output_candidate`，但 `LiveModelAdapter` 没有把 `agent.*` 控制能力注册为 provider function。

三个真实请求均为 HTTP 200、`deepseek-flash`、可信 usage；前两轮返回 `VALID_RESPONSE` 且为原生 `tool_calls`。第 3 轮 usage 也完整，因此不是 R01 已修复的 `response_model_mismatch` 回归。

## 2. 真实证据

| 项 | 值 |
|---|---|
| run_id | `SCHEME-A-L0-20261203-02` |
| 真实发送 | 3 |
| 第 1 轮 request | `live-2c7660d8a5784d53a19e470696974c54`，5,164 / 107 / 5,271，0.0016776 USD |
| 第 2 轮 request | `live-744bad4447a34244ac49acb7f82b3632`，6,136 / 306 / 6,442，0.0022080 USD |
| 第 3 轮 request | `live-5a3557dc26b64ceeb883ecbc1c33f468`，9,814 / 51 / 9,865，0.0030054 USD |
| 第 3 轮分类 | `OUTPUT_REJECTED` |
| 第 3 轮拒绝码 | `tool_not_allowlisted:output_candidate` |
| 第 3 轮 response body SHA-256 | `f2c7143516f5a09b36c466f58c26d3d26d816b5f8e306e246ff653c2e5c37cb4` |
| 失败记录 | `failure_class=model_or_verification_failure`；`reason=dual-agent exception: tool_not_allowlisted:output_candidate` |
| 候选 / 事务 / 回读 | 均无；`variants=[]`，`transaction={}`，`readback=null` |

## 3. 为什么不能只加 `output_candidate` 例外

单点例外会留下四类未定义行为：

1. A4 的 `finish`、`acceptance_plan`、`coverage_review` 等内部动作同样没有原生表达路径；
2. 角色边界不明确：如果直接把控制动作塞进 CAD registry，控制工具可能继承 `transaction.*` 写权限；
3. 参数没有严格 schema，模型可用任意字段覆盖 canonical action；
4. 未知工具与合法控制动作的 allowlist 边界会变得依赖名称猜测。

因此 R02 采用 **两个权限层 + 统一命名空间**：

- CAD 层：保留 A2 registry 原有 `construct.*`、`edit.*`、`measure.*`、`scene.*` 等原生函数；
- 控制层：新增 `agent.*` 内部 id，provider 名统一为 `agent__*`，只表达阶段请求、查询、计划、覆盖复核、澄清和失败；
- 控制层不进入 `transaction.*`，不直接调用 registry 写操作；
- 未知工具仍被严格 allowlist 拒绝；裸 `output_candidate` 不是注册函数，仍被拒绝。

## 4. 角色化动作全集

- 生成端 8 个：`query_scene`、`query_tools`、`execute_plan`、`output_candidate`、`regenerate_candidate`、`clarify`、`unsupported`、`failure`。
- 验收端 7 个：`query`、`acceptance_plan`、`measure`、`coverage_review`、`finish`、`clarify`、`failure`。
- 生成端原有 `tool_calls` 仍作为 CAD 原生调用批次的内部伪动作，不新增 `agent.tool_calls`；已有 CAD 工具可以完整表达的动作继续复用 CAD 层。
- 验收端 `agent.measure` 是对既有只读测量批次的控制包装；原生 `measure.*` / `scene.get` 仍可直接调用。

## 5. 门禁保持

`agent.output_candidate` 只设置终止请求，A3 仍调用 `_assess_completion()`，检查：

- 是否真实执行所需操作；
- 是否具有可信候选；
- 是否存在未解决失败；
- 是否符合工作区状态；
- 是否需要澄清；
- 是否具有完整候选身份。

`agent.finish` 只设置验收终止请求，A4 仍走 `AcceptancePlanner`、`AcceptanceVerifier`、`EvidenceLedger`、`TrustedAcceptanceRegistry` 与 A5 事务门禁；模型不能签发证据或提交正式版本。验收端仍禁止任何变更类 CAD 工具。

## 6. R02 验证结论

- 原生控制工具 `agent__output_candidate`、`agent__clarify`、`agent__acceptance_plan`、`agent__measure`、`agent__coverage_review`、`agent__finish` 均已在离线严格协议中实际经过；
- 未创建几何、存在失败操作、混合批次、未知工具、裸控制名、角色越权均被拒绝；
- 多轮 provider `tool_call_id` 全部配对；
- 生成候选后验收异常时未提交；
- 真实模型发送 0 次。
