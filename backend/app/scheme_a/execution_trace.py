"""Event-level execution trace for the LIVE dual-agent loop.

The trace is written as each event happens, not reconstructed from a successful
return value.  That distinction is the R02-02 requirement: an exception in turn
three must still leave turns one and two and every attempted tool call on disk.

Only operational metadata is stored.  API keys, authorization headers, hidden
chain-of-thought and raw provider response bodies are never accepted by this
module; any mapping key that looks secret is redacted before serialization.
"""
from __future__ import annotations

import hashlib
import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

_SECRET_KEYS = frozenset(
    {
        "api_key",
        "apikey",
        "authorization",
        "auth",
        "bearer",
        "cookie",
        "set-cookie",
        "password",
        "secret",
        "token",
        "access_token",
        "refresh_token",
        "deepseek_api_key",
        "x-api-key",
        "reasoning_content",
        "chain_of_thought",
        "hidden_reasoning",
        "raw_response",
        "response_body",
    }
)

_MAX_STRING = 1200
_MAX_LIST = 100
_MAX_DEPTH = 6


def _is_secret_key(key: str) -> bool:
    lowered = key.lower().replace("-", "_")
    return (
        lowered in _SECRET_KEYS
        or lowered.endswith("_api_key")
        or lowered.endswith("_authorization")
        or lowered.endswith("_password")
        or lowered.endswith("_secret")
        or lowered.endswith("_token")
    )


def sanitize(value: Any, *, depth: int = 0) -> Any:
    """Return a bounded, secret-free JSON value suitable for an audit log."""
    if depth > _MAX_DEPTH:
        return "[TRUNCATED_DEPTH]"
    if isinstance(value, Mapping):
        result: dict[str, Any] = {}
        for key, item in value.items():
            name = str(key)
            if _is_secret_key(name):
                result[name] = "[REDACTED]"
            else:
                result[name] = sanitize(item, depth=depth + 1)
        return result
    if isinstance(value, (list, tuple)):
        return [sanitize(item, depth=depth + 1) for item in list(value)[:_MAX_LIST]]
    if isinstance(value, str):
        if len(value) <= _MAX_STRING:
            return value
        return value[:_MAX_STRING] + f"...[truncated:{len(value)}]"
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    return str(value)[:200]


