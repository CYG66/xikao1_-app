# 阵列执行分支整合

日期：2026-11-27。仅修改 codex-cad-agent/backend。

## 变更

实例 rectangular/polar 阵列委托已有 cad_selected_operations.apply_selected_operation，共用复制、平移/旋转、图元 ID 分配和 created_geometry_ids。实例入口仅保留范围政策及副本分组适配：每批 len(selected) 个新增图元分配一个新 template_instance，保留现有实例不变。

保留：行列排序、选区包围盒中心旋转、正负非零间隔角、实例总数50上限。实例入口仍要求显式角度，图元选区仍允许缺省360/count。1行1列的既有不新增几何行为不改变。

共同入口补齐：无效模式拒绝；行列/count 不接受布尔值；间距必须有限且为正；角度必须有限且非零。共同新增图元预算100现在同时适用于实例阵列，这是相对旧实例分支的明确收紧。

确认无其他调用者后，删除 _array_rectangular_copies、_array_polar_copies 及实例内旧循环。旧实现保留在 .local-dev/array-instance-replaced-20261127.txt，未删除公共编辑入口。

## 验证

新增 tests/test_shared_array_execution.py：实例/图元两种范围，矩形/负角度环形两种模式，逆序输入、独立坐标预期、保护对象不变、ID唯一、逐份实例分组、合同重放、预检、非法参数原子拒绝、实例/图元预算。

真实服务隔离验证使用规则生成并正式保存的基图、真实任务仓储和带完整性摘要的请求上下文：预览不保存；真实 _confirm_impl 重放及预检后保存；重载候选保持正式资格；再次确认幂等。矩形2行3列、环形2份均通过。中心矩形4份旋转产生重合副本，保存门禁拒绝且项目仍只有原候选；未放松校验以取得通过。

最终相关测试130 passed（2.44s），包括新阵列测试、原镜像/偏移/阵列/约束、选区操作、共同复制、对象图刷新和画布目标测试。

日志：.local-dev/shared-array-verified-tw1h2ejf/pytest.log。

中间验证发现测试模块路径写错，修正为 app.task_store；另一个四份旋转保存失败保留为拒绝用例，并增加合法两份保存正例。没有将拒绝案例改成正式交付，也没有修改门禁。

Python3.11 test环境，isolated_environment 隔离仓储；最终运行禁止外部 socket/urlopen，仅允许本地loopback。没有真实模型、API、设备、原生转换或GitHub操作。这不是70条真实复测，也不是全库回归。

## 后续

几何 duplicate/mirror/offset/array 的实例适配均已复用共同执行；后续基于已有审读报告继续核对对应逻辑对象/拓扑更新和正式保存入口的分支，先证明职责与实际差异，再决定迁移与删除，不因名称相似删除独立验收。
