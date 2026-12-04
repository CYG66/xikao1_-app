"""Run R02 offline verification and write machine-readable result evidence."""
from __future__ import annotations

import json
import os
import pathlib
import re
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PYTHON = sys.executable
ENV = dict(os.environ)
ENV["PYTHONPATH"] = str(ROOT)
ENV.setdefault("XLINE_TEST_ISOLATION_ROOT", str(ROOT / ".test-isolation"))

NINE = [
    "tests/test_c_round8_caller_wiring.py::test_A1_single_heart_uses_backend_binding_and_heart_channel",
    "tests/test_c_round8_caller_wiring.py::test_A9_reconstructed_single_heart_fixture_is_not_history_replay",
    "tests/test_c_round9_g1_summary_guard.py::test_A1_and_A9_heart_fixtures_still_not_accepted",
    "tests/test_cad_construction.py::test_parametric_sampling_accounts_for_final_layout_amplification",
    "tests/test_cad_final_source_contract.py::test_upper_bound_not_equality_and_local_size_not_whole_size",
    "tests/test_cad_final_source_contract.py::test_multi_object_single_subject_size_is_not_measured_as_overall",
    "tests/test_cad_final_source_contract.py::test_explicit_overall_size_still_measures_all_objects",
    "tests/test_integration_m2m3_defaults.py::test_missing_environment_variables_default_to_off",
    "tests/test_integration_m2m3_defaults.py::test_flags_are_independent",
]


def run(args: list[str]) -> tuple[int, str]:
    completed = subprocess.run(
        [PYTHON, "-m", "pytest", *args],
        cwd=ROOT,
        env=ENV,
        text=True,
        capture_output=True,
    )
    return completed.returncode, completed.stdout + completed.stderr


def parse_summary(output: str) -> dict:
    tail = output.strip().splitlines()[-1] if output.strip() else ""
    counts = {}
    for number, word in re.findall(r"(\d+)\s+(passed|failed|skipped|error|errors)", tail):
        counts[word] = int(number)
    return {"last_line": tail, **counts}


def main() -> int:
    targeted_code, targeted_out = run([
        "tests/scheme_a/test_live_control_protocol_r02.py", "-q", "--no-header",
    ])
    full_code, full_out = run(["tests/scheme_a", "-q", "--no-header"])
    nine_code, nine_out = run([*NINE, "-v", "--tb=no", "--no-header"])
    failed_nodes = re.findall(r"^FAILED\s+(\S+)", nine_out, flags=re.MULTILINE)
    result = {
        "schema": "cad.scheme-a-r02-offline-verification.v1",
        "targeted": {
            "command": "pytest tests/scheme_a/test_live_control_protocol_r02.py -q --no-header",
            "exit_code": targeted_code,
            "summary": parse_summary(targeted_out),
            "output": targeted_out,
        },
        "full_scheme_a": {
            "command": "pytest tests/scheme_a -q --no-header",
            "exit_code": full_code,
            "summary": parse_summary(full_out),
            "output": full_out,
        },
        "nine_frozen_failures": {
            "command": "pytest <nine frozen node ids> -v --tb=no --no-header",
            "exit_code": nine_code,
            "expected": NINE,
            "failed_nodes": failed_nodes,
            "exact_match": failed_nodes == NINE,
            "summary": parse_summary(nine_out),
            "output": nine_out,
        },
        "no_network_request": True,
    }
    (HERE / "r02_test_results.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps({
        "targeted": result["targeted"]["summary"],
        "full": result["full_scheme_a"]["summary"],
        "nine": result["nine_frozen_failures"]["summary"],
        "nine_exact_match": result["nine_frozen_failures"]["exact_match"],
    }, ensure_ascii=False))
    return 0 if targeted_code == 0 and full_code == 0 and nine_code == 1 and result["nine_frozen_failures"]["exact_match"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
