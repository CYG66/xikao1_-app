# C 线：Open CASCADE / OCP 精确几何内核实验报告

- 实验代码：`src/occt_backend.py`、`src/run_c_occt.py`
- 原始结果：`results/c_occt_results.json`（27 个案例）
- 环境：Python 3.12.16，`cadquery-ocp==7.8.1.1.post1`（`OCP`），Windows 11（10.0.28000）
- 结论：**C 线 PASS（有明确边界；C1 未认证）**。OCCT 能承担精确曲线、复合 Wire、面积/长度/包围盒、交点、距离、偏移、变换、圆角/倒角、Wire 有效性；但不能把 `IsValid` 当作语义验收，也不能把曲率相等当作 C1。

## 1. C1 精确几何转换

实际跑通并回读：

| 图元 | OCP 对象 | 实测结果 |
| --- | --- | --- |
| 直线 | `Geom_Line` + `Geom_TrimmedCurve` | 10 mm 直线长度 10.0，端点/方向可回读 |
| 圆 | `Geom_Circle` | 半径 5，周长 31.41592653589793 |
| 逆时针圆弧 | `Geom_TrimmedCurve(Geom_Circle)` | 半径 4，`0→90°`，弧长 6.283185307179586 |
| 顺时针圆弧 | 交换参数并 `sense=False` | `90→0°`，`direction=cw`，`sweep=90°`，弧长 6.283185307179586 |
| 椭圆 | `Geom_Ellipse` | 长半轴 6、短半轴 3 可回读 |
| Bezier | `Geom_BezierCurve` | 4 个控制点、端点可回读 |
| B-spline | `Geom_BSplineCurve` | 次数 3、节点 [0,1]、重数 [4,4] 可回读 |
| NURBS | `Geom_BSplineCurve` + weights | 3 个控制点、权重可回读，四分之一圆半径正确 |

关键实现约束：

- `ArcSpec` 契约保留：圆弧以中心、半径、起止角、方向为准；顺时针通过交换参数并设置 `Geom_TrimmedCurve(..., sense=False)`。
- 转换记录 `ConversionRecord` 保留 `source_id`、`source_kind`、`exact`、`identity_preserved`、`curve_type_changed`。
- B-spline 输入必须是**唯一节点 + 重数**，不能把展开后的节点向量直接传给 `Geom_BSplineCurve`；这是实际踩到的 `Standard_ConstructionError`。
- OCP 绑定差异：`BRepGProp.LinearProperties_s`、`SurfaceProperties_s`、`BRepBndLib.Add_s`、`BRep_Tool.IsClosed_s`；Bezier/B-spline 回读用 `Pole(i)`/`Knot(i)`/`Multiplicity(i)`/`Weight(i)`。

## 2. C2 精确复合曲线

实际案例：

| 案例 | 结果 |
| --- | --- |
| 直线 + 两圆弧闭合“跑道” | Wire `valid=True`、`closed=True`、4 段；长度 32.56637061435917；面积 52.56637061435917（= 40 + 4π） |
| 两段半圆弧闭合整圆 | `valid=True`、`closed=True`；面积 78.53981633974483（=25π）；G0/G1 通过；曲率数值相等，但**未据此认证 C1** |
| 直线 + 三次 Bezier 闭合 | `valid=True`、`closed=True`；面积 36.0；连接点 G0 通过、G1 不通过（切线夹角 90°） |
| 直线 + 圆弧开放路径 | `valid=True`、`closed=False`；G0/G1 通过 |
| 圆环（外圆 + 内孔） | 面积 263.8937829015426（=π(100−16)）、`valid=True` |
| 矩形 Wire | 长度 32.0、面积 60.0、包围盒正确 |

关键发现：

1. **内孔必须反向**。不反转内 Wire 时 OCCT 把内圆当成额外材料，面积变成 364.42 且 `valid=False`；用 `TopoDS.Wire_s(inner.Reversed())` 后面积 263.89、`valid=True`。这是“不能静默改变孔洞/对象数量”的直接证据。
2. **闭合轮廓面积用 Face，不用采样多边形**。所有面积由 `BRepGProp.SurfaceProperties_s` 计算。
3. **G0/G1 用端点、切线与参数方向检查；C1 未认证**。`composite_continuity` 读取端点和 `GeomLProp_CLProps` 的切线与曲率；跑道案例 `all_g1=true`、`all_c1=false`（直线曲率 0，圆弧曲率 0.5）。两段同半径圆弧的曲率数值相等，但这只说明曲率大小相同，**不等于 C1 连续**：C1 还要求一阶导矢（含方向、参数化速度）在连接点一致，当前实现没有做该认证。因此原结果中的 `all_c1` 字段只能视为“曲率相等 smoke 指标”，报告和后续生产代码不得把它当 C1。
4. **方案 A 与方案 B 的对照**：
   - 方案 A：精确子图元 + 有序逻辑对象聚合 + 现有 IR。保留 `source_id` 和身份，适合持久化/编辑；但没有 OCP Wire 拓扑。
   - 方案 B：精确子图元 + OCP Edge/Wire。能直接做面积、偏移、有效性、Section、距离；但 Wire 是派生对象，不能替代逻辑身份。
   - 建议：**A 作为权威持久化，B 作为按需几何运算视图**；同一 `source_id` 映射，避免两套权威几何语义。这比“二选一”更符合现有编辑/持久化体系。

