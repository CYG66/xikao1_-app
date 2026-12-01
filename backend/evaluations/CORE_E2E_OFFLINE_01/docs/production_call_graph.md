# CORE-E2E-OFFLINE-01 生产调用图

本图只记录实际源码调用，不以架构示意图替代调用证据。行号取自 `core/cad-e2e-offline-01`（base `8ab7bae`）。

## 1. 总图

```mermaid
flowchart TD
    A["客户端 POST /api/agent/chat"] --> B["routers/agent.py:289 agent_chat"]
    B --> C["agent_http_service.py:742 agent_chat"]
    C --> D["_prepare_run_step / _prepare_agent_chat_context<br/>agent_http_service.py:1107"]
    D --> E["_generate_run_result / _agent_chat<br/>agent_http_service.py:1532"]
    E --> F["agent_service.py:1001 chat"]
    F --> G["agent_service.py:1026 _chat_impl"]
    G --> H["agent_service.py:6211 resolve_intent"]
    H --> I{"意图与操作"}
    I -->|create| J["agent_service.py:2719 _run_advanced_cad_pipeline<br/>:7016 _formal_cad_construction"]
    I -->|modify| K["agent_service.py:2719 _run_advanced_cad_pipeline<br/>:8726 _apply_incremental_candidate_edit"]
    J --> L["agent_service.py:6836 _interpret_cad_construction_plan"]
    K --> L
    L --> M["cad_construction_interpreter.py:747 interpret_construction_request"]
    M --> N["确定性预校验<br/>:218 clarify_construction_request<br/>requirement_contract / coordinate_scale / semantic_requirements"]
    N -->|规则命中| O["cad.construction-plan.v1"]
    N -->|规则未命中| P["结构化模型一次调用 + 一次 JSON 修复<br/>:444-535"]
    P --> O
    O --> Q["cad_construction.py:696 execute_construction_plan"]
    Q --> R["步骤执行 :713 / 几何构造 :784<br/>自由布局 :861"]
    R --> S["约束求解 :866 solve_geometric_constraints<br/>graph 验证 :889"]
    S --> T["计划断言 :907 _run_assertions"]
    T --> U["cad_source_acceptance.py:314 verify_scoped_primitives"]
    U --> V["cad_source_acceptance.py:104 verify_final_source_contract"]
    V --> W["cad_semantic_acceptance.py:647 verify_semantic_requirements"]
    W --> X["cad_construction_commit.py:78 commit_construction_interpretation<br/>create 调用点 agent_service.py:7693"]
    K --> Y["_persist_candidate_edit<br/>agent_service.py:8350"]
    Y --> X
    X --> Z["agent_http_service.py:702 _finalize_run_result"]
    Z --> AA["agent_http_service.py:207 _bind_and_filter_candidate_visibility"]
    AA --> AB["HTTP 响应：candidate_visibility / candidate_binding / variant"]
```

## 2. 节点与证据

| 节点 | 生产入口 | 责任 | 本阶段证据 |
|---|---|---|---|
| C0 | `POST /api/agent/chat` | HTTP 边界、请求体与鉴权上下文 | `test_core_e2e_offline_01.py::_Harness.chat` 真实 `TestClient` 调用 |
| C1 | `agent_http_service.py:742` | 运行记录、会话上下文、请求作用域 | 每个 E2E 场景均产生真实 run |
| C2 | `agent_http_service.py:1107` | 读取项目、会话、选区与待处理编辑 | 创建/编辑路由上下文 |
| C3 | `agent_http_service.py:1532` | 调用 AgentService 并收口结果 | `body` 返回 `variant`、`candidate_visibility` |
| C4 | `agent_service.py:1001/1026` | Agent 主循环与高级 CAD 分支 | 真实执行 |
| C5 | `agent_service.py:6211` | 意图识别；规则优先，必要时模型复核 | 创建路径显式调用真实 `resolve_intent`；编辑路径由夹具注入选区 |
| C6 | `agent_service.py:2719` | 高级 CAD 管线入口 | 创建/编辑均经过 |
| C7 | `agent_service.py:7016` | 新建 CAD 分支 | 创建 E2E |
| C8 | `agent_service.py:8726` | 增量编辑分支 | 编辑 E2E |
| C9 | `agent_service.py:6836` | 唯一生产构造解释入口 | 模型回调只在此边界被替换 |
| C10 | `cad_construction_interpreter.py:747` | 规则、合同、坐标、语义、模型计划统一解释 | 真实解释与试算 |
| C11 | `cad_construction_interpreter.py:218` | 缺参澄清 | 澄清场景返回“请提供圆的直径” |
| C12 | `cad_construction.py:696` | 确定性几何执行、预算、断言 | 真实几何结果 |
| C13 | `cad_construction.py:866` | 约束求解；B4 graph 模式 | 原生配置下 `native_result.mode=constraint_graph` |
| C14 | `cad_source_acceptance.py:314/104` | 范围图元与最终来源合同验收 | 真实验收结论 |
| C15 | `cad_semantic_acceptance.py:647` | 用户语义要求验收 | 真实验收结论 |
| C16 | `cad_construction_commit.py:78` | 候选提交与持久化 | 真实临时存储；失败路径注入 `ConstructionCommitError` |
| C17 | `agent_http_service.py:207` | 候选可见性与绑定过滤 | 创建/编辑 `visible`；graph `draft_review` |

## 3. 分支细节

### 3.1 新建

`_formal_cad_construction` 在 `agent_service.py:7016` 进入，先调用 `_interpret_cad_construction_plan`，再执行 `interpret_construction_request` 的试算，随后走 `execute_construction_plan`、三项独立验收，最后在 `agent_service.py:7693` 调用 `commit_construction_interpretation`。

### 3.2 编辑

`_apply_incremental_candidate_edit` 在 `agent_service.py:8726` 进入，使用路由中的 `selected_project_id`、`selected_variant_id`、`drawing_selection`；候选写入 `_persist_candidate_edit`（`agent_service.py:8350`），新 variant 的 `parent_variant_id` 指向父候选。

### 3.3 未覆盖入口

`agent_chat_stream`（`routers/agent.py:335`）复用同一 `_agent_chat` 结果，但其流式封装、断线重连与前端消费未在本阶段测试。该入口列为覆盖缺口，不声称已验证。
