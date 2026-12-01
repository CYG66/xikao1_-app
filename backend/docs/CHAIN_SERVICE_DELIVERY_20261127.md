# 单项任务：复合链服务交付集成验证

日期：2026-11-27；状态：完成。仅修改codex-cad-agent/backend的测试和文档；本任务未修改生产代码。

## 入口与范围

新增tests/test_chain_service_delivery.py。使用真实规则解释器生成矩形、正式commit基图、真实CreativeProjectStore/AgentTaskStore、合法请求上下文摘要、_apply_incremental_candidate_chain预览、_confirm_impl确认、既有仓储版本门禁以及磁盘重载。两步合同为绕组合中心逆时针270度，再向右移动11米；后一步触发现有高风险确认政策。

没有模拟验收passed、预检ready或写入成功；只替换仓储获取为临时真实仓储，并按场景注入明确故障。复合步骤由测试提供，未验证模型规划或自然语言路由解析；这是实际服务方法集成，不是HTTP端到端测试。

## 五项验收

1. 正常：预览不新增候选；确认后新增一个候选，重载几何与合同重放一致，candidate_is_accepted为真，revision_contract为verified且内含chain合同。
2. 取消：不写候选，重载项目完全不变。
3. 篡改：修改持久化任务的预览摘要，确认拒绝，项目不变。
4. 伪造图：在服务对象演进边界注入未声明的对象标签，真实仓储版本门禁拒绝，项目不变。
5. 存储失败：写入前注入OSError，报告失败，重载项目不变。

五种场景均再次确认，必须返回幂等结果且项目不再变化。OSError测试不证明任意写入中途故障的事务回滚。

## 验证结果

141项相关测试通过（3.83s），包含上述五种场景和前轮链对象图、目标并集、链执行、拓扑、复制类来源、阵列及复制写入失败测试。
日志：.local-dev/chain-service-final-jkn3kqj2/pytest.log。
Python3.11 test、isolated_environment隔离仓储。最终运行禁止外部socket/urlopen，仅允许loopback。未使用真实模型/API/设备/原生转换或GitHub。

中间测试补齐明确旋转中心，修正合同位于revision_contract.edit_contract的断言；未为测试放松门禁。

## 明确后续任务

独立修复“复合链与单步高风险判定不一致”：单步旋转大于180度需确认，现有chain风险分支只汇总大平移和高倍缩放，270度旋转加3米平移直接保存。该行为本轮已观察，未合并到本验证任务中修改。下一轮应复用现有风险规则，验证正反例及真实服务确认行为。
