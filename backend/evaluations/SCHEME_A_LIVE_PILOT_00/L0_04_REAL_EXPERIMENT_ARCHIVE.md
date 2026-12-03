# L0-04 真实实验归档

## 1. 结论

`SCHEME-A-L0-20261203-04` 已真实发送并消费 `run_id`，不是合成彩排。运行结果：

- `status=budget_exhausted`
- `failure_class=request_budget_exhausted`
- `reason=shared generator capacity exhausted at the exact boundary: max_model_requests`
- `formal_submission=false`
- `transaction={}`
- `readback=null`
- `network_used=true`
- `run_id_consumed=true`
- 模型已重新冻结，发送开关已关闭，`deploy=NO_GO`

本次没有发生正式事务提交，也没有回读。验收协议在计划提交阶段连续两次返回安全诊断 `SOURCE_SPAN_MISMATCH`，未进入测量、覆盖复核或 `finish`。12 次共享请求在验收端第 3 轮后耗尽。生成端交接的候选包含 3 条完全重合的正确直线，违反“只创建这一条直线”的基数要求，因此即使几何尺寸正确，也不能视为满足用户意图。

## 2. 固定身份与前置

| 项目 | 值 |
|---|---|
| run_id | `SCHEME-A-L0-20261203-04` |
| 案例 | `L0-01` |
| 模型 | `deepseek-flash` |
| 路由 | DeepSeek 官方直连，thinking disabled |
| 代码 SHA | `b8b2c08f01b570e11a7969501dec6fbefca3e950f15beadc4a0186eb5aeb307f` |
| Git 提交 | `49eb00c995064e9f260be2980498a1c7f371f09f` |
| 运行前 manifest SHA | `80e52f551a48524f5c169aade11ffddf66a74814bf51f94891c20cc29b93a86f` |
| case text SHA | `222a7f5d125294c5a1bcbf53b41169d954e80a85f32584c31d93c463deb43a11` |
| 生成端提示词 SHA | `0394dc8e611f91b35336b7de189f15903839cc07ff0f8577022ab0559915fc2c` |
| 验收端提示词 SHA | `60a28caa7f1b8f0033095b2c0b99e25ded6aef154fba8432dbd7483f444f1eed` |
| 生成端工具 SHA | `efe58c747e5c516710bbfc5500555f50abd6d80fdc3541f9b105e6455b4cd0e4` |
| 验收端工具 SHA | `ef70d73ba7e060003629dbee94bccd276596caf640eacff4cdec4b707416dbd9` |
| 消息构造器 | `scheme-a-live-message-builder.v1` |
| 运行前 workspace | `workspace_pristine=true`，`credential_present=true` |
| 价格复核 | 2026-12-03 官方页：输入 0.30 USD/MTok，输出 1.20 USD/MTok |

远端基线为 `342810af7e2f113a4ac0f5ea02dba7edf4e0d775`；补丁提交为 `49eb00c995064e9f260be2980498a1c7f371f09f` 和 `b85e624089a4f469c8c9c01b5e120d0dc51879d0`，普通推送至 `scheme-a/live-pilot-00-send-gate`，未强制推送、未合并 PR #32。远端 CI run `47140314011` 对 `b85e624` 为 `Success`，9 个 job 全部结束。

## 3. 真实请求账本

12 次请求全部成功响应，失败响应 0，发送拦截 0，发送异常 0；生成端 9 次，验收端 3 次。

