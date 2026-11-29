# 分阶段生产迁移路线

- 前置：本 POC 分支只提供证据，不直接切换生产；`main` 保持 `c02d2a47b90d5d147f4fb2a3cbca983a9062cbf9`
- 原则：每个阶段独立 PR、独立回归、可回退；不删除已验收能力

## Phase 0：基线与证据冻结（本轮已完成）

- 固定 `origin/main`、独立 worktree、Python 3.12 POC 环境。
- 产出 A-D 可运行代码、结果 JSON、原始日志、独立测试。
- 不修改生产依赖、不部署、不调用真实模型。

**Gate 0**：证据可复现；测试通过；`main` 未变。

## Phase 1：曲线求值统一（低风险，先做）

范围：

- `cad_construction._bezier_point` / `_bspline_point` / `_clamped_uniform_knots`
- `drawing_store._sample_spline` / `_basis_values` / `_clamped_knots`
- `cad_topology_safety._eval_bezier` / `_bspline_point` / `_spline_pieces`

做法：

1. 新增内部 `curve_eval` 模块，底层 SciPy `BSpline`；
2. 生产函数改为薄封装，保留原签名；
3. `drawing_store` 显式单位参数，移除隐式 `/1000`；
4. 独立解析 oracle 对照，覆盖 Bezier、uniform clamped B-spline、NURBS、导数、曲率、弧长。

**Gate 1**：曲线求值误差 ≤1e-12；预览单位测试通过；无几何行为变化；旧测试全绿。

## Phase 2：PlaneGCS 整草图求解

范围：`native_constraint_worker._planegcs_pair` → `solve_sketch`。

前置决策：

- 生产运行环境升级到 Python 3.12，或 PlaneGCS 后端仅在 3.12 worker 中运行；
- `planegcs 0.9.6` 作为可选 extra，不进入核心安装；
- 保留 builtin 回退。

做法：

1. 在 `native_constraint_worker` 内按连通分量注册整草图；
2. 保留子进程 JSON 协议、超时、ABI 隔离；
3. 回读后继续用 `_verify_native_scope` / 独立残差；
4. 输出 `residual_failed_constraint_ids`，不冒充 `conflicting_constraint_ids`；
5. 加 feature flag，默认关闭，灰度开启。

**Gate 2**：可满足案例 100% 独立残差通过；冲突/退化案例 0 错误接受；固定实体位移为 0；旧 builtin 结果不回退。

## Phase 3：精确复合路径

范围：`AddCompositePathStep`、`drawing_store` 持久化、DXF 导出。

做法：

1. 复合路径持久化为精确子图元 + 有序逻辑对象聚合（方案 A）；
2. OCP Wire 按需派生，用于面积/偏移/有效性（方案 B）；
3. 预览仍可采样，但标记 `preview`；
4. `ArcSpec` 方向契约不变；内外环方向显式处理；
5. 无法精确表达的自由曲线标 `approximate`，不冒充精确。

**Gate 3**：直线+圆弧、双圆弧、直线+Bezier、开放/闭合、内外边界全部通过；原生曲线回读一致；编辑后身份保持。

## Phase 4：Shapely / NetworkX 局部替换

- Shapely：二维直线多边形面积、包含、相交、Hausdorff、空间索引；
- NetworkX：连通分量、依赖、环、影响范围；
- 圆弧/样条仍用 OCP；语义判定仍保留。

**Gate 4**：直线多边形结果与现有实现一致；圆弧场景不使用多边形近似；环不被误判为冲突。

## Phase 5：SQLite 运行记录增量写入（独立 PR）

- 设计与迁移分开；先测试库，后生产库；
- 事务、WAL、并发、恢复、保留策略、历史迁移；
- 不修改现有用户数据库。

**Gate 5**：全量 JSON 与增量写入结果一致；崩溃恢复测试通过；性能基线达到数量级改善。

## Phase 6：清理与发布

- 删除已替换的重复函数（按 `function_disposition_list.md`）；
- 补 OCCT/PlaneGCS/GEOS/SolveSpace 许可证 notice；
- 全量离线回归、CAD 门禁、独立数学验收；
- 更新同步清单与发布说明。

**Gate 6**：无错误接受、无越界修改、无几何精度回退；许可证审核通过；可回滚。

## 停止/回退条件

- 任一阶段出现错误接受、精确曲线被降级为采样、非目标对象被修改；
- PlaneGCS/OCP 在生产环境出现 ABI/超时/崩溃且无法隔离；
- 许可证无法满足分发要求；
- 回归指标低于冻结基线。

出现任一条：停止该阶段，保留旧实现，记录失败样本，不强行迁移。

## 依赖顺序

```text
Phase 1 (SciPy 曲线)
   ↓
Phase 2 (PlaneGCS 整草图) ──→ Phase 4 (NetworkX 图)
   ↓
Phase 3 (精确复合路径) ──→ Phase 4 (Shapely 多边形)
   ↓
Phase 5 (SQLite，独立)
   ↓
Phase 6 (清理/发布)
```

Phase 5 可与 2-4 并行，但不得混入同一几何 PR。
