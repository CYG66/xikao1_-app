# SCHEME-A / AGENT-INTERFACE-SIMPLIFICATION-01

## 1. 最终状态

`AGENT_INTERFACE_SIMPLIFIED / CONTRACT_REPLAY_VERIFIED / PHASE_ROUTING_CORRECTED / MODEL_FROZEN / WAIT_MASTER_REVIEW / DEPLOY_NO_GO`

- 本轮真实模型调用：**0 次**。
- 未执行第六次真实实验；未进入 L1/L2；未合并 PR #32。
- 未修改独立数学规格、容差、CAD 生成器、RAG、训练、OCP、SQLite、前端或设备。
- 未改写 `L0-01`–`L0-05` 历史原始记录。
- 模型状态保持冻结；部署保持 `NO_GO`。

## 2. 固定基线

| 项目 | 值 |
|---|---|
| 仓库 | `CYG66/xikao1_-app` |
| 分支 | `scheme-a/live-pilot-00-send-gate` |
| 起始 HEAD | `b905212403ee63473e59b5ba59703ae2829d4475` |
| 起始 tree | `da61cd914133bdf2eea9b98e8262d22bd8872950` |
| Draft PR | #32，未合并 |
| 历史 L0-05 结论 | `L0_05_CLOSED_FAILED` |
| 历史正确草稿 | `cand:a3:ce8024a24dd8`，revision 1，未提交 |
| 历史 draft geometry hash | `ade6e59606a9f2d960753682a65f6f74a4ab069c6a9473412ab2940b14fdf9c0` |

## 3. R01–R05 实际修改

### R01 统一生成端变更入口

- `agent__execute_plan` 成为结构化模式下唯一模型可见的 workspace 变更入口。
- 结构化目录过滤全部 `side_effects ∈ {workspace_only, project_store_write}` 的裸 CAD 工具；`construct.*`、`edit.*`、`constraint.*` 底层能力仍保留在 A2 registry。
- `agent_control` 的任务契约 schema 补齐 `quantity`、`scope`，生成任务 schema 将 `contract` 设为 required。
- `live_runtime._role_descriptors(..., structured=True)` 与 `tool_provider_payload(..., structured=True)` 从权威 registry 生成与 A3 一致的目录。

### R02 统一模型可见工具名

- `agent_control.provider_function_name(tool_id)` 成为唯一命名权威。
- `agent_control.resolve_registered_tool_id(...)` 只接受精确内部 id 或精确 provider 名；不接受大小写变体、缩写、后缀或模糊匹配。
- `live_runtime.provider_tool_name` 改为委托权威函数，删除自行 `replace(".", "__")`。
- A3 `_query_tools` 输出 `tool_id`（provider 名）、`internal_tool_id`、`invocation`、`direct_mutation_allowed`。
- A4 `agent__measure` 可精确接受 `measure.length` 与 `measure__length`；`query(kind=tools)` 同时返回 provider 名与内部 id。

### R03 阶段内协议纠错

结构化模式下，以下错误返回 `protocol_error` 结构化观察，不执行非法操作、不丢工作区、不消耗几何修复轮次、不切换 `repair_generation`：

- 裸变更调用 / 缺少任务契约；
- 非法参数或非法 contract；
- 未知或错误 CAD 调用标识；
- 重复 `task_id`、未知依赖、依赖环。

同一阶段最多 2 次协议纠正，超过返回 `PROTOCOL_CORRECTION_LIMIT_EXCEEDED`。依赖环在任何执行前拒绝，不产生部分几何。A5 的 stage 模型请求预算改为 `min(全局剩余, 当前 stage 剩余)`。

### R04 几何修复边界

- 初始生成未产生可信候选时，A5 直接返回 `generation_failed`；不递增 `repairs`，不进入 `repair_generation`。
- 只有已有可信候选、且验收证据绑定当前 `candidate_revision` 和 `geometry_hash` 时才允许 D 类几何修复。
- 证据未绑定返回 `acceptance_evidence_unbound`。
- 候选交接前不得宣称完成；外部评估不替代生成 Agent 的结束动作或 A4 独立验收。

### R05 统计口径

`run_l0_live_05._external_verdict` 升级为 v3：

- `draft_geometry_verified`
- `acceptance_verified`
- `submission_verified`
- `readback_verified`
- `full_task_verified`
- `verified` 仅等于 `full_task_verified`

record 升级为 v2，新增 `verification_summary` 与 `request_accounting`（真实发送、预检阻断、协议纠正、几何修复轮次、generator/verifier 发送数、四阶段计数）。历史 L0-05 记录未改写。

## 4. 接口复杂度变化

来源：`model_interface_audit.json`，由真实 A2 registry、`agent_control` schema 和 `live_runtime` provider 适配层生成。

