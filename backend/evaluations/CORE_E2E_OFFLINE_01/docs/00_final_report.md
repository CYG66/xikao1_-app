# CORE-E2E-OFFLINE-01 自然语言 CAD 主链路离线审计报告

**最终状态**：`CORE_E2E_OFFLINE_AUDITED / PRODUCTION_CHAIN_EVIDENCE_READY / MODEL_FROZEN / WAIT_MASTER_REVIEW / DEPLOY_NO_GO`

- 审计基线：正式 `main` `8ab7bae`（`8ab7baebb855b9588b7d5d57acfe458e5f34ed50`）
- 审计分支：`core/cad-e2e-offline-01`
- 测试提交：`870c08f`（`870c08f8191cda540726139f574d944dbd404baf`）
- Draft PR：#24
- 生产代码改动：无；本阶段只新增端到端测试、证据和报告
- 真实大模型：未作为审计手段使用；结构化模型响应为夹具注入
- 独立保留集、Oracle、答案：未接触
- Phase 5 SQLite 迁移、OCP：未启动

---

## 1. 结论摘要

主链路已能从真实 HTTP 入口走到候选交付，并在默认配置下完成“新建 → 独立验收 → 可见候选 → 持久化 → 继续编辑 → 父候选不变”的闭环；B4 候选原生配置下，约束求解真实进入生产路径并得到 `verified=True`，但候选最终为 `draft_review`，没有形成 `visible` 交付。

本阶段确认了 4 个需要主控裁决的问题：

1. **复合非法计划的持久化边界缺陷**：`has_compound_primitives` 清空 `clarification` 后，生产代码仍调用 `_persist_clarification_requirements(None)`，触发 `AttributeError`，最终被 HTTP 边界吞成“AI 服务暂时不可用”，响应没有 `error_code`，也没有候选。该问题以 strict xfail 记录，未修改生产代码。
2. **本地规则路由缺口**：`新建一个直径20毫米的圆...` 在 `mode=local`、无模型时被 `resolve_intent` 判为 `conversation`；只有 `请画一个...` 能由确定性规则进入 `drawing_design/create`。因此创建 E2E 使用后者来验证真实规则路由，前者作为生产入口缺口单独记录。
3. **B4 求解成功但未形成可见交付**：`constraint_graph` 求解成功、`verified=True`、圆心为 `[15.000000000131292, 20.000000000013728, 40.0]`，但 `candidate_visibility=draft_review`。这可能是独立语义验收的保守复核，也可能是验收误拒，当前不下结论。
4. **多对象候选编辑的非目标保护未完全覆盖**：已有测试覆盖“组件修复保留未受影响部件”和“父候选不被修改”，但缺少“同一新 variant 内编辑一个对象、另一个对象逐字段不变”的直接断言。

在这些问题关闭前，不能把当前链路视为可部署的完整自然语言 CAD 生产闭环。

---

## 2. 审计对象与执行环境

### 2.1 固定对象

| 项目 | 值 |
|---|---|
| 仓库 | `CYG66/xikao1_-app` |
| 正式 main | `8ab7baebb855b9588b7d5d57acfe458e5f34ed50` |
| main tree | `e492c16422f5426ebc78cbc28bd39fdbe457acd8` |
| 审计分支 | `core/cad-e2e-offline-01` |
| 分支基点 | `8ab7bae` |
| 测试提交 | `870c08f8191cda540726139f574d944dbd404baf` |
| 测试文件 | `backend/tests/test_core_e2e_offline_01.py` |
| Draft PR | #24 |

### 2.2 默认配置

- `XLINE_TEST_ISOLATION_ROOT`：工作树内 `.test_isolation`
- `PYTHONUTF8=0`
- `XLINE_CONSTRAINT_GRAPH`：空
- 不设置 `XLINE_PLANEGCS_PYTHON`、`XLINE_SOLVESPACE_PYTHON`
- 解释器：项目 `xikao` 环境 Python 3.11

### 2.3 B4 候选原生配置

- `XLINE_TEST_ISOLATION_ROOT`：工作树内 `.test_isolation_graph`
- `PYTHONUTF8=1`
- `XLINE_CONSTRAINT_GRAPH=on`
- `XLINE_PLANEGCS_PYTHON` / `XLINE_SOLVESPACE_PYTHON`：`opensource-312` 环境 Python 3.12
- 生产默认值未切换；只在独立进程环境中显式开启

