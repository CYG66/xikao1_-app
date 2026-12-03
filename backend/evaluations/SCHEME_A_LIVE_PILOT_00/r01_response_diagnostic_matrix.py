"""Emit the R01 response-classification matrix from synthetic provider bodies.

No network and no real model call.  The output records only the same bounded,
desensitized fields that the production diagnostic may persist.
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from app.scheme_a.live_provider import classify_response  # noqa: E402

OUTPUT = pathlib.Path(__file__).resolve().parent / "r01_response_diagnostic_matrix.json"
MODEL = "deepseek-flash"


def body_sha(body: object) -> str:
    return hashlib.sha256(
        json.dumps(body, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()


def valid_body(**overrides):
    body = {
        "id": "chatcmpl-synthetic",
        "model": MODEL,
        "choices": [{
            "index": 0,
            "finish_reason": "stop",
            "message": {"role": "assistant", "content": '{"action":"query_scene"}'},
        }],
        "usage": {
            "prompt_tokens": 100,
            "completion_tokens": 20,
            "total_tokens": 120,
            "prompt_cache_hit_tokens": 0,
        },
    }
    body.update(overrides)
    return body


CASES = [
    ("http_400", 400, {"error": {"code": "invalid_request_error", "type": "invalid_request_error", "message": "bad messages key sk-abcdef123456"}}),
    ("http_200_error_body", 200, {"error": {"code": "invalid_request_error", "type": "invalid_request_error", "message": "bad message order"}, "usage": {"prompt_tokens": 10, "completion_tokens": 2, "total_tokens": 12}}),
    ("schema_invalid", 200, {"model": MODEL}),
    ("model_missing", 200, {k: v for k, v in valid_body().items() if k != "model"}),
    ("model_unknown", 200, valid_body(model="deepseek-unknown")),
    ("usage_missing", 200, {k: v for k, v in valid_body().items() if k != "usage"}),
    ("usage_invalid", 200, valid_body(usage={"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 999})),
    ("valid", 200, valid_body()),
]


def main() -> int:
    results = {}
    for name, status, body in CASES:
        diagnostic = classify_response(
            http_status=status,
            data=body,
            expected_model=MODEL,
            body_sha256=body_sha(body),
        )
        results[name] = {
            "classification": diagnostic["classification"],
            "http_status": diagnostic["http_status"],
            "model_present": diagnostic["model_present"],
            "actual_response_model": diagnostic["actual_response_model"],
            "error_code": diagnostic["error_code"],
            "error_type": diagnostic["error_type"],
            "error_message": diagnostic["error_message"],
            "finish_reason": diagnostic["finish_reason"],
            "usage_present": diagnostic["usage_present"],
            "usage_valid": diagnostic["usage_valid"],
            "usage_trusted": diagnostic["usage_trusted"],
            "response_body_sha256": diagnostic["response_body_sha256"],
            "top_level_keys": diagnostic["top_level_keys"],
        }
    payload = {
        "schema": "cad.live-pilot-r01-response-diagnostic-matrix.v1",
        "network_used": False,
        "model_call_used": False,
        "expected_model": MODEL,
        "results": results,
        "coverage": {
            "response_classes": sorted({item["classification"] for item in results.values()}),
            "output_rejected": "covered separately by test_output_rejected_uses_known_usage_and_stops",
        },
        "safety": {
            "api_key_or_auth_header_stored": False,
            "hidden_chain_of_thought_stored": False,
            "raw_body_stored": False,
            "error_message_redacted": results["http_400"]["error_message"],
        },
    }
    OUTPUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "output": str(OUTPUT),
        "classifications": {name: item["classification"] for name, item in results.items()},
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
