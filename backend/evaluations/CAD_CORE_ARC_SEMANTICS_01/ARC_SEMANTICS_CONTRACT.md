# CAD 圆弧方向与扫角语义契约（B2）

任务：`CAD-CORE-ARC-SEMANTICS-01`
冻结基线：`29adac0aab3235cbeb1d4606ac560de2d91ca809`
基线 Tree：`21977c873c08b9e11305a3153fd597d3595c926e`
范围：只统一圆弧方向/扫角语义并贯通既有生产路径；不启动 B3 复合曲线新架构，不启动 B1 全面需求证明重构。

## 1. 根因

冻结版本把“起止角”当成完整圆弧定义，但一组起止角对应两条不同的圆周轨迹。生产链路的各个消费者又各自决定如何补足这个缺失信息，形成至少四套不一致的角度取模规则。

| 编号 | 位置（冻结版本） | 实际行为 | 后果 |
| --- | --- | --- | --- |
| R1 | `backend/app/cad_construction.py` `AddArcStep` | 只有 `start_angle` / `end_angle`，没有方向字段 | 构造层无法表达“相同端点、不同轨迹”的两条弧 |
| R2 | `backend/app/drawing_store.py` `_positive_sweep` | 负角差循环加 360°；相等角返回整周；纯 `%360` 得到的零不补整周 | 预览把负角差一律解释为正扫角，顺时针弧被画成另一条轨迹 |
| R3 | `backend/app/cad_geometric_predicates.py` `measure_geometry` | `(end - start) % 360` 作为扫角 | 测量值恒为正，无法区分方向；与 R2 的零扫角规则也不同 |
| R4 | `backend/app/cad_construction.py` `_bounds` | `(end - start) % 360`；零但起止角不相等时补四个象限点 | 包围盒对“整周”的判定与预览/测量不一致 |
| R5 | `backend/app/cad_construction.py` 复合路径 | `CompositeArcSegment` 已有 `clockwise`，但旋转重叠检查、采样、中点探针、段终点各自复制一份 `%360` 与零跨度特判 | 同一段复合弧在四个消费者中可能得到不同扫角 |
| R6 | `backend/app/cad_atomic_requirement_proof.py` `_prove_arc` | 预期扫角恒为正向取模；方向只用于文案判断 | 明确顺时针的需求与实际顺时针几何无法在证明层形成同一条有符号证据 |
| R7 | `backend/app/cad_import.py` | DXF `ARC` 导出直接传起止角；负 bulge 导入丢弃符号 | 有向弧导出后方向信息丢失；顺时针导入被当成旧版正扫角 |
| R8 | `backend/app/incremental_cad.py`、`cad_constraint_solver.py` | 镜像交换端点、旋转只改点或只改角；签名不含方向 | 编辑后方向可能被静默改写，或方向变化不进入差异比较 |

结论：B2 不能只修一个渲染函数。必须建立唯一解释入口，并让构造、测量、预览、证明、编辑、持久化和 DXF 共同消费同一份解析结果。

## 2. 唯一权威入口

新增 `backend/app/arc_semantics.py`：

- `resolve_arc(start_deg, end_deg, clockwise=None, *, strict=True, source="arc") -> ArcSpec`
- `arc_spec_from_mapping(geometry, *, strict=True, source="geometry") -> ArcSpec`
- `composite_arc_spec(segment, *, strict=False) -> ArcSpec`

`ArcSpec` 只保存解析后的唯一轨迹：

| 字段/方法 | 含义 |
| --- | --- |
| `start_deg` / `end_deg` | 原始角度，保留调用方语义 |
| `clockwise` | `None` 表示旧版无方向弧；`True/False` 表示显式有向弧 |
| `sweep_deg` | 有符号扫角；正值为逆时针，负值为顺时针 |
| `legacy` | 是否为旧版无方向弧 |
| `full_circle` | 是否整周 |
| `endpoint()` / `point_at_fraction()` / `sample_points()` | 由同一扫角推导轨迹点 |
| `tangent_deg()` | 按方向给出切向角 |
| `bounds()` | 精确包围盒，显式包含落在弧上的 0/90/180/270° 极值点 |
| `length()` | 弧长 `abs(radius) * abs(sweep_rad)` |

除椭圆弧外，任何圆弧生产者或消费者不得再自行对圆弧做 `% 360`、负角差补周或“零角差等于整周”的判断。

