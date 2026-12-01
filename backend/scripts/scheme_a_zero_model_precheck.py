#!/usr/bin/env python3
"""Zero-model preflight for Scheme A / A1 offline tests.

Run from ``backend`` before pytest.  It performs no network call and writes a
machine-readable result to stdout.  A non-zero exit status means the test
environment is not allowed to start.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

MODEL_KEYS = (
    "DEEPSEEK_API_KEY",
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "GEMINI_API_KEY",
    "QWEN_API_KEY",
    "KIMI_API_KEY",
    "GLM_API_KEY",
    "MINIMAX_API_KEY",
    "ARK_API_KEY",
    "VOLCENGINE_API_KEY",
    "DOUBAO_API_KEY",
    "XLINE_MODEL_API_KEY",
)


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    guard = root / "tests" / "scheme_a" / "conftest.py"
    checks = {
        "external_network_opt_in": os.getenv("XLINE_ALLOW_EXTERNAL_TEST_NETWORK", "").strip(),
        "model_keys_present": sorted(name for name in MODEL_KEYS if os.getenv(name, "").strip()),
        "offline_guard_file": str(guard),
        "offline_guard_present": guard.is_file(),
        "xline_offline_model_guard": os.getenv("XLINE_OFFLINE_MODEL_GUARD", ""),
        "python": sys.version.split()[0],
    }
    failures: list[str] = []
    if checks["external_network_opt_in"] == "1":
        failures.append("XLINE_ALLOW_EXTERNAL_TEST_NETWORK=1 is forbidden for A1")
    if checks["model_keys_present"]:
        failures.append("model credentials are present: " + ",".join(checks["model_keys_present"]))
    if not checks["offline_guard_present"]:
        failures.append("A1 zero-model conftest is missing")
    result = {
        "status": "ZERO_MODEL_PRECHECK_OK" if not failures else "ZERO_MODEL_PRECHECK_FAILED",
        "checks": checks,
        "failures": failures,
        "model_calls": 0,
        "network_calls": 0,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