| 角色 | 轮次 | request_id | 输入 tokens | 输出 tokens | 合计 tokens | 费用 USD | 状态 |
|---|---:|---|---:|---:|---:|---:|---|
| generator | 1 | live-ff4a2f312bd14d0381a55980759bd396 | 6250 | 101 | 6351 | 0.0019962 | succeeded |
| generator | 2 | live-32c3b56f031f4ae4a18ee515244fa570 | 6400 | 24 | 6424 | 0.0019488 | succeeded |
| generator | 3 | live-41bc4e23a0c0475eba20a73f2d299411 | 8086 | 94 | 8180 | 0.0025386 | succeeded |
| generator | 4 | live-3f7d7ed7c1a441dda0ef5f5ff8c4a664 | 8229 | 44 | 8273 | 0.0025215 | succeeded |
| generator | 5 | live-2a2f34e00f4f49a6a18112aee8b1d5c1 | 8594 | 113 | 8707 | 0.0027138 | succeeded |
| generator | 6 | live-e9103668464c422899a9c0ec7293998a | 9670 | 57 | 9727 | 0.0029694 | succeeded |
| generator | 7 | live-7ca2c3c1290141c38198a448f5a5a04a | 9915 | 168 | 10083 | 0.0031761 | succeeded |
| generator | 8 | live-a313bedc4cc24f53a09a63f09b7235b3 | 10224 | 143 | 10367 | 0.0032388 | succeeded |
| generator | 9 | live-1ca701569f054eb7b98488cbfe9611af | 12506 | 109 | 12615 | 0.0038826 | succeeded |
| verifier | 1 | live-c5432fd134df4fa58825e2260c453a5f | 2735 | 191 | 2926 | 0.0010497 | succeeded |
| verifier | 2 | live-2d9ccbda7d9943fa9dfb6c724aa3e757 | 5194 | 764 | 5958 | 0.0024750 | succeeded |
| verifier | 3 | live-951545b212714e5f9cb165951f1b788b | 6226 | 884 | 7110 | 0.0029286 | succeeded |

汇总：

- 输入 94,029 tokens
- 输出 2,692 tokens
- 合计 96,721 tokens
- 实际费用估算 `0.0314391 USD`
- 耗时 `14.3895194530487` 秒
- 预算上限：12 请求、200,000 输入、24,000 输出、224,000 合计、0.30 USD、300 秒、最多 2 轮修复、自动重试 0

费用与 token 均未超过授权上限；失败原因是请求次数在精确边界耗尽，而不是 token 或费用超限。

## 4. 生成端动作与候选

生成端 9 轮，工具调用 10 次，候选操作 3 次。关键动作：

1. 第 1 轮直接执行 `construct.line`，创建 `(0,0)→(100,0)`。
2. 第 3 轮再次执行 `construct.line`，创建同一条直线。
3. 第 5 轮通过 `agent.execute_plan` 再次执行 `construct.line`，创建第三条同一条直线。
4. 第 8 轮执行 `measure.length` 与 `measure.endpoints`，测得长度 100、起点 y=0、终点 x=100，但只测了 `obj_line_3`。
5. 第 9 轮执行 `agent.output_candidate`，理由写“已创建唯一一条直线”，随后由服务端候选注册表签发 `trusted_candidate_handoff`。

候选事实：

- `candidate_id=cand:a3:a000fe023941`
- `candidate_revision=3`
- `geometry_hash=13179d3449025a106f9ae0003ffd92d8fb7ac0c26b85be135d0ced475e2158f3`
- `geometry_count=3`
- 三个几何均为 `line`，起点 `(0,0)`、终点 `(100,0)`，两两完全重合
- 三个逻辑对象 `obj_line_1`、`obj_line_2`、`obj_line_3` 的 label 均为 `horizontal_line_100mm`

交接后的候选没有被删除或回滚，生成端也没有在 `output_candidate` 后再次修改草稿。L0-03 的“交接后继续变更草稿 `scene_version`”风险在本次未复现，但本次出现了新的完整性风险：模型在场景已有重复对象时仍声称“唯一”，候选注册表按现有协议签发了 rev 3。

## 5. 验收端计划协议链

验收端只有 3 轮，没有执行任何 `measure`、`coverage_review` 或 `finish`；`measurements_executed=0`，`queries_executed=7`，`plan_status=none`，`plan_revision=0`，`plan_locked=false`。

### 5.1 第 1 轮：查询

`agent.query` 执行 7 个查询：scene、parent、tools、diff，以及 `obj_line_1`、`obj_line_2`、`obj_line_3` 三个对象查询。模型已经看到场景有 3 个对象，但后续计划仍以 3 个对象作为长度/端点义务的目标。

### 5.2 第 2 轮：第一次计划

提交 7 条义务，全部使用规范 property 名：`geometry_count`、`length_mm`、`start_x_mm`、`start_y_mm`、`end_x_mm`、`end_y_mm`、`angle_deg`。这说明 19 个规范 property 的单一权威定义已经在真实模型输出中生效，L0-03 的别名问题没有复现。

但所有义务的 `text_span` 都是 `[0,40]`。按字符切片，`[0,40]` 得到的是请求前缀“在空白草图中创建一条从原点 (0,0) 到 (100,0) 的水平直线，长度 1”，不等于任何一条 `source_text`。系统返回：

