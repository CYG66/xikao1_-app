# 剩余重复入口与可删除实现核对清单

2026-11-28当前结构状态：26项对账为18项已迁移/删除、8项必要保留、0项未决结构候选。下面候选和逐项执行顺序是历史核查记录，后续批次已回写处置，不应据此重复删除。当前验证重点转为现有入口、实际基图资格、验收汇总与保存回执的合同一致性；不代表86条原始审计问题或所有历史测试失败已经关闭。

## 2026-11-28 规划/旧需求/圆组来源联合核验后的当前状态

15文件306通过、10子测试通过，118.46秒，`.local-dev/planning-legacy-circle-navigation-final-rla6lga6/pytest.log`。前次剩余的3条测试均已在当前合同下复验：规划正例来自实际生成、编辑、验收和存储重载，篡改对象图或几何仍拒绝；旧爱心就绪检查保持只读，需求经现有补参写入后可恢复就绪，模型不可用时保留同一项目、完整原文与可重试状态，不伪造出图成功。前次20条失败的已观察集合不再有未处理测试条目；这不是完整全库重跑结果，更不是20项生产缺陷全部修复。

生产修复两处：现有圆组独立测量已证明数量、半径、圆心距和相交关系时，补记普通“两个圆”库存声明的来源覆盖，三个等价表达和不同尺寸（含半径123.4米）均经过正式解释/commit/重载；未知附加要求、额外圆和错误尺寸不升级通过。另修正上批数量恢复范围：`begin_design_iteration`默认不从无声明数量的旧候选推断并覆盖用户当前数量，只有经过历史边快照验证的撤销/重做调用显式恢复实例数。原数量保护测试在修正前实际失败，日志`.local-dev/planning-legacy-circle-final-7z8cnnnd/pytest.log`；最终同时覆盖普通继续优化与真实undo/redo。

能力边界：双圆原请求的半径归属未明确时仍为草稿；通过现有补参说明“两个圆的半径均为1米”后，同一项目能正式验收保存，未新增生成器或验收链。旧爱心自动出图仍依赖模型规划；本批只证明需求恢复和正确失败保留，不把旧辅助几何生成器接回正式链冒充交付。原始3失败基线：`.local-dev/planning-legacy-source-baseline-ejqqc248/pytest.log`；圆组3个等价表达修复前均partial：`.local-dev/circle-inventory-before-leeg091k/pytest.log`。当前逐项状态及源码哈希：`.local-dev/planning-legacy-circle-navigation-final-rla6lga6/remaining-failures.current.json`。

下一步应冻结当前源码，完成此前中断的全库离线回归，再判断尚未覆盖的实际问题；全量真实模型及留出稳定性成绩仍未更新。不再按下方历史待办重复开发。

## 历史：2026-11-28 会话/版本/补参联合核验后的3条待处理状态

13文件231通过、5子测试通过，156.77秒，`.local-dev/conversation-version-followup-unified-odgea8ks/pytest.log`。普通/流式请求、项目端点、选区、冻结上下文、连续编辑、来源绑定、解释commit、历史导航、保存回执一起验证；未调用真实模型/设备。下方历史17项中，本批涉及的14项已复验通过，含实际修复与旧测试合同迁移，不能称为修复14个生产缺陷。

实际生产修复：新建请求不会仅因带现有画布选区而强制变成编辑；会话指代解析后的图纸引用保留至普通/流式共同服务消息；撤销到没有expected_quantity字段、但全部几何均有明确实例分组的合格父版本时，恢复该版本实例数，不残留删除后的数量。两个HTTP行为以内存中恢复修改前逻辑做同输入对照，修复前失败、当前通过：`.local-dev/conversation-context-before-after-j967jr52/comparison.json`；这不是Git旧版本全量对照。

测试迁移：导航与连续编辑的基图通过生产生成，子版本经过实际编辑、验收、保存；不再裸拼子版本或注入passed。流式模板测试从mock整个服务入口改为mock供应商请求，验证已有正式构造优先执行。显式选中项目优先于记忆项目；没有显式选择时，新建不继承旧项目。非尺寸回答在模型无法形成计划时仍保留同一项目及原文；新增坐标单位补参经过正式交付和重载的正例。复合双圆确认使用真实解释器及来源证据，不用缺plan的伪ready结果。

