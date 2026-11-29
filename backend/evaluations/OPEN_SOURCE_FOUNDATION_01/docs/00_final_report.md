# CAD-CORE-OPEN-SOURCE-MIGRATION-01 第一批最终报告

- 报告日期：实验 2026-10-10；归档修订 2026-11-29
- 基线：`origin/main c02d2a47b90d5d147f4fb2a3cbca983a9062cbf9`
- 归档复核 HEAD：`138b733290f250fa6537c543d00ce606a0841279`，Tree `c9428b718affde1e543a96b9e04eae5c9ada3788`
- 分支：`core/opensource-foundation-01`
- 环境：Python 3.12.16 POC（B/C）；Python 3.11.18 项目环境（D 对照）；Windows 11 `10.0.28000`
- 真实模型授权：0；真实请求：0；部署：0；正式保留集重跑：0
- `main`：未修改

## 1. 最终状态

**OPEN_SOURCE_FOUNDATION_POC_COMPLETE / MIGRATION_DECISION_READY / MODEL_FROZEN / DEPLOY_NO_GO**

说明：A-D 第一批均有可运行代码、真实结果、测试和日志；B、D 为 PARTIAL，限制在报告中逐条列出，未把 POC 宣称成生产已完成。

## 2. 各线结论

| 线 | 结论 | 关键证据 | 未解决 |
| --- | --- | --- | --- |
| A 现有实现核查 | **PASS** | 21 个模块函数级盘点；映射表精确到函数/调用路径 | 部分 DXF/编辑路径未逐项实测 |
| B PlaneGCS 整草图 | **PARTIAL** | 7 案例；5 个可满足案例全部通过独立残差；2 个冲突/退化被拒绝；旧逐对仅 3/7 | 冲突语义诊断不稳定；未接生产子进程；Python 3.12 依赖 |
| C OCCT/OCP | **PASS** | 27/27；精确曲线、复合 Wire、面积/长度/布尔/偏移/圆角/倒角 | 曲面圆角、全部自由曲线组合、许可证文本 |
| D SciPy 曲线 | **PARTIAL** | 7/7；Bezier/B-spline/NURBS/导数/曲率/弧长/自适应采样 | 周期曲线、OCP 权威对照、生产接口未替换 |
| E Shapely | **PARTIAL** | 直线多边形通过；圆角偏移面积误差 0.005，证明其非精确 | 曲线语义不可替代 |
| F SciPy Optimize | **PARTIAL** | 最小二乘收敛，残差 1.78e-15 | 生产接线与 P3 重构未做 |
| G NetworkX/SQLite | **PARTIAL** | 连通分量/环；SQLite 300 次更新约 239× 快于全量 JSON | 并发/迁移/ezdxf 往返未完成 |
| H 统一架构 | **DESIGN READY** | IR/图/权威边界/迁移顺序 | 未实施生产切换 |

## 3. 对照指标（实测）

| 指标 | 原有实现 | 开源复用方案 | 口径 |
| --- | --- | --- | --- |
| 实际几何正确率 | B 3/7；C 未涉及 | B 5/5 可满足；C 27/27；D 7/7 | 独立残差/解析期望 |
| 全部约束同时满足率 | builtin 3/7；旧 PlaneGCS 3/7 | 新整草图 5/7（2 个应拒绝） | 7 个合成案例 |
| 精确曲线保持率 | 生产复合路径仍采样（0/1 精确） | POC 复合路径 4/4 精确子图元；C 27/27 | 未改造生产 |
| 编辑后约束保持率 | 未测 | 未测 | 本轮无编辑器实验 |
| 错误接受数量 | 旧逐对 2 个错误接受（退化/冲突） | 新方案 0（独立残差拒绝） | 7 案例 |
| 越界修改数量 | 未测 | 未测 | 本轮无编辑实验 |
| 运行时间 | builtin 约 3.2–3.5 ms/案例；旧逐对 0.6–5.3 ms | 新整草图 0.46–0.60 ms/案例 | 本机单进程 |
| 峰值内存 | 未采集 | B 5.2–8.3 KB（tracemalloc） | 不含解释器/库 |
| 依赖成本 | 现有 SciPy/Shapely/NetworkX | +Planegcs 1.0 MB；+OCP 121.4 MB；SciPy 83.4 MB | 安装体积 |
| 可删除自研函数 | — | 约 12 个重复求值/逐对入口（替换后） | 源码核查 |
| 集成复杂度 | 低（现状） | 中-高：Python 3.12、OCP 体积、许可证、双几何语义 | 分析 |

> 运行时间是单机、单进程、小案例，不是生产吞吐结论；峰值内存只覆盖 POC 求解函数，不含 OCP 首次导入。

## 4. 关键实测结论

