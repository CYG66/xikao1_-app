# AGENT-RELIABILITY-01 远端审读包

## 1. 状态

- 最终状态：`AGENT_RELIABILITY_LOCAL_ACCEPTED / REMOTE_CI_SUCCESS / NEXT_LIVE_AUTHORIZATION_PENDING / MODEL_FROZEN / DEPLOY_NO_GO`
- 固定代码与证据提交：`9c55c6c775aa494ab85f463ea9a6b3a70effd9f1`
- 最终本地 HEAD：`d795030bb592fd3577afbafc6044734a6cd93626`
- Tree：`2839aafe58883729cf0cdd8434facce70d69cdf2`
- 远端基线：`e46cd62d8f81b17e16b1d23ef3b69070d5861391`
- 远端 CI：`47261587563`，9 个 job 全部 success

## 2. 包内容

| 文件 | 用途 | 大小 | SHA-256 |
|---|---|---:|---|
| `e46cd62_to_d795030.patch` | 远端基线到最终 HEAD 的完整增量补丁 | 584,198 | `bf4e5f428d6c11d23e0941f9c2424a88f734ce8950ae80f8d14bcaa34969e2df` |
| `changed_files.txt` | 变更文件清单 | 1,350 | `6bf71e856aeab4422f92cf8ce6f3fd13790850159871004ede55e6c3998e536b` |
| `authorization_manifest_05_pending.json` | 第五次实验待授权 manifest，`real_send_authorized=false` | 36,930 | `d34b434b9a986886e9f8fea40e76308138b32ab60bb207d27721e9bb140b09ec` |
| `NEXT_LIVE_BUDGET_REQUEST.md` | 20 请求、8/8/4 阶段额度与逐轮 token 预留申请 | 6,038 | `936e90b1260d43814c4bc8229b2de405c53451f46974d7144319176822b6b5d6` |
| `verification/AGENT_RELIABILITY_01_REPORT.md` | 研发、验证、回归与提交报告 | 15,163 | `2cbb9a47785863efb82c87a45c608a31e0bba1076577476fad8c84d41d6bcb7f` |
| `verification/l0_04_rehearsal_record.json` | 正式入口离线彩排记录 | 169,812 | `2036141afb21e88c9826ed27ef25080998b2055ddbbf0baea28f8e528fb39e97` |
| `verification/l0_04_rehearsal_preflight.json` | 彩排预检 | 3,157 | `d4e0ad0c4d77e75772403be9fdaa7910a752350912d58e121df227525ef7d980` |
| `verification/l0_04_rehearsal_live-trace.jsonl` | 彩排 trace | 122,467 | `7717c56cd74a9a3cf18ec5121dd84c900feb04694eb84eed6b349f463ab37c81` |
| `verification/l0_04_rehearsal_live-ledger.jsonl` | 彩排账本 | 31,853 | `bfe12ee8ce890397a93afa11ac9429a96058da622a9e9e7b9d3d5f2651159a3c` |
| `verification/r01_nine_frozen_failures.json` | 九项冻结失败 node-id 对照 | 1,276 | `cd7d63adcbcd62f4f055ff1de087575f1beb66bcf0596647befda89b5dcdb378` |
| `verification/r01_nine_frozen_failures.txt` | 九项冻结失败文本对照 | 1,108 | `f639a1e377801b6b4fed6f0013e80803bafeeb335e0da211d616bcb03a7a4df2` |
| `REMOTE_PUSH_STATUS.md` | 推送与网络故障记录 | 见文件 | 见文件 |
| `REMOTE_CI_RESULT.md` | 远端 CI run `47261587563` 的 9/9 success 证据 | 见文件 | 见文件 |
| `git_state.txt` | 本地 HEAD、tree、提交与工作区状态 | 见文件 | 见文件 |

## 3. 补丁范围

补丁只包含 `e46cd62..d795030` 的受 Git 跟踪变更：

- 新增：`source_resolution.py`、`task_state.py`、`failure_routing.py`
- 修改：`acceptance.py`、`a4_verifier.py`、`a3_generator.py`、`a5_orchestrator.py`、`a5_budget.py`、`live_provider.py`、`live_runtime.py`、`run_l0_live_04.py`
- 测试：6 个技能相关测试文件，含 15 项专项验证、6 个开发案例和正式入口彩排
- 证据：交付报告、彩排记录、彩排 preflight、trace、ledger 与 projects 快照

不包含：

- API key、`.env`、凭据、私钥或认证头
- 未跟踪的 `l0_dry_run_workspace/` 与 `pytest_iso_acceptance_rework/`
- 被 `.gitignore` 忽略的 live stdout/stderr 日志
- 历史真实实验 `l0_04_live_record.json`、`l0_04_live_workspace/` 等已归档证据（不修改、不重打包）

补丁已用凭据模式扫描：`sk-*`、`Bearer`、`api_key=...`、私钥头均为零命中。

## 4. 应用与复核

```powershell
git fetch origin
git checkout -b review/agent-reliability-01 e46cd62d8f81b17e16b1d23ef3b69070d5861391
git apply --check e46cd62_to_d795030.patch
git apply e46cd62_to_d795030.patch
git diff --stat
```

复核建议：

1. 先核对 `changed_files.txt` 与补丁文件数是否一致。
2. 检查 `source_resolution.py` 是否只做精确匹配，模型 span 是否只作为诊断。
3. 检查 `task_state.py` 是否允许用户明确要求的多个重合对象。
4. 检查 `failure_routing.py` 的 A/B/C 是否不触发几何修复。
5. 检查 `a5_budget.py` 的阶段门禁与修复池锁定。
6. 查看彩排记录中的 `failure_matrix`、`stage_limits`、`agent_rounds` 与 `model_send_attempts`。
7. 不把本地测试隔离目录或历史真实运行账本混入复核分支。

## 5. 验证摘要

- 15 项专项验证：15 passed
- 6 个开发案例：6 passed
- 正式入口离线彩排：1 passed，`committed`、`network_used=false`
- `scheme_a`：291 passed / 2 skipped
- 全仓：9 failed / 2823 passed / 38 skipped / 62 subtests passed
- 9 个失败与冻结 node-id 集合逐一相同
- `compileall`：通过
- 本轮未重复执行全仓测试，以上为已接受本地研发轮结果

## 6. 未关闭项

- `REMOTE_CI_PENDING`：需网络恢复后普通推送 `d795030`，取得实际远端 CI 9/9 success。
- `NEXT_LIVE_AUTHORIZATION_PENDING`：预算申请已准备，但 `real_send_authorized=false`。
- `BUDGET_WIRING_PENDING`：正式 runner 仍固定 12 次请求；20/8/8/4 需下一轮最小预算接线并通过离线彩排后才能强制执行。
- PR #32 保持 Draft；未强推、未合并、未进入 L1/L2。
