# SCHEME-A / AGENT-RELIABILITY — L0-05 真实实验结果

## 0. 结论

- 唯一一次真实 L0-05 已执行并失败。`SCHEME-A-L0-20261204-05` 的 `run_id` 已消费，未进行第二次实验。
- 失败点不在几何构造。保留的 draft 中有一条正确的水平线：`(0,0) → (100,0)`，长度 100 mm，场景中仅 1 条几何。
- 失败点在候选交接之前：生成侧协议恢复消耗完 4 次 `repair_generation` 阶段额度；第 6 个生成请求在发送前被阶段门禁阻断。`verifier_requests=0`，因此没有独立验收、没有正式事务、没有回读。
- 由于没有形成 candidate handoff，`formal_submission=false`，`transaction` 与 `readback` 均不存在，顶层 `candidate=null`，`external_verified=null`。
- 按授权立即重新冻结：不重跑、不执行第六次实验、不进入 L1/L2、不合并 PR #32。

## 1. 固定身份

| 项 | 值 |
|---|---|
| run_id | `SCHEME-A-L0-20261204-05` |
| case_id | `L0-01` |
| case | 在空白草图中创建一条从原点 (0,0) 到 (100,0) 的水平直线，长度 100 mm；只创建这一条直线，不要添加其他对象。 |
| model | `deepseek-flash` |
| provider | DeepSeek official direct |
| thinking | `{"type":"disabled"}` |
| input price | `0.30 USD/Mtok` |
| output price | `1.20 USD/Mtok` |
| HEAD | `5b8a20a590ed1a72ed299bf7e601cb6e680279c3` |
| tree | `c665aedfa726b1a1fafc1c8f13116878da3226ad` |
| manifest SHA-256 | `910d77929ccb3b9cfd647a3193146df2d93f7a937db8affa6abf2a8bd43d751a` |
| code SHA-256 | `d62b259a4940b666863d50517193d3ba8862a03f7bf458d5cc3a691fb608fca0` |
| task contract SHA-256 | `bc6862714197d9e5f67bd157b05433e36d9b34adedca83c7c0f8626358d13d08` |

## 2. 真实执行序列

| 请求 | 阶段 | turn | 实际动作 | 结果 |
|---|---|---|---|---|
| 1 | `initial_generation` | 1 | 模型首次响应；构造调用未携带来源绑定任务契约 | A3 返回 `STRUCTURED_TASK_CONTRACT_REQUIRED`；`tool_attempts=0` |
| 2 | `repair_generation` | 2 | `execute_plan` 内层使用 provider 名 `construct__line` | 控制层接受，内层工具按 A3 暴露规则拒绝：`TOOL_NOT_EXPOSED` |
| 3 | `repair_generation` | 3 | `query_tools` | 观察成功；模型据此改用内部工具标识 |
| 4 | `repair_generation` | 4 | 改正为 `construct.line` 后再次 `execute_plan` | 成功创建 draft：`cand:a3:ce8024a24dd8`，revision 1，1 条 line |
| 5 | `repair_generation` | 5 | `query_scene` | 成功取得 `geometry_count=1`，绑定同一 `geometry_hash` |
| 6 | `repair_generation` | 6 | 下一次生成请求 | 发送前阻断：`shared_budget_stage:repair_generation`，`stage_remaining=0`，未发送 |

真实请求共 5 次，全部为 `agent_role=generator`，全部 `status=succeeded`；实际发送 5 次，阻断 1 次。第 6 次没有形成网络请求。

## 3. 保留的 draft 候选

| 字段 | 值 |
|---|---|
| candidate_id | `cand:a3:ce8024a24dd8` |
| candidate_revision | `1` |
| candidate_state | `draft` |
| geometry_count | `1` |
| geometry_hash | `ade6e59606a9f2d960753682a65f6f74a4ab069c6a9473412ab2940b14fdf9c0` |
| geometry | line `(0,0) → (100,0)`，长度 100 mm |
| committed | `false` |

实验结束后，使用独立评估器对**已保留的 draft 快照**做事后评估，结果不注入任一 Agent：

| 维度 | 结果 |
|---|---|
| `single_entity_geometry` | `verified` |
| `object_cardinality` | `verified` |
| `scene_overall` | `verified` |
| `submission` | `unverified` |
| `readback_consistency` | `unverified` |
| 总 `verified` | `false`（因为 submission 与 readback 未发生） |

这说明：真实模型在 draft 工作区中已经算出了正确的单条水平线，但没有完成从 draft 到 candidate handoff 的正式交接。

## 4. 失败归因

记录中的顶层结论为：

- `status=failed`
- `reason=dual-agent exception: shared_budget_stage:repair_generation`
- `failure_class=model_or_verification_failure`
- `error=null`
- `formal_submission=false`
- `external_verified=null`

运行层面的直接原因是：生成侧在协议恢复过程中连续使用 4 次 `repair_generation` 请求，第 5 次修复请求在发送前被阶段额度阻断。`repair_generation` 池为 4，已用 4，剩余 0。由于 `verifier_requests=0`，失败并非独立验收或几何测量触发，也没有可信候选错误触发 D 类重绘。

记账字段存在需要单独注明的语义差异：

- `global_usage.repairs=0`，但 `repair_generation_requests=4`。前者统计的是已形成的几何修复循环，后者统计的是修复阶段请求槽；本轮没有 verifier，因此没有形成一次完整的 D 类修复循环。
- 顶层 `verifier_requests=null`，`global_usage.verifier_requests=0`。本报告采用 0。
- 顶层 `error=null`，终止原因只在 `reason` 字符串与最后的 `send_blocked` 事件中。

