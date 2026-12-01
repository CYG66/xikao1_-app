# 证据索引

## 1. 基线

| 证据 | 内容 | 来源 |
|---|---|---|
| E01 | 正式 main = `8ab7baebb855b9588b7d5d57acfe458e5f34ed50` | `git rev-parse origin/main`；GitHub API |
| E02 | main tree = `e492c16422f5426ebc78cbc28bd39fdbe457acd8` | `git rev-parse origin/main^{tree}` |
| E03 | PR #23 已 merged | GitHub API |
| E04 | PR #24 open/draft/mergeable，2 commits，14 files，`+1015` | `https://github.com/CYG66/xikao1_-app/pull/24` |
| E05 | PR #13 open/draft，17 commits，36 files，`+7234/−144` | `https://github.com/CYG66/xikao1_-app/pull/13` |
| E06 | 审计分支 `scheme-a/a0-architecture-audit`，工作树 HEAD `8ab7bae` | 本地 git |

## 2. 同步清单

| 证据 | 内容 | 来源 |
|---|---|---|
| E07 | 实际同步清单约 319,033 bytes / 2,032 行 | `xikao-recovery/后端最终同步清单.md` |
| E08 | 第 74 节：Phase 4 合并与 main 验收 | 同上 |
| E09 | 第 75 节：CORE-E2E 审计、缺陷、CI、PR #24 | 同上 |
| E10 | 偏好路径不存在，`SYNC_LIST_PATH_CONFLICT` OPEN | 文件系统检查 |

## 3. 生产调用链

| 证据 | 内容 | 源码位置（main `8ab7bae`） |
|---|---|---|
| E11 | HTTP 同步入口 | `backend/app/routers/agent.py:289 agent_chat` |
| E12 | HTTP 流式入口 | `backend/app/routers/agent.py:335 agent_chat_stream` |
| E13 | 服务层入口 | `backend/app/agent_http_service.py:742 agent_chat` |
| E14 | 上下文准备与二次路由 | `backend/app/agent_http_service.py:1107 _prepare_agent_chat_context` |
| E15 | 选区绑定强制 modify | `backend/app/agent_http_service.py:1324-1340` |
| E16 | `parse_incremental_edit` 覆写 | `backend/app/agent_http_service.py:1400-1435` |
| E17 | 主对话 | `backend/app/agent_http_service.py:1532 _agent_chat` |
| E18 | 流式对话 | `backend/app/agent_http_service.py:1635 agent_chat_stream` |
| E19 | 可见性门禁 | `backend/app/agent_http_service.py:207 _bind_and_filter_candidate_visibility` |
| E20 | Agent 实例 | `backend/app/agent_service.py:1001 chat` |
| E21 | 对话实现 | `backend/app/agent_service.py:1026 _chat_impl` |
| E22 | advanced CAD 管线 | `backend/app/agent_service.py:2719 _run_advanced_cad_pipeline` |
| E23 | 编辑命令应用 | `backend/app/agent_service.py:2796 _apply_cad_edit_commands` |
| E24 | 正式构造入口 | `backend/app/agent_service.py:7016 _formal_cad_construction` |
| E25 | 构造解释器 | `backend/app/cad_construction_interpreter.py:747 interpret_construction_request` |
| E26 | 构造执行器 | `backend/app/cad_construction.py:696 execute_construction_plan` |
| E27 | 提交事务 | `backend/app/cad_construction_commit.py:78 commit_construction_interpretation` |

## 4. 确定性路由

