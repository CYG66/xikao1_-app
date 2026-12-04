# L0-05 远端 CI 结果

| 项 | 值 |
|---|---|
| 证据提交 | `7531b9f0a2bf9e448dd878702d019c98a64ca4ff` |
| tree | `da7cb0028a5f38cd001e748d7afb82afaac764ef` |
| workflow | `release-test-01-regression` |
| run_id | `47267347711` |
| event | `pull_request` |
| 状态 | `completed / success` |
| job 结果 | 9 success / 0 failure |
| 覆盖范围 | manifest property/tool pin 修正、真实 L0-05 记录、live trace/ledger、draft 事后评估、失败报告与重新冻结记录 |

## Job 明细

| Job | 结果 |
|---|---|
| `import-check (3.13)` | success |
| `flutter-auth-gate` | success |
| `security-isolation` | success |
| `cad-acceptance-gate` | success |
| `native-cad-gate` | success |
| `offline-mock-regression` | success |
| `manual-collection` | success |
| `collect-audit` | success |
| `report-diff` | success |

该 CI 覆盖的是证据提交 `7531b9f`，不改变真实 L0-05 的失败结论。真实实验只执行一次，`run_id` 已消费；未强推、未合并 PR #32。
