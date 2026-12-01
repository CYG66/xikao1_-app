# 冻结请求上下文传递修复

日期：2026-11-27。第三批主体可靠性工作；仅修改codex-cad-agent/backend，不修改旧目录。

## 修改

- 流式result附带准备阶段route中的冻结execution_context，pending_action回执也携带其快照；复制event避免修改上游字典。
- 流式result_generated检查点保留execution_context和prepared_context，不再用缺少原始上下文的结果覆盖准备检查点。外层使用已准备route快照，不依赖provider返回该字段。
- 流式异常终态也携带原始上下文，便于后续诊断与按既有恢复规则处理。
- _register_pending增加内部可选execution_context；确认重试显式传入已经校验的原任务上下文，不从当前无关ContextVar重新取得。默认入口仍使用当前请求快照。
- 相同工具/参数的pending去重增加上下文一致性条件，避免不同冻结请求被合并为同一待确认任务。
- resume的缺失与哈希校验、confirm的完整性门禁保持不变，没有从新请求猜补旧上下文。

## 验证

新增tests/test_frozen_context_handoff.py：

1. 实际流式适配器接收受控上游结果，在真实result_generated检查点之后注入中断；检查原始上下文与准备快照。
2. 重新实例化真实AgentRunStore，从持久化检查点恢复，禁止重新准备/执行，确认仅finalize且上下文一致。
3. 缺失/篡改快照均拒绝恢复，执行函数不调用。
4. 确认在模拟控制权不可用时创建重试，当前另有无关请求上下文也不能覆盖原任务；连续重试保留快照，设备执行函数始终禁止。

与候选身份/导航、可见性和公开摘要测试一起执行：41 passed，2.89s。

日志：`.local-dev/frozen-context-bcpgxqdl/pytest.log`。

使用Python3.11独立test环境、真实临时run/task存储；允许Windows事件循环内部回环连接，阻断外部socket及urlopen。上游返回由替身提供，无真实模型、设备或部署调用。不是完整流式HTTP故障注入或全套回归。

## 未完成边界

历史4项resume用例未因此改断言或关闭：其缺少合法冻结快照的输入仍需独立归类，不能为了通过去掉恢复门槛。其余历史63项仍按原任务逐项闭环。

本批处理上下文创建与传递，不包含普通工具流EOF/error协议判定、空响应raw_followup、传输超时包装、flash配置或跨层重试账本。这些留给下一批请求异常生命周期修复。

未上传GitHub、未使用原生转换或硬件。
