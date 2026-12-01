# 12 原有研发任务关闭、延期及继续保留清单

## 1. 处置口径

| 处置 | 含义 |
|---|---|
| `CONTINUE` | 本轮继续执行 |
| `KEEP_FROZEN` | 保留成果/分支/PR，不再推进，等待主控裁决 |
| `CLOSE` | 工作流关闭，不删除代码、分支、证据 |
| `DEFER` | 延期到后续阶段，明确重启条件 |
| `CANCEL` | 方向取消，不再投入 |
| `SUPERSEDE` | 被新任务/新架构取代 |

**规则：**

- 关闭不等于删除；
- 分支、PR、证据包保留；
- 不重写历史；
- 不把已完成任务重新打开来“补做”；
- 任何重新打开需要主控明确指令。

## 2. 本轮继续

| 任务 | 状态 | 处置 | 说明 |
|---|---|---|---|
| A0-ARCHITECTURE-TRANSITION-AUDIT | 进行中 | `CONTINUE` | 本轮唯一主任务；完成 12 项交付与证据索引 |

## 3. 保留但冻结

| 任务/PR | 状态 | 处置 | 理由 | 重启条件 |
|---|---|---|---|---|
| PR #24 `CORE-E2E-OFFLINE-01` | open/draft | `KEEP_FROZEN` | 生产链路与离线证据可继承；但审计目标已切换为方案 A | 主控决定是否合并/改写为 A0 证据 |
| PR #13 `CAD-CORE-GENERALIZATION-INTEGRATION-03` | open/draft | `KEEP_FROZEN` / `SUPERSEDE` | 旧集成草稿，不属于当前 main，不作为 A0 基线 | 主控决定关闭或归档 |
| PR #1 `version2` | open | `KEEP_FROZEN` | 与本轮 CAD 架构无关 | 不在本轮处理 |
| OCP / OCCT 实验线 | 未激活 | `DEFER` | `DEPLOY_NO_GO`，不激活 OCP | 主控授权 + 独立评估 |
| SQLite Phase 5 | 未启动 | `DEFER` | 纪律禁止启动 | 主控授权 |
| 真实模型 live/replay/worker | 未启动 | `KEEP_FROZEN` | `MODEL_FROZEN` | 主控授权 + 预算/安全评审 |
| 默认求解器/graph flag 切换 | 未启动 | `KEEP_FROZEN` | 不得改变默认 | 主控授权 |

## 4. 关闭

### 4.1 已完成阶段

| 任务 | 状态 | 处置 | 说明 |
|---|---|---|---|
| Phase 4 最终冻结 / PR #23 | merged | `CLOSE` | main 已是 `8ab7bae`，基线确认；资产保留 |
| B3 精确复合曲线生产接入 | completed | `CLOSE` | 能力已进入 main，作为工具资产复用 |
| B4 PlaneGCS 整草图求解 | completed | `CLOSE` | 求解能力保留，作为 `constraint.solve` 资产 |
| D1 统一生产曲线求值 | completed | `CLOSE` | 曲线资产保留 |
| Wiring-02A / 03A | completed | `CLOSE` | 反馈链/候选出口已收口 |
| Coverage-01 / Delivery-01 | completed | `CLOSE` | 覆盖与交付闭环已完成 |
| R-IDENTITY-1 身份验收矩阵 | completed | `CLOSE` | 身份能力保留 |
| P0/P1/P2/P3 早期修复线 | completed | `CLOSE` | 已被 Phase 4 合并吸收 |
| LIVE-01 隔离评测 | completed | `CLOSE` | 结果包保留，不再重跑 |
| CLOSE-02 隔离工作区/生产只读归因 | completed | `CLOSE` | 报告与证据保留 |
| ARC 方向语义 / 圆弧生产接线 | completed | `CLOSE` | 方向语义资产保留 |
| 开源替换映射 / SciPy 曲线实验 | completed | `CLOSE` | 结论保留；是否采用由主控决定 |
| D 线独立复核系列 | completed | `CLOSE` | 验收记录保留 |

### 4.2 过期 pending

| 任务 | 状态 | 处置 | 理由 |
|---|---|---|---|
| #119 P1 原子证明正确性 | pending | `CLOSE` / `SUPERSEDE` | 其目标已被 Phase 4 / 现有原子证明覆盖；如仍有缺陷，另开 A1 任务 |
| #120 P2 P3 生产接线 | pending | `CLOSE` / `SUPERSEDE` | 生产接线已由 Phase 4 完成；新接线属于 A1/A2 |
| #121 P3 历史回归与澄清 | pending | `CLOSE` / `SUPERSEDE` | 历史回归已并入 Phase 4 验收 |
| #122 P4 远端 CI 与交付 | pending | `CLOSE` | Phase 4 CI 已完成并合并 |
| #156 P4-R01 审计精度声明 | in_progress | `CLOSE` / `KEEP_FROZEN` | Phase 4 已合并，本轮不继续；证据保留 |
| #157 P4-R02 成功路径精度证据传播 | pending | `CLOSE` / `KEEP_FROZEN` | 同上 |
| #158 P4-R03 固定采样与有界误差 | pending | `CLOSE` / `KEEP_FROZEN` | 同上 |
| #159 P4-R04 精确成员采样语义消费 | pending | `CLOSE` / `KEEP_FROZEN` | 同上 |
| #160 P4-R 测试与完整回归 | pending | `CLOSE` / `KEEP_FROZEN` | 同上 |
| #161 P4-R 报告、同步清单与 Draft PR | pending | `CLOSE` / `KEEP_FROZEN` | 同上 |

