# 角色选择契约整合

日期：2026-11-27。仅修改codex-cad-agent/backend。

## 本批变更

核对schema、cad_import、agent_skills的路径角色消费者和incremental_cad的属性选择器。发现编辑端自行维护的映射与导入合同漂移：ignored仅匹配IGNORE，无法选择SKIP；reference仅匹配TRAVEL，遗漏AUXILIARY。

incremental_cad语义选择器改为使用cad_import已有ROLE_TO_PATH_SEMANTIC，删除独立的完整映射表。保留IGNORE与ANNOTATION旧标签兼容；reference兼容TRAVEL。annotation不能仅凭AUXILIARY猜测，必须有明确annotation角色或旧ANNOTATION标签；reference的语义回退不吞入明确标注。

修改使用apply_patch。没有增加生成器、角色仓库或保存入口。没有把角色匹配改写成执行资格；选择、预览准入、层级优先级、独立验收仍各自负责。未调整导入层分类政策，也未声称所有角色优先级已经统一。

## 验证

新增test_semantic_selector_contract：SKIP/IGNORE兼容、AUXILIARY/TRAVEL参考选择、标注与辅助区分、DRAW选择、非目标保护和不存在目标拒绝，源输入保持不变。

相关首轮132 passed、3 subtests passed。
扩展导入/语义分派后156 passed、1 failed、3 subtests passed。
日志：.local-dev/semantic-selector-final-kmce6yc6/pytest.log。

失败为test_semantic_dispatch_regression.py::test_recorded_profile_does_not_fall_through_to_letter_checker，期望partial、实际passed。内存加载本轮之前的incremental_cad备份复跑同一测试，仍失败；未改断言、未排除该结果。
对照日志：.local-dev/semantic-dispatch-baseline-li77tl40/pytest.log。

离线Python3.11 test、隔离仓储；主回归禁止外部socket/urlopen，只允许loopback。没有真实模型/API/设备/GitHub操作，不是全库或70条真实成绩。

## 剩余边界

layer分类、显式实体覆盖、preview对path_semantic优先的政策仍不同，不能简单合并为一个布尔角色。后续需分别核对冲突输入的优先级和保存回读；本批仅完成已证实的导入到编辑选择漂移修复。独立语义验收的partial/passed差异另行核查，不与角色映射合并修复。
