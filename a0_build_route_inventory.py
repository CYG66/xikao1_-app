import csv
from pathlib import Path

rows = [
    ("R01","HTTP","routers.agent_chat","backend/app/routers/agent.py:289","A","同步 HTTP 入口，转发到 agent_http_service。","无业务风险；必须与流式入口共用同一上下文。","KEEP","transport","源码"),
    ("R02","HTTP","agent_chat_stream","backend/app/agent_http_service.py:1635","A","流式 HTTP 入口，复用 prepared context。","CORE-E2E 未覆盖流式路径，行为差异不可见。","KEEP_REQUIRE_PARITY","transport","源码；CORE-E2E 记录"),
    ("R03","Context","_prepare_agent_chat_context / binding validation","backend/app/agent_http_service.py:1107-1198","A/B","校验 project / variant / selection 身份和存在性。","绑定错误必须以澄清结束，不能猜测。","KEEP","gateway","源码"),
    ("R04","Context","bound_project_edit override","backend/app/agent_http_service.py:1324-1340","C/B","已有项目+选区+variants 时强制 drawing_design/modify。","新建请求可能被历史选区强制成编辑。","SPLIT_BINDING_FROM_SEMANTICS","gateway","源码"),
    ("R05","Context","incremental edit override","backend/app/agent_http_service.py:1400-1435","C","再次用 parse_incremental_edit(_chain) 覆盖 route。","与 R04、R06 形成多重权威。","MIGRATE_TO_MODEL","gateway","源码"),
    ("R06","Service routing","route_intent","backend/app/agent_service.py:5895-6111","C","关键词/短语决定 intent family。","高置信度错误分类不触发复核。","REPLACE_WITH_LLM_FIRST_PLANNER","generator","源码；a0_route_probe.json"),
    ("R07","Service routing","route_intent / drawing operation keywords","backend/app/agent_service.py:6003-6023","C","create/modify/inspect/compare/export 由词表决定。","'裁剪'、'挪一下'、'加一个圆' 被误判。","REPLACE_WITH_TOOL_SELECTION","generator","源码；a0_route_probe.json"),
    ("R08","Service routing","_route_needs_model_review","backend/app/agent_service.py:6142-6165","C/B","决定是否允许模型复核。","复核触发条件与错误分类同源；部分错误永远不复核。","REPLACE_WITH_INDEPENDENT_RISK_GATE","gateway","源码"),
    ("R09","Service routing","_merge_route_review","backend/app/agent_service.py:10511-10618","B/C","合并模型复核，但物理动作不可被改判。","保留安全否决；语义改判仍以规则初判为锚。","KEEP_SAFETY_VETO_ONLY","gateway","源码"),
    ("R10","Service routing","resolve_intent","backend/app/agent_service.py:6211-6430","C","规则顺序 + 大量提前 return，模型最后兜底。","长尾表达先被降级，模型看不到完整任务。","REPLACE_WITH_LLM_FIRST_PLANNER","generator","源码"),
    ("R11","Service routing","_constrained_addition_followup_route","backend/app/agent_service.py:7955-7996","D","只识别矩形上下相连且外顶点在圆上的追加。","任务专用，不可泛化。","EXIT_MAIN_KEEP_AS_FIXTURE","generator","源码"),
    ("R12","Edit parsing","parse_constrained_addition","backend/app/incremental_cad.py:1028-1061","D","矩形+上下方+相连+圆上顶点同时满足才解析。","专项几何组合硬编码。","EXIT_MAIN_KEEP_AS_FIXTURE","generator","源码"),
    ("R13","Service routing","_relative_template_addition_route","backend/app/agent_service.py:10281-10311","D","只识别上下方添加篮球场/羽毛球场/车位/停车位。","模板专用。","EXIT_MAIN_TOOLIZE_TEMPLATE","generator","源码"),
    ("R14","Service routing","_drawing_layout_followup_route","backend/app/agent_service.py:8242-8279","D","只识别固定形状词的并排/间距/排列。","模板专用，且依赖历史形状词。","EXIT_MAIN_TOOLIZE_LAYOUT","generator","源码"),
    ("R15","Service routing","_design_generation_confirmation_followup_route","backend/app/agent_service.py:4187-4225","E/C","识别短确认并绑定上一轮设计问题。","应变成结构化会话状态，不应靠正则。","MIGRATE_TO_STATE_MACHINE","generator","源码"),
    ("R16","Service routing","_local_intent","backend/app/agent_service.py:4841-5147","E","旧版本地意图快速路径，含喷墨/状态/停车。","历史兼容入口，可能与新路由竞争。","COMPAT_ONLY","compat","源码"),
    ("R17","Service routing","_local_template_intent","backend/app/agent_service.py:5167-5195","D","本地模板识别快速路径。","模板专用。","TOOLIZE_AS_TEMPLATE_CATALOG","generator","源码"),
    ("R18","Hardware routing","_base_rectangular_motion_request_route","backend/app/agent_service.py:7908-7952","A/D","base 模式下由形状关键词生成方形运动。","必须与 CAD 生成分离；不得由几何描述触发设备。","KEEP_HARDWARE_ONLY","hardware_gateway","源码"),
    ("R19","Hardware routing","_base_circular_motion_request_route","backend/app/agent_service.py:7999-8032","A/D","base 模式下由半径/圆关键词生成圆周运动。","同上。","KEEP_HARDWARE_ONLY","hardware_gateway","源码"),
    ("R20","Hardware routing","_base_polygonal_motion_request_route","backend/app/agent_service.py:8035-8075","A/D","base 模式下只识别等边三角形运动。","同上。","KEEP_HARDWARE_ONLY","hardware_gateway","源码"),
    ("R21","Hardware routing","_base_motion_demo_followup_route","backend/app/agent_service.py:8078-8142","E","基础模式运动演示的 follow-up。","历史兼容。","COMPAT_ONLY","compat","源码"),
    ("R22","Hardware routing","_circular_motion_parameter_followup_route","backend/app/agent_service.py:8145-8239","E","圆周运动参数追问 follow-up。","历史兼容。","COMPAT_ONLY","compat","源码"),
    ("R23","Service routing","_affirmative_followup_route","backend/app/agent_service.py:10413-10476","E/C","识别肯定回复并续接 pending action。","应迁移为结构化会话状态。","MIGRATE_TO_STATE_MACHINE","generator","源码"),
    ("R24","Edit parsing","parse_incremental_edit_chain","backend/app/cad_edit_chain.py:32-65","C","按连接词切成 2–8 步并逐步解析。","依赖固定连接词和目标语法。","REPLACE_WITH_MODEL_PLAN","generator","源码"),
    ("R25","Edit parsing","parse_incremental_edit","backend/app/incremental_cad.py:540-1025","C","大型正则编辑解析器。","目标词/方位/操作词缺失即失败或误判。","REPLACE_WITH_MODEL_PLAN","generator","源码"),
    ("R26","Creation parsing","local_creation_objects","backend/app/cad_creation_intent.py:24-51","C/D","截取首个创建短句并按和/与/及切分。","创建动词和对象名受限。","REPLACE_WITH_MODEL_REQUIREMENT_PARSE","generator","源码"),
    ("R27","Creation parsing","has_compound_primitives","backend/app/cad_creation_intent.py:5-21","D","用对象名/形状词计数判断复合请求。","词表驱动，长尾复合请求漏判。","RETIRE","generator","源码"),
    ("R28","Creation parsing","generic_shape_words (inline)","backend/app/agent_service.py:6248-6251","C","通用形状词表。","词表外对象掉出 CAD。","RETIRE","generator","源码"),
    ("R29","Creation parsing","dimensioned_drawing_request (inline)","backend/app/agent_service.py:6252-6257","C","要求句首绘制动词+数值单位+尺寸词。","句式稍变即不触发。","RETIRE","generator","源码"),
    ("R30","Edit routing","_structured_cad_edit_fallback","backend/app/agent_service.py:6432-6598","C","规则未命中时尝试结构化编辑。","仍是规则优先的补救，不是统一入口。","MIGRATE_TO_MODEL_PLAN","generator","源码"),
    ("R31","Construction routing","_formal_cad_construction create gate","backend/app/agent_service.py:7016-7066","C","只有 create 才进入通用构造。","编辑/新建的语义被 route 固化。","UNIFY_MUTATION_ENTRY","generator","源码"),
    ("R32","Construction routing","_is_generic_cad_construction_request","backend/app/agent_service.py:6997-7014","F","先要求创建动词，随后两个分支都 return True。","后两个条件重复/不可达。","FIX_UNREACHABLE","generator","源码"),
    ("R33","Clarification","clarify_construction_request","backend/app/cad_construction_interpreter.py:218-316","C/D","固定形状词表 + 尺寸/曲线/坐标正则决定追问。","词表外图形被判缺少图形；尺寸正则不足会误判。","REPLACE_WITH_MODEL_CLARIFICATION","generator","源码"),
    ("R34","Construction","interpret_construction_request rule-first","backend/app/cad_construction_interpreter.py:747-953","C","规则计划优先，模型只在规则无法解析时调用一次。","模型不能重新理解完整任务。","INVERT_TO_LLM_FIRST","generator","源码"),
    ("R35","Construction","template_plan_from_text / template catalog","backend/app/cad_template_plan.py；backend/app/agent_skills.py:437-508","D","篮球场/羽毛球场/停车位/停车场模板。","模板专用，但可作为工具目录复用。","TOOLIZE_AS_TEMPLATE_CATALOG","generator","源码"),
    ("R36","Geometry","execute_construction_plan","backend/app/cad_construction.py:696-944","B","隔离执行构造计划，输出毫米几何。","强资产；失败不返回部分几何。","KEEP","geometry_kernel","源码；测试"),
    ("R37","Geometry","edit_candidate_geometries","backend/app/incremental_cad.py:2114-2154","B","在深拷贝上执行编辑并校验 ID 唯一。","强资产；操作集有限。","KEEP","geometry_kernel","源码；测试"),
    ("R38","Geometry","solve_geometric_constraints","backend/app/cad_constraint_solver.py:125-260","B","builtin / SolveSpace / PlaneGCS 约束求解。","强资产；仅 6 类约束。","KEEP","geometry_kernel","源码；测试"),
    ("R39","Acceptance","verify_* embedded in interpreter","backend/app/cad_construction_interpreter.py:1238-1341","B/C","同一次解释调用内做来源/语义/路径/重复验收。","不是独立验收；需求解释共享。","EXTRACT_TO_VERIFIER","verifier","源码"),
    ("R40","Acceptance","deterministic_repairs","backend/app/cad_construction_interpreter.py:1436-1518","D/B","自动修正圆弧方向、断言、径向边界。","绕过用户语义，不能进入新路径。","DISABLE_IN_NEW_PATH","verifier","源码"),
    ("R41","Transaction","commit_construction_interpretation","backend/app/cad_construction_commit.py:78-300","A/B","验证后写入、回读哈希、失败回滚。","强资产；直接复用。","KEEP","delivery_gate","源码；测试"),
    ("R42","Visibility","_bind_and_filter_candidate_visibility","backend/app/agent_http_service.py:207-338","A","验收+run/project/variant 绑定后才可见。","强资产；直接复用。","KEEP","delivery_gate","源码"),
    ("R43","Scene","resolve_cad_target","backend/app/cad_target_resolver.py:488-808","B/C","按选区/显式 ID/历史/位置解析目标。","规则化解析；需作为只读工具暴露。","KEEP_AS_READONLY_TOOL","scene","源码"),
    ("R44","Safety","_physical_action_signals","backend/app/agent_service.py:6168-6192","A","识别物理动作信号并阻止 CAD 误吞。","安全边界必须保留。","KEEP","gateway","源码"),
    ("R45","Service routing","drawing_capacity_query / cad_object_edit","backend/app/agent_service.py:5950-5966","C/D","容量查询和对象编辑的专用词表。","词表误判；应迁移到语义理解。","RETIRE","generator","源码"),
]

out = Path("backend/evaluations/SCHEME_A_A0_ARCHITECTURE/route_inventory.csv")
out.parent.mkdir(parents=True, exist_ok=True)
with out.open("w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f)
    w.writerow(["route_id","layer","entry","source","classification","current_effect","failure_mode","disposition","target_owner","evidence"])
    w.writerows(rows)

md = ["| ID | 层 | 入口 | 分类 | 处置 | 主要失败模式 |","|---|---|---|---|---|---|"]
for r in rows:
    md.append(f"| {r[0]} | {r[1]} | `{r[2]}` | {r[4]} | {r[7]} | {r[6]} |")
Path("route_table.md").write_text("\n".join(md), encoding="utf-8")
print(len(rows))