| 指标 | 简化前 | 简化后 | 变化 |
|---|---:|---:|---:|
| generator 模型可见工具数 | 45 | 26 | −19 |
| generator schema 字节 | 22,559 | 10,669 | −11,890 |
| 合成单请求输入 token 估计 | 6,209 | 3,276 | −2,933 |
| verifier 模型可见工具数 | 22（旧 CAD 工具面口径） | 7 | −15 |

口径说明：旧报告的 22 计的是历史 CAD 工具面；当前正式发送目录以 `agent_control._SPECS["verifier"]` 和 `tool_provider_payload(..., "verifier")` 为准，只有 7 个验收控制动作（acceptance_plan、clarify、coverage_review、failure、finish、measure、query），且 `model_interface_audit.json` 的 `verifier.tool_count` 亦为 7。两者不是同一层，不能直接比较；本表已改为正式发送口径。

审计检查全部通过：

- 所有 provider 名可精确解析到唯一内部 id；
- 所有内部 id 可精确回译为同一 provider 名；
- 无重复 provider 名；
- 结构化目录无裸变更工具；
- `agent__execute_plan` 已暴露；
- verifier 无直接变更工具。

## 5. 离线反例验证

`contract_replay_matrix.json` 将十类冻结失败形状映射到 18 个真实测试节点，全部通过；历史记录未改写。

| 反例 | 结果 |
|---|---|
| 01 原生历史消息与 tool_call_id 配对 | passed |
| 02 控制动作名称不一致 | passed |
| 03 规范 property 与可修订验收计划 | passed |
| 04 错误字符偏移与来源消歧 | passed |
| 05 重复构造与合法重复对象 | passed |
| 06 缺少任务契约 | passed |
| 07 provider 名与内部工具名不一致 | passed |
| 08 初始协议纠正不侵占修复预算 | passed |
| 09 正确草稿保留并完成候选交接 | passed |
| 10 完整独立验收、事务与回读 | passed |

## 6. 回归与正式入口

| 验证 | 结果 |
|---|---|
| 完整 `tests/scheme_a` | **320 passed, 2 skipped** |
| 十项反例矩阵 | **18 passed** |
| 九项冻结失败对照 | **9 failed，节点完全匹配，`exact_match=true`** |
| 正式入口离线彩排 | `status=committed`，9 requests，`formal_submission=true`，`external_verified=true` |

离线彩排的 R05 记录：

```json
{
  "draft_geometry_verified": true,
  "acceptance_verified": true,
  "formal_submission": true,
  "submission_verified": true,
  "readback_verified": true,
  "full_task_verified": true,
  "verified": true
}
```

请求分项：9 次发送，0 次预检阻断，0 次协议纠正，0 次几何修复；generator 4 次，verifier 5 次。

## 7. 九项冻结失败对照

节点集合与 `run_r02_verification.py` 中 `NINE` 完全一致；运行结果为 9 failed，`failed_nodes` 与预期集合逐项相等，未为了让历史失败变绿而放宽权限。

## 8. 变更边界

生产代码仅修改：

- `backend/app/scheme_a/agent_control.py`
- `backend/app/scheme_a/a3_generator.py`
- `backend/app/scheme_a/a4_verifier.py`
- `backend/app/scheme_a/a5_orchestrator.py`
- `backend/app/scheme_a/live_runtime.py`

证据/入口修改：

- `backend/evaluations/SCHEME_A_LIVE_PILOT_00/run_l0_live_05.py`
- `backend/evaluations/SCHEME_A_LIVE_PILOT_00/run_r02_verification.py` 产物刷新
- `backend/evaluations/SCHEME_A_LIVE_PILOT_00/audit_model_interface.py`
- `backend/evaluations/SCHEME_A_LIVE_PILOT_00/run_contract_replay.py`
- `backend/evaluations/SCHEME_A_LIVE_PILOT_00/model_interface_audit.json`
- `backend/evaluations/SCHEME_A_LIVE_PILOT_00/contract_replay_matrix.json`
- `backend/evaluations/SCHEME_A_LIVE_PILOT_00/l0_05_rehearsal_*`
- `backend/tests/scheme_a/test_agent_interface_simplification_01.py`

未纳入提交的四个旧材料保持未跟踪：

- `NEXT_LIVE_BUDGET_REQUEST.md`
- `authorization_manifest_05_pending.json`
- `l0_dry_run_workspace/`
- `pytest_iso_acceptance_rework/`

## 9. 远端状态

- 代码提交：`f30f5fa848764c049c36ed7a2c00b6445fa12c79`。
- 远端 CI：run `47271741363`，workflow `release-test-01-regression`，**9/9 success**。
- PR #32 保持 Draft，不合并。
- 同步清单路径冲突保持 OPEN：偏好路径不存在，实际更新路径为 `C:\Users\29924\Codes\xikao-recovery\后端最终同步清单.md`。

## 10. 冻结

- 真实模型调用授权：0。
- 第六次真实实验：禁止。
- 模型：`MODEL_FROZEN`。
- 部署：`DEPLOY_NO_GO`。
- 最终动作：`WAIT_MASTER_REVIEW`。