| 证据 | 内容 | 源码位置 |
|---|---|---|
| E28 | 关键词路由 | `backend/app/agent_service.py:5895 route_intent` |
| E29 | 意图信号 | `backend/app/agent_service.py:6114 _intent_signals` |
| E30 | 模型复核触发规则 | `backend/app/agent_service.py:6142 _route_needs_model_review` |
| E31 | 意图解析顺序 | `backend/app/agent_service.py:6211 resolve_intent` |
| E32 | 模型复核合并 | `backend/app/agent_service.py:10511 _merge_route_review` |
| E33 | 通用创建判定 | `backend/app/agent_service.py:6997 _is_generic_cad_construction_request` |
| E34 | 本地创建对象 | `backend/app/cad_creation_intent.py:24 local_creation_objects` |
| E35 | 复合原语判断 | `backend/app/cad_creation_intent.py:5 has_compound_primitives` |
| E36 | 确定性澄清 | `backend/app/cad_construction_interpreter.py:218 clarify_construction_request` |
| E37 | 增量编辑解析 | `backend/app/incremental_cad.py:540 parse_incremental_edit` |
| E38 | 编辑链解析 | `backend/app/cad_edit_chain.py:32 parse_incremental_edit_chain` |
| E39 | 相对模板追加 | `backend/app/agent_service.py:10281 _relative_template_addition_route` |
| E40 | 布局 follow-up | `backend/app/agent_service.py:8242 _drawing_layout_followup_route` |

## 5. 能力资产

| 证据 | 内容 | 源码位置 |
|---|---|---|
| E41 | 构造步骤执行 | `backend/app/cad_construction.py:784 _execute_step` |
| E42 | 约束求解 | `backend/app/cad_constraint_solver.py:125 solve_geometric_constraints` |
| E43 | 约束后端 | `backend/app/cad_constraint_solver.py:101 available_constraint_backends` |
| E44 | 约束图 | `backend/app/cad_constraint_graph.py:80 build_constraint_graph` |
| E45 | 几何测量 | `backend/app/cad_geometric_predicates.py:96 measure_geometry` |
| E46 | 矩形测量 | `backend/app/cad_geometric_predicates.py:236 rectangle_measure` |
| E47 | 对称测量 | `backend/app/cad_geometric_predicates.py:378 mirror_symmetry` |
| E48 | 闭合测量 | `backend/app/cad_geometric_predicates.py:439 closure_measure` |
| E49 | 路径关系 | `backend/app/cad_path_relation_acceptance.py:verify_path_relations` |
| E50 | 重复关系 | `backend/app/cad_repetition_acceptance.py:109 verify_repetition_requirements` |
| E51 | 覆盖证据 | `backend/app/cad_source_acceptance.py:1257 build_requirement_coverage_evidence` |
| E52 | 语义验收 | `backend/app/cad_semantic_acceptance.py:647 verify_semantic_requirements` |
| E53 | 需求绑定 | `backend/app/cad_requirement_binding.py:81 bind_construction_coverage` |
| E54 | 原子覆盖 | `backend/app/cad_atomic_requirement_proof.py:1989 bind_atomic_coverage` |
| E55 | 编辑执行 | `backend/app/incremental_cad.py:2114 edit_candidate_geometries` |
| E56 | 编辑计划 | `backend/app/cad_edit_plan.py:68 build_cad_edit_plan` |
| E57 | 编辑预检 | `backend/app/cad_edit_preview.py:44 build_cad_edit_preview` |
| E58 | 目标解析 | `backend/app/cad_target_resolver.py:488 resolve_cad_target` |
| E59 | 候选状态 | `backend/app/cad_candidate_state.py:7 geometry_evidence_hash` |
| E60 | 版本校验 | `backend/app/cad_revision.py:86 verify_cad_revision_state` |
| E61 | 项目存储 | `backend/app/creative_projects.py:68 CreativeProjectStore` |
| E62 | 候选生成上下文 | `backend/app/cad_project_candidates.py:547 candidate_generation_context` |
| E63 | 需求账本 | `backend/app/cad_requirement_ledger.py:8 project_requirement_ledger` |
| E64 | 几何 IR | `backend/app/tooling.py:33 CadGeometryBase`、`:122 CadGeometry` |
| E65 | 模板目录 | `backend/app/agent_skills.py:437-508 DRAWING_TEMPLATE_SKILLS` |

## 6. 审计产物