### 2.4 证据分层

| 层 | 本阶段做法 | 是否可称为真实生产执行 |
|---|---|---|
| 模型结构化响应 | 夹具注入合法 `cad.construction-plan.v1`，冻结解释结果 | 否，明确为模型响应模拟 |
| 意图路由 | 创建场景调用真实 `resolve_intent`；编辑场景注入选区路由；澄清场景注入澄清路由 | 部分真实；缺口见第 5 节 |
| HTTP 入口 | 真实 FastAPI `TestClient` 调用 `POST /api/agent/chat` | 是 |
| AgentService / 解释器 | 真实生产函数 | 是 |
| 几何执行 | 真实 `execute_construction_plan` | 是 |
| 约束求解 | 默认关闭；B4 配置下真实调用 | 是（仅 B4 配置） |
| 独立验收 | 真实 `verify_scoped_primitives`、`verify_final_source_contract`、`verify_semantic_requirements` | 是 |
| 持久化 | 真实 `CreativeProjectStore`，但落在临时目录，不是生产数据库 | 是临时存储；不是生产库 |
| 交付 | 真实 `_bind_and_filter_candidate_visibility` 与 HTTP 响应 | 是；未接真实前端/生产存储 |

没有模拟验收结论、修改后的几何结果或交付成功状态。所有 `passed`、`visible`、`draft_review` 都来自真实生产函数的返回。

---

## 3. 生产调用图

完整调用图见 `production_call_graph.md`。核心链路如下：

```mermaid
flowchart TD
    A["POST /api/agent/chat"] --> B["agent_http_service.py:742"]
    B --> C["_prepare_agent_chat_context :1107"]
    C --> D["_agent_chat :1532"]
    D --> E["agent_service.py:1001 chat"]
    E --> F["_chat_impl :1026"]
    F --> G["resolve_intent :6211"]
    G -->|create| H["_formal_cad_construction :7016"]
    G -->|modify| I["_apply_incremental_candidate_edit :8726"]
    H --> J["_interpret_cad_construction_plan :6836"]
    I --> J
    J --> K["interpret_construction_request :747"]
    K --> L["确定性预校验 / 澄清 :218"]
    K --> M["结构化模型边界（本阶段夹具）"]
    M --> N["execute_construction_plan :696"]
    N --> O["约束求解 :866 / graph 验证 :889 / 断言 :907"]
    O --> P["verify_scoped_primitives :314"]
    P --> Q["verify_final_source_contract :104"]
    Q --> R["verify_semantic_requirements :647"]
    R --> S["commit_construction_interpretation :78"]
    I --> T["_persist_candidate_edit :8350"]
    T --> S
    S --> U["_finalize_run_result :702"]
    U --> V["_bind_and_filter_candidate_visibility :207"]
    V --> W["HTTP candidate_visibility / variant"]
```

---

## 4. 端到端场景与结果

测试文件共 6 个场景；默认配置下 4 passed、1 skipped、1 xfailed；B4 配置下 5 passed、1 xfailed。

| # | 场景 | 输入与注入 | 实际结果 | 证据 |
|---|---|---|---|---|
| 1 | 新建并交付可见候选，再继续编辑 | `请画一个直径20毫米的圆...`；真实规则路由；注入单圆计划 | HTTP `ok=true`；半径 10.0 mm；验收 `passed`；`review_required=false`；`candidate_visibility=visible`；编辑后新 variant 父 ID 指向原候选，中心 x 从 0 变 2.0；重新加载存储后父候选仍为 0.0 | `test_create_delivers_visible_candidate_and_persists` |
| 2 | 单对象非法计划 | 宽度断言 0.05 m，计划被判 invalid | 未产生候选；HTTP 走“确认是否新建”澄清；`clarification_persisted=true`；只创建澄清项目 | `test_invalid_plan_returns_clarification_without_candidate` |
| 3 | 复合非法计划 | 两个圆并排，非法宽度断言 | `xfail(strict=True)`：HTTP `ok=false`，`error_code=None`，消息为“AI 服务暂时不可用”；未产生候选 | `test_invalid_compound_plan_hits_persistence_boundary_defect` |
| 4 | 路由直接要求澄清 | `clarification_required=true`，问题“请提供圆的直径。” | HTTP `ok=true`；返回澄清问题；不创建项目 | `test_clarification_returns_question_before_any_candidate` |
| 5 | 持久化失败 | 注入 `ConstructionCommitError` | HTTP `ok=false`；`error_code=candidate_persistence_failed`；`failure_category=persistence_failure`；无 variant；存储为空 | `test_persistence_failure_is_classified_and_not_delivered` |
| 6 | B4 原生约束求解 | 三圆 + 两个中心距约束；`constraint_backend=planegcs` | `native_result.mode=constraint_graph`；`verified=true`；圆心 `[15.000000000131292, 20.000000000013728, 40.0]`；`candidate_visibility=draft_review`；持久化 1 个 variant | `test_graph_production_path_solves_constraints_and_persists` |

