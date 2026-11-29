# B 线：PlaneGCS 整草图/连通分量联立约束求解实验报告

- 实验代码：`src/poc_ir.py`、`src/planegcs_backend.py`、`src/run_b_planegcs.py`
- 原始结果：`results/b_planegcs_results.json`
- 环境：Python 3.12.16，`planegcs==0.9.6`，Windows 11（10.0.28000）
- 生产代码基线：`origin/main c02d2a47b90d5d147f4fb2a3cbca983a9062cbf9`
- 本轮未修改生产后端，未调用真实模型

## 1. 结论

**B 线：PARTIAL。**

整草图联立求解在可满足案例上全部通过独立残差验收，并能覆盖生产 builtin 不支持的水平、垂直、长度、半径、重合、相切等约束；但 PlaneGCS 在冲突/退化案例上返回 `success` 并把线段压成零长度，**不能把 `SolveStatus.Success` 当作验收通过**。独立残差能拒绝错误结果，但当前还不能稳定给出“哪条约束冲突”的语义诊断。

## 2. 实现方式

`planegcs_backend.solve_sketch(sketch)`：

1. 一次性注册草图的全部点、直线、圆、圆弧；
2. 一次性注册全部约束，保留约束 tag 到 POC 约束 ID 的映射；
3. 调用一次 `plane.solve()`，再 `plane.diagnose()`；
4. 从 `get_point/get_line/get_circle/get_arc` 回读实际几何；
5. 用 `poc_ir.constraint_residual` 独立计算每条约束残差，并检查固定实体位移；
6. 只有“求解状态成功 + 全部独立残差通过 + 固定实体未移动”才判为通过。

当前支持的点/线/圆/圆弧约束：`fixed`（通过点固定实现）、`coincident`、`horizontal`、`vertical`、`parallel`、`perpendicular`、`length`、`distance`、`radius`、`concentric`、`equal_radius`、`tangent_line_circle`、`tangent_line_arc`、`tangent_circle_arc`、`tangent_arc_arc`。`tangent_circle_circle` 未在 0.9.6 绑定中找到对应接口，代码分支未使用。

## 3. 对照结果

同一初始几何、同一约束、同一独立残差：

| 案例 | 约束数 | builtin 顺序 | 旧 PlaneGCS 逐对 | 新 PlaneGCS 整草图 | 新方案独立残差 |
| --- | --- | --- | --- | --- | --- |
| `coupled_lines`（平行/垂直/平行闭合） | 3 | 3/3 通过 | 1/3 通过 | `success`，dof=10 | 3/3 通过 |
| `conflicting_lines`（平行+垂直+平行冲突） | 3 | 异常，未同时满足 | 1/3 通过 | `degenerate_geometry` | 1/3 通过；c1/c2 退化失败 |
| `circles_equal_distance`（等半径+圆心距） | 2 | 2/2 通过 | 2/2 通过 | `success`，dof=4 | 2/2 通过 |
| `redundant_parallel`（重复平行） | 2 | 2/2 通过 | 2/2 通过 | `converged`，dof=7，识别冗余 | 2/2 通过 |
| `degenerate_parallel_perpendicular`（平行+垂直无长度） | 2 | 异常 | 1/2 通过 | `degenerate_geometry` | 0/2 通过；零长度被拒绝 |
| `constraint_matrix_new_only`（固定/重合/水平/垂直/长度/半径/同心/等半径/相切） | 9 | 不支持一元约束 | 6/9 通过 | `success`，dof=6 | 9/9 通过 |
| `arc_direction_new_only`（圆弧半径，保留顺逆时针） | 1 | 不支持 | 1/1 通过 | `success`，dof=4 | 1/1 通过 |

汇总必须按“共同支持”“新增能力”“应拒绝”分组，不能把不同总体混成一个 5/7 结论：

| 分组 | 案例 | builtin | POC 逐对 PlaneGCS | 新整草图 |
| --- | --- | --- | --- | --- |
| 共同支持且可满足 | `coupled_lines`、`circles_equal_distance`、`redundant_parallel` | 3/3 全部满足 | 2/3 全部满足（`coupled_lines` 仅 1/3） | 3/3 全部满足 |
| 新增能力 | `constraint_matrix_new_only`、`arc_direction_new_only` | 0/2（一元约束不支持） | 1/2 全部满足（`constraint_matrix` 仅 6/9） | 2/2 全部满足 |
| 应拒绝 | `conflicting_lines`、`degenerate_parallel_perpendicular` | 0/2 未满足 | 0/2 未满足，但不是按独立退化语义拒绝 | 2/2 被独立残差拒绝 |

