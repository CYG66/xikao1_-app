# OPEN_SOURCE_FOUNDATION_01 证据包

本目录是 `CAD-CORE-OPEN-SOURCE-MIGRATION-01` 第一批的独立实验包。它不修改生产后端，不替代正式保留集，不调用真实模型。

## 目录

```text
docs/                         报告、映射表、许可证、路线图
src/                          可运行 POC 代码与 runner
tests/                        独立数学/冒烟测试
results/                      结果 JSON、原始 stdout、pytest 日志
fixtures/                     预留（本轮未使用外部 fixture）
```

## 快速复现

### B 线（PlaneGCS 整草图）

```powershell
$py='C:\Users\29924\Codes\poc-envs\opensource-312\python.exe'
$root='C:\Users\29924\Codes\worktrees\opensource-foundation-01\backend'
$src="$root\evaluations\OPEN_SOURCE_FOUNDATION_01\src"
$env:PYTHONPATH="$root;$src"
& $py "$src\run_b_planegcs.py"
```

输出：`results/b_planegcs_results.json`；原始日志：`results/b_planegcs_stdout.log`。

### C 线（OCCT/OCP）

```powershell
$env:PYTHONPATH="$src"
& $py "$src\run_c_occt.py"
```

输出：`results/c_occt_results.json`；原始日志：`results/c_occt_stdout.log`。

### D 线（SciPy 对照生产）

```powershell
$py='C:\Users\29924\Softwares\miniconda\envs\xikao\python.exe'
$env:PYTHONPATH="$root;$src"
& $py "$src\run_d_scipy.py"
```

输出：`results/d_scipy_results.json`；原始日志：`results/d_scipy_stdout.log`。

### E/F/G 最小探针

```powershell
$env:PYTHONPATH="$src"
& $py "$src\run_efg_probes.py"
```

输出：`results/efg_probe_results.json`。

### 测试

```powershell
$env:XLINE_TEST_ISOLATION_ROOT="$root\evaluations\OPEN_SOURCE_FOUNDATION_01\results\pytest_iso312"
& $py -m pytest "$root\evaluations\OPEN_SOURCE_FOUNDATION_01\tests" -q
```

## 当前结果

| 线 | 结果 |
| --- | --- |
| A | 映射表完成（函数级） |
| B | PARTIAL：共同支持可满足 3 案例 builtin 3/3、POC 逐对 2/3、新联立 3/3；新增能力 2/2；应拒绝 2/2 |
| C | PASS：27/27；C1 未认证，部分案例仅 smoke |
| D | PARTIAL：7/7 覆盖项通过；三点采样仅为误差估计，周期曲线未认证 |
| E/F/G | PARTIAL：最小验证完成 |
| H | 设计完成，未生产切换 |
| 测试 3.12 | 9 passed |
| 测试 3.11 | 6 passed, 2 skipped（原生依赖跳过） |

## 重要限制

- 不把 `SolveStatus.Success` 或 `BRepCheck_Analyzer.IsValid` 当作需求验收。
- 采样折线不冒充精确曲线。
- 未调用真实模型、未部署、未重跑正式保留集。
- 未修改 `main`。
- 许可证（尤其 OCP、SolveSpace/slvs）需法务复核。

## 证据完整性

`docs/evidence_manifest.md` 记录关键文件的 SHA-256。结果 JSON 与 stdout 均为实际运行产物；失败样本保留在日志中，未删除。