### 4.1 实际创建/编辑证据

```json
{
  "acceptance_status": "passed",
  "candidate_visibility": "visible",
  "delivery_status": "visible",
  "edited_center_x_mm": 2.0,
  "http_ok": true,
  "parent_center_x_mm_after_reload": 0.0,
  "radius_mm": 10.0,
  "review_required": false
}
```

### 4.2 B4 原生证据

```json
{
  "candidate_visibility": "draft_review",
  "center_x_mm": [15.000000000131292, 20.000000000013728, 40.0],
  "http_ok": true,
  "native_mode": "constraint_graph",
  "persisted_variants": 1,
  "verified": true
}
```

---

## 5. 能力覆盖矩阵

状态定义：**覆盖** = 本阶段有真实生产入口证据；**部分** = 主路径有证据但存在明确缺口；**未覆盖** = 没有可交付证据。

| # | 能力 | 状态 | 证据与缺口 |
|---|---|---|---|
| 1 | 用户自然语言与项目上下文输入 | 覆盖 | 真实 HTTP、会话 ID、项目 ID、选中 variant 均进入生产；创建/编辑各一条 |
| 2 | 意图识别及原始需求提取 | 部分 | `请画...` 由真实 `resolve_intent` 规则命中 `deterministic_generic_cad_creation`；`新建...` 在 `mode=local` 下被判为 `conversation`；编辑路由的选区由夹具注入；未验证真实模型复核 |
| 3 | 信息充分性检查与多轮澄清 | 部分 | 已有澄清场景与单对象非法计划的“确认是否新建”持久化；未完成“澄清后用户补充 → 继续生成”的完整多轮闭环 |
| 4 | 新建 CAD 与编辑 CAD 路由 | 部分 | 两个分支均进入真实生产函数；编辑分支的 `selected_project_id` / `variant_id` / `geometry_ids` 由夹具提供，未验证真实选区解析 |
| 5 | 结构化构造计划与编辑合同 | 覆盖 | `cad.construction-plan.v1` 经真实 schema 校验；编辑合同由 `build_cad_edit_plan` 生产路径处理；模型计划内容为夹具注入 |
| 6 | 计划合法性、参数、对象引用预校验 | 覆盖 | 非法 `bounds_size` 被判 invalid；`execute_construction_plan` 内 `model_validate`、预算、步骤引用、断言均真实执行 |
| 7 | 确定性几何执行及约束求解 | 覆盖 | 圆创建、平移编辑真实执行；B4 下 `solve_geometric_constraints` 返回 `constraint_graph` 且 `verified=true` |
| 8 | 独立几何、拓扑、约束及语义验收 | 覆盖 | 三项验收函数真实调用；创建 `passed`；B4 `verified=true` 但最终可见性为 `draft_review` |
| 9 | 有限修复、澄清、未验证与明确失败 | 部分 | 澄清、持久化失败已覆盖；复合非法计划没有明确失败码；Phase 4 三态 `unverified` 有独立测试，但未在本 E2E 主链路复现 |
| 10 | 候选版本保存、来源身份核验及正式交付 | 部分 | `commit_construction_interpretation`、`parent_variant_id`、重新加载、`visible` 均真实；存储是临时目录，不是生产数据库；未接真实前端 |
| 11 | 多轮继续编辑与非目标对象保护 | 部分 | 父候选不被编辑覆盖；`test_c11_round2_reuses_scope_keeps_unaffected_part_and_constraints` 覆盖组件修复保留未受影响部件；缺少同一新 variant 内多对象非目标逐字段断言 |

---

