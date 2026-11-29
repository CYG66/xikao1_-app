# H 线：统一 Geometry IR、Constraint Graph 与生产模块边界

- 状态：设计建议，未切换生产后端
- 基线：`origin/main c02d2a47b90d5d147f4fb2a3cbca983a9062cbf9`
- 原则：复用现有 `cad_constraint_solver`、`logical_topology`、`arc_semantics` 边界；不新增第二套框架

## 1. 分层与权威边界

```text
自然语言
  → 现有意图/需求解析（保留自研）
  → 统一需求契约（保留自研）
  → Geometry IR + Constraint Graph（稳定 ID）
  → 约束求解（PlaneGCS，按连通分量）
  → 精确几何运算（OCP，按需）
  → 独立测量/需求证明（保留自研）
  → 残差修复（传统求解优先，SciPy 兜底）
  → 候选/编辑保护/持久化
```

权威划分：

| 层 | 权威职责 | 不承担 |
| --- | --- | --- |
| Geometry IR | 稳定实体 ID、参数、来源、精确/近似标记 | 求解、拓扑运算 |
| Constraint Graph | 约束 ID、引用、硬/软、可编辑/固定、连通分量 | 判定需求是否满足 |
| PlaneGCS | 联立求解、自由度、冗余/冲突候选 | 最终验收 |
| OCP | 精确曲线、Wire、面积/长度/包围盒、Section、距离、偏移 | 用户语义验收、身份 |
| SciPy | 曲线求值、导数、曲率、弧长、数值优化、预览采样 | 精确拓扑/布尔 |
| Shapely | 二维直线多边形、空间索引 | 圆弧/样条精确证明 |
| 项目语义层 | 需求证明、允许接触、非法自交、对象保护、编辑范围 | 底层几何算法 |

**唯一权威规则**：同一几何量只能有一个“权威来源”。精确测量以 OCP 为准；预览/导数可用 SciPy，但必须标记 `preview`，不得回流成精确几何。独立验收用解析公式或独立实现，不与生产共享同一错误。

## 2. Geometry IR 记录

建议在现有 IR 上增加最小字段，不重写对象模型：

```text
Entity:
  id: stable string
  kind: point | line | circle | arc | ellipse | bezier | bspline
  params: kind-specific
  source_text: 原文需求
  identity: logical object id
  exactness: exact | approximate | unsupported
  native_ref: optional OCP/PlaneGCS handle (not persisted as identity)
  editable: bool
  fixed: bool

Constraint:
  id: stable string
  kind: fixed | coincident | horizontal | vertical | parallel | perpendicular |
        length | distance | radius | concentric | equal_radius |
        tangent_line_circle | tangent_line_arc | tangent_circle_arc | tangent_arc_arc
  refs: [entity id]
  value: number | null
  tolerance: number
  source_text: 原文
  hardness: hard | soft
  editable_params: [param path]
```

- `id` 是唯一持久化身份；OCP `TShape`、PlaneGCS 内部索引、数组下标都不能作为身份。
- `ArcSpec` 继续作为圆弧方向/优劣弧契约；OCP 转换只做几何，不改方向语义。
- `exactness` 必须显式：复合路径如果只能采样，标 `approximate`，不得冒充精确。

## 3. Constraint Graph

- 节点：实体节点 + 约束节点；约束节点连到引用实体。
- 边：`constraint -> entity`，带 `role`（target/reference/center/start/end）。
- 连通分量：NetworkX `connected_components`；每个分量独立送入 PlaneGCS，缩小问题规模。
- 环：用 `cycle_basis` 分析依赖；**环不一定是冲突**，闭合轮廓本来就是环。
- 影响范围：编辑实体 → 反向依赖闭包 → 只重解受影响分量；非目标对象加入保护集。
- 冲突：先看独立残差失败集合，再看 PlaneGCS `diagnose`；两者不一致时以独立残差为准，并标记 `diagnosis_incomplete`。

## 4. 求解流程

