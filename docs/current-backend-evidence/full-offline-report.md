# 当前源码全库离线回归 — 独立验收报告（2026-12-01）

- 冻结标识：`doubao-full-regression-20261201-094259`
- 本轮唯一证据目录：`C:\Users\29924\Codes\codex-cad-agent\backend\.local-dev\doubao-full-regression-20261201-094259`
- 性质：只冻结、测试、核验、报告。**未修改任何生产代码、测试预期、通过规则或配置默认值；未安装/升级/删除依赖；未提交 Git、未上传 GitHub、未调用真实模型 API 与外网服务、未操作真机。**
- 历史项目 `C:\Users\29924\Codes\xikao\backend` 全程未访问、未修改；历史评测目录未覆盖。

---

## 0. 摘要

| 项目 | 结果 |
| --- | --- |
| 全库离线回归是否完成 | **完成**（collected = completed = 3571） |
| 失败 / 收集错误 / 运行错误 | **0 / 0 / 0** |
| 通过 / 跳过 | **3569 / 2** |
| pytest 退出码 | **0**（包装脚本同为 0） |
| 耗时 | 1953.36s（pytest 自报 1952.25s） |
| 冻结源码是否零变更 | **是**（清单哈希前后一致，changed/added/deleted 全空） |
| 归档是否与清单一致 | **是**（811 成员逐一比对名称、大小、内容哈希，0 差异） |

---

## A. 结论

当前源码已冻结并完成**全库离线软件回归**：3571 个收集项全部执行完毕，3569 通过、**0 失败**、2 跳过（均为可选原生约束求解器 `planegcs` 未安装）、**0 收集错误、0 运行期错误**、退出码 0。冻结范围内源码在运行前后**逐文件哈希零变更**。

本轮为**先前报告的同一后端的新版本**：与本目录历史冻结（2026-11-29，792 文件）相比，新增 19 个文件、变更 37 个文件、删除 0 个文件 —— 即 11-29 之后的新开发内容，因此本轮成绩与 11-29 的 3340 通过**不可混用**。历史参考摘要 `3bb911a94ccdf2eb80150af52824c6552e9b7c032462bacece04b5860d5b1d82` 对应 815 文件的更早状态，与本轮 811 文件的清单算法不同源，**未直接比对，仅作历史参考**。

---

## B. 成绩与统计口径

| 指标 | 值 | 口径 |
| --- | --- | --- |
| collected | 3571 | `collection.json.collected`，与唯一 nodeid 数一致（3571） |
| completed | 3571 | 非子测试用例完成 teardown 的去重计数 |
| passed | 3569 | call 阶段 `passed` 的顶层用例数 |
| failed | 0 | `pytest-result.json.testsfailed` 与 `failures.json` 一致 |
| skipped | 2 | call 阶段 `skipped` 的顶层用例 |
| collection_errors | 0 | `pytest_collectreport` 中 failed 的报告数 |
| run_errors | 0 | setup/teardown 阶段 failed 的报告数（`run-errors.json`） |
| subtests passed | 71 | pytest 9 内建 subtest 报告，**单列，不计入 3569** |
| warnings | 36 | 第三方库弃用告警 |
| xfail / xpass / deselected / rerun | 0 / 0 / 0 / 0 | terminal 统计中无对应键 |
| 空分类桶 `""` | 7142 | = 2 × 3571，为 terminal 记录的 setup/teardown 通过报告，**不是通过数** |
| 阶段矩阵 | setup 通过 3571、call 通过 3569、call 跳过 2、teardown 通过 3571、子测试通过 71 | `report-matrix.json` |

三方一致性（`result.json.reconciliation`）：

- 控制台末行：`3569 passed, 2 skipped, 36 warnings, 71 subtests passed in 1952.25s (0:32:32)`
- JUnit：`tests=3642`、`errors=0`、`failures=0`、`skipped=2`、`time=1952.193`；**testcase 元素 = 3571**
- 机器结果：3571 / 3569 / 0 / 2 / 0
- 解释：JUnit 的 `tests` 属性 = 顶层 3571 + 子测试 71 = 3642，**不能当作顶层用例数**；三者已对齐。

---

## C. 失败与跳过

### 失败

**无。** `failures.json` = `[]`；`run-errors.json` = `[]`；`collection-errors.json` = `[]`；JUnit failure/error 元素 0。

### 跳过（2 项，原始原因照录）

