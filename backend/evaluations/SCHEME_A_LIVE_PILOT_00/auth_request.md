# LIVE-PILOT-00 真实实验授权申请清单

本清单只提交主控审批，不构成授权。当前 `SCHEME_A_LIVE_SEND=off`，真实请求为 0。

## A. 必须由主控明确批准

1. **实验编号**：`SCHEME-A / LIVE-PILOT-00-SEND-GATE`。
2. **授权层级**：仅 L0，或 L0 + L1。
3. **provider**：`deepseek`。
4. **正式模型 ID**：候选 `deepseek-flash`，须由网关配置确认；不得自动回退 `deepseek-chat` 或其他模型。
5. **固定 `run_id`**：一次性、不可复用。
6. **固定代码版本**：实际检出的 LIVE-PILOT commit SHA，发送期间不得变更，不得使用浮动分支名或脏工作区。
7. **提示词 SHA-256**：逐案例冻结，使用 `case_id=sha256` 列表且必须覆盖全部授权案例；变更即拒绝发送。
8. **工具 schema SHA-256**：冻结现有白名单工具 schema，变更即拒绝发送。
9. **案例范围**：L0 仅 `L0-01`；L1 仅 `L1-01`～`L1-05`。
10. **预算**：L0 为 8 请求 / 100k 输入 / 20k 输出 / 0.30 USD；L1 为 40 请求 / 500k 输入 / 80k 输出 / 1.00 USD。
11. **价格口径**：确认输入/输出每百万 token 单价及币种，写入 `SCHEME_A_LIVE_INPUT_USD_PER_MTOK` 与 `SCHEME_A_LIVE_OUTPUT_USD_PER_MTOK`。
12. **全局执行时间**：确认 `SCHEME_A_LIVE_WALL_SECONDS`，超时后拒绝新请求；硬中断仍未实现，须如实记录。
13. **隔离环境**：确认临时项目目录、开发数据库路径和 ledger 路径，不得接触生产数据。
14. **人工复核安排**：确认谁按 `scoring.json` 对完整原文需求做独立复核。

## B. 发送前必须由执行方核验

- `SCHEME_A_LIVE_SEND=1` 仅在单次实验进程内设置，结束立即清除。
- `DEEPSEEK_API_KEY` 只存在于隔离进程环境，不写入仓库、日志或证据。
- `LiveUsageLedger` 已加载且 `stopped=false`。
- 12 项门禁全部通过；任一失败即终止，不重试、不降级。
- 每次 transport retry 重新申请额度并计入请求数。
- 成功响应必须包含合法 `usage`；缺失或非法立即停止后续请求。
- 不请求、不记录隐藏思维链；只保留结构化 action/tool calls 与必要元数据。
- 模型输出只能调用现有白名单 CAD 工具；未知工具直接拒绝。
- 生成与验收使用独立 `context_id`，不共享消息上下文。

## C. 明确不在本次授权范围

- L2 的 20 个正式评测案例。
- 生产部署、生产数据库、真实用户项目。
- 设备启动、OCP 激活、SQLite Phase 5。
- A6 RAG、A8 前端工作台、模型训练/SFT/LoRA。
- 修改默认求解器、graph flag、旧生产入口或旧确定性路由。
- 访问独立正式保留集、Oracle 或答案。

## D. 申请结论

请主控在批准时逐项给出：授权层级、正式模型 ID、`run_id`、代码 SHA、价格、时间上限、隔离路径与复核人。未逐项确认前，保持 `MODEL_FROZEN` 与 `DEPLOY_NO_GO`。