```text
1. 解析需求 → 实体/约束 + 原文来源
2. 建图 → 连通分量
3. 每个分量：PlaneGCS 一次注册全部实体/约束 → solve
4. 回读几何 → 独立残差 + 固定实体位移
5. 全通过 → 候选；失败 → 残差修复
6. 修复：传统求解器优先；必要时 SciPy least_squares（带边界/保护参数）
7. 再独立验证；仍失败 → 受控模型修复/澄清
```

- 不得把 `SolveStatus.Success` 当验收。
- 不得因求解失败直接断言“数学无解”；区分不收敛、冲突、退化、超时、ABI 错误。
- 固定实体位移 > 容差即失败，即使残差为 0。

## 5. 精确几何与预览

| 场景 | 实现 |
| --- | --- |
| 预览折线 | SciPy 自适应采样；标记 preview |
| 精确曲线持久化 | 精确子图元（line/arc/ellipse/bezier/bspline）+ 有序逻辑聚合 |
| 面积/长度/包围盒 | OCP `BRepGProp`/`BRepBndLib` |
| 交点/自交/距离/偏移 | OCP `BRepAlgoAPI_Section`/`Check`、`BRepExtrema`、`BRepOffsetAPI` |
| 直线多边形 | Shapely |
| 圆角/倒角 | OCP `BRepFilletAPI_MakeFillet2d`（先覆盖直线边） |

复合路径推荐：**方案 A 做权威持久化，方案 B 做按需运算视图**。同一 `source_id` 映射，OCP Wire 是派生对象，不写回成为第二套身份。

## 6. 持久化与交换

- 项目 JSON：保存 IR、约束、逻辑对象、`schema_version`、`exactness`；不保存 OCP 句柄。
- SQLite：运行记录增量表；与几何迁移分开。
- DXF：ezdxf 导出 ARC/SPLINE/LWPOLYLINE bulge；区分轨迹无损、参数无损、身份无损。
- DWG：保持现有转换器；不自研解析器。
- 版本兼容：新增字段可选，旧 JSON 缺省 `exactness=exact`（仅对已知精确类型），复合路径缺省 `approximate` 并提示。

## 7. 编辑与保护

- 自然语言编辑 → 选中实体/约束 → 图依赖闭包 → 受影响分量。
- 非目标对象进入保护集；求解后逐项对比，越界即回滚候选。
- 修改一个尺寸：该尺寸作为硬约束，其他硬约束保持；只有 `editable_params` 允许变动。
- 候选状态机不变；失败候选不得进入正式交付。

## 8. 异常与隔离

- PlaneGCS/OCP 放独立子进程或受控 worker；设置超时、内存上限、导入失败降级。
- 原生库异常不得拖垮主进程；返回结构化错误码（`native_import`、`solve_timeout`、`abi_mismatch`、`degenerate`、`conflict`）。
- Python 3.11/3.12 ABI 不兼容：生产必须显式选择运行环境；不能在同一进程混用。
- 失败时保留原始日志与输入，不静默回退到近似几何。

## 9. 迁移顺序

1. 曲线求值统一（SciPy）+ 预览单位显式化；行为不变，先删重复。
2. PlaneGCS 整草图替换 `_planegcs_pair`，feature flag + 子进程 + 独立残差；保留 builtin 回退。
3. 复合路径改精确子图元持久化（方案 A），OCP 按需做拓扑（方案 B）。
4. Shapely/NetworkX 接入直线多边形与图分析。
5. SQLite 运行记录增量写入（独立 PR）。
6. 删除重复函数、补许可证 notice、全量回归与发布门禁。

## 10. 验收门槛

- 每个替换点必须有：同一输入、同一独立数学 oracle、旧/新对照、失败样本。
- 精确曲线保持率、约束同时满足率、编辑后约束保持率、错误接受数、越界修改数、运行时间、峰值内存全部实测。
- 任一指标下降或出现错误接受，停止迁移并保留旧实现。
- `main` 不直接修改；所有变更走独立分支/PR。