| 证据 | 内容 |
|---|---|
| E66 | `a0_ast_inventory.json`：1,219 个顶层函数，762 个 CAD/Agent 相关 |
| E67 | `a0_ast_summary.md`：162 行能力摘要 |
| E68 | `a0_route_probe.json`：27 条消息的 `route_intent` / `resolve_intent` 结果 |
| E69 | `a0_route_probe.py`：本地只读探针，`mode=local`、空 API key、无模型调用 |
| E70 | `route_inventory.csv`：45 条路由处置清单 |
| E71 | `a0_build_route_inventory.py`：路由清单生成脚本 |
| E72 | `tool_registry.draft.json`：54 个工具条目 |
| E73 | `a0_build_tool_registry.py`：注册表生成脚本 |

## 7. CI

| 证据 | 内容 | 链接 |
|---|---|---|
| E74 | main CI 9/9 success | `https://github.com/CYG66/xikao1_-app/actions/runs/46611989662` |
| E75 | CORE-E2E 测试提交 9/9 success | `https://github.com/CYG66/xikao1_-app/actions/runs/46619509683` |
| E76 | CORE-E2E docs-only 9/9 success | `https://github.com/CYG66/xikao1_-app/actions/runs/46620696557` |
| E77 | A0 尚未提交，无新 CI | 事实 |

## 8. 文档

| 文档 | 内容 |
|---|---|
| `00_final_report.md` | 总报告与 12 项索引 |
| `01_current_architecture.md` | 生产架构与调用链 |
| `02_route_classification.md` | 45 条路由分类与探针 |
| `03_capability_inventory.md` | 六大类能力目录 |
| `04_gap_matrix.md` | 差距矩阵 |
| `05_tool_registry_and_permissions.md` | 工具注册与权限 |
| `06_scene_and_task_contract.md` | 场景与任务契约 |
| `07_generation_agent.md` | 生成 Agent |
| `08_verification_agent.md` | 验收 Agent |
| `09_delivery_gate.md` | 交付门禁 |
| `10_migration_rollback.md` | 迁移与回退 |
| `11_roadmap_acceptance.md` | 路线与指标 |
| `12_task_disposition.md` | 任务处置 |

## 9. 复现命令

### 9.1 路由探针

```text
PYTHONPATH=<worktree>/backend
PYTHONUTF8=1
python a0_route_probe.py
```

脚本内部固定 `mode=local`、`api_keys={}`，不读取真实密钥，不调用模型。

### 9.2 AST 清单

```text
PYTHONPATH=<worktree>/backend
python a0_audit_ast.py
```

### 9.3 路由清单

```text
python a0_build_route_inventory.py
```

### 9.4 工具注册表

```text
python a0_build_tool_registry.py
```

### 9.5 JSON 校验

```text
python -c "import json; json.load(open('backend/evaluations/SCHEME_A_A0_ARCHITECTURE/tool_registry.draft.json', encoding='utf-8'))"
```

## 10. 限制与未覆盖

1. 路由探针是**本地规则路径**结果，不代表配置模型后的生产结果；`MODEL_FROZEN` 下未验证 `model_review` 能否纠偏。
2. `agent_chat_stream` 流式入口未被 CORE-E2E 覆盖。
3. PR #13 只核验元数据，未逐文件审计其生产接线。
4. 54 个工具条目是设计草案；运行时注册、schema 校验、权限执行均未实现。
5. 构造/编辑原语在当前实现中是 plan step，不是独立运行时工具；注册表中标注为 `existing_step_type_not_standalone`。
6. `AcceptanceReport` / `DeliveryDecision` / `DeliveryReceipt` 尚未有生产实现。
7. 未运行 A0 相关测试；未提交、未推送、未创建 PR。
8. `SYNC_LIST_PATH_CONFLICT` 仍 OPEN；偏好路径未恢复。
9. 未接触独立保留集、Oracle、答案。
10. 未调用真实大模型，未运行 live/replay/worker，未激活 OCP。

## 11. 证据使用规则

- 所有源码结论必须带文件+函数+行号；
- 行号以 `8ab7bae` 为准，后续 main 变化需重新核对；
- 探针结果只能证明“当前规则路径的行为”，不能证明“生产模型行为”；
- 注册表条目只能证明“设计映射”，不能证明“已上线”；
- 未运行的能力必须标 `design_only` 或 `test_only`；
- 不使用“应该/大概”作为证据。
