# SCHEME_A_A0_ARCHITECTURE

A0-ARCHITECTURE-TRANSITION-AUDIT 的审计与设计包。

## 状态

```text
SCHEME_A_DIRECTION_LOCKED
LEGACY_ARCHITECTURE_AUDITED
TOOL_INVENTORY_READY
DUAL_AGENT_MIGRATION_PLAN_READY
MODEL_FROZEN
WAIT_MASTER_REVIEW
DEPLOY_NO_GO
```

- 审计基线：`8ab7baebb855b9588b7d5d57acfe458e5f34ed50`
- 未修改生产代码
- 未调用真实大模型
- 未切换默认路径
- 未部署

## 文档

| 文件 | 内容 |
|---|---|
| `docs/00_final_report.md` | 总报告、结论、验证、裁决事项 |
| `docs/01_current_architecture.md` | 生产调用链 |
| `docs/02_route_classification.md` | 45 条确定性路由分类 |
| `docs/03_capability_inventory.md` | 六大类能力目录 |
| `docs/04_gap_matrix.md` | 25 项差距矩阵 |
| `docs/05_tool_registry_and_permissions.md` | 工具注册与三类 principal |
| `docs/06_scene_and_task_contract.md` | 场景/任务/候选/验收/证据契约 |
| `docs/07_generation_agent.md` | LLM-First 生成 Agent |
| `docs/08_verification_agent.md` | 独立验收 Agent |
| `docs/09_delivery_gate.md` | 确定性交付门禁 |
| `docs/10_migration_rollback.md` | 渐进迁移与回退 |
| `docs/11_roadmap_acceptance.md` | 路线、指标、学习路线 |
| `docs/12_task_disposition.md` | 任务处置 |
| `docs/evidence_index.md` | 源码/探针/CI 证据与限制 |

## 机器可读产物

| 文件 | 内容 |
|---|---|
| `tool_registry.draft.json` | 54 个工具条目，设计草案 |
| `route_inventory.csv` | 45 条路由处置 |
| `a0_ast_inventory.json` | 1,219 个顶层函数清单 |
| `a0_ast_summary.md` | 能力函数摘要 |
| `a0_route_probe.json` | 27 条只读路由探针 |

## 校验

```text
python a0_validate_package.py
```

期望输出：

```text
docs=14 tools=54
A0_PACKAGE_VALID
```

校验范围：文档存在性、注册表必填字段/唯一 ID/schema/权限/实现映射、45 条路由、27 条探针关键结果、过度声明扫描。

## 边界

- 所有源码行号以 `8ab7baebb855b9588b7d5d57acfe458e5f34ed50` 为准；
- 路由探针只代表本地规则路径，不代表配置模型后的生产行为；
- 工具注册表未接入运行时；
- `AcceptanceReport` / `DeliveryDecision` / `DeliveryReceipt` 尚未实现；
- 未接触独立保留集、Oracle、答案；
- 未提交、未推送、未创建 PR。
