# 镜像主体修复与实例分支迁移

日期：2026-11-27。第八批主体整合，仅新目录backend。

## 修复与清理

- 实例mirror委托已有cad_selected_operations.apply_selected_operation，保留实例数量预算、新实例分配和keep_source合同。
- 删除旧实例镜像的单独变换、重合边删除、空结果时未经授权平移一整宽/高及重复ID回退。原代码片段保存于`.local-dev/mirror-instance-replaced-20261127.txt`。
- 完全重合且保留原图的请求明确拒绝，不擅自增加平移；用户给出非重合轴时，按轴生成完整副本和新ID。
- 部分边重合时保留完整新轮廓，不能从新实例删除这些边导致轮廓开口。重合边使用不同图元身份，不等同原逻辑共享边复用。
- 替换模式复用选区路径保持原图元ID与实例身份，改变仅存在新版本；原候选历史几何不变。
- 公共入口拒绝NaN/Inf/非数值镜像轴坐标，统一缺方向和重合错误信息。

## 测试

新增test_shared_mirror_execution.py覆盖实例/图元×保留/替换、明确轴的精确反射坐标、源和非目标保护、ID唯一与预检；默认/明确中心轴重合拒绝；L形部分重合仍为完整六边闭合轮廓；坏轴拒绝；真实构造/来源验收→明确图元合同编辑服务→保存→独立仓储重载。

原TestMirror.test_mirror_vertical_keep_source的旧断言要求L形副本删去重合边后只剩四边，本批改为完整六边，并新增独立polygonize/面积断言，记录为有意语义修正，不声称旧四边期望仍成立。原test_mirror_fully_symmetric_shape_rejected的拒绝断言保持不变，本批已通过，不再排除。

最终七文件：116 passed，3.00s。包括镜像/偏移、原镜像偏移阵列约束文件、选区操作、逻辑拓扑、候选身份导航与编辑链。

日志：`.local-dev/shared-mirror-final-07o8oprp/pytest.log`。

使用Python3.11独立隔离环境，socket/urlopen禁用，无真实模型、设备、原生转换或HTTP部署。

## 边界与接续

服务存储正例使用已有明确geometry_ids合同，不伪造实例分组。实例路径验证到实际执行和预检，不扩大为所有实例HTTP操作已验证。沿用现有重合签名算法，不宣称任意曲线/样条的几何等价性已完整证明。

本批对历史test_mirror_fully_symmetric_shape_rejected形成定向失败→通过证据，其他历史失败不因此关闭，也不声称完整回归全通过。后续历史状态单独追加，原63项日志不修改。

下一批处理复制/删除后的对象bounds刷新与共享复制衔接，先修真实对象演化，再迁移重复复制分支，不删对象图或拓扑门禁。

未修改旧xikao/backend、未上传GitHub。
