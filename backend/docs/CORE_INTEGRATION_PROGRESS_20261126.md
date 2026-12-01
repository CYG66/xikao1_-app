# 主体整合执行记录

2026-11-28规划/旧需求/圆组联合批次：15文件306 passed、10子测试passed，118.46秒，`.local-dev/planning-legacy-circle-navigation-final-rla6lga6/pytest.log`。规划2条旧测试改用真实接受的编辑子版本，保留合法通过与几何/对象图篡改拒绝；旧爱心测试核验就绪检查不临时推断需求、实际补参持久化、模型不可用不产生候选且可重试。三条已观察测试失败在当前合同下收口，不把合同迁移算作新增生产能力。

现有圆组验收器补记普通双圆库存声明，修复前3个等价表达都partial，修复后均完成正式解释、验收、保存和重载，尺寸与原文约束仍独立检查；额外圆、镜架横梁或错误尺寸不获完整覆盖。原双圆项目在补充明确两个圆的半径后可正式交付，未补充的版本仍草稿。没有新生成器或第二验收器。

同批发现并纠正上批数量恢复的范围回归：普通继续优化旧版本时应保留当前确认数量；仅已验证历史导航显式启用无数量声明版本的实例数恢复。最终同时覆盖两者及冻结上下文、连续编辑和规划来源。当前20条历史失败集合无未处理测试条目，但全库此前中断未完成、旧爱心模型依赖与真实模型泛化成绩仍分别保留；详见当前剩余清单顶部，不宣称全项目问题清零。

2026-11-28会话/版本/补参联合批次完成：13文件231 passed、5子测试passed，156.77秒，`.local-dev/conversation-version-followup-unified-odgea8ks/pytest.log`。修改仅在现有HTTP准备及项目历史导航内：新建不因选区被强制改编辑；解析出的图纸引用不再被原消息覆盖；切换完整实例父版本恢复数量。生产生成/实际编辑的版本替换测试中无证明的基图和子版本；坐标单位补参实际验收、保存、重载通过。两个HTTP问题的修改前逻辑恢复对照均失败，当前通过；数量问题由真实导航复现后修复。

前次17条测试失败中，本批14条已复验通过，含旧mock/合同迁移，不能当成14项生产能力提升。剩余3条为规划版本验证2条、旧爱心恢复1条。复合双圆确认保留几何但来源覆盖仍unknown，明确维持待复核草稿。所有原失败日志保留，当前逐项状态在同回归目录remaining-failures.current.json。没有新增生成器、保存器、历史导航实现或防御框架；未改旧目录、未调用真实模型/设备、未上传GitHub。

本批扩展核验收尾：2965 passed、20 failed、4 skipped、68子测试passed，565.02秒，达到20失败停止；不是全量完成。随后关闭其中3项明确的合同测试差异，补充52 passed（2.87秒）。尚有17项待核验，按会话10、规划存储2、需求补参3、旧模板1、新建项目优先1分组，详见REMAINING_INTEGRATION_INVENTORY_20261127.md顶部当前清单。保留全部原失败日志，不宣称扩展运行已变为通过。

2026-11-28入口与交付合同核验：扩展离线回归在第10个失败处停止（1217通过、10失败、4跳过、28子测试通过；127.73秒，`.local-dev/core-integration-expanded-audit-y18niu7i/pytest.log`），不能当作全库完成成绩。已修复验收汇总的一处实际错误：没有试算几何时，即使结构/组合报告passed，也不能清除预检待复核状态；有实际几何的既有正式链仍可按独立报告收敛。

同批迁移测试入口：反事实编辑基图改用生产生成与验收，不再使用无资格裸几何；候选writer使用实际解释器的构造记录，验证存储失败回滚、并发重试、外部writer已保存但读回失败。仅附父版本但没有编辑合同仍拒绝；合法编辑经现有服务执行、版本保存和重载。模型环境测试隔离BASE/ADVANCED覆盖；管理路由检查唯一注册而非固定总数；构造坐标与步骤预算断言对齐现行合同。没有新增生成器、writer或第二套验收规则。统一12文件291项全部通过，77.11秒，`.local-dev/integration-contract-drift-verified-p0is07gt/pytest.log`。包含解释器、commit、来源交付、链式编辑和真实临时存储。首次10个失败在本批相关范围内全部收口，扩展回归另行记录，不能累加成全库成绩。

日期：2026-11-26。工作目录为codex-cad-agent/backend；旧xikao/backend不修改。

## 总体顺序

1. 明确当前生产主体：已完成，见CORE_BACKEND_BOUNDARY_20261126.md。
2. 修正主体错误并统一契约：进行中，首批候选权威判定已完成。
3. 迁移重复分支：按职责逐批进行；本批资格bool与响应消费者已复用现有摘要权威函数，其他几何/身份/入口分支尚未迁移。
4. 删除被替代实现：本批已删除一份重复资格谓词，保留两个公共接口；未批量删除兼容入口、历史证据或其他模块。

## 第一批：候选共同资格与公开摘要

修改app/cad_candidate_state.py：candidate_is_accepted委托现有authoritative_acceptance_summary，移除重复判定，保留bool与summary/None两个不同输出接口。

修改app/agent_response_builder.py：响应消费者复用同一摘要权威；存在候选但顶层/嵌套证据冲突、只有legacy嵌套通过或缺资格证据时，公开摘要为review_required；无候选但source报告failed也不能保留乐观passed。

保持正常候选资格、独立解释摘要及非CAD响应既有合同。已接受候选的单个partial子报告不会覆盖完整验收；当前失败修复仍保留原有降级行为，未改成隐藏历史合法候选。