def _sha256(value: Any) -> str:
    payload = json.dumps(
        sanitize(value), ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


class ExecutionTrace:
    """Append-only JSONL event log plus a deterministic summary."""

    def __init__(self, path: str | Path, *, run_id: str, case_id: str) -> None:
        self.path = Path(path)
        self.run_id = str(run_id)
        self.case_id = str(case_id)
        self._lock = threading.Lock()
        self._seq = 0
        self._events: list[dict[str, Any]] = []
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # A run has one trace.  Refuse to silently mix a second run into an
        # existing file; the caller must choose a fresh workspace.
        self._handle = self.path.open("x", encoding="utf-8")

    def close(self) -> None:
        with self._lock:
            if not self._handle.closed:
                self._handle.flush()
                self._handle.close()

    def __enter__(self) -> "ExecutionTrace":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    def record(
        self,
        event_type: str,
        *,
        agent_role: str | None = None,
        turn: int | None = None,
        provider_request_id: str | None = None,
        provider_tool_call_id: str | None = None,
        action: str | None = None,
        tool_id: str | None = None,
        arguments: Any = None,
        status: str | None = None,
        error_code: str | None = None,
        result: Any = None,
        evidence_ids: Any = None,
        workspace_revision: Any = None,
        geometry_hash: str | None = None,
        detail: Any = None,
    ) -> dict[str, Any]:
        with self._lock:
            self._seq += 1
            event = {
                "schema": "cad.live-execution-event.v1",
                "seq": self._seq,
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "run_id": self.run_id,
                "case_id": self.case_id,
                "agent_role": agent_role,
                "turn": turn,
                "event_type": str(event_type),
                "provider_request_id": provider_request_id,
                "provider_tool_call_id": provider_tool_call_id,
                "action": action,
                "tool_id": tool_id,
                "arguments_sha256": _sha256(arguments) if arguments is not None else None,
                "arguments": sanitize(arguments) if arguments is not None else None,
                "status": status,
                "error_code": error_code,
                "result_summary": sanitize(result) if result is not None else None,
                "evidence_ids": sanitize(evidence_ids) if evidence_ids is not None else None,
                "workspace_revision": workspace_revision,
                "geometry_hash": geometry_hash,
                "detail": sanitize(detail) if detail is not None else None,
            }
            self._events.append(event)
            self._handle.write(json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n")
            self._handle.flush()
            return event

    def summary(self) -> dict[str, Any]:
        with self._lock:
            events = list(self._events)
        model_turns = {
            (event.get("agent_role"), event.get("turn"))
            for event in events
            if event.get("event_type") in {"model_request", "model_response", "model_exception"}
        }
        responses = [event for event in events if event.get("event_type") == "model_response"]
        exceptions = [event for event in events if event.get("event_type") == "model_exception"]
        tool_attempts = [
            event for event in events if event.get("event_type") == "tool_attempt"
        ]
        tool_executions = [
            event for event in events if event.get("event_type") == "tool_execution"
        ]
        tool_rejections = [
            event for event in events if event.get("event_type") == "tool_rejection"
        ]
        control_attempts = [
            event for event in events if event.get("event_type") == "control_attempt"
        ]
        control_rejections = [
            event for event in events if event.get("event_type") == "control_rejection"
        ]
        control_executions = [
            event for event in events if event.get("event_type") == "control_execution"
        ]
        candidate_operations = [
            event for event in events if event.get("event_type") == "candidate_operation"
        ]
        preflights = [
            event for event in events if event.get("event_type") == "send_preflight"
        ]
        budget_reservations = [
            event for event in events if event.get("event_type") == "budget_reserved"
        ]
        send_attempts = [
            event for event in events if event.get("event_type") == "send_attempt"
        ]
        response_settlements = [
            event for event in events if event.get("event_type") == "response_settled"
        ]
        send_blocks = [
            event for event in events if event.get("event_type") == "send_blocked"
        ]
        send_exceptions = [
            event for event in events if event.get("event_type") == "send_exception"
        ]
        return {
            "schema": "cad.live-execution-summary.v1",
            "run_id": self.run_id,
            "case_id": self.case_id,
            "event_count": len(events),
            "agent_rounds": len({role for role, _ in model_turns if role}),
            "model_requests": len(model_turns),
            "generator_requests": len(
                {turn for role, turn in model_turns if role == "generator"}
            ),
            "verifier_requests": len(
                {turn for role, turn in model_turns if role == "verifier"}
            ),
            "successful_responses": len(
                [event for event in responses if event.get("status") == "ok"]
            ),
            "failed_responses": len(
                [event for event in responses if event.get("status") not in {None, "ok"}]
            )
            + len(exceptions),
            "tool_attempts": len(tool_attempts),
            "tool_executions": len(tool_executions),
            "tool_rejections": len(tool_rejections),
            "tool_calls": len(tool_executions),
            "control_attempts": len(control_attempts),
            "control_executions": len(control_executions),
            "control_rejections": len(control_rejections),
            "candidate_operations": len(candidate_operations),
            "send_preflights": len(preflights),
            "budget_reservations": len(budget_reservations),
            "send_attempts": len(send_attempts),
            "responses_settled": len(response_settlements),
            "send_blocks": len(send_blocks),
            "send_exceptions": len(send_exceptions),
            "requests_sent": len(send_attempts),
            "provider_tool_call_pairs": self._call_pairs(events),
            "trace_path": str(self.path),
            "trace_sha256": self._file_sha256(),
        }

    def _file_sha256(self) -> str | None:
        with self._lock:
            if not self._handle.closed:
                self._handle.flush()
        try:
            return hashlib.sha256(self.path.read_bytes()).hexdigest()
        except OSError:
            return None

    @staticmethod
    def _call_pairs(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
        by_id: dict[str, dict[str, Any]] = {}
        for event in events:
            call_id = event.get("provider_tool_call_id")
            if not call_id:
                continue
            pair = by_id.setdefault(
                call_id,
                {
                    "provider_tool_call_id": call_id,
                    "attempted": False,
                    "executed": False,
                    "rejected": False,
                    "observation_event_seq": None,
                },
            )
            if event.get("event_type") in {"tool_attempt", "control_attempt"}:
                pair["attempted"] = True
            if event.get("event_type") in {"tool_execution", "control_execution"}:
                pair["executed"] = True
            if event.get("event_type") in {"tool_rejection", "control_rejection"}:
                pair["rejected"] = True
            if event.get("event_type") in {"tool_observation", "control_observation"}:
                pair["observation_event_seq"] = event.get("seq")
        return sorted(by_id.values(), key=lambda item: item["provider_tool_call_id"])


__all__ = ["ExecutionTrace", "sanitize"]