- **必须明确的对照口径**：表中的“POC 逐对 PlaneGCS”是 `src/run_b_planegcs.py` 中的逐条约束顺序求解复现，**不是生产 `native_constraint_worker._planegcs_pair` 子进程的原样调用**。因此这组数据只能说明算法形态差异，不能冒充生产 worker 的实测结论。
- 新整草图方案在 3 个共同支持可满足案例上 3/3，在 2 个新增能力案例上 2/2，在 2 个应拒绝案例上 2/2 拒绝；合计 7 个案例全部达到预期，但总体只有 5 个“可满足”案例，不能表述为“5/5 覆盖全部 7 个案例”。
- builtin：只支持生产已有的 6 类约束；遇到一元约束直接标记 `supported=false`，没有伪造通过。

## 4. 实际几何与约束覆盖

已实际跑通：

- 矩形/耦合线：4 条线、水平/垂直/平行/垂直 + 长度；解为 `(0,0),(10,0),(10,6),(0,6)` 一类可验证几何。
- 直线—圆相切：固定水平线，圆半径 3 mm，相切；圆心解 `(0,3)`，残差约 `4.44e-16`。
- 三圆耦合：A 固定，B 与 A 同心且等半径，C 与 B 圆心距 8；三约束同时满足。
- 圆弧方向：固定圆弧 `ccw 0→90` 与 `cw 90→0` 均保留起止角/方向字段；半径约束通过。
- 冲突：`diagnose().conflicting_info` 的 `ConstraintInfo.tag` 可映射回约束 ID；但退化冲突场景下 `diagnose` 可能返回空冲突列表。
- 冗余：`diagnose().redundant_info` 返回 tag，可映射到第二条平行约束。
- 退化保护：独立残差新增零长度检查；PlaneGCS 返回 `success` 但线段零长度时判为 `degenerate_geometry`。

## 5. 已知限制

1. **PlaneGCS 的 `ArcInfo.start_point/end_point` 在固定角度参数时可能与 `start_angle/end_angle` 不一致**；圆弧语义以中心、半径、起止角为准，不能把 `ArcInfo.start_point` 当作精确端点。
2. **冲突诊断不稳定**：冲突/退化案例可能返回 `success` 且 `conflicting_info` 为空；当前只能由独立残差拒绝，并在结果中输出 `residual_failed_constraint_ids`（冲突案例为 `['c1','c2']`），不能把它们冒充为 PlaneGCS 的 `conflicting_constraint_ids`。
3. **固定约束**通过 `Point.fixed` 实现，`Constraint(kind="fixed")` 在求解器中跳过、由独立固定位移检查承担；没有单独的“固定线/固定圆”API 语义。
4. **未做连通分量拆分**：当前一次注册整张草图；大草图需要按 NetworkX 连通分量拆分，尚待 G1 接入。
5. **未接生产子进程**：实验直接进程内调用 `planegcs`；生产必须继续走 `native_constraint_worker` 的独立子进程、超时和 ABI 隔离。
6. **Python 版本约束**：`planegcs 0.9.6` 要求 Python >=3.12；项目主环境 Python 3.11.18 无法安装。生产迁移必须升级运行环境或保留 builtin 后端。

## 6. 证据与复现

```powershell
$py='C:\Users\29924\Codes\poc-envs\opensource-312\python.exe'
$root='C:\Users\29924\Codes\worktrees\opensource-foundation-01\backend'
$env:PYTHONPATH="$root;$root\evaluations\OPEN_SOURCE_FOUNDATION_01\src"
& $py "$root\evaluations\OPEN_SOURCE_FOUNDATION_01\src\run_b_planegcs.py"
```

结果文件包含每个案例的 `geometry`、`residuals`、`fixed_entity_deltas`、`conflicting_constraint_ids`、`redundant_constraint_ids` 和耗时/内存。

原始 `results/b_planegcs_results.json` 已冻结，其中含 Python 扩展的 `Infinity` 值，不是严格 RFC 8259 JSON。需要机器处理时使用派生文件 `results/b_planegcs_results.strict.json`：12 个非有限数值替换为 `null`，原 token 记录在 `strict_json.non_finite_values`，并用 `allow_nan=False` 重新序列化。派生文件不覆盖原始证据；默认 `json.loads` 会接受 `Infinity`，不能用它证明严格 JSON 合法，必须用 `parse_constant` 拒绝非有限值后再解析。

## 7. 建议

- 保留 `cad_constraint_solver` 作为唯一适配边界，不新建第二套约束框架。
- 用 `planegcs_backend.solve_sketch` 替换 `native_constraint_worker._planegcs_pair` 的逐对逻辑，但保留子进程、超时、JSON 协议和 `_verify_native_scope`。
- 生产接入前补：连通分量拆分、冲突约束映射、圆弧端点契约、固定线/固定圆语义、Python 3.12 运行环境决策。
- 在冲突诊断未稳定前，不能把“PlaneGCS success”直接返回给用户；必须继续以独立残差为准。
