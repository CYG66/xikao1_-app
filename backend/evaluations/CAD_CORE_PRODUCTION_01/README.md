# CAD-CORE-PRODUCTION-01 证据包

本目录记录生产迁移 `D1`（统一认证曲线求值）与 `B3`（精确复合曲线生产接入）的离线证据。
所有实验均为本地、离线、零模型请求；不读取 API Key，不部署，不重跑正式保留集。

## 状态

| 项目 | 状态 |
| --- | --- |
| D1 曲线求值统一 | `CURVE_EVALUATION_UNIFIED` |
| B3 精确复合曲线核心 | `EXACT_GEOMETRY_AUTHORITY_CLOSED` |
| R01 精确成员/预览一致性 | `CLOSED` |
| R02 权威测量与结构校验 | `CLOSED` |
| R03 身份、持久化与 DXF | `CLOSED` |
| 独立验收 | `27 passed` |
| 完整 CAD 门禁 | `671 passed` |
| 全量离线回归 | `9 failed / 2452 passed / 7 skipped`；失败集合与基线一致，新增失败 0 |
| OCP 原生 worker | `NOT_ACTIVATED`（无已证明的 OCP-only 收益；许可证未完成审查） |
| 真实模型请求 / API Key / 部署 / 正式保留集 | `0 / 0 / 0 / 0` |
| 总体 | `D1_B3_INTEGRATED / EXACT_GEOMETRY_AUTHORITY_CLOSED / B4_READY / MODEL_FROZEN / DEPLOY_NO_GO` |

## 提交

| 阶段 | 提交 | 说明 |
| --- | --- | --- |
| base | `4fe6c3cd4f758cab82cdc891cde6bcc33108a8f5` | PR20 合并后的 main |
| D1 | `450e5798e2c95e2a57648a4fc2b279585f911990` | `feat(cad): unify certified curve evaluation` |
| B3 | `6a2535fd3a97e12b3e193fbe47e486381e8c19af` | `feat(cad): persist exact composite subgeometry` |
| CLOSE-01 代码 | `ee7f254e5a79e61d7ba7ac36a25bbd30edb08978` | `fix(cad): close exact composite geometry authority`；8 文件，+1045/−109 |
| 证据 | PR HEAD（证据提交） | `docs(cad): close exact geometry authority evidence` |

base tree `37f123a6b1a448355b8ac8566ac8ef4d87897c45`；
B3 tree `e251b636058eac75c356c213728422ffa1fdfe3c`。
证据提交的准确 SHA 以 PR 页面为准，不在被提交文件内自引用。

## 目录

- `src/produce_evidence.py`：直接调用生产构造执行器与统一求值入口，生成曲线对照和精确复合实例。
- `src/build_evidence_manifest.py`：生成文件哈希清单。
- `results/evidence.json`：曲线对照 + 精确复合实例（机器可读）。
- `results/new_tests.txt`：两组独立验收测试输出。
- `results/cad_gate.txt` / `results/cad_gate.xml`：完整 CAD 门禁输出与 JUnit。
- `results/regression_full.txt`：全量离线回归输出。
- `results/git_metadata.txt`：提交、tree、diff 统计。
- `docs/00_final_report.md`：最终报告。
- `docs/evidence_manifest.md`：SHA-256 与 Git blob SHA-1 清单。

## 复现

在 `backend` 目录、项目 Python 3.11 环境、设置 `PYTHONPATH=backend` 与独立
`XLINE_TEST_ISOLATION_ROOT` 后：

```powershell
python evaluations/CAD_CORE_PRODUCTION_01/src/produce_evidence.py
python -m pytest tests/test_cad_curve_evaluation_production.py tests/test_cad_exact_composite_acceptance.py -q
```

不设置测试隔离根时，测试框架会拒绝回退到生产数据库。

## 边界

- `exact_composite` 是权威几何；同一输出上的 `vertices` 只是预览，`preview.authoritative=false`。
- 只支持普通非有理 Bezier 与非周期 clamped B-spline；周期、非均匀未认证权重、退化参数仍走旧路径或明确拒绝。
- 未接入 OCP 原生 worker；未进行许可证与分发审查，不进入核心启动路径。
- B4 约束求解后端未切换。