`SOURCE_SPAN_MISMATCH: obligation R_count_one source_text does not match its text_span`

计划被拒绝，旧计划不存在，模型获得安全诊断并继续。

### 5.3 第 3 轮：第二次计划

模型重新提交 7 条义务，property 仍全部规范，但 `text_span` 仍是猜测值：

| requirement | property | 提交 span | 实际切片 | 结果 |
|---|---|---|---|---|
| R_count_one | geometry_count | [51,69] | 越界（文本长度 64） | mismatch |
| R_length_100 | length_mm | [40,50] | `00 mm；只创建这` | mismatch |
| R_start_origin_x | start_x_mm | [16,26] | `,0) 到 (100` | mismatch |
| R_start_origin_y | start_y_mm | [16,26] | `,0) 到 (100` | mismatch |
| R_end_x | end_x_mm | [27,36] | `0) 的水平直线，` | mismatch |
| R_end_y | end_y_mm | [27,36] | `0) 的水平直线，` | mismatch |
| R_horizontal | angle_deg | [37,41] | `度 10` | mismatch |

正确字符偏移应为：`从原点 (0,0) 到 (100,0) 的水平直线` = `[10,35]`；`长度 100 mm` = `[36,45]`；`只创建这一条直线，不要添加其他对象` = `[46,63]`；`水平直线` = `[31,35]`。模型两次都没有使用正确偏移。

系统返回：

`SOURCE_SPAN_MISMATCH: obligation R_length_100 source_text does not match its text_span`

该轮响应后，共享请求计数达到 12，运行在验收端第 3 轮后以 `budget_exhausted` 结束。没有第三次计划提交。

### 5.4 协议收口实际表现

- pending 计划没有进入测量：两次计划均被拒绝，`plan_status=none`、`measurements_executed=0`、`plan_locked=false`。
- 普通计划参数错误返回了安全诊断，没有终止运行，模型获得了重提机会。
- 规范 property 的单一权威定义生效，提示词、schema 和验收实现没有出现别名漂移。
- 因为没有 accepted plan，`full_task_verified=false`，事务和回读都没有发生。
- 失败发生在计划来源定位，不是权限、发送门禁或真正越权；发送门禁没有异常。

## 6. 失败根因

### 6.1 生成端重复构造未清理

模型在第 1、3、5 轮各执行一次 `construct.line`，每次都向同一场景追加一条完全重合的直线。第 8 轮的测量只针对 `obj_line_3`，没有检查 `geometry_count`，也没有删除 `obj_line_1`、`obj_line_2`。第 9 轮 `output_candidate` 的理由与场景事实不一致，但服务端候选注册表仍签发了 rev 3。

这直接违反用户请求中的“只创建这一条直线，不要添加其他对象”。即使每条直线的端点、长度、方向都正确，候选整体仍然错误。

### 6.2 验收端字符偏移不可靠

`source_text` 是模型可以准确复述的文本，但 `text_span` 要求模型自己数中文字符。两次提交的 7 个 span 全部错误，且第二次是“重新猜测”，不是从诊断中恢复。当前诊断只返回第一个 mismatch，模型没有获得每个义务的正确偏移或可复制的修复提示，导致第二次仍然全错。

这不是规范 property 的问题，也不是 pending 计划被错误接受的问题；它暴露的是计划来源定位契约对模型不友好：要求模型提供精确字符偏移，却没有服务端派生或逐项纠错机制。

### 6.3 共享预算在错误路径上被生成端占满

生成端再次使用 9 次请求，验收端只剩 3 次。验收端第 1 轮查询、第 2 轮首次计划、第 3 轮第二次计划，刚好用尽 12 次。即使协议允许重提，预算也没有留下第三次纠正或测量空间。

## 7. 独立数学评价

运行入口自带的 `_external_verdict` 在候选不是单几何时返回 `not_evaluable`，因为其单对象守卫把 `line = geometries[0] if len(geometries)==1 else {}`，随后浮点转换失败。这个 `not_evaluable` 不代表几何正确，也不代表几何错误；它只是评价器对多对象候选的保守缺口。

独立补充评价（不调用模型、不修改生产代码）结果：

