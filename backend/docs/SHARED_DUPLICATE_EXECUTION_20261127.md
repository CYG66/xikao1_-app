# 实例复制几何分支迁移

日期：2026-11-27。第十一批主体整合，仅codex-cad-agent/backend。

## 修复、迁移与清理

- 实例duplicate改为调用既有cad_selected_operations.apply_selected_operation，共用复制位移、gap尺寸换算、新图元ID分配、源ID标记与创建预算。
- 实例适配保留50实例上限和新实例号分配；明确传入reject_duplicate_overlap=True，保留旧实例复制对包络重叠的拒绝。图元选区默认不强加该实例政策，保持原语义。
- 共同入口增加非有限距离拒绝，避免NaN/Inf到达几何计算。
- 删除旧实例分支重复dx/dy换算、逐图元ID分配与复制平移循环；原片段保存于`.local-dev/duplicate-instance-replaced-20261127.txt`。
- execution_identity仍由原公共edit_candidate_geometries产生；迁移后的图元顺序按ID稳定排列，后续逻辑对象复制使用已核对的源→副本映射，不依赖旧数组顺序。

## 验证

新增test_shared_duplicate_execution.py：四方向×offset/gap×实例/图元，独立边界坐标、原图保持、新ID唯一、每条来源边对应关系、真实preflight、命令序列化重放与operation identity稳定；零/负/NaN/Inf拒绝；两作用域重叠政策区别；49→50允许、50→51拒绝；超过100新增图元共同预算拒绝。

同时执行既有复制稳定ID、重叠拒绝、复制后指代用例，以及共享拓扑、图元复制真实保存/回读与写入前故障拒绝、偏移/镜像和画布目标权威相关回归。

最终103 passed，2.69s。

日志：`.local-dev/shared-duplicate-ii5sn0jb/pytest.log`。

Python3.11隔离环境，socket/urlopen阻断，没有真实模型/原生转换/硬件调用。真实保存正例为明确图元合同；实例迁移验证包括实际执行、合同重放、拓扑/引用，不扩大为所有实例HTTP保存链验证。

## 行为边界

共用新增图元100预算现在也约束实例复制；这属于与现有选区合同收敛的明确变化，不声称与旧无该检查的实例分支完全等价。不能为迁移而放松预算。保留两个目标作用域和必要适配，不将所有instance变成geometry合同。

阵列仍有实例与选区的独立编排，尚未迁移；下一批按相同方法收敛矩形/环形阵列的几何复制和ID分配，保留份数、间距、组中心、实例数量及失败语义。历史问题不因此全部关闭。

未修改旧xikao/backend、未上传GitHub。
