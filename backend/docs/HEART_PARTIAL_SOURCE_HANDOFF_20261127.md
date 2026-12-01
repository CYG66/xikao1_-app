# 心形局部验收与完整来源覆盖的等级衔接

日期：2026-11-27。仅修改codex-cad-agent/backend。

## 根因与决定

遗留测试要求partial、实际passed的差异来自cad_semantic_acceptance对heart_outline_features的专门升级。该分支验证轮廓有效性、双瓣、中央凹口、下尖点及按需对称/平滑，但没有独立核对原文宽高。缩小宽度仍可通过这些归一化形态检查，不能将该报告解释成完整原文验收。

因此保留原测试的partial期望，修复生产返回，而非提高测试期望以消除失败。

## 修改

心形形态报告保持partial，已测量子检查仍passed。cad_semantic_source_coverage仅为这一已知coverage、partial且无需复核的报告开放后续完整覆盖校验；仍要求全部子检查passed，并继续执行既有宽高、中心、未消费原文和其他限制检查。其他partial或unknown配置不能因此取得完整覆盖。

未新增心形生成器，没有降低形态、尺寸、完整来源或正式保存门禁。其他已有语义配置的判定保持。

## 验证

保留原语义分派回归断言。新增：记录几何宽度减半后形态partial、完整来源不能complete；正确记录计划通过真实解释、正式commit及仓储重载后保持正式资格；添加未核验面积不能取得passed。

89 passed，33.10s。覆盖语义分派、remaining_source_binding、measured_semantic_source_handoff及角色保存回读。原先单列的语义分派失败在本范围内关闭，不代表其他历史失败全部解决。

日志：.local-dev/heart-partial-contract-1_zublj4/pytest.log。

Python3.11 test、隔离仓储，禁止外部socket/urlopen，仅允许loopback。模型输出由已记录计划提供，未调用真实模型/API；未操作设备、GitHub。不是全库或70条真实复测。

## 边界

本次修复是验收层职责和证据等级衔接，不是新增几何生成能力，也不应计作真实语料通过率提升。整体整合仍需通过更广泛离线回归与后续冻结评估核查。