## 3. 新旧契约

### 3.1 旧版：`clockwise is None`

用于冻结版本已保存的弧和没有方向字段的旧调用方。

1. 起止角相等：整周，扫角 `+360°`。
2. `end - start < 0`：等价于不断加 360°，直到扫角非负；实现使用取模，避免大角度循环。
3. `end - start > 0`：保留该正扫角，不截断到 360°。
4. 因此 `0° → -360°` 的旧版弧扫角为 `0°`（零长度），不是一个新解释出的顺时针整周；历史负角差不被重新解释为顺时针。
5. 构造结果与数据库回读保持旧版字段形状，不得凭空增加 `clockwise` 键；测量结果属于派生的证据对象，可显式返回 `clockwise=None` 与 `legacy_arc=True`，但不得把该字段回写到旧版几何。

### 3.2 显式：`clockwise is True/False`

1. `False`：逆时针；`True`：顺时针。方向唯一决定走哪条圆周分支。
2. 扫角绝对值由方向上的角度差取模得到。
3. 起止角相同：零长度，`strict=True` 以 `arc_zero_sweep` 拒绝；整周必须写 360° 跨度。
4. 起止角差超过一周：`strict=True` 以 `arc_sweep_exceeds_one_turn` 拒绝。
5. 恰好一周：整周；`full_circle=True`。
6. 相差整周但原始差值不等于 0 的角度（如 30° → 390°）按整周处理。
7. 非布尔方向值以 `arc_direction_not_boolean` 拒绝，不静默猜测。

### 3.3 决策表

| 输入 | `clockwise` | 结果 |
| --- | --- | --- |
| 350° → 10° | `None` | `+20°`，旧版正扫角 |
| 350° → 10° | `False` | `+20°`，劣弧 |
| 350° → 10° | `True` | `-340°`，优弧 |
| 0° → 180° | `False` | `+180°`，上半圆 |
| 0° → 180° | `True` | `-180°`，下半圆 |
| 45° → 45° | `None` | `+360°`，整周 |
| 45° → 45° | `True/False` | 拒绝：`arc_zero_sweep` |
| 0° → 360° | `False` | `+360°`，整周 |
| 0° → 720° | `True/False` | 拒绝：`arc_sweep_exceeds_one_turn` |
| 0° → 90° | `"clockwise"` | 拒绝：`arc_direction_not_boolean` |

## 4. 生产调用路径

### 4.1 生产者

| 模块 | 角色 | 本轮处理 |
| --- | --- | --- |
| `cad_construction.py` `AddArcStep` | 新建圆弧 | 新增可选 `clockwise`；显式方向在模型校验和执行两处调用 `resolve_arc(strict=True)`；旧版省略方向不写字段 |
| `cad_construction.py` `CompositeArcSegment` | 复合路径圆弧 | 保留既有 `clockwise`；新增“不得超过一周”校验；采样、探针、终点、旋转重叠检查统一走 `composite_arc_spec` |
| `cad_standard_templates.py` | 标准模板圆弧 | 继续输出旧版无方向弧，语义不变 |
| `cad_project_candidates.py` | 候选补全的半圆 | 继续输出旧版无方向弧，语义不变 |
| `image_drawing_import.py` | 图像识别圆弧 | 图像 Y 轴翻转后目标轨迹恒为逆时针，生产端显式写 `clockwise=False`；预览统一走 resolver |
| `cad_import.py` `bulge_arc` | DXF bulge 转圆弧 | 正 bulge 写 `clockwise=False`，负 bulge 写 `clockwise=True` |
| `incremental_cad.py` `_mirror_transform` | 镜像复制/替换 | 显式有向弧映射两端点并翻转 `clockwise`；旧版弧保留原“交换端点”路径以保持旧轨迹 |
| `incremental_cad.py` `_rotate` | 旋转 | 起止角同步加旋转角，方向不变 |
| `cad_constraint_solver.py` `_rotate` | 约束求解旋转 | 起止角同步加旋转角，方向不变 |
| `incremental_cad.py` `_geometry_signature` | 几何差异签名 | 签名纳入 `clockwise`，方向变化不再被视为等价 |

### 4.2 消费者

