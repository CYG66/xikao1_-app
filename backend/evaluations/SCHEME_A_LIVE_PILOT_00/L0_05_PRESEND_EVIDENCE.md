# L0-05 发送前验证与逐请求预留证据

- run_id：`SCHEME-A-L0-20261204-05`
- 离线彩排记录 SHA-256：`4e993d8549dd3654c3b933dbde5838de8f73c181c851f1c0df99a0d2840d91b3`
- 九项发送前验证：全部通过
- 离线彩排：committed；请求 9 次；事务 ok；外部独立验收 verified

## 九项验证

| # | 验证项 | 结果 | 证据节点 |
| --- | --- | --- | --- |
| 1 | 原生来源消歧 | PASS | `tests/scheme_a/test_agent_reliability_02.py::test_counterexample_native_plan_source_occurrence` |
| 2 | 合法多个对象不被误拦截 | PASS | `tests/scheme_a/test_agent_reliability_02.py::test_counterexample_two_circles_and_one_line` |
| 3 | 重复逻辑操作不产生额外对象 | PASS | `tests/scheme_a/test_agent_reliability_02.py::test_counterexample_repeated_logical_operation_adds_nothing` |
| 4 | 验收协议错误保持原候选 | PASS | `tests/scheme_a/test_live_control_protocol_r02.py::test_candidate_built_but_verifier_exception_does_not_commit` |
| 5 | 可信候选错误才触发定向修复 | PASS | `tests/scheme_a/test_agent_reliability_02.py::test_counterexample_failure_routing_evidence_gate` |
| 6 | 阶段额度在第 9 次初始生成请求前阻断 | PASS | `tests/scheme_a/test_agent_reliability_02.py::test_counterexample_ninth_initial_generation_is_blocked; tests/scheme_a/test_agent_reliability_02.py::test_counterexample_live_ledger_stage_quota_before_send` |
| 7 | 全局 20 次边界 | PASS | `tests/scheme_a/test_agent_reliability_02.py::test_counterexample_global_twenty_request_boundary` |
| 8 | 修复与复验预算不足时停止 | PASS | `tests/scheme_a/test_agent_reliability_02.py::test_counterexample_repair_capacity_shortage_stops_before_redraw` |
| 9 | 完整生成、验收、事务及回读 | PASS | `tests/scheme_a/test_formal_entry_rehearsal.py::test_formal_entry_offline_rehearsal` |

## 逐请求 token 预留与合成压力

| 序 | 角色/阶段 | 发送前输入上界 | 输出上界 | 费用上界 USD | 实际输入 | 实际输出 | 实际费用 USD |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | generator/initial_generation | 47412 | 2000 | 0.01662360 | 4600 | 820 | 0.00236400 |
| 2 | generator/initial_generation | 51876 | 2000 | 0.01796280 | 4860 | 875 | 0.00250800 |
| 3 | generator/initial_generation | 56494 | 2000 | 0.01934820 | 5120 | 930 | 0.00265200 |
| 4 | generator/initial_generation | 59709 | 2000 | 0.02031270 | 5380 | 985 | 0.00279600 |
| 5 | verifier/initial_verification | 15596 | 2000 | 0.00707880 | 5200 | 1040 | 0.00280800 |
| 6 | verifier/initial_verification | 20287 | 2000 | 0.00848610 | 5510 | 1105 | 0.00297900 |
| 7 | verifier/initial_verification | 26126 | 2000 | 0.01023780 | 5820 | 1170 | 0.00315000 |
| 8 | verifier/initial_verification | 40406 | 2000 | 0.01452180 | 6130 | 1235 | 0.00332100 |
| 9 | verifier/initial_verification | 44544 | 2000 | 0.01576320 | 6440 | 1300 | 0.00349200 |

- 实际合计：49060 输入 + 9460 输出 = 58520 tokens；0.02607000 USD。
- 单请求最大预留：61709 tokens；单请求最大输出上界：2000。
- 逐请求上界机械求和：380450 tokens（在飞预留，结算后释放，不是并发总量）。
- 预算内判定：{"requests": true, "input_tokens": true, "output_tokens": true, "max_total_tokens": true, "cost_usd": true, "per_request_output": true, "initial_generation_stage": true, "initial_verification_stage": true, "repair_stage": true}