## 6. 默认生产配置与 B4 候选原生配置对照

| 维度 | 默认生产配置 | B4 候选原生配置 |
|---|---|---|
| `XLINE_CONSTRAINT_GRAPH` | 空 | `on` |
| 约束后端 | 默认/非 graph | `planegcs` |
| 测试文件结果 | 4 passed, 1 skipped, 1 xfailed | 5 passed, 1 xfailed |
| 组合套件结果 | 27 passed, 1 skipped, 1 xfailed | 28 passed, 1 xfailed |
| 组合套件耗时 | 123.81 s | 116.28 s |
| graph 场景 | 跳过（配置未开启） | 执行并通过 |
| 求解证据 | 无 | `native_mode=constraint_graph`、`verified=true` |
| 候选可见性 | 创建/编辑 `visible` | graph `draft_review` |
| 生产默认值 | 未改变 | 未改变；仅测试进程显式开启 |

**对照结论**：B4 graph 能力确实进入了生产调用路径，并真实参与了约束求解；但它没有把 graph 场景变成正式可见候选。当前不能把“底层求解通过”等同于“完整自然语言交付通过”。

---

## 7. 失败分类与阻塞项

| 分类 | 观察 | 证据 | 严重度 |
|---|---|---|---|
| 底层几何能力缺失 | 本阶段测试集内未观察到；任意曲线布尔、偏移、面积并集仍未覆盖 | 不在本阶段范围 | 信息项 |
| 模型计划缺失 | 单对象非法计划未返回 `candidate_generation_failed`，而降级为“确认是否新建”的澄清 | 场景 2 | 中 |
| 路由错误 | `新建一个直径20毫米的圆...` 在 `mode=local`、无模型时为 `conversation`；`请画...` 才是 `drawing_design/create` | `routing_probe_local.json` | 阻塞本地/离线模式 |
| 验收误拒 | B4 求解 `verified=true`，候选仍为 `draft_review` | 场景 6 | 待裁决 |
| 错误接受 | 本阶段未观察到；Phase 4 的 8 齿反例仍为 `failed`，未在本阶段重跑 | Phase 4 证据 | 信息项 |
| 持久化失败 | 注入 `ConstructionCommitError` 后返回 `candidate_persistence_failed`、`persistence_failure`，无 variant、无脏写 | 场景 5 | 处理正确；真实磁盘故障未测 |
| 正式交付失败 | 复合非法计划触发 `AttributeError`，被 HTTP 边界吞成通用不可用，无 `error_code` | 场景 3、`e2e_defect_runxfail.txt` | **阻塞** |
| 身份/父版本 | 编辑后 `parent_variant_id` 正确；父候选重新加载仍为 0.0 | 场景 1 | 通过 |

### 7.1 阻塞项 B1：复合非法计划的持久化边界

生产代码路径：

- `agent_service.py:7515-7516`：`has_compound_primitives(message)` 为真且无 `model_clarification` 时，`clarification = None`
- `agent_service.py:7576-7580`：当 `selected` 不完整或存在 `model_clarification` 时，仍调用 `_persist_clarification_requirements(..., clarification, route)`
- `agent_service.py:7797`：函数第一行执行 `clarification.get("question_key")`，此时 `clarification is None`

结果是 `AttributeError` 被上层 HTTP 边界捕获，返回“AI 服务暂时不可用”，没有 `error_code`，没有候选，也没有可重试的结构化失败。该问题需要主控决定是否做一行最小修复；本阶段未改生产代码。

### 7.2 阻塞项 B2：本地规则路由

`routing_probe_local.json` 显示：

- `新建一个直径20毫米的圆...` → `name=conversation`、`decision_source=rules_fallback`
- `请画一个直径20毫米的圆...` → `name=drawing_design`、`operation=create`、`decision_source=deterministic_generic_cad_creation`
- `把选中的图形向右移动2毫米` → `drawing_design/modify`、`decision_source=incremental_cad_edit`

这意味着完全离线、无模型复核时，用户说“新建…”不会进入 CAD 主链路。生产配置下模型复核可能纠正，但本阶段未调用真实模型，不能声称已验证。

### 7.3 待裁决 B3：graph 成功但 `draft_review`