| # | nodeid | 阶段 | 原始原因 | 归属 |
| --- | --- | --- | --- | --- |
| 1 | `tests/test_cad_constraint_solver.py::test_available_native_backend_solves_in_isolated_worker_and_is_reverified[planegcs]` | call | 第 197 行 `Skipped: planegcs is not installed` | 环境/依赖缺失 |
| 2 | `tests/test_cad_constraint_solver.py::test_native_backend_reports_ordered_builtin_fallback_for_equal_size[planegcs]` | call | 第 254 行 `Skipped: planegcs is not installed` | 环境/依赖缺失 |

对照：11-29 同一文件有 4 条跳过（planegcs 与 solvespace 各 2 条）。本轮只剩 planegcs 两条，说明当前测试文件的参数化已不含 `solvespace`（文件内容在本轮 freeze 的 changed 列表中），这是**测试改动**而非本轮过滤所致 —— 本轮未加任何 `-k/-m/-x` 过滤、未改断言、未排除文件。

环境实测（`freeze.json.dependencies`）：`planegcs=False`、`solvespace=False`、`jsonschema=False`；`pytest=9.2.0`、`pytest_subtests=False`、`ezdxf/shapely/numpy/pyparsing/httpx/fastapi=True`；PATH 中无 `dwg2dxf/dxf2dwg/dwgread`。

> 跳过与未执行路径的机器记录：`skips.json`（全量 nodeid + 原因 + 耗时）。

---

## D. 完整性核验

| 核验项 | 结果 | 证据 |
| --- | --- | --- |
| 冻结范围 | app 151 / tests 332 / evaluations 135 / scripts 4 / docs 167 / 根级白名单 22 = **811 文件 / 7,677,988 字节** | `freeze.json.scope`、`by_top_dir` |
| 清单哈希 | `48a5a801370aab89027a748897df66c85e022619c146e22a15d640b59bc222b8` | `freeze.json.manifest_sha256` |
| 归档哈希 | `3b0f0cdbe0dc094fa300c95f20faba8a2878ad3a4517e9a8de623c773ab228b9`（2,365,099 字节） | `freeze.json.archive` |
| 归档成员 vs 清单 | 名称集合一致、数量一致、逐成员内容哈希一致，**0 差异** | `freeze.json.archive.member_verification.ok = true` |
| Git 溯源 | 仓库无提交（unborn HEAD），全部源码为未跟踪文件（25 个顶层条目），无 stash | `freeze.json.git` |
| 运行前/后逐文件哈希 | changed 0 / added 0 / deleted 0，清单哈希复算一致 | `freeze-verification.json`、`wrapper-freeze-verification.json` |
| 日志 vs JUnit vs 机器结果 | 一致（见 B 节对齐） | `pytest.log`、`junit.xml`、`pytest-result.json` |
| 未结算进程/未完成测试 | 无（3571/3571 完成，进程已退出，退出码 0） | `progress.json`、`console.log` 的 `DRIVER_EXIT 0` |

### 离线与隔离落实（可核验记录）

1. 环境构造复用项目既有机制 `scripts/local_dev.py::isolated_environment(..., live=False)`：数据库、CAD 输出、项目/会话/任务/计划/审计/记忆存储、`HOME`/`TEMP`/`XDG_STATE_HOME`、workspace 全部重定向到本轮目录（`environment.json` 逐项可查）。运行后该目录内确有 `backend.db`、`tasks.json`、`plans.sqlite`、`audit.jsonl` 等落盘，说明重定向生效，未写入日常数据。
2. 继承环境中的 API key 变量被整批移除：`environment.json.removed_api_key_vars` = 空列表（说明父进程环境本就没有 `*_API_KEY` 变量）；`XLINE_AGENT_PROVIDER=local`。
3. 网络限制：`PYTHONPATH` 前置 `offline-hooks`，`sitecustomize.py` 劫持 `socket.connect/connect_ex/sendto/getaddrinfo`，仅放行回环。实测（`offline-policy-proof.json`）：外部 TCP、DNS、UDP 均被 `RuntimeError: External network disabled for frozen offline regression` 拦截，回环连接放行，`sitecustomize` 确认已加载。
4. 运行期禁止日志 `network-denials.jsonl` **从未生成** → 整套用例没有发起过任何外部连接尝试（`network-denials-probe.jsonl` 是探针自身产生的 3 条记录，**不是**运行期记录）。
5. 冻结范围检查：本轮未新增任何过滤/跳过条件；pytest 目标为 `tests/` 全目录，磁盘上 256 个 `test_*.py` 与收集到的 256 个测试文件完全一致，无未收集测试文件（`scope-analysis.json`）。

