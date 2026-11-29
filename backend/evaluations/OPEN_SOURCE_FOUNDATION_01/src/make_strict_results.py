"""Create a strict-JSON derivative of the frozen B-line result.

The raw result is intentionally kept unchanged.  Python's json module accepts
Infinity/NaN by default, which is not valid RFC 8259 JSON.  This script replaces
every non-finite number with null, records its JSON path and original token in
a side table, and writes a separate derivative with allow_nan=False.
"""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "results" / "b_planegcs_results.json"
OUT = ROOT / "results" / "b_planegcs_results.strict.json"


def walk(value: Any, path: str, replacements: list[dict[str, Any]]) -> Any:
    if isinstance(value, dict):
        return {key: walk(item, f"{path}.{key}" if path else key, replacements) for key, item in value.items()}
    if isinstance(value, list):
        return [walk(item, f"{path}[{index}]", replacements) for index, item in enumerate(value)]
    if isinstance(value, float) and not math.isfinite(value):
        token = "Infinity" if value > 0 else "-Infinity" if value < 0 else "NaN"
        replacements.append({"path": path, "original": token, "replacement": None})
        return None
    return value


def main() -> None:
    raw_bytes = RAW.read_bytes()
    payload = json.loads(raw_bytes.decode("utf-8"))
    replacements: list[dict[str, Any]] = []
    strict = walk(payload, "", replacements)
    strict["strict_json"] = {
        "schema": "cad.planegcs-results.strict.v1",
        "source": RAW.name,
        "source_sha256": hashlib.sha256(raw_bytes).hexdigest(),
        "policy": "non-finite numbers become null; original token is recorded in non_finite_values",
        "non_finite_values": replacements,
    }
    text = json.dumps(strict, ensure_ascii=False, indent=2, allow_nan=False)
    OUT.write_text(text + "\n", encoding="utf-8")
    print(f"wrote {OUT.name}: {len(replacements)} non-finite values replaced")


if __name__ == "__main__":
    main()