当前仍待核验的测试失败只有前次已观察范围内的3项：`creative_projects`的规划前逻辑对象图篡改与几何漂移验证2项；`composite_templates`的旧爱心项目恢复1项。逐项状态：`.local-dev/conversation-version-followup-unified-odgea8ks/remaining-failures.current.json`。另外，双圆确认虽保留两个圆，来源覆盖仍unknown，只能保存待复核草稿；该能力边界未因测试通过而关闭。全库仍未跑完，不代表项目仅有这些问题。

## 历史：2026-11-28扩展验证后的17项待核验清单

本批12文件291项通过；扩展运行2965通过、20失败、4跳过、68子测试通过，565.02秒，在20失败处停止，并未跑完全库。日志`.local-dev/core-integration-unified-regression-z0azfk0o/pytest.log`。其中3项明确合同差异已补充修正并复验：组合验收汇总测试提供真实执行几何；截断回退期望flash；200米圆改验正式原生圆保存和重载。补充52项通过，2.87秒，`.local-dev/integration-contract-final-supplement-xei76n_c/pytest.log`。两次结果重叠，不相加计算通过率。

剩余17项是当前已观察、尚未完成根因核验的失败，不等于17个生产缺陷，也不能先归为全部旧测试。逐项ID和处置状态见`.local-dev/core-integration-unified-regression-z0azfk0o/remaining-failures.json`。

| 当前分组 | 数量 | 后续核验范围 |
|---|---:|---|
| conversation_memory | 10 | 普通/流式HTTP、创建与选区、连续编辑、纠正、undo/redo、外部切换；先证明基图资格及子版本合同，再判断生产接线 |
| creative_projects | 2 | 规划前版本/逻辑对象图验证的合法正例与篡改反例 |
| design_requirement_followup | 3 | 非尺寸补参复用项目、复合图确认；构造计划steps缺失与既有保存合同衔接 |
| composite_templates | 1 | 旧爱心项目需求恢复与现有模板构造边界 |
| stale_project_guard | 1 | 显式选中项目、记忆项目和新建意图的优先关系 |

下一批集中处理会话/项目/版本上下文及补参入口，不新造历史导航、生成器或保存器；在证明现有路径不能满足合同之前不删除兼容路径。

最新尺寸合同（替代下方历史50米范围选择）：按用户要求取消无依据的绘图尺寸上限，保留有限数值、正值/非负和资源预算。44个构造/图元/选区/补丁/编辑器物理字段，及结构化编辑位移/尺寸/中心距已调整；模板间距不再截到100米。200米圆、远处坐标、多种图元米/mm等价，正式验收/预览/保存/回读/缩放通过。运动演示的设备范围未改。13文件269通过、4跳过、16子测试通过，53.92秒，`.local-dev/drawing-size-contract-final-ahgcqtmp/pytest.log`；跳过为可选native依赖，非通过。另21项定向尺寸/溢出/资源检查通过，与前述重叠不累加。50米不再是当前绘图半径上限。

用户已选择保持现有尺寸范围。200米旧用例已校准为50米边界可通过实际解释/commit/保存/重载，以及200米明确超范围、不生成正式候选的正反例；原未确认的新建描述也不得声称已生成。现有分区测试独立运行，不用超范围圆证明分区。10文件194通过、18.26秒，`.local-dev/supported-geometry-contract-final-k1zraghd/pytest.log`。目录、草稿规划、重试及大圆旧测试的本批合同差异已收口；半径50米仍是保留的当前能力边界，不是已支持200米，也不代表全库历史问题清零。

最新交付合同核验：目录测试已拆为未验收基图不展示与真实双篮球场生成/保存/重启后目录展示的正反例；矩形测试实际走ready_for_design→真实解释/commit→designing→选择合格候选→ready_for_planning，并回读验证，取代旧的草稿直接规划断言。确认重试仅在已有dict冻结上下文时传递该可选参数，保留旧内存适配器调用兼容，不为缺快照的持久化任务制造上下文。9文件189通过、1失败（18.56秒），`.local-dev/integration-acceptance-fixtures-2980x393/pytest.log`。先前目录基图、矩形状态及急停重确认mock差异已处理；当前选定范围仅剩200米半径圆用例，属尺寸能力边界，未扩大上限或增加生成器。下文3失败为历史批次记录，不是当前未完成清单。

## 2026-11-28 深读条目逐项对账（结构整合范围）