测试增加在tests/test_agent_acceptance_response.py，覆盖冲突/legacy/缺证据、工具结果递归、无候选失败来源、输入不变与归一化幂等。存储正例使用受控结构化模型返回，但执行真实解释器、几何/来源验收、commit、独立临时仓储及重载，不手工注入passed。

首次存储正例依赖规则解释被要求澄清，未到保存层；调整为受控结构化输出后通过，未修改规则解释器或放宽验收。

## 验证

Python3.11 test环境，scripts.local_dev.isolated_environment，禁止socket连接和urlopen，未调用真实模型/设备。

相关测试：test_agent_acceptance_response、test_authoritative_candidate_evidence、test_candidate_visibility_gate、test_candidate_save、test_source_delivery_precision，40 passed（2.31s）。

日志：`.local-dev/candidate-authority-xodrt__4/pytest.log`。

修改前文件备份：`.local-dev/candidate-authority-baseline-20261126/`。

修改前后资格与权威摘要的86组输入对照结果一致，见备份目录predicate-equivalence.json。公开摘要对不合格候选的修正是有意行为变化。

以上不是完整HTTP故障闭环、全套pytest或真实70条成绩。未宣布P15/P16问题全部关闭，历史63项失败也未因此关闭。

## 下一批

2026-11-28按用户最新策略修正通用绘图尺寸合同：tooling、construction、DrawingSegment共44个物理字段移除任意大小上限并加有限值约束；结构化编辑dx/dy/value/distance和求解center_distance同步调整；模板间距取消100米静默截断。数量、顶点、控制点、采样预算与几何/来源/正式保存门槛不变；运动演示0.1–50米标注为设备范围，未放宽。200米圆、1200米坐标、圆弧/椭圆/矩形/样条米/mm等价及真实commit/预览/回读/缩放通过；NaN/Inf、非正半径、单位换算溢出、4097顶点及采样不足仍拒绝。13文件269通过4跳过16子测试通过，53.92秒，.local-dev/drawing-size-contract-final-ahgcqtmp/pytest.log；4跳过属native依赖。21项定向检查另通过（重叠不相加）。旧200米拒绝测试替换为非正半径不得交付；自然语言零半径返回澄清也不形成候选，直接schema严格拒绝。无专用生成器、模型/设备/GitHub调用，不承诺无限数值范围或任意精度。

2026-11-28依用户明确选择保持尺寸范围：核查50米原生圆正式解释/提交保存成功，200米m表示在输出schema拒绝、mm表示在输入schema拒绝，实际正式提交均不放行。旧200米生成/分区用例拆成50米圆正式候选与重启回读正例、200米invalid+commit拒绝且仓储不产生合格版本反例；原未确认请求不声称生成。没有改schema、规则或半径上限，没有新增生成器，分区继续由独立测试覆盖。10文件194通过（18.26秒），.local-dev/supported-geometry-contract-final-k1zraghd/pytest.log。此为测试合同校准，不算几何能力扩展；无真实API/设备/GitHub调用。

2026-11-28整合后的交付合同核验：旧目录基图无资格的场景保留为反例，新增真实双篮球场生成、accepted检查、begin_design_iteration、目录显示和独立重载正例，不手工注入passed。旧矩形测试校准为草稿ready_for_design并增加实际IR解释/commit、选择与回读至ready_for_planning全流程。确认重试对无冻结字典的旧内存适配器省略execution_context=None关键字，存在真实快照时照常传递；原急停重确认测试原断言通过。9文件189通过1失败，18.56秒，.local-dev/integration-acceptance-fixtures-2980x393/pytest.log；唯一失败是200米半径圆的旧能力用例，本轮未改半径上限/生成器。该批是调用兼容与验收校正，不计作新增自然语言几何能力；无真实模型/设备/GitHub调用。

2026-11-28收口来源覆盖编排：逐分支核对后只迁移20处同构“passed完整证明记录/提升+可选未消费原文”的分支到cad_source_acceptance.record_complete_source_proof，删除重复条件块；验证器调用、顺序、实测、最终资格函数均保留，wave局部测量及final尺寸报告等不同合同不机械合并。原20分支960组状态/剩余原文/历史覆盖/已有字段对照零差异，净减少约49行函数代码。18文件最终428通过，78.58秒，.local-dev/source-coverage-integration-verified-khs6b9bb/pytest.log；原内外圆不嵌套却期待按标签绑定的测试，改为普通左/右命名正例，原场景留作反例，未改变生产拒绝。现有26项结构对账为18迁移删除、8必要保留，无未决结构候选，不意味着原86审计问题或全项目全部解决。同步deepread_summary当前摘要与证据，保留历史源快照；无新md报告、无模型/设备/GitHub调用。

2026-11-28按用户要求将DeepSeek缺省从chat改为flash：agent_service_config.DEFAULT_DEEPSEEK_MODEL统一普通/高级/CAD规划缺省、用户配置缺字段、结构化reasoner截断回退；保留显式chat/reasoner。空BASE_MODEL继承显式DEEPSEEK_MODEL，空CAD规划回落flash。配置HTTP schema增加flash，env示例及AI测试启动脚本缺省同步修改。离线验证默认请求真实payload model=flash/thinking=disabled、显式覆盖、三模型重载及截断回退/请求内记忆；6文件86通过1失败（1.87秒），.local-dev/deepseek-default-verification-zgghcfv7/pytest.log。唯一失败为既有急停重确认mock未包含execution_context=None，与模型选择无关，本轮未修改该测试或上下文合同。未真实调用DeepSeek或更改API密钥，未修改旧仓库。