| 检查 | 结果 |
|---|---|
| 每条直线起点 `(0,0)` | 3/3 通过 |
| 每条直线终点 `(100,0)` | 3/3 通过 |
| 每条直线水平 | 3/3 通过 |
| 每条直线长度 100 mm | 3/3 通过 |
| 每条直线类型 `line` | 3/3 通过 |
| 场景对象数 = 1 | 失败，实际 3 |
| 草稿整体符合用户意图 | 失败 |

结论：草稿的**单条直线几何**正确，但**基数语义**错误；三条完全重合的直线不构成“唯一一条直线”。因此不能把本次候选评价为正确交付。

## 8. 费用与累计账本

本次：

- 请求 12
- 输入 94,029 tokens
- 输出 2,692 tokens
- 合计 96,721 tokens
- 确认费用 `0.0314391 USD`
- 保守预留成本 `0.1865544 USD`（按 12 次请求的输入上界与 2,000 输出上限）
- 保守上界 `0.0888 USD`（200,000 输入 + 24,000 输出）
- 实际费用与保守上界均低于 0.30 USD 硬上限

累计（01、02、03、04）：

- 真实发送 29 次
- 确认 token 213,427
- 确认费用 `0.0692103 USD`
- 保留风险敞口 `0.0144711 USD`（01 的未知用量风险，未冲销）
- 已知费用加风险 `0.0836814 USD`

历史费用没有清零。

## 9. 冻结、证据与残余风险

已重新冻结：

- `send_enabled=false`
- `real_send_authorized=false`
- `authorization.L0=CONSUMED`
- `experiment_runs_consumed=1`
- `refrozen.model_state=MODEL_REFROZEN`
- `refrozen.second_run_performed=false`
- `deploy=NO_GO`

证据文件（相对本目录）：

- `l0_04_live_record.json`：222,356 bytes，SHA-256 `de1a5be4c5a41aa6e613398178be10900eaf8ff5ab539862de63315f2e6f851d`
- `l0_04_live_workspace/live-trace.jsonl`：152,434 bytes，SHA-256 `ff58380ee0b18dc16a8889d00ed11a693d84c3329b68bb3aaa25e0451a2abcba`
- `l0_04_live_workspace/live-ledger.jsonl`：43,246 bytes，SHA-256 `c8d4d7b41f99ce4e7ab970d1f6ee437caa546c3d44ab4b52cec516564af9e057`
- `l0_04_live_preflight.json`：3,157 bytes，SHA-256 `97b98398dcd659de60f84b795e05ea8bfe15ff960a71b156ea058d7d723a51d3`
- `l0_04_protocol_trace_supplement.json`：14,944 bytes，SHA-256 `bf7b4a4b4788945ab19c99cd5707de1fb315e2e86a02ce1d3ed8d9de8e463501`
- `authorization_manifest_04_pre_run.json`：35,116 bytes，SHA-256 `80e52f551a48524f5c169aade11ffddf66a74814bf51f94891c20cc29b93a86f`
- `authorization_manifest_04.json`：运行后冻结 manifest，SHA-256 `bb5db2dc8ae69ca9787ef443e1ace5aff18b4fda82a1919133a672aae6408499`

残余风险：

1. **生成端重复构造**：模型可在同一场景反复执行 `construct.line` 而不清理，候选交接前没有基数门禁。该问题不在本轮“验收计划协议收口”范围内，未擅自修改生成器。
2. **来源定位契约**：模型仍可能给出错误 `text_span`；当前只返回第一个 mismatch，且没有逐项正确偏移。该问题已由真实运行证实，但本轮不再扩大修复范围。
3. **独立评价器多对象缺口**：`_external_verdict` 对 `geometry_count != 1` 返回 `not_evaluable`，未给出逐项失败。补充评价已记录，但运行入口的评价器本身未修改。
4. **请求预算分配**：生成端固定消耗 9 次后，验收端只剩 3 次；在计划需要两次以上纠正时必然触发边界。该预算分配是否调整属于下一轮授权范围，本轮不自行修改。

## 10. 复用禁令

- `SCHEME-A-L0-20261203-04` 的 `run_id` 已消费，不得复用。
- 本次 12 次发送已计入历史账本，不得清零。
- 本次候选 `cand:a3:a000fe023941` 为 `draft`，未提交事务，不得当作正式交付。
- 本次真实结果不得用于下一次真实实验的“成功前置”；下一次实验必须重新授权、重新冻结、重新彩排。
- 不进入 L1/L2，不自行合并 PR #32。