**说明：** 这些任务不是“失败”，而是其目标已被 Phase 4 合并或本轮方案 A 取代。关闭时保留分支和证据，不删除。

## 5. 任务 ID 对照

| 任务 ID / 范围 | 状态 | 处置 |
|---|---|---|
| #62–#118 | completed | `CLOSE` |
| #119–#122 | pending | `CLOSE` / `SUPERSEDE` |
| #123–#155 | completed | `CLOSE` |
| #156 | in_progress | `CLOSE` / `KEEP_FROZEN` |
| #157–#161 | pending | `CLOSE` / `KEEP_FROZEN` |
| A0-ARCHITECTURE-TRANSITION-AUDIT | in_progress | `CONTINUE` |
| PR #24 | open/draft | `KEEP_FROZEN` |
| PR #13 | open/draft | `KEEP_FROZEN` / `SUPERSEDE` |

## 6. 延期

| 方向 | 处置 | 重启条件 |
|---|---|---|
| 方案 A 默认切换 | `DEFER` | A3 达标 + 主控授权 |
| 生成/验收影子 | `DEFER` | A1 完成 |
| 门禁 authoritative | `DEFER` | A2/A3 完成 + 主控授权 |
| RAG 索引 | `DEFER` | A3 完成 + 数据治理 + 主控授权 |
| SFT/LoRA | `DEFER` | 数据治理 + 主控授权 |
| trim / fillet / chamfer | `DEFER` | A1 能力目录确认后 |
| 通用布尔 / NURBS | `DEFER` | 几何内核评估 + 主控授权 |
| 物理执行与 CAD 联动 | `DEFER` | 独立安全评审 + 双授权设计 |

## 7. 取消

| 方向 | 处置 | 理由 |
|---|---|---|
| 继续扩充关键词/正则词表 | `CANCEL` | 与 LLM-First 方向冲突 |
| 为单个题目新增专用生成器 | `CANCEL` | 禁止用专用规则模拟通用智能 |
| 继续扩展专项形状路由 | `CANCEL` | 专项路由退出主链路 |
| 用生成端修复覆盖验收失败 | `CANCEL` | 违反证据分离 |
| 降低容差/修改冻结断言换通过率 | `CANCEL` | 违反研发纪律 |
| 在生成端直接提交 | `CANCEL` | 必须经独立验收 + 门禁 |

## 8. 资产继承

| 资产 | 来源任务 | 继承方式 |
|---|---|---|
| `execute_construction_plan` | Phase 4 / 构造线 | 直接复用为 `construct.execute_plan` |
| `commit_construction_interpretation` | Phase 4 / 交付线 | 直接复用为门禁提交 |
| `solve_geometric_constraints` | B4 | 复用为 `constraint.solve` |
| `measure_geometry` 等 | D1 / 验收线 | 复用为 `measure.*` |
| `build_requirement_coverage_evidence` | Coverage-01 | 门禁覆盖检查 |
| `geometry_evidence_hash` | 身份线 | 候选/证据身份 |
| CORE-E2E 调用链 | PR #24 | A0 审计证据 |
| 圆弧方向语义 | ARC 线 | 构造/测量复用 |

## 9. 关闭操作规范

1. 不删除分支；
2. 不删除 PR；
3. 不删除证据包；
4. 不重写 commit；
5. 在任务/PR 中注明 `SUPERSEDED_BY: A0-ARCHITECTURE-TRANSITION-AUDIT`；
6. 更新同步清单；
7. 关闭后如需继续，新开任务，不复用旧任务 ID；
8. 关闭不影响已合并代码。

## 10. 待主控裁决

| 事项 | 选项 | 建议 |
|---|---|---|
| PR #24 去向 | 保持 Draft / 合并为证据 / 关闭 | 保持 Draft，A0 完成后由主控决定 |
| PR #13 去向 | 关闭 / 归档 / 拆分复用 | 关闭并归档，不进入 A0 |
| A0 交付形式 | 独立 PR / 并入 PR #24 | 独立 Draft PR，便于审计 |
| 默认切换时点 | A3 后 / A4 后 | A3 指标达标后评审 |
| 是否启动 A1 | 是 / 否 | 本轮结束后由主控决定 |
| 学习路线启动 | RAG / SFT / 暂缓 | 暂缓，先完成工具与验收 |

## 11. 本轮状态

```text
SCHEME_A_DIRECTION_LOCKED
LEGACY_ARCHITECTURE_AUDITED
TOOL_INVENTORY_READY
DUAL_AGENT_MIGRATION_PLAN_READY
MODEL_FROZEN
WAIT_MASTER_REVIEW
DEPLOY_NO_GO
```