1. PlaneGCS 整草图能把“逐条约束各自建草图”的 3/7 提升到 5/5 可满足案例全通过；约束矩阵 9/9 通过，旧逐对仅 6/9。
2. PlaneGCS 会对“平行+垂直但无长度”返回 `success` 并把线压成零长度；独立残差将其判为 `degenerate_geometry`，错误接受为 0。**求解器 success 不能当验收。**
3. OCCT 能精确处理直线、圆、顺逆时针圆弧、椭圆、Bezier、B-spline、NURBS、复合 Wire、内外环、面积/长度/Section/距离/偏移/圆角/倒角。
4. OCCT 内环不反转会把孔当材料（面积 364.42 vs 263.89），必须显式 `Reversed()`；`BRepCheck_Analyzer` 对蝴蝶结仍为 true，自交必须用 `BRepAlgoAPI_Check`。
5. SciPy 与生产 `_bezier_point`/`_bspline_point` 误差约 `3.55e-15`；`drawing_store` 预览有 1000 倍单位差，统一后 `1.78e-15`。
6. 自适应采样只用中点会假通过；改为每段 3 点检查后，S 曲线需要 27 个样本才满足 0.01 mm。
7. Shapely 圆角偏移不是精确圆弧：默认 8 段近似使面积少约 0.005 mm²；不能拿它证明圆弧精确要求。
8. SQLite 单行更新在本机基线约比全量 JSON 快 239 倍；但并发/恢复/迁移仍未验证。

## 5. 交付物索引

- `docs/A_open_source_replacement_map.md`
- `docs/B_planegcs_whole_sketch_report.md`
- `docs/C_occt_exact_geometry_report.md`
- `docs/D_scipy_curve_unification_report.md`
- `docs/E_F_G_minimal_validation.md`
- `docs/H_unified_architecture.md`
- `docs/function_disposition_list.md`
- `docs/production_migration_roadmap.md`
- `docs/licenses_and_distribution_risk.md`
- `docs/native_environment_record.md`
- `src/poc_ir.py`、`src/planegcs_backend.py`、`src/occt_backend.py`、`src/scipy_curves.py`
- `src/run_b_planegcs.py`、`src/run_c_occt.py`、`src/run_d_scipy.py`、`src/run_efg_probes.py`
- `tests/test_poc_ir.py`、`tests/test_planegcs_whole_sketch.py`、`tests/test_occt_exact.py`、`tests/test_scipy_curves.py`
- `results/*.json`、`results/*_stdout.log`、`results/pytest_*.log`
- `results/b_planegcs_results.strict.json`（严格 JSON 派生；原始结果未覆盖）

## 6. 明确未完成

- B 线未直接调用生产 `native_constraint_worker._planegcs_pair` 子进程做原样对照；当前旧 PlaneGCS 是 POC 级逐对复现。
- B 线未做连通分量拆分、圆弧端点契约、固定线/固定圆语义。
- C 线未覆盖曲面圆角/倒角、全部自由曲线组合、OCP 许可证原文归档。
- D 线未认证周期曲线，未与 OCP 做权威点/导数/曲率对照，未替换生产接口。
- E/F/G 只做最小验证，未生产接线。
- 未做编辑后约束保持率、越界修改数量实验。
- 许可证（OCP/SolveSpace）未完成法务级审查。

## 7. 建议决策

- **可以先做**：D 线曲线求值统一 + 预览单位显式化（低风险，收益明确）。
- **需要门禁后再做**：B 线整草图替换（Python 3.12/子进程/冲突诊断/回退）。
- **需要架构决策**：C 线精确复合路径采用“方案 A 持久化 + 方案 B 按需拓扑”，不二选一。
- **暂不做**：SolveSpace 整草图、DWG 自研、全量 P3 重构、知识检索向量库。

## 8. 归档修订（2026-11-29）

- B 线按共同支持可满足 3 案例、新增能力 2 案例、应拒绝 2 案例重新分组；共同支持组 builtin 3/3、POC 逐对 2/3、新联立 3/3；新增能力 2/2；应拒绝 2/2。明确 POC 逐对不是生产 worker 原样调用。
- C 线明确 `all_c1` 只是曲率相等 smoke 指标，不是 C1；闭合首尾连接未检查；椭圆/NURBS/偏移/圆角/倒角/Section/变换等部分案例只是 smoke。
- D 线明确三点采样只是误差估计，`max_depth` 终止不能认证满足容差。
- 原始结果冻结；新增 `b_planegcs_results.strict.json`，12 个非有限值替换为 `null` 并记录原 token。
- manifest 同时记录工作区 SHA-256 与 Git blob SHA-1/SHA-256；报告日期、Windows 11 环境与 reviewed HEAD/Tree 已核对。

