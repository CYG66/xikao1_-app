# 原生库真实安装与运行记录

## 1. 机器与环境

| 项目 | 值 |
| --- | --- |
| OS | Windows 11 / `Windows-11-10.0.28000-SP0` |
| POC Python | 3.12.16（Anaconda packaged） |
| POC 解释器 | `C:\Users\29924\Codes\poc-envs\opensource-312\python.exe` |
| 项目原 Python | 3.11.18（`C:\Users\29924\Softwares\miniconda\envs\xikao\python.exe`） |
| 隔离 worktree | `C:\Users\29924\Codes\worktrees\opensource-foundation-01` |
| 分支 | `core/opensource-foundation-01` |
| 基线 | `origin/main c02d2a47b90d5d147f4fb2a3cbca983a9062cbf9` |

## 2. 实际安装版本

| 包 | 版本 | 导入验证 |
| --- | --- | --- |
| `planegcs` | 0.9.6 | `import planegcs` 成功；真实 `Sketch.solve()` 已调用 |
| `slvs` | 3.2 | `import slvs` 成功；本轮未用于求解 |
| `numpy` | 2.5.5 | 成功 |
| `scipy` | 1.18.1 | 成功；D 线使用 1.18.1，生产对照使用 1.17.1 |
| `shapely` | 2.2.0 | 成功；E 线探针 |
| `networkx` | 3.7 | 成功；G1 探针 |
| `ezdxf` | 1.4.5 | 成功；未做 DXF 往返矩阵 |
| `cadquery-ocp` / `OCP` | 7.8.1.1.post1 / OCP 7.8.1.1 | 成功；C 线 27 个案例 |
| `vtk` | 9.3.1 | OCP 依赖，未直接调用 |
| `matplotlib` | 3.11.2 | OCP 依赖，未直接调用 |
| `pydantic` | 2.14.4 | 用于导入生产 `app` 做 B 线对照 |
| `pytest` | 9.2.0 | 测试运行 |

## 3. 兼容性实测

- `planegcs==0.9.6` 的 PyPI 元数据要求 Python `>=3.12`；项目原 `xikao` 环境为 Python 3.11.18，安装失败。
- Python 3.11 可安装的 `planegcs` 只有 `0.1.0/0.1.1`，API 与 0.9.6 不同，**不能混用**。
- 因此本轮使用独立 Python 3.12 环境；生产迁移必须显式决定升级运行环境，或在 3.12 worker 中运行 PlaneGCS。
- OCP 首次导入较慢，依赖 `vtkmodules`（39.6 MB）和 `matplotlib`（21.4 MB）；总安装体积约 121.4 MB。

## 4. 安装体积（实际 `site-packages` 统计）

| 包 | MB |
| --- | --- |
| `OCP` | 121.4 |
| `scipy` | 83.4 |
| `vtkmodules` | 39.6 |
| `matplotlib` | 21.4 |
| `numpy` | 19.7 |
| `ezdxf` | 14.5 |
| `networkx` | 6.9 |
| `pydantic` | 1.8 |
| `shapely` | 1.5 |
| `planegcs` | 1.0 |
| `slvs` | 0.6 |

## 5. 运行命令

### B 线

```powershell
$py='C:\Users\29924\Codes\poc-envs\opensource-312\python.exe'
$root='C:\Users\29924\Codes\worktrees\opensource-foundation-01\backend'
$src="$root\evaluations\OPEN_SOURCE_FOUNDATION_01\src"
$env:PYTHONPATH="$root;$src"
& $py "$src\run_b_planegcs.py"
```

### C 线

```powershell
$env:PYTHONPATH="$src"
& $py "$src\run_c_occt.py"
```

### D 线

```powershell
$py='C:\Users\29924\Softwares\miniconda\envs\xikao\python.exe'
$env:PYTHONPATH="$root;$src"
& $py "$src\run_d_scipy.py"
```

### 测试

```powershell
$env:XLINE_TEST_ISOLATION_ROOT="$root\evaluations\OPEN_SOURCE_FOUNDATION_01\results\pytest_iso312"
& $py -m pytest "$root\evaluations\OPEN_SOURCE_FOUNDATION_01\tests" -q
```

## 6. 运行结果（摘要）

| 线 | 结果 | 原始日志 |
| --- | --- | --- |
| B | 7 案例；新方案 5 个可满足案例全通过，2 个冲突/退化被拒绝 | `results/b_planegcs_stdout.log` |
| C | 27/27 通过 | `results/c_occt_stdout.log` |
| D | 7/7 通过 | `results/d_scipy_stdout.log` |
| 测试（3.12） | 9 passed in 1.73s | `results/pytest_poc312.log` |
| 测试（3.11） | 6 passed, 2 skipped in 1.53s | `results/pytest_xikao.log` |

## 7. 限制

- 未读取 API Key、未调用真实模型、未部署。
- 未执行正式保留集重跑。
- 未修改 `main`。
- `slvs` 只验证了导入，未验证求解；其许可证风险未解决。