2026-11-28深读条目对账与剩余收敛：按本地R/O条目、阶段2–6及外部最终duplication/capability/final_task_basis整理现有清单26项，17已迁移删除、8必要保留、1来源覆盖编排待证；原86ID索引完整保留，不当成86个待删实现。当前实测诊断试算C3=3次/1输入、C6=4次/3输入、C10=3次/3输入；接已有ConstructionEvidence请求内作用域和完整输入缓存，正式执行与commit重执行保留；成功结果深拷贝、错误不缓存、不同请求/输入不混用。新增诊断试算3测试通过。合并4份相同ID转换到geometry_catalog现有模块，旧名同函数别名保留int/bool/小数及OverflowError合同。修复阶段6记录的flash配置载入白名单漂移，读取和载入共用常量，三模型真实配置往返通过。P13-01两份同名测试体AST一致，删除先前被覆盖的一份，实际收集数不变且单测通过。扩展14文件295通过3失败16子测试通过，90.60秒，.local-dev/deepread-final-consolidation-vyok715l/pytest.log；失败逐项记录在现有清单，不放宽验收或增加大圆生成器。没有新建md、真实模型/原生/设备调用或GitHub写入。

2026-11-28按用户要求完成跨进程互斥后回归主体收敛：AgentTaskStore所有读/改/写统一_transaction，既有线程锁内使用稳定旁路.lock文件（Windows字节锁/POSIX flock），锁内重新加载JSON再比较状态并原子替换，不创建新任务框架。executing记录executor_pid，启动恢复不再中断存活进程；已退出者仍interrupted且不自动执行。两真实子进程确认同一任务仅一次执行/图纸版本，并发登记保留双方任务；新增仓储实例不误中断活跃执行者，异常退出自动释放OS锁，退出执行者恢复为interrupted。同步删除登记/transition的重复异常回滚，统一事务异常重新读取持久状态；recoverable_pending复用既有_expire_if_needed，删除第二份过期解析；暂存写失败清理.tmp。17文件239通过、15子测试通过，52.65秒，.local-dev/process-mutex-unified-final-rrs8w275/pytest.log；恢复fixture从模拟同进程重启改为真实子进程退出，整理后9项复跑通过，.local-dev/task-recovery-readable-fixture-gv21dcd0/pytest.log。现有剩余清单已更新关闭该同机共享任务文件边界；不宣称跨机器或其他仓储全面分布式一致性。未新增md/生成器或调用模型/设备/GitHub，后续回到深读职责/调用收敛。

2026-11-28三项成组收口：直接chat/chat_stream与HTTP准备复用request_context.build_execution_context及execution_context_stale_reason，新请求在入口冻结，既有任务确认不制造缺失快照；流式推进/关闭复用iterate_in_execution_scope并限制用户上下文作用域。role/semantic选择和layer_drawing_paths共用cad_import.geometry_role_and_semantic，规范语义优先、AUXILIARY保留annotation/ignored细分，legacy ANNOTATION/IGNORE归一化。任务登记/transition写盘失败回滚内存，持久化成功后才发布service.pending；确认预检/执行/验证异常共用失败终态与重放收口。16文件最终236通过、15子测试通过，28.68秒，.local-dev/three-contracts-final-regression-cakky2wy/pytest.log。先前4条直接确认失败及reference选择失败的原断言已通过；新增角色测试初期缺template_instance被原分组门槛拒绝，仅补齐合法fixture，未放宽生产门槛。

两个真实子进程独立预加载同一JSON后抢占均成功，明确复现跨进程互斥仍缺失，证据.local-dev/independent-process-claim-boundary-_7ejy0cc/boundary.json；未自动扩大为分布式仓储迁移。已在既有REMAINING_INTEGRATION_INVENTORY_20261127.md顶部更新本轮已关闭、已验证开放和未验证范围，历史结论不再充当当前缺陷。本轮未新建md报告或生成器，未调用真实模型/设备或GitHub，不宣称全库/70条/泛化率。

2026-11-28确认/重放/持久化状态机连续整合：原确认在pending锁内弹出内存动作，释放锁后才进入执行；并发请求可由持久化pending重建同一动作。现复用AgentTaskStore.transition添加可选expected_state，在同一仓储锁内比较并转换；确认/取消在策略和实时preflight前取得状态，竞争失败沿原所有权/持久化重放返回，不进入执行。持久化executing/终态覆盖残留本地动作副本，原无持久化适配保持兼容；抢占时在锁内重验过期。新增两服务对象共享同一仓储实例、陈旧缓存、批准/取消竞争、阻塞preflight、终态重放与真实DrawingVersionStore写入/重启回读，执行/版本均一次；仓储Barrier同时抢占仅一赢家，过期任务拒绝并持久化expired。8文件72通过，3.35秒，.local-dev/confirmation-state-machine-final-vnvbh4fu/pytest.log，含原冻结重试、取消权限、复合编辑交付、候选保存、项目事务和生命周期。测试早期把注册阶段preflight误用作并发等待已纠正，不改生产规则。保证范围是共享同一AgentTaskStore实例的线程/服务对象，不宣称独立进程或各自加载同一JSON的多个仓储实例已具分布式互斥。未新增状态机/保存器/md，未调用真实模型/设备或GitHub。

