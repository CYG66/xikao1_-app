"""Reconcile the closed L0-01 live ledger with the A5 aggregate.

Read-only over the historical evidence: this script never rewrites the ledger,
the live record, or the manifest.  It treats ``request_started`` as the
authoritative send event, which is the R03 rule, and reports the delta against
the aggregate that was persisted at the time of the failed run.
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
WORKSPACE = HERE / "l0_live_workspace_SCHEME-A-L0-20261203-01"
LEDGER = WORKSPACE / "live-ledger.jsonl"
RECORD = HERE / "l0_live_record.json"
OUTPUT = HERE / "r01_live_accounting_reconciliation.json"
RUN_ID = "SCHEME-A-L0-20261203-01"


def sha256(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    events = [
        json.loads(line)
        for line in LEDGER.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    started: dict[str, dict] = {}
    settled: dict[str, dict] = {}
    stopped: list[str] = []
    for event in events:
        kind = event.get("event")
        record = event.get("record") or {}
        request_id = record.get("request_id")
        if kind == "request_started" and request_id:
            started[request_id] = record
            if len(started) > 2:
                raise AssertionError("unexpected third send attempt in closed run")
        elif kind == "request_settled" and request_id:
            settled[request_id] = record
        elif kind == "ledger_stopped":
            stopped.append(str(event.get("reason") or ""))

    known = {
        request_id: record
        for request_id, record in settled.items()
        if record.get("usage_available") is True
    }
    unknown = {
        request_id: record
        for request_id, record in started.items()
        if request_id not in known
    }
    successful = {
        request_id: record
        for request_id, record in known.items()
        if record.get("status") == "succeeded"
    }
    failed = {
        request_id: record
        for request_id, record in started.items()
        if request_id not in successful
    }
    confirmed_tokens = sum(
        int(record.get("prompt_tokens") or 0)
        + int(record.get("completion_tokens") or 0)
        for record in known.values()
    )
    confirmed_cost = round(
        sum(float(record.get("cost_usd") or 0.0) for record in known.values()), 12
    )
    retained_risk = round(
        sum(
            float(started[request_id].get("reserved_cost_usd") or 0.0)
            for request_id in unknown
        ),
        12,
    )
    computed = {
        "reserved_requests": len(unknown),
        "actual_send_attempts": len(started),
        "settled_requests": len(known),
        "successful_responses": len(successful),
        "failed_responses": len(failed),
        "generator_requests": sum(
            1 for record in started.values() if record.get("agent_role") == "generator"
        ),
        "verifier_requests": sum(
            1 for record in started.values() if record.get("agent_role") == "verifier"
        ),
        "usage_known_requests": len(known),
        "usage_unknown_requests": len(unknown),
        "confirmed_token_usage": confirmed_tokens,
        "confirmed_cost_estimate": confirmed_cost,
        "retained_risk_exposure": retained_risk,
        "total_known_plus_risk_usd": round(confirmed_cost + retained_risk, 12),
        "all_usage_available": bool(
            started and len(known) == len(started) and not unknown
        ),
    }
    record = json.loads(RECORD.read_text(encoding="utf-8"))
    historical = record.get("global_usage") or {}
    historical_equivalents = {
        "actual_send_attempts": historical.get("model_send_attempts"),
        "settled_requests": historical.get("model_requests"),
        "successful_responses": historical.get("model_requests"),
        "failed_responses": 0 if historical.get("model_requests") == 1 else None,
        "usage_known_requests": historical.get("model_requests"),
        "usage_unknown_requests": 0 if historical.get("usage_available") else None,
        "confirmed_token_usage": (
            int(historical.get("input_tokens") or 0)
            + int(historical.get("output_tokens") or 0)
        ),
        "confirmed_cost_estimate": historical.get("actual_cost_usd"),
        "retained_risk_exposure": round(
            sum(
                float(item.get("reserved_cost_usd") or 0.0)
                for item in (record.get("requests") or [])
                if item.get("usage_available") is False
            ),
            12,
        ),
    }
    deltas = {
        key: {
            "historical_equivalent": historical_equivalents.get(key),
            "from_live_ledger": value,
            "delta": (
                None
                if not isinstance(historical_equivalents.get(key), (int, float))
                else round(value - historical_equivalents[key], 12)
            ),
        }
        for key, value in computed.items()
        if key != "all_usage_available"
    }
    payload = {
        "schema": "cad.live-pilot-r01-accounting-reconciliation.v1",
        "run_id": RUN_ID,
        "authority": "request_started events in live-ledger.jsonl",
        "ledger_path": LEDGER.name,
        "ledger_sha256": sha256(LEDGER),
        "record_path": RECORD.name,
        "record_sha256": sha256(RECORD),
        "historical_record_modified": False,
        "request_ids": {
            "started": sorted(started),
            "settled_with_usage": sorted(known),
            "unknown_usage": sorted(unknown),
        },
        "ledger_stop_reasons": stopped,
        "computed_from_ledger": computed,
        "historical_global_usage": {
            key: historical.get(key)
            for key in (
                "model_requests",
                "model_send_attempts",
                "generation_requests",
                "verification_requests",
                "input_tokens",
                "output_tokens",
                "actual_cost_usd",
                "usage_available",
            )
        },
        "deltas": deltas,
        "errata": (
            "The historical A5 aggregate counted one send because the second "
            "request was rejected before usage settlement. The live ledger's "
            "two request_started events are authoritative. The historical file "
            "is preserved unchanged; this reconciliation is the correction of "
            "record for reporting and cumulative project cost."
        ),
        "verdict": "RECONCILED_WITH_HISTORICAL_DELTA",
    }
    expected = {
        "actual_send_attempts": 2,
        "successful_responses": 1,
        "failed_responses": 1,
        "usage_known_requests": 1,
        "usage_unknown_requests": 1,
        "confirmed_token_usage": 5273,
    }
    for key, value in expected.items():
        if computed[key] != value:
            raise AssertionError(f"{key}: {computed[key]} != {value}")
    if computed["all_usage_available"]:
        raise AssertionError("closed failed run cannot claim all usage available")
    OUTPUT.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps({
        "output": str(OUTPUT),
        "actual_send_attempts": computed["actual_send_attempts"],
        "confirmed_token_usage": computed["confirmed_token_usage"],
        "retained_risk_exposure": computed["retained_risk_exposure"],
        "all_usage_available": computed["all_usage_available"],
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
