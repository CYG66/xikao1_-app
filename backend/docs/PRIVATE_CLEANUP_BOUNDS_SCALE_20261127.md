# 批次收口：私有辅助清理、边界及旧公共缩放对照

日期：2026-11-27。用户要求一次完成本批三部分，均已完成。仅修改codex-cad-agent/backend，不改旧xikao/backend。

## 一、无调用私有辅助：已删除

agent_service：_merge_design_requirements包装、_discarded_mojibake_drive_intent废弃运动意图，共40行函数及1行专用导入。删除的只是无调用包装，共同agent_service_context.merge_design_requirements仍被cad_project_candidates使用。
incremental_cad：_is_closed_loop旧辅助，31行。
合计3函数、1无用导入、72行。源文件其余函数AST完全一致；未改真实运动任务入口、当前构造或编辑主体。

原前轮旧复制闭包3函数2常量95行已经删除，不重复计数。本次清理后，整合清单原列的私有候选全部已处理。

本次备份和证据 .local-dev/private-cleanup-comparison-20261127/：agent_service.before.py、incremental_cad.before.py、cleanup-evidence.json。

## 二、边界计算：完成对照，保留入口合同

对照incremental_cad._bounds与cad_target_resolver._bounds。线、圆、圆弧、旋转椭圆、二次样条、多段线、文字及空输入共8组一致；缺少y的点和无效radius两组不一致。

执行侧对缺y/坏radius分别抛KeyError/ValueError；目标解析侧跳过坏字段并保留能读取的范围。把执行器直接替换成容错版本会掩盖坏几何；把解析器替换成严格版本会改变澄清/候选筛选行为。因此本批决定保留两种入口，未强行共用bounds。

两者目前对圆弧均采用整圆包围范围，对椭圆采用保守半径；结果一致不等于它们是真实曲线紧边界。独立实测与预览边界也不能替换为它们。

可合并的未来范围仅限正常输入的点收集/数值计算，并必须通过显式容错策略保留上述差异；当前小幅共用收益不足以在本清理批次改变基础接口。该项决定为保留，并非留作未经判断的待办。

## 三、旧公共缩放：完成对照，保留兼容接口

cad_project_candidates.scale_geometries和scale_factor_from_message在app内未发现调用，在test_cad_project_candidates有直接公共导入测试；不属于当前活跃自然语言编辑链。

旧scale_geometries以preview_paths采样包围中心缩放；主体以编辑边界中心缩放，且经合同校验、目标范围和来源/保存门禁。

factor=2时：线、圆、多段线三个案例几何相等；四分之一圆弧、旋转椭圆、二次样条及文字不相等。样条旧中心依赖实际显示曲线采样，主体中心依赖控制点范围；不能只因都叫“缩放”静默替换。

额外对照factor=0、-1、21：旧公共工具直接计算；主体拒绝超出0.05至20的倍数。旧工具空输入返回[]，主体拒绝无图元。两者支持/错误政策不同。

决定：保留公共缩放和缩放语句解析作为现有兼容工具，不接入主体、不包装成正式已验收交付，也不删除对应测试。旧_scale_geometries的单位迁移用途和以中心缩放不同，继续保留。若将来移除公共接口，应另做显式废弃合同，而非以私有清理名义删除。

## 四、实测与回归

完整10组边界对照、7组有效形状缩放、坏输入及三个越界倍数结果均记录在results.json；可复现脚本compare.py。对照逐项检查源输入不变，不调用模型。

删除后158 passed、3 subtests passed（2.96s）。包含目标解析、公共缩放、镜像/偏移/阵列/约束、共同复制、复制来源重放、真实复制保存/失败保护、请求异常生命周期及复合链真实服务。
日志 .local-dev/private-cleanup-batch-5s4mah84/pytest.log。
测试在Python3.11 test、isolated_environment隔离仓储下执行，禁止外部socket/urlopen，仅允许loopback。没有真实模型/API/设备/GitHub操作。耗时及局部通过数不代表全库回归或泛化通过率。

## 五、本批结果

清理完成；边界/缩放均有实际差异证据及明确保留决定，无整模块删除或能力重建。剩余整合工作应回到有证据的生产缺陷/重复职责，如角色归一化和优先级，不能继续仅按重名扩展删除范围。