2026-11-28上下文/所有权生命周期连续整合：将原agent_service底部ContextVar及set/reset移至已有request_context模块，agent_service保留同名导入兼容（同一变量/函数，不新增第二上下文）。HTTP普通执行、流创建、逐次推进和关闭共用request_execution_scope，删除四份手工token/finally；流首次推进冻结route.execution_context副本，后续路由修改不能替换其原请求快照，跨worker Context仍逐段绑定/恢复，不把token跨yield持有。project_ownership的同步/流推进/流关闭共用_owner_scope；原先iterator.close在所有权作用域外，现提前关闭和关闭异常中的finally也绑定原owner，且请求owner在流开始时冻结，避免调用方修改route改变清理归属。新增跨Context推进与close异常、路由变更及真实项目存储/重启所有权核验。7文件59通过，3.27秒，.local-dev/context-scope-owner-integration-jc_2re7j/pytest.log，包含冻结确认/恢复、取消、失败生命周期、复合编辑交付、候选保存和项目事务。未放宽缺失/篡改拒绝、不新建md/生成器，未调用真实模型或设备、未上传GitHub；不宣称所有历史直接chat调用已补足冻结上下文。

2026-11-28请求主体契约连续整合：确认、run恢复、HTTP准备上下文的3份SHA校验改委托既有request_context模块中的execution_context_is_valid，删除重复字典剔除/JSON/摘要判定；HTTP保留default=str约定，确认/恢复仍严格JSON，不混同协议。损坏上下文中的不可序列化对象、循环结构、混合键、非法Unicode改返回不通过，避免未处理异常；取消分支不再提前执行可能失败的序列化。新增内存兼容任务损坏上下文的取消/执行故障注入，验证取消成功、批准失败、任务终态正确且_execute_confirmed未调用；持久化缺失/篡改、所有权、恢复/重试冻结值保持原门槛。5文件39通过，1.31秒，.local-dev/shared-context-final-5tl9zxd7/pytest.log，含流式上下文、请求失败生命周期、候选保存和项目事务回读。之前4条直接chat历史测试仍因缺冻结快照被拒绝，不以制造快照或放宽确认处理；reference选择历史差异也未冒称修复。未新建md/生成器，未调用模型/设备/GitHub。

2026-11-28主体整合批次（非语料形状扩展）：增量编辑_scale_factor与旧公共scale_factor_from_message改委托现有cad_edit_intent中的共同解析，旧公共入口通过legacy政策保留原词法范围及缩小到/小于1倍等历史语义；删除两份原解析函数体，保留薄适配，未合并中心/舍入合同不同的几何缩放接口。修改前283种语句、两入口共566对照全部一致，基线和源码备份.local-dev/scale-parser-consolidation-20261128/。全体app顶层Python函数体完全相同AST扫描仅剩约束求解/native worker的_points、_rotate，属于隔离进程职责，继续保留；不据此宣称近似重复或全部死代码清零。

同批扩展复现Windows长显示名事务临时路径过长：DrawingVersionStore._replace_file_group沿用同目录原子替换，临时/回滚路径改短事务ID+序号，不再重复目标长名；临时路径先登记再写，部分暂存写入失败也可清理；回滚文件同样登记清理。新增部分写入、替换中断、commit异常三种故障验证：原文件字节恢复、新文件不存在、临时文件清理、同目录替换均通过；原长中文名保存测试恢复通过。

扩展7文件最终107通过、5失败、14子测试通过，17.09秒，.local-dev/scale-and-save-integrated-final-y3bcjgg4/pytest.log。5失败为4条旧直接chat确认缺冻结上下文及1条旧reference选择预期；修改前同环境运行旧incremental/candidate源码已复现同组失败，另含此次已修复长名保存失败（基线6失败89通过），.local-dev/scale-entrypoint-baseline-cmsklgli/pytest.log。旧源码通过子进程内exec备份加载，未回写生产目录。未放宽上下文/角色门槛、未修改旧失败断言，不宣称全库绿色；新解析差异测试及真实候选/项目规划事务保存回读均在本批范围。仅修改新backend，未新建md或生成器、未调用真实模型/设备/GitHub。

2026-11-28约束冲突与引用保留连续批次：outline_requirements识别不闭合/不要闭合/开放曲线等否定要求，不再强制注入闭合径向合同；不同星角数量、花瓣与星形混合要求不选择第一条绑定，数字/中文等价星角计数仍一致。bind_outline_requirements仅替换当前输出及全局单轮廓的模型径向假设，其他target_ref的断言保留，避免静默删除错误引用及其约束；引用仍由原schema检查拒绝，ID冲突及重放幂等保持。扩展3文件筛选92项中91通过1失败，失败为新增测试误期望ConstructionPlanError，实际缺失引用按既有schema更早抛ValidationError/unknown_reference；仅修正测试，未改生产拒绝。最终绑定整文件12通过，3.63秒，日志.local-dev/outline-conflicts-scope-final-ugwxkjba/pytest.log；米/毫米正式候选/未测颜色草稿4项真实commit与重启回读通过，50.15秒，.local-dev/outline-reference-real-commit-zi8prufn/pytest.log。原扩展日志.local-dev/outline-conflicts-scope-references-c00uailm/pytest.log保留；范围重叠不累加为唯一总数。没有新增生成器、测量器或md，未调用真实模型/设备或上传GitHub；上述矛盾要求目前是不注入不适用合同，不宣称已提供通用澄清求解能力。