| 模块 | 角色 | 本轮处理 |
| --- | --- | --- |
| `cad_construction.py` `_bounds` | 构造断言包围盒 | 使用 `resolve_arc` + `arc_bounds`，不再复制角度取模 |
| `drawing_store.py` `_sample_arc` | 预览 | 使用 `resolve_arc`；显式零扫角返回空预览；旧版整周零角差保留历史 9 点退化预览 |
| `cad_geometric_predicates.py` `measure_geometry` | 实际几何测量 | 返回有符号 `sweep_deg`、`clockwise`、`legacy_arc` 与精确 bounds；显式零扫角返回 `None` |
| `cad_atomic_requirement_proof.py` `_prove_arc` | 原子需求证明 | 需求明确“顺/逆时针”时用 resolver 生成预期有符号扫角并校验实际方向；未明确方向时保持旧版正扫角预期；`failed` 条款保护未删除 |
| `cad_topology_safety.py` `_arc_sweep` | 拓扑安全 | 统一走 `arc_sweep_for_topology` |
| `construction_quality.py` 圆弧切线 | 质量诊断 | 按 `clockwise` 取 `+90°` 或 `-90°` |
| `cad_source_acceptance.py` 圆弧匹配 | 源需求验收 | 使用 resolver 比较周期等价起止角与扫角绝对值；源文本没有方向语法，因此不把方向作为源事实 |
| `mission_analysis.py` 圆弧长度 | 任务分析 | 使用 `ArcSpec.length` |
| `cad_import.py` `export_dxf` | DXF 导出 | 旧版弧保持 `ARC`；显式顺时针写双顶点负 bulge `LWPOLYLINE`；显式整周写 `CIRCLE` 并输出“方向/起止角不可保留”警告 |
| `ros_adapter.py` | 几何透传 | 白名单加入 `clockwise`，避免下游丢字段 |
| `agent_service.py` | 构造提示词 | 增加通用规则：`add_arc` 可选 `clockwise`；明确顺/逆时针必须写布尔值；有向弧不得零跨度或超过一周 |
| `cad_construction_interpreter.py` | 半圆方向解释 | 方向判断改用统一 resolver；`reversed_arc` 仍保持“交换起止角并翻转方向” |

### 4.3 审计但未改方向计算

| 模块 | 原因 |
| --- | --- |
| `cad_generation_recovery.py` | 仅把 `arc_sweep` 当离散谓词名，未计算几何 |
| `cad_relation_acceptance.py` | 只读取圆弧端点，不断言扫角或方向 |
| `cad_project_candidates.py` | 只缩放尺寸并生成固定旧版半圆 |
| `cad_standard_templates.py` | 模板固定输出旧版无方向弧 |

## 5. 等价性与不可无损表达

- 几何轨迹等价：同一圆心、半径和圆周点集，不区分遍历方向。
- 有向路径等价：起点、终点、遍历方向和扫角均一致。
- 镜像会反转方向；因此显式有向弧镜像后必须翻转 `clockwise`，不能只交换端点。
- DXF `ARC` 只能表达逆时针弧；显式顺时针弧必须用负 bulge 折线表达。
- DXF `CIRCLE` 不保留起止角与遍历方向。显式整周导出为 `CIRCLE` 时会记录 warning，明确“仅保留同一圆周轨迹”，不宣称无损。
- 复合路径在冻结版本中统一采样为多段线；精确复合曲线持久化属于 B3，本轮不改变该输出形态。

## 6. 兼容性与安全边界

1. 旧版保存制品没有 `clockwise` 时继续按旧版正扫角解释；回读不强制补方向。
2. 构造结果对旧版弧保持原字段形状，不新增 `clockwise: null`。
3. 不修改历史用户数据库或旧版保存文件。
4. 证明层从执行后的实际几何读取 sweep/direction，不读取计划预期值冒充已验证证据。
5. 原子证明的 `failed` 条款仍然跳过，不因 B2 删除该安全约束。
6. 未放宽任何验收容差、未删除未知需求处理、未增加保留集专用生成器。

## 7. 已知未覆盖

1. 前端源码不在本仓库范围，前端圆弧编辑/预览兼容性未验证。
2. 复合路径仍采样为多段线；原生复合曲线实体属于 B3。
3. DXF `CIRCLE` 对显式整周的方向信息不可保留，仅以 warning 报告。
4. 图像识别器自身输出的 `clockwise` 语义未在本轮重新标定；生产适配层按 Y 轴翻转后的固定逆时针轨迹写入方向。
