# 候选身份一致性与历史导航交付修复

日期：2026-11-27。只修改codex-cad-agent/backend；旧目录未修改。接续CORE_INTEGRATION_PROGRESS_20261126.md第二批。

## 修改

1. cad_candidate_state增加candidate_snapshot_matches，对候选ID、父版本、创建时间、实际几何、逻辑对象、拓扑与顶层/记录验收证据作同口径比较，畸形或非有限JSON内容拒绝。
2. HTTP可见性要求项目ID一致、项目快照内唯一版本条目与响应候选相符。相同ID不同几何、父版本或验收证据、重复条目不再仅凭ID放行；no-op复用此检查。普通结果核对的是响应携带的项目快照，不宣称所有普通响应已独立重新读取仓储。
3. 历史导航单独重算证明：当前运行用户消息须为同一undo/redo操作，项目与可选来源绑定一致，真实仓储活动版本为目标；重读父子版本，检查revision身份和前后两端几何快照。满足后仅豁免“本轮新建”及普通新候选父版本条件，候选资格及项目/几何身份保护保留。
4. 导航成功保留visible与candidate_binding兼容接口，额外提供history_binding；伪造标志无效。拒绝时清除旧候选/历史/来源绑定。
5. _navigate_cad_candidate先核对历史两端与revision再切换活动版本。缺少历史证明或任一端损坏时拒绝，不先修改状态再回滚。

## 测试与结果

新增test_candidate_identity_navigation.py：实际确定性构造验收、真实临时项目/会话/run存储，经agent_chat完成undo/redo，独立重载后几何和活动版本一致，无新增候选，run完成；禁止模型分支调用。负例覆盖同ID异几何/父版本/项目/证据、重复条目、伪造导航、错误来源/目标、损坏revision、父或子快照损坏及无证明的旧候选。

原草稿测试仅更新响应候选但没有同步其项目快照，本轮补齐同一快照夹具，不删除断言或降低资格门槛。

最终相关七个文件57 passed，3.43s，日志 `.local-dev/candidate-identity-final-vqml2ezx/pytest.log`。临时隔离环境，阻断socket连接与urlopen，无真实API或设备。

扩展八文件运行曾为60 passed、4 failed；四个resume测试与原历史失败清单同名，仍开放。最初HTTP测试因全socket拦截误伤Windows异步自通信失败；调整为只允许回环、禁止外网后，最终修改前的扩展选择运行62 passed、4 deselected，日志 `.local-dev/candidate-identity-yfi4v44k/pytest.log`。4项resume不作为通过项，未修改其断言来消除失败。之后补强导航两端验证，最终七文件重新通过57项。

## 边界

本轮证明真实离线业务函数与真实隔离存储的导航交付，不是部署HTTP、并发事务、真实模型或设备验收。普通候选从仓储写入到响应的全面原子性、同步/流式上下文恢复仍属后续任务。缺revision的legacy历史导航现在明确拒绝，不制造快照证明。没有宣告历史63项失败全部关闭。

未上传GitHub、未调用原生转换或硬件。下一项为冻结上下文、确认/恢复与异常流生命周期。