2026-11-28数量/单位/对象范围连续核验：等价表达测试复现“5个凸瓣”被多对象保护中的“5个”误挡，米/厘米/毫米3项失败；修复outline_requirements现有保护，仅排除凸瓣/波瓣特征计数，保留多个对象、内外圈拒绝，并补充中文五个及10个对象范围。无新生成或测量算法。来源轮廓回归61通过（79.34秒），.local-dev/periodic-count-scope-final-piv4x4l_/pytest.log；最终单位×3种表达及6项复合对象保护15通过（1.19秒），.local-dev/periodic-scope-final-guards-vgm0equt/pytest.log，包含前述回归重叠案例。构造绑定/星形兼容6通过（0.59秒），.local-dev/periodic-binding-compatibility-v5aclw_b/pytest.log。扩大真实保存测试到5/7周期×米/毫米×完整/未验证颜色要求，保持坐标及连接/断言容差物理等价；正式资格和草稿分流、实际commit、重启回读、输入不变均通过，同文件布局与预算拒绝一起14通过（114.35秒），.local-dev/periodic-count-units-real-commit-56d5oeaw/pytest.log。各测试运行范围单列不累加冒充唯一全量成绩。仅修改codex-cad-agent/backend，未调用真实模型/设备、未上传GitHub、未新增md。

2026-11-28周期来源覆盖衔接：核查确认既有verify_periodic_outline_source已复用独立径向测量、单对象/闭合断言及宽高实测，无需新建测量器。缺口为构造契约和覆盖消费均不识别“5瓣闭合轮廓”，且覆盖残留“整体”。提取共同PERIODIC_LOBE_PATTERN给既有两消费者，窄范围补充“瓣+闭合/封闭/轮廓”表述；尺寸消费支持整体/总前缀，仍须真实宽高实测通过。增加原文瓣数冲突拒绝，不能选第一条并消费冲突要求。5/7周期真实解释器→commit→临时存储→重启回读正例取得正式资格，带未验证颜色要求仍为草稿。3文件61通过（136.38秒），日志.local-dev/periodic-source-delivery-final-_ccdwtfo/pytest.log；独立无模型断言的7项核验通过（正确、错瓣数、错尺寸、额外对象、开放、未测等面积、冲突），日志.local-dev/periodic-source-conflict-guard-x7z_y2aw/pytest.log，两次存在覆盖重叠不相加为唯一测试数。早期导入常量放错函数造成NameError已纠正，保留失败日志，不计为业务能力缺口。未调用真实模型、未新建生成器/测量器/md或上传GitHub；不宣称任意花瓣表达或全部自然语言支持。

2026-11-28用户确认后，将共同COMPOSITE_POINT_BUDGET由500提高到1000，仍低于既有4096顶点schema；不修改0.2毫米采样精度、来源验收或自交/重复边检查。原5/7周期正反向4项构造失败已通过。旧预算固定计数测试随新合同校正（四曲线开放路径513点、每段128），心形仍检查闭合及误差；布局拒绝改为比较实际生效limit，米/毫米超预算用明确0.02毫米请求检验且仍拒绝。新增5/7瓣来源不完整的真实解释器→commit→临时项目保存→重启回读测试：几何通过且超过500点，但保留review_required，candidate_is_accepted为False；没有伪造完整覆盖。7文件最终191通过，121.86秒，日志.local-dev/composite-1000-final-qp6pjsw3/pytest.log。正式交付缺口仍为瓣数/闭合轮廓来源覆盖衔接，不能以构造成功宣布全部交付成功。本轮未新建md、生成器，未调用真实模型或上传GitHub。

上述等价单位隔离实验已完成24组：500预算8组均拒绝；1000与1500预算16组全部执行断言通过、独立误差不超过0.2毫米、真实版本序列化重载一致。1000预算5/7周期独立误差约0.098/0.196毫米，每次约2.2至2.4秒；1500预算约0.060/0.087毫米，每次约3.8至5.1秒。均未获得正式来源候选资格，不作为生产能力提升计分。

2026-11-28采样预算整合核验：三处复合路径500点策略统一引用cad_precision.COMPOSITE_POINT_BUDGET，生产仍为500，SAMPLING_MM仍为0.2。构造、布局追踪、精度回归58通过4失败，日志.local-dev/precision-consolidation-regression-airjjz92/pytest.log；失败仍为5/7周期正反向采样不足。另纠正隔离预算实验的单位转换：断言默认尺寸容差、端点连接容差须与坐标一起换算，不可把0.001米与0.001毫米当作等价要求。修正实验存于.local-dev/sampling-contract-baseline-20261127/probe-output-equivalent-units/results.json，原实验保留。通用多段线schema实际支持4096顶点，500是复合采样内部策略，先前“必需修改schema”的判断不准确。实验运行只修改子进程中的预算，不修改生产配置；独立Bernstein探测和版本序列化不等同来源完整验收或正式候选交付。

2026-11-27采样预算边界批次：核查剩余6项曲线失败。两项旧测试把请求容差.001与实际统一上限.0002强制等同、把初始采样提示强制当64点输出，已按现有SAMPLING_MM/请求更严上限及500点/实测误差合同校准；保留旧文件于.local-dev/sampling-contract-baseline-20261127/test_cad_construction.before.py。新增更严请求.0001参数，源请求保持不变，不计生成能力增益。生产拒绝证据统一补sampling_error_mm、sampling_limit_mm及plan_units，布局后拒绝同样带毫米字段；新增米/毫米预算失败对照。剩余5/7周期正反向4项继续失败，均匀500/490区间误差约.391492/.814092毫米，超过.2；复用现有sample_curve、诊断性8格初始网格的自适应对照分别需要约710/1072区间（非生产变更，不构成任意算法不可能的证明）。预算取舍通过异步问题提交用户：保持限制并明确拒绝，或另开展扩大预算性能/兼容验证；未收到回答前不改变上限。扩展最终91通过4失败，26.41s，日志.local-dev/sampling-budget-expanded-final-f54hby16/pytest.log。采样/追踪定向13项此前通过，未隐去剩余失败。未新建md或专用生成器，未调用真实API/设备/GitHub。