这些差异按原样保留，不在实验后修改记录或测试。

## 5. 预算与费用

| 项 | 限额 | 实际 |
|---|---:|---:|
| 全局请求 | 20 | 5 |
| initial_generation | 8 | 1 |
| initial_verification | 8 | 0 |
| repair_generation | 4 | 4 |
| repair_verification | 4 | 0 |
| input tokens | 300,000 | 47,371 |
| output tokens | 40,000 | 525 |
| total tokens | 340,000 | 47,896 |
| 单请求最大输出 | 2,000 | 188（实际最大） |
| 费用 | 0.30 USD | 0.0148413 USD |
| 保守预留费用 | — | 0.0999531 USD |
| 最大保守费用 | — | 0.138 USD |
| 墙钟 | 300 s | 4.016 s |
| 自动重试 | 0 | 0 |
| 阶段转移 | — | `[]` |

实际请求明细：

| # | request_id | 阶段 | prompt | completion | cost USD |
|---|---|---|---:|---:|---:|
| 1 | `live-68a02c1639434e52aba6e2781c26c8d8` | initial_generation | 6,653 | 103 | 0.0021195 |
| 2 | `live-312dd65015284e2f8baa9ea5705e798f` | repair_generation | 6,809 | 188 | 0.0022683 |
| 3 | `live-cc7320d8900e424e9cb0ddcd0e249d50` | repair_generation | 7,286 | 24 | 0.0022146 |
| 4 | `live-98e98a7a527645899ee94b5d5631b82c` | repair_generation | 12,728 | 186 | 0.0040416 |
| 5 | `live-dc7b536b6b184fbf8ded6637f2a3cc04` | repair_generation | 13,895 | 24 | 0.0041973 |

历史累计（含本次真实 5 次）：

| 项 | 累计 |
|---|---:|
| 请求 | 34 |
| tokens | 261,323 |
| 确认费用 | 0.0840516 USD |
| 未知风险 | 0.0144711 USD |

本次 `usage_unknown_requests=0`，未新增未知风险。

## 6. 发送前门禁与离线彩排

以下结果均已在真实发送前完成，且未因真实失败而放宽：

- 九项发送前验证全部 PASS。
- `tests/scheme_a` 全量：310 passed, 2 skipped。
- 九项冻结失败对照：9 failed，`exact_match=true`。
- 正式入口离线彩排：`status=committed`，9 次请求，`formal_submission=true`，`external_verified=true`，`failure_class=none`。
- 离线彩排实际 49,060 输入 + 9,460 输出 = 58,520 tokens，0.02607 USD。
- 旧 HEAD 的远端 CI：run `47265971288`（#170），9/9 success。

离线彩排通过不能替代真实结果；本轮真实结果是失败。新增的 live 证据尚未被旧 CI 覆盖，需在提交后取得新的远端 CI。

## 7. 证据与完整性

| 文件 | 字节 | SHA-256 |
|---|---:|---|
| `l0_05_live_record.json` | 53,758 | `9c1dee9e56452d20bb6fb6552d1db27dd68af0df7fd807bb9fadc5dcb4a0d8dd` |
| `l0_05_live_preflight.json` | 3,316 | `e12f917bdccf863b76dc6bce2c1e16d910de54b3c14298358b3f8d1569828069` |
| `l0_05_live_workspace/live-trace.jsonl`（事件 1–54） | — | `76b1c0e11a70994a6c4d45b307fa475ea38802dfcb5b65cafbeec42928beec7e` |
| `l0_05_live_workspace/live-trace.jsonl`（完整 55 事件） | 51,325 | `605b77a5d1743ee1ba38ab66a5e91d5d29a20e15d8cc6b7c1942319fe413177a` |
| `l0_05_live_workspace/live-ledger.jsonl` | 18,386 | `90b81d7433c6384426e183ebf277c6ba955414cab4f2ca155642094981237a8f` |
| `l0_05_live_workspace/projects.json` | 962 | `66fdc6befb9bfb071654285aea136cda5adefb45a866d65dc5d25735b6eaa7f5` |
| `l0_05_draft_external_evaluation.json` | 2,599 | `f559b3efd764efc6fc87a07c22930f06362d327eaa37310d083caa6a17ab7b17` |
| `authorization_manifest_05.json` | 34,269 | `910d77929ccb3b9cfd647a3193146df2d93f7a937db8affa6abf2a8bd43d751a` |

`live-trace.jsonl` 在记录生成时覆盖前 54 个事件，摘要为 `76b1...`；随后运行器追加了第 55 个 `run_finished` 事件，因此完整文件摘要为 `605b...`。两者对应的是同一运行，前者是记录内嵌摘要，后者是最终落盘文件摘要。

## 8. 冻结状态

- `run_id_consumed=true`
- `second_run_performed=false`
- `send_switch_after=off`
- `model_state=MODEL_REFROZEN`
- `deploy=NO_GO`
- PR #32 保持 Draft，未合并
- 未进入 L1/L2
- 未扩展 CAD 内核、RAG、模型训练、OCP、SQLite 或设备执行
- 不执行第六次实验

## 9. 本轮交付判断

本轮 L0-05 的结论是：**真实入口可发送、门禁可阻断、draft 几何正确，但候选交接未完成，实验失败。**

失败暴露的是生成侧协议恢复与修复阶段预算的匹配问题，不是几何算法错误，也不是独立验收放水。按授权，本轮只记录和冻结，不在实验后修改生产代码再重跑，不以离线彩排或事后评估替代真实提交与回读。

后续若要继续，需要新的、明确范围的授权与新的 run_id；不得复用本次已消费身份，也不得把本报告解释为 PASS。