**证据边界（不夸大）**：离线强制是在 Python 进程层面（`sitecustomize`）实现的。若某个测试派生出**非 Python 子进程**去联网，该钩子不覆盖；本轮未观察到此类行为（无禁止日志、全部用例通过），但并未做进程级网络取证。真实模型/真机调用被"环境变量无密钥 + provider=local + 禁止日志为空"三重事实共同排除，不能表述为"经系统级抓包验证"。

---

## E. 证据位置

目录：`C:\Users\29924\Codes\codex-cad-agent\backend\.local-dev\doubao-full-regression-20261201-094259`

- `REPORT.md` — 本报告
- `result.json` — 机器可读结果（含 unavailable 说明）
- `freeze.json` / `source.zip` / `freeze-diff-vs-previous.json` — 冻结清单、归档、与 3 个历史冻结的差异
- `freeze-verification.json` / `wrapper-freeze-verification.json` — 运行后逐文件核验（脚本级 + 包装级）
- `environment.json` / `run-config.json` / `launch.json` / `scope-analysis.json` — 环境、命令、收集范围
- `pytest.log` / `junit.xml` / `pytest-result.json` / `report-matrix.json` — 完整日志与结果
- `collection.json` / `failures.json` / `skips.json` / `collection-errors.json` / `run-errors.json`
- `progress.json` — 持续进度快照
- `offline-policy-proof.json` / `network-denials-probe.jsonl` — 离线策略实测
- `tools-manifest.json` — `tools/` 第三方二进制（66 文件 / 123,359,146 字节）哈希记录，未入归档
- `artifacts-checksums.json` — 全部证据文件的大小与 SHA-256
- `console.log` — 外层驱动原始输出
- 辅助脚本（仅在本轮目录）：`freeze.py`、`run.py`、`run_pytest.py`、`offline_driver.py`、`postverify.py`、`analyze_and_build.py`、`checksums.py`、`tools_manifest.py`

---

## F. 待 Codex 处理（本轮不修复）

1. **两个 planegcs 用例长期跳过**：原生约束求解后端缺失，`test_available_native_backend_solves_in_isolated_worker_and_is_reverified` 与 `test_native_backend_reports_ordered_builtin_fallback_for_equal_size` 的 planegcs 分支从未在本机被执行。若要验证该路径，需要安装后端（本轮禁止装依赖），或提供可验证的替代证据。
2. **Git 溯源为空**：仓库无任何提交，全部源码未跟踪，无法用 commit 定位版本。建议 Codex 侧建立基线提交，否则只能依赖本报告的清单哈希。
3. **包装脚本与冻结字段耦合**：上一轮 `offline_driver.py` 因假设 freeze.json 含顶层 `sha256` 而崩溃；本轮已在本轮目录内改为读取 `manifest_sha256`/`archive.sha256` 并另存 `wrapper-freeze-verification.json`，同时用 `postverify.py` 做范围重枚举（可检出新增文件）。该改动只在本轮证据目录，**未回写项目脚本**，建议 Codex 决定是否固化到项目通用入口。
4. **空分类统计桶**：terminal 统计中的 `""` 桶（7142）成因按 2 × completed 推断为 setup/teardown 通过报告，未逐条验证；建议在通用记录器中显式过滤，避免后续误读。
5. **`tools/` 二进制未纳入归档**：仅哈希记录。若要求"源码+依赖完整冻结"，需另开一轮把 123MB 二进制纳入。
6. **未验证范围**：真实模型 API、真机/机器人、手机导出与端到端交付、`evaluations/` 下的基准脚本、`tests/manual/` 辅助脚本，本轮均未执行。

---

## 硬性声明

本轮是**全库离线软件回归**（pytest 覆盖 `tests/` 全目录、隔离环境、无外网、无真实模型、无真机），**不是**自然语言 CAD 业务通过率测试。3571 收集 / 3569 通过 / 0 失败 / 2 跳过只能说明当前冻结源码在该环境下自洽通过，**不能据此推断真实模型生成质量、手机导出能力或真机执行能力**，也不能与前序语料评测的分数互相换算。