2026-11-27曲线采样/布局/追踪连续批次：复合路径原先只在放大前检查采样，布局放大后才失败；现在复用现有_effective_composite_samples与误差估计器，按布局放大提前收紧内部采样容差，不改曲线控制点、500点预算或SAMPLING_MM=0.2。质量记录同时保留内部容差和最终误差上限；最终布局检查继续执行。采样不足时补齐误差/限制/实际点数诊断，并保持原sampling_error_bound/limit/scale字段，避免把更早拒绝变成诊断合同回归。execution_layout_trace_v1按生产quality的真实容差重放原采样提示，保持同一采样格点，不把内部细化计数回填到最高128的请求提示；原米/毫米孤立极小值及平底区间5测试全部通过。新增米/毫米×4/8米放大、源输入不变、独立Bernstein实测最终折线距离<=0.2毫米、预算不足拒绝5测试。构造整文件扩展曾86通过7失败，其中新增诊断字段缺失已修复并复跑原断言通过；原参数容差固定值、旋转5/7周期预算不足、固定64顶点等6项未修改断言或宣称解决。最终10文件133通过，20.33s，日志.local-dev/curve-precision-final-ng4upexz/pytest.log；扩展失败原文.local-dev/curve-production-expanded-inj64hk1/pytest.log。本批不新建生成器、几何执行器或md报告；无真实API/设备/GitHub，未宣称完整来源或全库通过。

2026-11-27单位/结构化属性交接连续批次：全库扩展在25失败处停止，1196通过、4跳过、19子测试通过，126.81s，日志.local-dev/integration-next-failure-batch-cwwsegvx/pytest.log；未完成全库，不使用截断结果计算总体通过率。集中修复模型属性path_semantic被转换为角色semantic而导致DRAW/TRAVEL等合法目标匹配失败；保持canonical路径语义精确匹配，缺少标签时沿用既有role/default printing政策，TRAVEL不等同所有reference。模型目标值新增原文依据核对，防止打印请求被模型改成参考路径；合同重放和未知值拒绝测试通过。另关闭原circle_centimeters语料失败：单图元来源验收不再将半径/直径的局部单位套给裸坐标，使用已有默认米坐标或显式坐标声明；跨行声明一致生效，冲突显式单位拒绝完整覆盖。厘米/毫米/米等价场景正式commit重载、错误坐标尺度拒绝均通过。新增直径验证为独立测量边界，不扩大尚未支持直径的规则解析能力。最终13文件167通过（14.61s），日志.local-dev/units-path-batch-final-odi_ar46/pytest.log。其他全库失败（采样精度、评测trace、部分无资格fixture、配置优先级等）尚未关闭；没有改旧断言、调用真实API/设备/GitHub或新增md交付。

2026-11-27生成失败/表达一致性连续批次：确定性试算invalid且存在construction_error时，正式入口返回原校验错误与cad_construction_validation_failed，不改写为缺少新建确认，不保存错误候选或自动修改尺寸。圆/圆弧来源验收消费精确的前导“新建/创建[一张]CAD图纸”指令，避免同一完整圆请求因创建前缀丢失来源覆盖；未放宽其他未消费要求。新增三种前缀真实保存回读、超大圆校验错误、额外未核验图元拒绝覆盖测试。定向57通过（9.03s），日志.local-dev/creation-contract-error-batch-dp_darky/pytest.log。生成入口整文件及恢复链扩展107通过2失败（19.81s），日志.local-dev/generation-entry-full-file-qkuau9sl/pytest.log：保留200米圆直接交付、无合格候选矩形直接ready_for_planning的两个旧断言，未修改测试或扩大半径上限，不宣称全库通过。新增修改均用apply_patch；未调用真实API/设备/GitHub，无新增md交付。

2026-11-27布局交付连续批次：关闭停车宽度旧单场重建双场失败。定点追踪发现旧候选没有正式资格，effective_parent_variant按现有门禁排除；入口却要求重新选择不可选旧候选，导致无法继续。现在仅当存在合格候选但不唯一时要求选择；仅有无资格旧快照且未显式选中时，使用已有需求更新+generate_project_candidate重建，不把旧快照提升为编辑基图。显式指定无资格版本仍拒绝。原停车场景原断言不改即通过，重建38图元/两个篮球场/2.5米间距；新增真实磁盘重载检查正式资格、旧快照不变、类型数量不漂移、生成失败、写入失败和显式无效基图拒绝。还修复生成失败被通用需求更新成功响应覆盖，失败保留requirements_saved=True而不伪装候选已交付。布局选择性回归19通过（其余57项未运行），日志.local-dev/legacy-layout-save-batch-n7zqac9y/pytest.log；相关14文件联合回归179通过，13.57s，日志.local-dev/layout-entry-integrated-regression-l3fsj9p5/pytest.log。两个集合重叠，不相加。需求可在生成失败时保留，未宣称全项目事务回滚；无真实API/设备/GitHub，未新建md交付。旧200米圆边界和全库其他失败未据此关闭。