对账来源：本地CODE_DUPLICATION_REVIEW的R1–R3/O1–O4、人工深读阶段2–6，以及归档external-phase25中的duplication_candidates、capability_call_map和final_task_basis。原zip17已归入deepread/zip17及.local-dev历史包；不将原86条审计观察、63条历史失败全部当作重复实现或全部关闭。以下按可实施职责拆项，同一原条目可对应多行；行数不是独立缺陷数。

| 原条目/职责 | 当前状态 | 当前源码证据与决定 |
|---|---|---|
| P15-01/P16-01：候选资格共同谓词 | 已迁移删除 | cad_candidate_state.candidate_is_accepted委托authoritative_acceptance_summary；response builder复用权威摘要，保留bool/summary不同输出。 |
| P16-02：visible/retained身份 | 已迁移删除 | HTTP共同候选身份与几何核对已整合；保留正常交付、no-op、导航的不同操作语义，见候选身份联合回归。 |
| O2：规则/模型目标合同 | 已迁移删除 | cad_edit_interpreter、cad_edit_intent、cad_target_resolver沿同一编辑合同传递对象名/类型/范围；不另造目标仓库。 |
| 阶段4：实例/选区duplicate | 已迁移删除 | incremental_cad分支调用cad_selected_operations.apply_selected_operation；旧复制循环及ID分配重复已移除。 |
| 阶段4：mirror/offset | 已迁移删除 | 实例复用共同选区操作；旧镜像回退及缩放冒充等距实现已删除，SHARED_MIRROR/OFFSET记录和回归保留。 |
| 阶段4：矩形/环形array | 已迁移删除 | 共同选区阵列执行，保留逐份实例对象图与数量上限，旧阵列算法已删除。 |
| 阶段5：复制对象图/来源映射 | 已迁移删除 | 共同对象克隆、复制来源重放与最终对象图核查；单步和复合链委托同一writer。 |
| 阶段5/6：旧复制恢复闭包 | 已迁移删除 | _recover_incremental_copy及两专用辅助/常量不再定义；未新增替代生成器。 |
| 阶段6：无调用私有辅助 | 已迁移删除 | _merge_design_requirements包装、_discarded_mojibake_drive_intent、_is_closed_loop均已移除，真实共同实现与设备入口保留。 |
| O1：重复_points提取 | 已迁移删除 | incremental_cad直接复用cad_target_resolver._points；两种_bounds的异常政策继续分开。 |
| 阶段5：缩放语句解析 | 已迁移删除 | cad_edit_intent.scale_factor_from_text共同实现；旧公共适配显式legacy政策，566对照不变。 |
| O4：单位/角色词法 | 已迁移删除 | cad_length_units共同单位词法；geometry_role_and_semantic供选择器与分层复用，保留canonical路径选择的精确匹配合同。 |
| 阶段2/6：空响应/流生命周期/冻结上下文 | 已迁移删除 | 公共请求作用域、快照构建/陈旧校验、普通/流式/直接调用已统一；已替换内联校验与token循环移除。 |
| R3：四份正ID转换 | 已迁移删除（本轮） | geometry_catalog.positive_geometry_id为共同实现；旧_geometry_id/_positive_id/_entity_id及agent_skills.as_id为同函数别名，三份重复函数体删除，保留bool、小数及inf原合同。 |
| P13-01：同名测试覆盖 | 已迁移删除（本轮） | 两个test_forward_distance_creates_confirmable_drive_action函数体AST完全相同；删除先前已被覆盖的一份，原实际收集的测试保留并通过，不增加测试数。 |
| 阶段6§3.4：规划模型白名单漂移 | 已迁移删除（本轮） | agent_service.CAD_PLANNING_MODELS供属性读取与_load_config复用；flash保存/重载加入实际配置往返。 |
| O1：bounds/几何缩放 | 必要保留 | 解析侧容错/执行侧报错、精确曲线/预览采样边界及缩放中心/舍入不同；保留已证明不等价的实现和旧公共兼容API。 |
| O3：构造/候选/会话引用 | 必要保留 | output_ref/object_id/geometry_refs与project/variant/会话指代分域；不将构造别名当作跨版本身份。 |
| O4及阶段3：独立来源验收/测量 | 必要保留 | cad_geometry_measurements及ConstructionEvidence已有共同事实/缓存；几何执行、来源消费、关系测量与正式资格不能互相替代。 |
| R1及外部计算候选：native/builtin | 必要保留 | worker独立进程、backend协议、角度/中心/异常与fallback各有职责；不为去除少量纯计算副本改变隔离或另设几何框架。 |
| R2/外部IO候选：SQLite/JSON及连接样板 | 必要保留 | database与agent_plan_sqlite_store确有连接样板相同，但事务、路径、初始化及业务仓储不同；本轮不为少量样板新增公共模块，更不合并仓储。 |
| 外部transport/转换候选 | 必要保留 | provider wire format、DWG↔DXF方向/产物检查/错误链分别保留；已有公共gateway/transport不重复建设。 |
| 阶段6：独立文件与候选保存 | 必要保留 | drawing_versions/drawing_commands与项目candidate writer是两个持久化域；modify_drawing现有预演、确认执行分支真实存在，不另建编辑器。 |
| 外部评测/native/vendor分类 | 必要保留 | heart版本、shadow、oracle、LibreDWG自动生成代理以及虚实设备证据各有用途，不按重复算法删除。 |
| 阶段3：来源覆盖结果编排 | 已迁移删除（本轮） | 20处同构的完整证明记录/提升及可选未消费原文保留，委托cad_source_acceptance.record_complete_source_proof；960修改前后对照无差异，净减少约49行函数代码。波形partial测量、最终尺寸报告等不同合同保留；所有验证器和正式资格计算仍独立执行。 |
| 阶段3：_trial_plan_without_assertions试算复用 | 已迁移删除（本轮） | 实际追踪C3为3次同输入，C6为4次/3个输入，C10为3次/3个输入；接现有ConstructionEvidence的请求内缓存，仅同一完整输入成功诊断可复用，输入改变/新请求重新执行，异常不缓存，最终正式执行和commit重执行不缓存。 |

