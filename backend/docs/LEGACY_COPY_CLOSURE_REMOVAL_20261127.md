# 单项任务：删除旧复制恢复闭包并验证主体

日期：2026-11-27；状态：完成。只修改codex-cad-agent/backend，未修改旧xikao/backend。

## 删除范围

app/agent_service.py删除_recover_incremental_copy、_parse_copy_offset、_translate_copy_geometries，及专用常量_INCREMENTAL_COPY_MARKERS、_COPY_DIRECTION_SCALE。清理删除后唯一用途消失的length_factors导入。共减少95行。

没有修改主体duplicate、候选生成、_recover_candidate_after_empty_response、目标解析、来源证明或保存门禁；没有新增替代生成器。其他私有删除候选不包含在本任务内。

## 调用与改动证据

删除前检查app/tests/scripts下Python、JSON、YAML、TOML、PowerShell、JS/TS文本引用，包括名称字符串；五个符号共10处匹配全部位于待删闭包。该结果不等于证明所有外部第三方反射均不存在。

备份目录：.local-dev/legacy-copy-removal-20261127/
- agent_service.before.py：修改前完整源码。
- removed-block.py.txt：删除代码原文。
- references.before.json：引用命中。
- removal-verification.json：删除清单、行数及修改前后SHA256；余下函数AST对照一致。

## 同组前后验证

Python3.11 test，isolated_environment隔离仓储。相同六个测试文件删除前后均82 passed。

删除前：3.13s，.local-dev/legacy-copy-before-ac6d6vcb/pytest.log。
删除后：2.67s，.local-dev/legacy-copy-after-uvm7bf2u/pytest.log。

覆盖：四方向/间距复制、实例与图元范围、重叠/数量预算拒绝、来源映射及篡改拒绝、真实规则生成基图后服务复制、正式候选保存与磁盘重载、写入前OSError原状态保护、候选保存门禁、请求失败生命周期和画布目标权威。没有新增“符号不存在”式实现镜像测试，复用现有业务回归。

两次运行禁止外部socket/urlopen，只允许loopback。未调用真实模型/API、设备、原生转换或GitHub。不是全库回归或70条真实复测；耗时差异不构成性能增益证据。

## 后续

剩余无调用私有包装/辅助另列任务；bounds和旧公共缩放仍需行为/兼容边界对照。本任务完成，不代表整个整合路线结束。
