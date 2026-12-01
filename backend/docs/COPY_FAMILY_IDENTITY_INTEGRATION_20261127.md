# 镜像、偏移、阵列的来源身份与对象拓扑整合

日期：2026-11-27。仅修改 codex-cad-agent/backend，旧 xikao/backend 未修改。

## 已证实的衔接问题

选区分支把 sorted(selected_refs) 与声明 created_geometry_ids 逐个配对；声明顺序变化可导致子对象错绑。实例 mirror/offset/array 分支使用整组实例收养，不能完整保留原子对象的 derived_from_object_id、装配归属和共享边界。

使用本批修改前 logical_topology 源码对照：两种范围×镜像、偏移、矩形阵列、环形阵列，共8组案例，修改前正确子引用数不足，修改后全部正确。选区案例反转声明的新增ID列表；实例案例保留原始两个子对象。证据 .local-dev/copy-family-before-after-20261127.json。

## 实施

cad_selected_operations 在分配新ID前记录来源ID，阵列同时记录copy_index；incremental_cad现有execution_identity机制扩展到mirror/offset/array。临时标记在公共执行出口移除，不进入几何快照。确认重放核对来源边及阵列批次后保留操作身份。

logical_topology 的 _proven_duplicate_mapping 归并为 _proven_copy_mappings：复用既有合同解析和确定性执行器，返回逐批来源映射。旧合同可通过重放恢复；现有证明摘要、成员边或批次错误则拒绝。删除选区按声明ID位置兜底和复制类实例整组收养调用。

副本对象统一通过现有_clone_logical_objects创建；每批复制原子对象、装配归属、共享边界和内部关系。独立连续性检查根据逐批证明验证新拓扑，同时保护原对象和原共享关系。

未删除 _adopt_new_template_instances：无编辑合同、add_template、rearrange_layout等既有新增职责仍使用它。独立几何关系验收与仓储版本门禁继续保留，没有新建第二套保存逻辑。

## 数值一致性

测试发现offset原输入整数时产出整数半径，合同反序列化距离为浮点后产出浮点半径，造成400与400.0摘要差异。新偏移执行统一float距离；重放几何比较复用cad_edit_gate现有_semantic_geometry_fingerprint，仅等同数值相等的整数/浮点，不引入容差。提交证明的原始source/result摘要仍绑定实际快照，不替换历史摘要协议。1e-9半径变化仍被拒绝。

## 合同变化与边界

实例副本现在保留原对象身份派生，名称采用现有实例克隆规则。例如原对象rect-1产生rect-2/3/4，代替旧整组收养的rectangle-2/3/4；已存历史候选不改写。原test_logical_graph_adopts_array_instances更新为验证全部子对象名称、派生身份和引用数量，而非只断言存在一个被收养名称。

原位镜像不制造新对象；实例单格阵列不制造副本。图元选区单格阵列仍由既有公共合同拒绝空新增，未放松合同以制造无变化交付。

偏移或旋转若不能满足原有空间关系，仍应被独立关系检查拒绝。本轮没有增加旋转语义区域求解或自动拓扑修复能力，不能宣称所有复杂关系均支持。

## 验证

新增tests/test_copy_family_identity.py覆盖：2种范围、4种操作、缺证明旧合同与当前证明、逆序来源/声明、逐批子对象/装配归属、合同重放、临时标记清理、证明成员交换/摘要错误/批次错误、目标变化拒绝、共享边界及内部关系逐批一致性、原位镜像和单格阵列边界、数值等价及微小几何变化拒绝。

既有真实服务阵列用例加强为检查正式保存、重载后每个副本仍具来源身份；原有镜像、偏移、复制保存用例及写入失败保护继续通过。

中间失败包括：共享测试缺assembly_label的无效夹具已补齐；旧阵列测试断言依赖整组收养命名，按上述明确合同变化更新；单格图元阵列的旧合同拒绝行为保留。没有放松验收。

最终254 passed（3.79s），12个相关测试文件。日志 .local-dev/copy-family-verified-mwz5zaiv/pytest.log。
Python3.11 test、isolated_environment隔离仓储，禁止外部socket/urlopen，仅允许loopback。没有真实模型/API、设备、原生转换或GitHub操作；不是全库回归或70条复测。

修改前备份：.local-dev/incremental_cad-before-copy-proof-20261127.py、cad_selected_operations-before-copy-proof-20261127.py、logical_topology-before-copy-proof-20261127.py；原阵列测试备份 .local-dev/array-adoption-test-before-20261127.txt。

## 后续

复制类执行与对象图衔接已收敛。下一步核对复合编辑链是否逐步传递同样的逻辑对象/拓扑证据，特别是复制后继续选择副本、移动共享对象，以及中间步骤失败时的整体拒绝和保存行为。仍按现有能力迁移，不新增专用生成器。