2026-11-27生成入口连续批次：发现_local_intent仍维护圆/矩形快捷生成器，且共同writer拒绝无证据候选后仍声称生成成功。删除两段独立生成/写入，保留入口并委托_formal_cad_construction，真实澄清和失败原样返回。原实现备份.local-dev/local-creation-migration-20261127/agent_service.before.py及removed-quick-generators.txt。新增真实正式构造/保存回读、无第二writer、澄清不冒充候选和超大圆不改多段线绕合同验证。CadCircle半径上限50000毫米未扩大；200米旧快捷场景不能宣称恢复，原先“直接成功”断言未改。另修复drawing_layout_followup被参数补全器当停车位新需求覆盖项目shape/quantity的问题，将其交给原布局handler。停车旧单场重建双场原测试仍失败（quantity已保留，spacing/正式保存未闭环），日志.local-dev/layout-followup-boundary-xvy_fo7e/pytest.log；不记场景通过。最终11文件134通过（14.28s），日志.local-dev/creation-entry-batch-regression-7ztwvrh0/pytest.log。该集合不含上述未关闭旧生成/布局断言；不是全库通过。无真实API、设备或GitHub操作，无新增md交付。

2026-11-27连续批次更新：扩展全库离线试跑，首15失败处停止（369通过，16子测试通过，47.65s），原始日志.local-dev/integration-expanded-audit-1yztnclz/pytest.log。按相关生命周期收敛修复：取消不被缺失/坏上下文阻断，确认执行仍拒绝；按需任务恢复先将UTC到期时间转换本地再去时区，沿用启动恢复政策；持久化任务终态结果重放也检查所有者。新增8组缺失/坏上下文、内存/恢复、批准/取消矩阵和取消后越权重放检查。四条恢复API正例及文件编辑确认正例补齐真实冻结上下文，保留既有严格拒绝门禁。最终联合266通过（12.07s），包括此前六条失败场景、复制/对象证明/候选身份/正式保存与失败保护。日志.local-dev/lifecycle-integration-batch-et325ce6/pytest.log。其他首批失败（大圆/布局/路由/环境/评测等）未据此关闭；全库未跑完，不宣称全库通过。以后按连贯批次推进，不逐项新建md报告。

2026-11-27第二十六批更新：回归主体整合重心，44组点提取等价对照后删除重复_points定义，保留原导入接口。23文件联合回归359通过、3子测试通过。四项任务的已落实/必要保留/未验证范围统一收口于CORE_INTEGRATION_CHECKPOINT_20261127.md，不继续扩展零散修复。

2026-11-27第二十五批更新：关闭心形partial/passed遗留失败，保留原断言并将形态局部报告恢复partial，完整来源覆盖层独立验证尺寸与剩余要求后才能正式通过。89项相关测试通过，包含正确计划正式保存回读及错尺寸/未知面积拒绝。见HEART_PARTIAL_SOURCE_HANDOFF_20261127.md。不是生成能力或真实通过率增益。

2026-11-27第二十四批更新：修复图层整理将相容的annotation+AUXILIARY降为reference的问题，复用现有映射保留实体身份，冲突仍按路径语义优先；真实图纸版本保存/回读后只选择标注。44项通过。见ROLE_LAYER_ROUNDTRIP_20261127.md。心形partial/passed定位到显式返回分支，仍单列未解决。

2026-11-27第二十三批更新：角色选择器复用导入公共映射，修复SKIP/AUXILIARY选择遗漏，保留旧别名并防止辅助与明确标注混选。扩展156通过、1失败、3子测试通过；partial/passed失败在修改前增量模块复跑仍存在，单列未关闭。见SEMANTIC_SELECTOR_INTEGRATION_20261127.md。其他入口优先级尚未宣称统一。

2026-11-27第二十二批更新：按用户新要求合批完成剩余私有清理、bounds及旧公共缩放实测对照。删除3函数1导入72行，其他函数AST一致；边界容错与预览中心缩放存在实测差异，决定保留相应入口和兼容接口。158项及3子测试通过。见PRIVATE_CLEANUP_BOUNDS_SCALE_20261127.md。

2026-11-27第二十一批更新：完成单项“删除旧复制恢复闭包并验证主体”。删除3函数2常量1无用导入，共95行；相同82项业务测试删除前后全部通过，余下函数AST一致。备份/证据见LEGACY_COPY_CLOSURE_REMOVAL_20261127.md。其他候选未删除。

2026-11-27第二十批更新：完成单项剩余重复入口/删除候选核对，确认4个无静态调用私有根节点及旧复制闭包专用依赖，共6函数2常量候选；公共缩放、bounds、角色分类待进一步对照。见REMAINING_INTEGRATION_INVENTORY_20261127.md。本轮不改生产代码、不删实现、不运行测试。下一轮优先单独删除旧复制恢复闭包并回归。

2026-11-27第十九批更新：完成单项“复合链与单步确认风险规则一致”，提取既有共同判定并删除链的重复规则；270度+3米真实服务要求确认，90度+3米仍直接正式保存。123项相关测试通过。见SHARED_CHAIN_RISK_20261127.md。下一轮核对整合清单的剩余重复入口及可删除实现。

2026-11-27第十八批更新：完成单项“复合链真实服务预览/确认/保存/重载验证”，新增五场景及重复确认幂等检查；141项相关测试通过，无生产代码修改。见CHAIN_SERVICE_DELIVERY_20261127.md。下一轮单独修复复合链未继承单步大角度旋转确认政策的问题。