本轮没有再次重开全库逐行阅读。表内26项职责对账，18项已迁移删除、8项必要保留，本表已无未决结构候选；分项可能同源，不代表26个独立缺陷或全库已经无重复。来源测量在3个实测样本已有4/6/11次缓存命中，不再另建测量缓存。原86个审计ID已在.local-dev/deepread-reconciliation-20261128/original-issue-index.json保留完整索引并校验无遗漏/重复，未批量标记关闭。模型、原生转换、设备、部署及历史评测缺陷仍归原审计账，不能据本表宣布全部解决。

来源编排收敛验证：18文件428通过（78.58秒），`.local-dev/source-coverage-integration-verified-khs6b9bb/pytest.log`；20旧分支960组对照无差异，`.local-dev/source-coverage-consolidation-20261128/comparison.json`。初次扩展426通过1失败：原命名绑定测试将不嵌套的圆称为内/外圆，违背唯一包含关系合同；普通命名正例改用左/右圆，原几何保留为内外圆标签不得覆盖实测的反例，生产规则未修改。不同状态/未消费原文的归并、正式commit/保存、额外要求草稿等回归通过，不推断全库或真实模型通过率。

本批扩展回归14文件295通过、3失败、16子测试通过（90.60秒），日志`.local-dev/deepread-final-consolidation-vyok715l/pytest.log`，不是全库。三项当前实际失败：①test_advanced_project_context_includes_active_variant_catalog的旧mock目标已纠正，但基图无正式验收资格，目录不展示；待补合法基图fixture，不能加手工passed解决。②test_large_circle_generates_preview_and_requires_partitioning请求200米半径，当前原生圆schema上限50000毫米且规则入口未交付；不为旧测试临时新建大圆生成器。③test_rectangle_request_creates_selected_creative_project要求草稿直接ready_for_planning，当前仅ready_for_design；待按正式交付/资格合同校准旧预期，不放宽生产规划门槛。三项与结构候选分列，不把报告中63项历史失败重新记作全部当前失败。此前新模型测试受本地flash配置影响，已固定其全局fallback fixture；没有改其他用户配置行为。原同名测试仍只收集1项且通过。

## 2026-11-28 本轮核验后的当前结论（优先于下方历史待办）

本轮范围为直接调用入口、角色选择契约、重复提交边界。统一回归16文件236通过、15子测试通过、28.68秒，日志`.local-dev/three-contracts-final-regression-cakky2wy/pytest.log`；不是全库pytest或真实DeepSeek评测。

后续跨进程收口：同机共享任务JSON的读/改/写已使用OS文件锁并在锁内重新读取；启动恢复按executor_pid区分存活执行者与已退出执行者。17文件239通过、15子测试通过，52.65秒，日志`.local-dev/process-mutex-unified-final-rrs8w275/pytest.log`。恢复fixture整理后9项独立复跑通过。范围不外推到跨机器或所有其他JSON仓储。

