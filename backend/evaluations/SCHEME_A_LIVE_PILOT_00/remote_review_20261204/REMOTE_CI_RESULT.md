# 远端 CI 结果

## 1. 结论

`REMOTE_CI_SUCCESS`。固定 HEAD `d795030bb592fd3577afbafc6044734a6cd93626` 已普通推送至 PR #32 分支，远端 CI 全部成功。

## 2. Run 身份

| 项 | 值 |
|---|---|
| workflow | `release-test-01-regression` |
| run_id | `47261587563` |
| run_number | `169` |
| event | `pull_request` |
| head_branch | `scheme-a/live-pilot-00-send-gate` |
| head_sha | `d795030bb592fd3577afbafc6044734a6cd93626` |
| base_sha | `9dd48d0853423c3eece837a9797013d2093a2b6b` |
| PR | #32，Draft，未合并 |
| 页面 | https://github.com/CYG66/xikao1_-app/actions/runs/47261587563 |

## 3. 结果

- 运行状态：`completed`
- 运行结论：`Success`
- Job 数：9
- 成功：9
- 失败：0
- 进行中：0

Job：

1. `import-check`（matrix，1 job）
2. `flutter-auth-gate`
3. `security-isolation`
4. `cad-acceptance-gate`
5. `native-cad-gate`
6. `offline-mock-regression`
7. `manual-collection`
8. `collect-audit`
9. `report-diff`

## 4. 证据说明

GitHub REST API 在轮询时返回 `403 rate limit exceeded`，因此状态由官方 Actions run 页面读取：页面显示 `Success`，9 个 job 均为 `completed successfully`，无 `failed`、无 `in progress`。远端分支 `refs/heads/scheme-a/live-pilot-00-send-gate` 已核验指向 `d795030bb592fd3577afbafc6044734a6cd93626`。

未强推、未合并、未进入 L1/L2。
