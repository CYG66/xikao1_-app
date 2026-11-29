# 临时探针脚本

这些脚本用于验证真实 API 行为（PlaneGCS 圆弧字段、OCP 绑定差异、CW 圆弧参数、复合路径、冲突/退化行为）。它们不是正式 runner，不作为生产代码。

保留原因：失败样本和 API 差异是证据；正式结论以 `src/run_*.py` 和 `results/*.json` 为准。

运行前需设置 `PYTHONPATH` 指向 `src`，并使用 Python 3.12 POC 环境。
