# 请求异常生命周期整合

日期：2026-11-27。第四批主体整合，仅修改codex-cad-agent/backend。

## 修复、迁移与清理

1. DeepSeekTransport新增纯静态stream_finish_reason与require_stream_completion，供普通工具流和结构化流共同处理provider error与缺失finish_reason。替换结构化流中的重复错误/完成判断，不新增第二套网络读取器。
2. 普通工具流累计工具参数后必须正常stop/tool_calls完成，才到工具分发边界。EOF、无finish_reason的DONE、provider error（含finish之后）、length或content_filter均拒绝。DONE现在终止读取，尾部usage-only事件不覆盖已收到finish状态。
3. 结构化流保留length等finish返回给既有有界修复流程，不混同“传输终止”与“可以执行工具”，避免破坏现有截断重试合同。
4. _set_deepseek_socket_timeout增加可选response并向已有传输层传递，普通流刷新deadline可使用response.fp.raw._sock回退。
5. _recover_candidate_after_empty_response从后端已绑定来源或明确user_message取得raw_followup，修复未定义变量及该处坐标正则转义；缺项目不构造，已有完整项目重新进入现有_formal_cad_construction，不另造生成器或通过结果。

## 验证

新增tests/test_request_failure_lifecycle.py覆盖：工具参数完整但EOF/DONE/error/截断/过滤/late error不得分发；正常tool_calls允许到分发边界；所有分支关闭响应和连接、释放lease；结构化流同样拒绝提前终止与错误；timeout响应套接字回退；无项目空响应与已有项目正式恢复路由。

结合传输、flash兼容、structured_usage、模型策略、冻结上下文、候选身份/历史导航、可见性与摘要，共74 passed，3.07s。

日志：`.local-dev/request-lifecycle-nawgnpq6/pytest.log`。

测试在Python3.11隔离环境，transport/provider响应为替身，工具分发为记录器或不应被调用的mock；未证明真实工具保存或实际供应商行为。外网与urlopen阻断，允许Windows事件循环所需本地回环。

第一次运行的模型策略测试受隔离启动器强制DEEPSEEK_CAD_PLANNING_MODEL=flash影响；仅移除该测试环境覆盖后默认合同通过，未改生产默认或原断言。另一次扩大回归误用全socket断网，导致Windows事件循环本地通信失败；恢复既有回环允许策略后全部通过，日志保留。

## 总体状态与下一步

已沿现有主体完成候选共同判定、身份与导航、上下文和请求异常的分批修复；相应消费者迁移，重复条件删除，公共接口和必要兼容保留。整个四步路线仍在执行，不代表所有入口、算法、预算和历史问题已解决。

下一批转向原文→对象→参数合同，优先显式单位、方向数值/轴、多轴续句与数量绑定。随后收敛实例/选区重复操作，迁移验证后删除被替代算法，不提前删模块。

跨层请求/repair尝试账本、全局flash配置载入、所有供应商协议、完整HTTP异常回归及历史63项失败仍需所属任务闭环。未修改旧xikao/backend、未调用真实模型/设备、未上传GitHub。
