# 逻辑对象克隆职责整合

日期：2026-11-27。仅修改 codex-cad-agent/backend；旧 xikao/backend 未修改。

## 判断与实施

图元选区 duplicate/mirror/offset/array 分支与实例 duplicate 分支分别维护对象深复制、identity_key、derived_from_object_id、geometry_refs、assembly 元数据与复制边界处理，存在可合并职责。

在 app/logical_topology.py 提取私有 _clone_logical_objects，两个现有分支调用它。保留两种已有命名规则：选区 .copy.<id> 后缀和实例编号/冲突避让；保留实例引用正整数归一化。共同 helper 不做对象解析、不执行几何、不授予验收资格、不写仓储。

删除被替代的两处对象克隆循环及一个无消费者的 bounds 计算。完整修改前源码备份：.local-dev/logical-topology-before-clone-merge-20261127.py。

未合并：非duplicate实例新增对象收养 _adopt_new_template_instances、选区对象克隆、_copied_topology、独立连续性检查、候选写入边界。它们并非相同输入/输出职责。原有无证明时的兼容映射行为未在本轮扩大或修正，不能宣称所有对象来源绑定已完成整合。

## 证据

修改前后20组直接对照：2种范围×正逆序×5种操作（复制、镜像、偏移、矩形阵列、环形阵列），完整对象与拓扑输出相等。

对照脚本：.local-dev/check-logical-clone-equivalence-20261127.py。
结果：.local-dev/logical-clone-equivalence-20261127.json。

新增 tests/test_logical_clone_integration.py：多副本完整对象身份/引用、实测边界、嵌套元数据隔离、图重放一致性，以及只复制部分边时不制造完整对象副本。

相关99项通过（2.50s）：新测试、logical_topology、shared_array_execution、copy_delete_graph_refresh、canvas_target_authority、shared_mirror_execution、shared_offset_execution。其中已有集成用例实际运行生成基图、服务编辑、确认、正式保存及重载；写入前OSError拒绝与旧项目状态保留仍通过。

中间新增测试暴露的是测试夹具错误：rectangle辅助函数ID为11至14；duplicate合同要求placement；现有图保留函数会填identity_key。修正夹具和完整合同后通过，未放松生产校验。

最终日志：.local-dev/logical-clone-complete-12sgk3kh/pytest.log。

Python3.11 test环境，isolated_environment隔离存储，禁止外部socket和urlopen，仅允许loopback。没有模型/API/硬件/GitHub操作；不是全库回归或70条真实复测。

## 下一步

继续核对克隆映射的来源证明与兼容回退边界，重点区分有执行证明的映射和仅按列表位置推断的映射。以正常、篡改、缺证据和重放用例确定可迁移范围，保留独立拒绝机制。