| 状态 | 项目 | 本轮证据与剩余边界 |
|---|---|---|
| 已关闭 | 4条旧直接chat确认缺冻结上下文 | 新请求的chat/chat_stream与HTTP复用同一快照构建和陈旧校验，旧4条原断言通过；不会补造已有持久化任务的缺失/损坏快照。 |
| 已关闭 | 参考线选择误含ignored+AUXILIARY | 选择与分层共用实体role/semantic解析；DRAW/TRAVEL/SKIP权威，AUXILIARY保留annotation/ignored细分，旧选择断言及矛盾标签正反例通过。 |
| 已关闭 | 注册/抢占写盘失败导致内存与磁盘不一致 | task_store登记和transition失败回滚；服务在持久化成功后才发布内存pending。注入磁盘失败、重新读取、取消重试及不执行检查通过。 |
| 已关闭 | 确认阶段异常留下执行/验证中状态 | 预检、执行、验证异常共用失败收口；终态持久化、重复确认和不重复执行反例通过。 |
| 已关闭（同机共享任务文件） | 多进程/独立任务仓储实例互斥 | 原两个进程均抢占成功的证据保留。当前真实子进程确认竞争只执行一次、写一个图纸版本；并发登记不丢任务；存活执行者不被新实例中断，退出者标记interrupted；异常退出释放OS锁。未实现跨机器分布式协调，不泛指其他仓储全部具有进程间事务。 |
| 待验证，非已证明缺陷 | 本轮范围外历史失败、全库及真实模型成绩 | 本轮未执行全库pytest与冻结源码全量API复测，不将历史清单中的旧结论直接当成当前缺陷，也不据236项推算语料或泛化通过率。 |

旧公共几何缩放仍按先前证据保留兼容合同；本轮没有新的证据支持直接删除。下方为历史记录，不再按其中的“下一项”重复实施已完成任务。

日期：2026-11-27；本轮单项核对完成。只读生产代码，没有删除或修改实现，没有运行模型/设备或上传GitHub。

依据：主体边界、整合路线、阶段25重复分类，以及当前app/tests/scripts调用搜索。没有重开全库人工审读。AST扫描app/tests Python引用，候选定义范围限定agent_service、incremental_cad、cad_project_candidates、logical_topology四个重点模块；结合rg检查脚本引用。不是全项目死代码证明。

后续状态更新：旧复制恢复闭包已完成删除（3函数、2常量及无用导入），同组82项测试前后通过，见LEGACY_COPY_CLOSURE_REMOVAL_20261127.md。下文保留核对时的历史候选依据，其余3个私有根节点仍待处理。

## 一、优先删除候选：4个私有根节点，连同2个专用辅助函数及2个常量

| 项目 | 当前定义位置 | 调用证据与决定 |
|---|---|---|
| 旧复制恢复闭包 | agent_service.py:4018–4110，_recover_incremental_copy:4073 | 根入口在app/tests/scripts只有定义，无发现调用；_parse_copy_offset:4027、_translate_copy_geometries:4042仅由该根调用；_INCREMENTAL_COPY_MARKERS、_COPY_DIRECTION_SCALE只在此闭包使用。可优先做一批删除，无需迁移一个未被调用的入口。删除前再查字符串/动态使用、备份并做相关回归。 |
| 旧需求合并包装 | agent_service.py:3855 _merge_design_requirements | 无发现对该方法的调用；其委托的agent_service_context.merge_design_requirements有cad_project_candidates等真实调用，必须保留共同实现。仅包装和随之变成无用的导入可候选删除。 |
| 废弃运动意图 | agent_service.py:4843 _discarded_mojibake_drive_intent | 无发现调用；内部会注册运动任务，不是CAD主体。独立小批清理，保留真实运动入口，不能按名称批量删除设备代码。 |
| 闭环旧辅助 | incremental_cad.py:1434 _is_closed_loop | 无发现调用。与已迁移镜像分支相关的旧拓扑辅助候选；删除后回归镜像/偏移/阵列/约束。 |

合计6个私有函数和2个常量是当前明确的优先候选，不是本轮已经删除。未发现静态引用不保证第三方反射使用不存在；不存在可靠的可直接删除整模块证据。

## 二、仍需行为对照，不能直接删除