2026-11-27第十七批更新：完成单项任务“复合链最终对象图与合同重放一致性”，复用现有单步执行/图演进拒绝伪造最终对象图，136项相关测试通过。见CHAIN_LOGICAL_GRAPH_DELIVERY_20261127.md。下一轮单独做真实服务预览确认保存重载集成验证。

2026-11-27第十六批更新：确认现有复合链安全操作边界，修复总目标可夹带未使用对象的范围漏洞；合同要求目标严格等于步骤并集，143项相关测试通过。见CHAIN_TARGET_UNION_INTEGRITY_20261127.md。未扩展复制类链，逐步逻辑拓扑证据仍待后续核查。

2026-11-27第十五批更新：mirror/offset/array复用现有来源执行证明并增加阵列批次；对象克隆/共享拓扑按重放映射处理，删除声明ID顺序兜底及复制类整组收养。8组修改前缺陷对照修复，254项相关验证通过，真实阵列保存重载的派生身份验证通过。见COPY_FAMILY_IDENTITY_INTEGRATION_20261127.md。下一批核对复合编辑链的逐步对象/拓扑证据。

2026-11-27第十四批更新：duplicate来源映射改为现有执行器重放验证，删除位置兜底；旧合同可通过真实重放恢复，篡改证明和外部传入对象图不可绕过仓储版本门禁。135项通过，修改前两种范围的错绑均复现并修复。见DUPLICATE_IDENTITY_REPLAY_20261127.md。下一批检查其他复制类操作的对象引用/拓扑合同。

2026-11-27第十三批更新：合并选区与实例duplicate的共同逻辑对象克隆，保留命名差异及独立拓扑/保存边界；删除两处被替代循环。修改前后20组输出一致，99项相关验证通过。见LOGICAL_CLONE_INTEGRATION_20261127.md。下一批核对来源映射证明与兼容位置回退。

2026-11-27第十二批更新：矩形/环形实例阵列复用共同选区执行，删除两份旧阵列辅助算法；参数有限性、逐份实例分组及预算保持或收紧。130项通过，真实确认、保存、重载、幂等及重合拒绝验证通过。见SHARED_ARRAY_EXECUTION_20261127.md。下一批核对逻辑对象/拓扑更新与保存入口的实际重复职责。

2026-11-27第十一批更新：实例duplicate委托共同选区复制，保留重叠/实例预算，删除重复位移和ID循环，103项通过。见SHARED_DUPLICATE_EXECUTION_20261127.md。下一批矩形/环形阵列分支迁移。

2026-11-27第十批更新：画布目标在成功绑定后不再被残留逻辑选择器覆盖，保留既有画布优先合同及共享边门禁；90项通过，真实左右对象保存重载验证通过。见CANVAS_TARGET_AUTHORITY_20261127.md。复制/阵列的几何分支尚待下一批迁移。

2026-11-27第九批更新：复制/删除对象范围及共享复制映射、声明与连续性衔接修复，90项通过，真实保存/重载与写入前OSError失败验证通过。见COPY_DELETE_GRAPH_REFRESH_20261127.md；几何复制/阵列与目标冲突仍待后续收敛。

2026-11-27第八批更新：实例mirror迁移到共同选区镜像，删除未授权平移/重合边裁剪/重复ID回退，116项通过。此前单列的对称镜像拒绝测试原断言通过，不再排除。见SHARED_MIRROR_EXECUTION_20261127.md；下一批对象bounds刷新及共享复制。

2026-11-27第七批更新：实例offset迁移到共同等距算法，删除旧缩放/半径/法向重复分支；93项通过、1项已知镜像失败单列未通过。真实图元合同编辑、保存与重载已验证，实例完整保存未宣称验证。详见SHARED_OFFSET_EXECUTION_20261127.md；下一批镜像回退。

2026-11-27第六批更新：显式方向向量与模型参数绑定共用现有计算，多轴续句与阵列份数修复，98项相关测试通过，见TRANSLATION_QUANTITY_BINDING_20261127.md。下一批实例/选区重复几何分支，先处理等距偏移。

2026-11-27第五批更新：单位共享词法与规则构造显式坐标单位已接通，米/厘米/毫米真实来源验收和存储重载通过。71项相关测试通过；扩展12项历史失败仍开放，详见SHARED_UNIT_ENTRYPOINTS_20261127.md。下一批方向/轴、多轴续句与阵列数量绑定。

2026-11-27第四批更新：异常流共享判定、普通流执行门槛、空响应恢复与timeout回退已修复；74项相关测试通过，见REQUEST_FAILURE_LIFECYCLE_20261127.md。下一批转向单位与原文参数绑定，后续继续重复几何分支迁移。

2026-11-27第三批更新：流式检查点/结果、确认重试的冻结上下文传递已修复，缺失或篡改仍拒绝。41项相关测试通过，详见FROZEN_CONTEXT_HANDOFF_20261127.md。下一批处理异常流结束、空响应与传输恢复；本轮未放宽历史resume门槛。

2026-11-27更新：第二批候选快照一致性、合法undo/redo交付及切换前历史证明已实施，见CANDIDATE_IDENTITY_NAVIGATION_20261127.md。最终相关57项通过，扩展运行发现的4项历史resume失败仍开放。下一项转向冻结上下文与异常恢复。

候选/project/variant/几何快照身份与合法历史导航，区分新建、编辑、no-op和导航；随后修上下文及异常恢复，再处理原文参数绑定与重复几何分支。按相关任务验证，不重开全库审读。当前仅完成第一批，不宣称整个整合路线已结束。

本轮未提交GitHub、未调用API/原生转换/ROS/硬件。
