# 画布目标权威与残留选择器修复

日期：2026-11-27。第十批主体整合，仅codex-cad-agent/backend。

## 既有合同与修复

当前代码注释及test_route_selection_overrides_model_target、test_group_selection_overrides_conflicting_spoken_instance等已经约定有效画布选区优先。本批保留该合同，不自行改为所有文字冲突一律澄清。纠正的是绑定后残留logical_object_selector再次解析并覆盖画布，而非新增选择优先级。

- _bind_incremental_selection在副本中执行现有选区绑定，仅完全验证成功才更新命令；错误不再部分清除原字段。
- 成功绑定清除旧属性/空间选择器、逻辑对象ID、实例/图元目标、位置等弱目标字段，只采用选区绑定输出。
- 明确项目/版本上下文冲突及过期/不完整选区拒绝；保留旧调用缺少完整上下文时的既有兼容边界，不声称该helper替代完整HTTP身份验证。
- 记录target_resolution.reason=canvas_selection及被替代文字目标，assumptions说明按有效画布目标执行。重复绑定不嵌套旧resolution。
- 画布绑定逻辑对象时，后续共同逻辑对象处理直接使用其稳定ID与图元，不重新用文字选择器重选；保留共享边冲突、split_shared和车位方向等已有处理。
- 无画布选区时，原有文字目标解析继续工作，没有新增解析器或对象仓库。

## 验证

新增test_canvas_target_authority.py覆盖entity/logical_object/group、残留目标清理、绑定失败原命令不变、项目/版本不一致、无选区文字目标保留、真实单次编辑方法到保存边界的目标对照、共享边授权检查。

持久化正例从真实规则圆构造/来源验收/commit开始，真实复制产生左右两个对象；画布选左圆而文字指右圆，实际编辑服务只移动左圆。仓储重载有3个历史版本，左圆y=1000，右圆y=0。未注入passed或替换目标解析/几何执行/保存。

现有test_group_selection_preserves_structured_operation的三组断言原来将全部非目标字段当参数严格比较，本批仅将新增target_resolution和assumptions按目标证据单独断言，其余操作参数仍严格等于原值，没有改为允许错误位移或操作。

最终六文件90 passed，12.83s，包括drawing_selection、镜像、复制对象演化、候选导航和编辑链。

日志：`.local-dev/canvas-authority-final-58rf1qem/pytest.log`。

Python3.11隔离环境，阻断外网与urlopen，允许Windows异步内部回环；没有真实模型/设备。实际保存测试为真实服务方法，未声称部署HTTP全链路。

## 状态与下一步

原本地P7-04场景已从“选1却改2”修正为既有合同“有效选区1保持权威”；没有改变用户显式选择的作用范围。后续继续复制/阵列几何重复分支与其合同迁移；其他目标解析歧义不因此全部关闭。

未修改旧xikao/backend、未上传GitHub。
