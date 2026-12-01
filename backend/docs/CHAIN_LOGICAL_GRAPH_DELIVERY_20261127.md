# 任务：复合链最终对象图与重放结果一致性

日期：2026-11-27；状态：本任务完成。仅修改codex-cad-agent/backend。

## 问题与修复

此前chain仅在最终几何上刷新对象边界，没有从各步骤推导最终对象图。连续性检查允许目标对象变化，因此调用方传入的目标对象名称、引用或拓扑关系可能超出实际合同效果。

在logical_topology复用现有replay_cad_edit_chain、cad_edit_contract_to_edit、edit_candidate_geometries和evolve_logical_graph_for_edit，逐步推导最终对象与拓扑。链合同及几何不一致时不返回部分对象图。最终连续性检查将提交的对象图与推导结果比较，失败报告chain_logical_graph_mismatch。

没有新增几何算法、保存入口或复制类链能力；现有安全操作及2至8步限制保持。单步对象更新负责语义转换，独立图校验及最终几何/关系验收继续保留。允许中间暂时破坏最终空间关系，避免误拒绝依次移动相邻对象。

## 验收

新增tests/test_chain_logical_graph_delivery.py：合法最终边界、保护对象及源输入不变；目标名称/引用/边界/关系篡改；实际几何与合同不一致；第二步失败不交付第一步部分结果；合法中间关系变化最终恢复。

136项相关测试通过，3.17s。包含既有编辑链、目标并集、逻辑拓扑、复制类来源、真实阵列保存及写入失败保护测试。
日志：.local-dev/chain-graph-final-8twytipj/pytest.log。
修改前源码：.local-dev/logical_topology-before-chain-graph-20261127.py。

Python3.11 test、隔离仓储，无真实模型/API/设备/GitHub操作。新用例验证到版本合同及对象连续性门禁；本轮未新增完整HTTP复合编辑保存测试，也不宣称全库回归或70条成绩。推导增加有界本地重放开销，尚无性能基准。

## 下一轮任务

单独完成复合链真实服务的预览、确认、正式保存与重载集成验证，覆盖非法对象图拒绝且项目不变。不要将该集成任务与本轮完成的合同门禁混为一谈。
