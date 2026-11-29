# D 线：SciPy 曲线计算统一实验报告

- 实验代码：`src/scipy_curves.py`、`src/run_d_scipy.py`
- 原始结果：`results/d_scipy_results.json`
- 运行环境：项目 `xikao` 环境，Python 3.11.18，SciPy 1.17.1，NumPy 2.4.6
- 对照对象：生产 `app.cad_construction`、`app.drawing_store` 的真实函数
- 结论：**D 线 PARTIAL（已覆盖 7 项全部 PASS；周期曲线和 OCP 权威语义对比未完成）**

## 1. 已覆盖与结果

| 案例 | 方法 | 实测最大误差 | 容差 | 结果 |
| --- | --- | --- | --- | --- |
| Bezier 求值 | 三次 Bezier → `scipy.interpolate.BSpline`，101 点，对比生产 `_bezier_point` | `3.552713678800501e-15` mm | `1e-12` | PASS |
| 普通 B-spline 求值 | clamped 三次 B-spline，101 点，对比生产 `_bspline_point` | `3.554447978966673e-15` mm | `1e-12` | PASS |
| `drawing_store` 预览采样 | 65 点，对比 `_sample_spline`；统一预览单位后 | `1.7798229048217483e-15` mm | `1e-12` | PASS |
| Bezier 解析导数 | SciPy `BSpline.derivative()` 对比解析导数，101 点 | `4.440892098500626e-15` | `1e-12` | PASS |
| NURBS 四分之一圆 | 有理二次，权重 `[1, √2/2, 1]`；半径与曲率 | 半径 `1.7763568394002505e-15` mm；曲率 `4.163336342344337e-17` | `1e-9` | PASS |
| NURBS 四分之一圆弧长 | `scipy.integrate.quad` 对 ‖C′(t)‖ 积分 | 实测 `15.70796326794897`，期望 `15.707963267948966`，误差 `3.552713678800501e-15` | `1e-7` | PASS |
| 自适应采样 | 每段 0.25/0.5/0.75 三个位置检查弦误差 | 27 个样本，最大弦误差 `0.00982833038861866` mm，`tolerance=0.01` | `0.01` | PASS |

## 2. 关键发现

### 2.1 预览单位口径

`drawing_store` 的预览坐标使用 `UNIT_CONVERSION_FACTOR=1000`（输出除以 1000）。直接把预览点与生产 mm 坐标比较会得到约 9.99 的“误差”，这不是曲线算法错误，而是单位口径不一致。统一单位后误差降到 `1.78e-15`。

结论：D 线不能只比较数值，必须先确认预览坐标系；生产统一接口应显式携带单位，禁止隐式除以 1000。

### 2.2 自适应采样不能只看中点

最初只用每段中点弦误差，S 形三次 Bezier 得到“2 个样本、误差 0”的假通过。改为每段 0.25/0.5/0.75 三点检查后，`tolerance=0.01` 需要 27 个样本，最大误差 `0.009828...`，才通过。

结论：弦误差验收必须是区间多探针或曲率上界；单点检查会漏掉 S 形曲线。**但三点采样仍然只是误差估计，不是容差满足的证明**：它只能说明这三个参数位置未超限，不能排除区间内其他位置超限。`adaptive_samples` 的 `max_depth` 终止条件表示“达到递归深度上限后停止细分”，此时可能留下尚未满足容差的区间；当前实现没有把该状态标记为不可认证，生产接入时不得把它当作通过。

### 2.3 NURBS 用齐次坐标

`scipy_curves` 对 NURBS 采用齐次坐标：控制点乘权重、B-spline 求值、再除以权重和；导数用齐次导数公式。四分之一圆的半径/曲率/弧长均通过，说明该实现可用于独立数学验收。

但本轮没有把 SciPy NURBS 与 OCP `Geom_BSplineCurve` 做权威语义对照；生产如果同时引入两者，必须指定唯一权威。

## 3. 与生产重复实现的核查

发现三套重复曲线求值：

- `cad_construction.py`：`_bezier_point`、`_bspline_point`、`_clamped_uniform_knots`；
- `drawing_store.py`：`_sample_spline`、`_basis_values`、`_clamped_knots`；
- `cad_topology_safety.py`：`_eval_bezier`、`_bspline_point`、`_spline_pieces`。

三套实现都只覆盖 uniform clamped B-spline 或 Bezier 的子集，且没有统一导数/曲率接口。建议：

1. 建立 `curve_eval` 统一接口，底层用 `scipy.interpolate.BSpline`；
2. `cad_construction`、`drawing_store`、`cad_topology_safety` 只保留调用点，删除重复求值；
3. 预览层显式传单位，禁止隐式 `/1000`；
4. 独立验收仍保留解析/符号参考，不与生产共享同一个实现。

## 4. 未完成项

- **周期曲线**：`BSpline` 的周期闭合参数化未认证；没有与生产周期曲线做对照。
- **带权重普通 B-spline 的完整矩阵**：只测了 NURBS 四分之一圆，没有覆盖不同次数、重数、权重组合。
- **OCP 权威语义对比**：没有把同一 NURBS 同时送入 SciPy 与 OCP 做点/导数/曲率对照。
- **自适应采样的正式准则**：三点检查是改进，但既不是容差证明，也没有曲率上界；`max_depth` 终止只表示停止细分，不能认证满足容差。生产接入不得把 `adaptive_samples` 直接替换正式误差认证与拓扑检测。
- **生产接口统一版本**：只验证了实验 `scipy_curves.py`，未替换生产函数；本报告不作为 D1 生产迁移已完成的证据。

## 5. 复现

```powershell
$py='C:\Users\29924\Softwares\miniconda\envs\xikao\python.exe'
$root='C:\Users\29924\Codes\worktrees\opensource-foundation-01\backend'
$env:PYTHONPATH="$root;$root\evaluations\OPEN_SOURCE_FOUNDATION_01\src"
& $py "$root\evaluations\OPEN_SOURCE_FOUNDATION_01\src\run_d_scipy.py"
```