| 候选 | 当前证据 | 下一步及保留边界 |
|---|---|---|
| 目标解析与增量编辑bounds | cad_target_resolver._bounds:453；incremental_cad._bounds:1269 | 两处均收集点并为圆/弧/椭圆扩展范围，但异常跳过政策不同。先对线、圆弧、旋转椭圆、样条、无效点做同输入对照，才能提取共用计算。保留解析侧容错合同。 |
| 旧全图缩放/缩放意图 | cad_project_candidates.scale_geometries:1098、scale_factor_from_message:1040 | app中未发现调用，tests/test_cad_project_candidates有直接导入和断言；不能冒充活跃生产主链，也不能删测试以制造无引用。先判断外部公共兼容承诺，若保留则委托现有变换；若废弃则记录公共接口迁移。其中心依赖preview采样，和单位换算_scale_geometries不是同一合同。 |
| 角色词汇/层级分类 | cad_import.classify_layer_semantic:181、classify_layer:200及schema/preview相关入口 | 阶段25列为候选；本轮只确认层分类入口，未完成全部消费者的precedence对照。仍是待核查候选，不能声称可立即合并。 |
| 主服务重复编排 | _persist_candidate_edit、单步/链式/确认分支 | 均有实际生命周期职责，使用共同writer；当前没有证据支持删掉整个入口。进一步拆分应按预览/确认/保存输入输出核对，不再写新writer。 |

## 三、已委托主体或明确应保留

- _deterministic_design_confirmation:3860是兼容适配，明确调用_formal_cad_construction；不是第二生成器。
- generate_project_candidate仍由服务恢复/用户生成入口及测试使用，不是无调用旧入口。
- prepare_new_candidate/persist_prepared_candidate仍被agent_service:3979/3993调用；后者构造解释分支调用commit，导入/legacy分支调用共同persist_candidate_variant。不能因两个分支而整体删除。
- cad_assertions、cad_edit_preview、cad_local_repair的fingerprint薄包装已委托canonical_json_hash，无需再做第二轮合并。
- geometry_diff._fingerprint使用round(...,3)及JSON字符串，原始几何证据hash拒绝NaN且保留整数/浮点编码，edit_gate语义hash仅等同整数值浮点。这些是不同协议，不能按函数名统一。
- _adopt_new_template_instances保留给无合同新增、add_template、rearrange_layout；复制类已转逐批证明，不代表这个收养函数整体无用。
- 构造bounds、显示preview bounds、语义区域bounds与独立测量不能只凭重名合并；native隔离/provider协议/独立oracle/历史评测版本/自动生成SWIG继续保留。

## 四、已完成部分的回写

候选资格公共判定；项目/版本/几何身份与合法导航；冻结上下文和异常流；共享单位；方向/数量绑定；duplicate/mirror/offset/array共同执行；复制对象克隆；来源映射重放；链目标并集、最终对象图、真实服务交付；单步/链式风险共同判定：均有逐批记录。本清单不把这些再次列为新增合并任务。

“全部入口已经统一”“全部86条问题关闭”“历史63项失败全部解决”均无证据，不能宣布。运行可靠性与全量真实成绩仍是另外任务。

## 五、建议执行顺序及每轮验收

1. 单独删除旧复制恢复闭包：备份，删除根/专用辅助/常量，清理新产生的无用导入；确认原主体调用保持，回归复制/来源/服务保存/异常恢复。不能新建替代生成器。
2. 单独清理其他无调用私有包装与辅助；设备废弃函数可单独留待非CAD清理，不占主线。
3. 单独完成目标解析/增量编辑bounds的行为差异对照，再决定共用计算。
4. 单独处理旧公共缩放兼容边界；不直接删有测试的公共API。
5. 角色分类属于后续独立核查，完整覆盖输入/优先级后才进入合并。

每轮只完成一个明确任务。删除任务须保存原实现及真实回归结果；本轮是核对任务，所以未运行测试，不产生新的通过率。

静态候选证据：.local-dev/integration-unused-static-candidates-20261127.json。
关键源码SHA256：.local-dev/integration-inventory-source-hashes-20261127.json。
行号对应本轮当前源码，后续删除会变动。


后续批次收口：剩余3个私有辅助已删除；bounds及旧公共缩放完成实测并作出保留决定，原因和对照见PRIVATE_CLEANUP_BOUNDS_SCALE_20261127.md。本文件前述待办为当时历史状态。
