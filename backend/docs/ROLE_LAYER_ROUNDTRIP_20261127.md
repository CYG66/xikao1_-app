# 实体角色与图层默认值的保存衔接

日期：2026-11-27。仅修改codex-cad-agent/backend。

## 修复

layer_drawing_paths原先无条件由路径语义覆盖实体角色，导致annotation+AUXILIARY被改成reference。导入端保留的明确标注身份在整理后消失，影响后续标注选择。

现复用已有ROLE_TO_PATH_SEMANTIC检查相容性：角色与显式语义相容时保留角色；冲突时继续执行既有path_semantic优先政策。共享AUXILIARY图层仍以reference作为默认角色，实体annotation保持，非打印准入不变。不新增角色词表或存储入口。

## 验证

新增tests/test_role_layer_roundtrip.py：5组相容/冲突输入，源输入不变、非打印不进入打印预览；真实DrawingVersionStore写盘、磁盘JSON重载；annotation与reference共处AUXILIARY时保留区别，重载后语义选择只移动标注。

44 passed，7个ezdxf依赖弃用警告，4.10s。包含角色选择器、导入、复合链真实交付和复制保存失败保护。
日志：.local-dev/role-roundtrip-johsvnaf/pytest.log。

离线Python3.11 test、隔离仓储；禁止外部socket/urlopen，仅允许loopback。没有模型/API/设备/GitHub操作。保存测试使用图纸版本仓储，不冒充HTTP端到端或正式候选验收测试。

## 独立遗留问题的定位

上一轮test_semantic_dispatch_regression的partial/passed差异来自cad_semantic_acceptance.verify_semantic_requirements对heart_outline_features的显式passed返回分支（约310行），不是角色映射或字母检查器串线。是否符合完整来源覆盖合同仍需对照该语义配置的验收边界，本轮没有更改返回值或测试期望，也没有把该失败记为解决。

## 剩余范围

导入层分类、用户显式图层覆盖和非打印准入有独立政策，本轮没有全量统一它们。当前已验证角色从导入词表到编辑选择、图层整理和图纸写盘回读的特定衔接。整体整合未宣布完成。