## 3. C3 几何运算与拓扑

| 能力 | OCP 接口 | 实测 |
| --- | --- | --- |
| 曲线长度 | `BRepGProp.LinearProperties_s` | 直线/圆/弧/椭圆/Bezier/B-spline 均通过 |
| 闭合轮廓面积 | `BRepGProp.SurfaceProperties_s` | 跑道、圆、Line+Bezier、圆环均通过 |
| 精确包围盒 | `BRepBndLib.Add_s` + `Bnd_Box` | 通过；边界有约 `1e-7` 容差 |
| 曲线交点 | `BRepAlgoAPI_Section` | 线—圆（长线 −10..10）得到 2 个顶点 |
| 自相交 | `BRepAlgoAPI_Check` | 蝴蝶结 Wire：`valid=False`；`BRepCheck_Analyzer` 仍为 true，说明基础有效性不足 |
| 最小距离 | `BRepExtrema_DistShapeShape` | 线与圆最小距离 0.0 |
| 轮廓闭合 | `BRep_Tool.IsClosed_s` | 闭合/开放路径均正确 |
| 圆角 | `BRepFilletAPI_MakeFillet2d.AddFillet` | 10×6 矩形倒 R1：面积 59.78539816339743、`valid=True` |
| 倒角 | `BRepFilletAPI_MakeFillet2d.AddChamfer` | 10×6 矩形 1×1 倒角：面积 59.49999999999999、`valid=True` |
| 偏移 | `BRepOffsetAPI_MakeOffset` | 矩形外偏 1 mm：长度 38.283185307179586、8 条边、`valid=True` |
| 裁剪 | `BRepBuilderAPI_MakeEdge(curve, u1, u2)` | 10 mm 直线裁 2..6：长度 4.0、`valid=True` |
| 几何变换 | `gp_Trsf` + `BRepBuilderAPI_Transform` | 平移 10 mm，长度 10.0 保持 |
| Wire 有效性 | `BRepCheck_Analyzer` | 矩形/跑道/开放路径通过 |

重要边界：

- `BRepAlgoAPI_Common` 对线—圆返回 0 个顶点，不能作为交点接口；必须用 `BRepAlgoAPI_Section`。
- `BRepCheck_Analyzer` 对蝴蝶结 Wire 仍返回 true，`BRepAlgoAPI_Check` 才返回 false；自交检测不能只看 `IsValid`。
- 圆角/倒角只测了直线边构成的平面 Face；曲线边、3D 圆角未覆盖。
- 面积/长度是几何内核测量；用户要求是否满足仍由项目语义层判断。

## 4. 必须保留的限制

1. **C1 定义错误必须保留在案**：`all_c1` 由“曲率相等”推导，只适用于曲率大小的 smoke 检查，不是 C1 连续认证。C1 至少需要连接点两侧的一阶导矢（方向和参数速度）一致；当前没有实现，也没有用错例证明。后续生产代码不得沿用该字段名或该判定。
2. **闭合轮廓首尾连接未检查**：复合路径只检查相邻段；没有对“最后一段终点 → 第一段起点”的闭合连接做位置、切线或方向检查。闭合 `closed=True` 只代表 OCP 认为 Wire 闭合，不代表首尾连接语义正确。
3. **部分案例只是 smoke 验证**：椭圆只做构造/参数回读；Bezier/B-spline/NURBS 只做单案例回读；偏移只测一个矩形外偏；圆角/倒角只测直线边平面 Face；Section 只测一条线与一个圆；变换只测平移。它们证明接口可用，不证明全参数矩阵、退化输入和复杂拓扑都正确。
4. **不能用 `BRepCheck_Analyzer.IsValid` 证明需求满足**：蝴蝶结 Wire 仍返回 true，必须叠加 `BRepAlgoAPI_Check` 和项目语义层。
5. **OCP 许可证未完成法务审查**：`cadquery-ocp` wheel 无 LICENSE 文件，生产分发前必须补齐 OCCT LGPL-2.1 with OCCT exception 文本及动态链接义务说明。

## 5. 结论与建议

**C 线 PASS**，但只覆盖第一批平面精确几何：

- 可以承担：精确图元、复合 Wire、面积/长度/包围盒、Section、距离、偏移、变换、2D 圆角/倒角、Wire 有效性。
- 不建议承担：用户需求语义判定、对象身份、编辑范围、参数化约束；这些继续保留自研。
- OCP 121.4 MB、首次导入慢；生产按需加载，不放入核心启动路径。
- 生产接入前必须解决：OCCT 许可证与 exception 文本、圆弧端点契约、内外环方向、自交/有效性的语义层封装、失败/超时隔离。

## 6. 复现

```powershell
$py='C:\Users\29924\Codes\poc-envs\opensource-312\python.exe'
$src='C:\Users\29924\Codes\worktrees\opensource-foundation-01\backend\evaluations\OPEN_SOURCE_FOUNDATION_01\src'
$env:PYTHONPATH=$src
& $py "$src\run_c_occt.py"
```
