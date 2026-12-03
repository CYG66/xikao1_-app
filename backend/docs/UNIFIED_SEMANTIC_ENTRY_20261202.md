# 统一语义入口：现有契约对账与首轮接通

本轮范围：核对相关生产路径，接通可切换入口；没有重新全库审读，没有替换执行器、求解器、验收器或存储。不是业务通过率提升报告。

## 已有能力与调用对账

| 职责 | 现有权威实现 | 本轮处理 |
| --- | --- | --- |
| HTTP 会话、项目、版本、选区绑定 | `agent_http_service._prepare_agent_chat_context`，`request_context` | 继续使用，统一规划在绑定后进入服务；不让模型指定项目权限 |
| 同步 / 流式聊天 | `RobotAgentService.chat` / `chat_stream` | 两条入口都接入同一实验方法，默认关闭 |
| 创建解释和执行 | `StructuredConstructionInterpretation` → `CadConstructionPlan` → `interpret_construction_request` | 嵌套复用原 schema；模型计划强制进入原解释器试算，不重新运行规则生成另一份计划 |
| 创建修复与正式候选 | `_formal_cad_construction` → `commit_construction_interpretation` | 复用有限修复、全部来源验收、候选写入；规划来源及其声明随构造记录保存 |
| 模型编辑解释 | `StructuredCadInterpretation` → `parse_structured_cad_interpretation` | 原文证据、参数依据及置信度仍由原适配器校验 |
| 编辑执行与保存 | `_apply_cad_edit_commands` → `_apply_incremental_candidate_edit` → `cad.edit.v2` → 原候选写入 | 继续由后端解析目标和绑定父版本；原版本保持不变 |
| 图纸上下文 | 原模型编辑兜底中的几何摘要 | 提取为 `_cad_planning_scene`，统一入口与原兜底共用；附带版本、几何哈希、选区、逻辑对象、实例合同、来源要求和约束 |
| 语义与数学验收 | 现有 source acceptance / semantic acceptance / edit preflight | 不以统一规划的 requirement links 替代任何验收，不由模型宣布 passed |

## 本轮定位的转换边界

1. `resolve_intent` 的多个早返回可能先确定创建或编辑；实验模式延后到上下文绑定后统一规划，省去额外通用模型分类请求。
2. 旧 `_physical_action_signals` 将“移动”一律归为运动信号。实验入口仅对明确 CAD 路由中的图形移动区分领域；出现设备指令或其他物理信号仍走原链路。没有修改全局设备控制门禁。
3. 编辑模型适配器仍依赖操作关键词、原文数值、方位及有限目标 schema。统一入口尚不能消除这些语言泛化限制，不能宣称 LLM 已完全接管语义解释。
4. 现有 `cad.edit.v2` 有 2–8 步、有限操作集合的编辑链，但现有模型编辑解释 schema 不直接表达编辑链。本轮不另建链执行器，多步编辑返回澄清，后续应适配已有链契约。
5. 模型编辑解释的 `constraints` 是字典列表，结构可通过不等于组合关系有执行和验收证据。实验入口只接附加 `preserve_non_target`；单独关系操作仍用已有 `constraint` 及参数。平移同时保持相切等组合暂不接通，不能仅执行平移。原路径能力不因此被删除。
6. 图纸摘要最多 50 个对象，明确标记截断。本轮没有新增主动查询协议、视觉模型或第二套场景数据库；更大场景和主动查询仍待按真实任务验证。

## 实验入口

新增 `cad_unified_planning.UnifiedCadPlanning` 是语义封装，内嵌既有构造或编辑解释，不是新的几何 IR。原文要求以原文片段与契约字段路径关联；程序检查引用存在及字段非空，但不证明模型没有遗漏要求，也不证明链接语义正确。后续仍需独立原文验收和对照评测。

开关（启动后端之前设置，结束实验后移除）：

```powershell
$env:XLINE_CAD_SEMANTIC_ENTRY = 'unified'
& 'C:\Users\29924\Codes\codex-cad-agent\backend\start_app_test.ps1'
```

未设置或设为 `current` 时使用原入口。环境变量只对新启动的进程生效；已经运行的后端不会被这条命令切换。没有修改本地网页默认测试服务的配置，也没有重启或切换当前网页服务。

实验路径：原文及已绑定场景 → 一次结构化规划 → 原契约校验 → 原执行/验收/有限修复/保存。模型失败、字段关联无效或暂不支持的组合会明确返回，不能静默降级后只执行局部要求。新建候选不是用户最终确认，也不授权任何设备执行。

原有确认、历史导航和待确认编辑继续使用原生命周期；本轮只针对新任务接通入口。尚未证明补参恢复、全部历史会话形态或任意操作组合在新入口中等效。

## 验证与下一步

`tests/test_unified_cad_entry.py` 使用注入的模型 JSON 验证生产入口，包括同步/流式创建、HTTP 会话准备、验收与保存回读、编辑父版本与身份绑定、错误拒绝、原文保留、附加关系不被静默忽略、开关与设备隔离。

这些属于离线软件集成测试，不是实际模型生成质量，也不能代替真实 Flash 的新留出对照。下一步先冻结源码与协议，再用相同任务、预算和验收版本比较 current / unified；优先记录错误交付、正确交付、需求遗漏、调用次数与延迟。没有证据前不迁移默认入口，不删除旧解析器。

本轮相关回归第一轮 154 项通过，补充 HTTP、原文保留及组合约束边界后 158 项通过。日志与 JUnit 位于 `.local-dev/unified-entry-final-regression-28cwbs8p/`。初次统一规划声明保留为来源追踪，即使经过有限修复也不把初次字段关联视为最终验收证明。