`constraint_graph` 求解 `verified=true`，几何圆心满足约束，候选已持久化；`candidate_visibility` 却是 `draft_review`。需要主控判断这是独立语义验收的预期复核，还是验收过度拒绝。当前不把它归为错误接受，也不归为已通过交付。

### 7.4 覆盖缺口 B4：非目标对象保护

已有证据：

- 编辑产生新 variant，父 variant 的几何未被覆盖；
- 组件修复测试保留未受影响部件。

缺口：没有在同一新 variant 内放两个对象，编辑其中一个，再逐字段断言另一个不变。该缺口不影响本轮已观察到的父版本保护结论，但不能声称“多对象非目标保护已完整验证”。

---

## 8. 回归与冻结对照

### 8.1 测试提交 CI

测试提交 `870c08f` 的远端 CI run `46619509683` 已完成，9/9 job 成功：

| job | 结果 |
|---|---|
| import-check (3.13) | success |
| flutter-auth-gate | success |
| security-isolation | success |
| cad-acceptance-gate | success |
| manual-collection | success |
| collect-audit | success |
| native-cad-gate | success |
| offline-mock-regression | success |
| report-diff | success |

CI：`https://github.com/CYG66/xikao1_-app/actions/runs/46619509683`

本阶段分支只新增测试与文档，未修改生产代码。正式 main 的冻结回归仍是：

`9 failed / 2532 passed / 36 skipped / 62 subtests passed`

- 失败集合与 Phase 4 冻结基线逐项一致；
- `new_failures=0`；
- 原容差未降低；
- Phase 4 旋转语义未退化（本轮未改生产代码）。

本阶段新增的 6 个 E2E 测试不计入上述冻结数字；它们的结果单独记录在 `results/`。因此不能把“main 全量 2532 passed”与本阶段 27/28 passed 混为同一个口径。

---

## 9. 证据文件

| 文件 | 内容 |
|---|---|
| `results/e2e_default_final.txt` / `.xml` | 默认配置组合套件：27 passed, 1 skipped, 1 xfailed |
| `results/e2e_b4_native_final.txt` / `.xml` | B4 配置组合套件：28 passed, 1 xfailed |
| `results/e2e_defect_detail.txt` | 复合非法计划的 xfail 摘要 |
| `results/e2e_defect_runxfail.txt` | 去掉 xfail 后的真实断言失败：`error_code=None` |
| `results/routing_probe_local.json` | 本地无模型路由探针 |
| `results/deterministic_route_probe.txt` | `route_intent` 规则初判 |
| `results/summary.json` | 机器可读结果汇总 |
| `coverage_matrix.csv` | 11 项能力矩阵 |
| `failure_classification.csv` | 失败分类 |
| `production_call_graph.md` | 生产调用图与行号 |

---

## 10. 审计纪律与偏差

1. 所有纳入证据的 E2E 测试均在 `robot_agent.mode='local'`、`api_keys={}` 下执行，结构化模型响应由夹具注入；没有使用真实模型 live/replay/worker。
2. 在编写路由说明时，一次独立探针在未显式关闭已配置 `deepseek` 的情况下调用了 `resolve_intent`，触发了一次 `model_review`。该探针没有产生几何、候选、验收或交付结果，未纳入本报告任何结论；其输出文件已删除。后续路由证据改用 `mode=local`、`api_keys={}` 的独立进程重新采集。该偏差不改变 E2E 测试结果，但必须记录。
3. 未接触独立保留集、Oracle 或答案；未启动 Phase 5 SQLite 迁移；未激活 OCP。
4. 未新增按题目定制的专用生成器；未修改生产默认值。

---

## 11. 最终状态

`CORE_E2E_OFFLINE_AUDITED / PRODUCTION_CHAIN_EVIDENCE_READY / MODEL_FROZEN / WAIT_MASTER_REVIEW / DEPLOY_NO_GO`

- `CORE_E2E_OFFLINE_AUDITED`：主链路已按真实生产入口完成离线审计，证据已落盘。
- `PRODUCTION_CHAIN_EVIDENCE_READY`：调用图、覆盖矩阵、配置对照、失败分类和 JUnit/终端证据齐全。
- `MODEL_FROZEN`：未改模型、未改生产默认值。
- `WAIT_MASTER_REVIEW`：B1、B2、B3、B4 待主控裁决。
- `DEPLOY_NO_GO`：复合非法计划无明确失败码，且本地规则路由存在入口缺口，不能部署。
