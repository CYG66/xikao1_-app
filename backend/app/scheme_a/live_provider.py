"""Fail-closed live provider adapter and request-level ledger for LIVE-PILOT-00.

Nothing in this module sends a request unless the explicit live switch is on
*and* every frozen experiment pin matches.  The default is off even when a
valid provider credential exists in the environment.  The adapter deliberately
does not retry: every call to ``send`` is one counted send attempt, so any
transport-level retry implemented elsewhere must obtain a new reservation.

The module is offline-testable through an injected transport.  The real
transport is the pre-existing :class:`DeepSeekTransport`; this adapter only
owns admission, usage accounting and structured-output validation.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Protocol

from ..agent_service_config import PROVIDERS
from ..deepseek_transport import DeepSeekTransport
from ..eval_token_bound import input_token_upper_bound
from ..integration_profile import require_external_model_calls_permitted

LIVE_SEND_ENV = "SCHEME_A_LIVE_SEND"
RUN_ID_ENV = "SCHEME_A_LIVE_RUN_ID"
MODEL_ENV = "SCHEME_A_LIVE_MODEL"
CODE_VERSION_ENV = "SCHEME_A_LIVE_CODE_VERSION"
PROMPT_SHA_ENV = "SCHEME_A_LIVE_PROMPT_SHA256"
TOOLS_SHA_ENV = "SCHEME_A_LIVE_TOOLS_SHA256"
CASE_IDS_ENV = "SCHEME_A_LIVE_CASE_IDS"
REQUEST_LIMIT_ENV = "SCHEME_A_LIVE_REQUEST_LIMIT"
INPUT_TOKENS_ENV = "SCHEME_A_LIVE_INPUT_TOKENS"
OUTPUT_TOKENS_ENV = "SCHEME_A_LIVE_OUTPUT_TOKENS"
COST_USD_ENV = "SCHEME_A_LIVE_COST_USD"
WALL_SECONDS_ENV = "SCHEME_A_LIVE_WALL_SECONDS"
INPUT_PRICE_ENV = "SCHEME_A_LIVE_INPUT_USD_PER_MTOK"
OUTPUT_PRICE_ENV = "SCHEME_A_LIVE_OUTPUT_USD_PER_MTOK"
LEDGER_PATH_ENV = "SCHEME_A_LIVE_LEDGER"

PROVIDER = "deepseek"
ROLES = frozenset({"generator", "verifier"})
GENERATOR_TOOL_IDS = frozenset(
    {
        "scene.get",
        "scene.get_object",
        "construct.line",
        "construct.circle",
        "edit.translate",
        "measure.radius",
        "measure.length",
        "measure.distance",
        "version.diff",
        "constraint.capabilities",
    }
)
VERIFIER_TOOL_IDS = frozenset(
    {
        "scene.get",
        "scene.get_object",
        "measure.radius",
        "measure.length",
        "measure.distance",
        "version.diff",
        "constraint.capabilities",
    }
)
PIN_FIELDS = (
    RUN_ID_ENV,
    MODEL_ENV,
    CODE_VERSION_ENV,
    PROMPT_SHA_ENV,
    TOOLS_SHA_ENV,
    CASE_IDS_ENV,
    REQUEST_LIMIT_ENV,
    INPUT_TOKENS_ENV,
    OUTPUT_TOKENS_ENV,
    COST_USD_ENV,
    WALL_SECONDS_ENV,
    INPUT_PRICE_ENV,
    OUTPUT_PRICE_ENV,
)


class LiveSendBlocked(RuntimeError):
    """Raised before any request bytes exist."""

    def __init__(self, reason: str, detail: str = "") -> None:
        self.reason = reason
        self.detail = detail
        super().__init__(reason if not detail else f"{reason}:{detail}")


class LiveUsageError(RuntimeError):
    """Raised when provider usage is missing, malformed or inconsistent."""


class ModelOutputRejected(RuntimeError):
    """Raised when a model output would escape the CAD tool allowlist."""


def _truthy(value: str | None) -> bool:
    return bool(value and value.strip().lower() in {"1", "true", "yes", "on"})


def _required(env: Mapping[str, str], name: str) -> str:
    value = str(env.get(name) or "").strip()
    if not value:
        raise LiveSendBlocked("missing_live_pin", name)
    return value


def _positive_int(env: Mapping[str, str], name: str) -> int:
    raw = _required(env, name)
    try:
        value = int(raw)
    except ValueError as error:
        raise LiveSendBlocked("invalid_live_pin", name) from error
    if value <= 0:
        raise LiveSendBlocked("invalid_live_pin", name)
    return value


def _positive_float(env: Mapping[str, str], name: str) -> float:
    raw = _required(env, name)
    try:
        value = float(raw)
    except ValueError as error:
        raise LiveSendBlocked("invalid_live_pin", name) from error
    if value <= 0:
        raise LiveSendBlocked("invalid_live_pin", name)
    return value


def canonical_hash(value: Any) -> str:
    body = json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(body).hexdigest()


def _require_sha256(value: str, name: str) -> str:
    if len(value) != 64 or any(char not in "0123456789abcdef" for char in value):
        raise LiveSendBlocked("invalid_live_pin", name)
    return value


def _prompt_pins(
    raw: str, case_ids: frozenset[str]
) -> tuple[str, dict[str, str]]:
    """Parse one global prompt hash or per-case ``case=sha`` pins."""
    text = str(raw or "").strip()
    if "=" not in text:
        return _require_sha256(text, PROMPT_SHA_ENV), {}
    pins: dict[str, str] = {}
    for item in text.split(","):
        case_id, separator, digest = item.partition("=")
        case_id = case_id.strip()
        if not separator or not case_id or case_id in pins:
            raise LiveSendBlocked("invalid_live_pin", PROMPT_SHA_ENV)
        pins[case_id] = _require_sha256(digest.strip(), PROMPT_SHA_ENV)
    if set(pins) != set(case_ids):
        raise LiveSendBlocked("invalid_live_pin", PROMPT_SHA_ENV)
    return "", pins


@dataclass(frozen=True)
class LivePilotPolicy:
    send_enabled: bool = False
    run_id: str = ""
    model: str = ""
    code_version: str = ""
    prompt_sha256: str = ""
    prompt_sha256_by_case: Mapping[str, str] = field(default_factory=dict)
    tools_sha256: str = ""
    case_ids: frozenset[str] = field(default_factory=frozenset)
    request_limit: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    wall_seconds: float = 0.0
    input_usd_per_mtok: float = 0.0
    output_usd_per_mtok: float = 0.0

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> "LivePilotPolicy":
        env = os.environ if environ is None else environ
        if not _truthy(env.get(LIVE_SEND_ENV)):
            # Frozen default: do not read or validate any other live pin.
            return cls()
        case_ids = frozenset(
            item.strip()
            for item in _required(env, CASE_IDS_ENV).split(",")
            if item.strip()
        )
        if not case_ids:
            raise LiveSendBlocked("invalid_live_pin", CASE_IDS_ENV)
        prompt_sha256, prompt_by_case = _prompt_pins(
            _required(env, PROMPT_SHA_ENV), case_ids
        )
        return cls(
            send_enabled=True,
            run_id=_required(env, RUN_ID_ENV),
            model=_required(env, MODEL_ENV),
            code_version=_required(env, CODE_VERSION_ENV),
            prompt_sha256=prompt_sha256,
            prompt_sha256_by_case=prompt_by_case,
            tools_sha256=_require_sha256(
                _required(env, TOOLS_SHA_ENV), TOOLS_SHA_ENV
            ),
            case_ids=case_ids,
            request_limit=_positive_int(env, REQUEST_LIMIT_ENV),
            input_tokens=_positive_int(env, INPUT_TOKENS_ENV),
            output_tokens=_positive_int(env, OUTPUT_TOKENS_ENV),
            cost_usd=_positive_float(env, COST_USD_ENV),
            wall_seconds=_positive_float(env, WALL_SECONDS_ENV),
            input_usd_per_mtok=_positive_float(env, INPUT_PRICE_ENV),
            output_usd_per_mtok=_positive_float(env, OUTPUT_PRICE_ENV),
        )

    @property
    def provider(self) -> str:
        return PROVIDER

    def prompt_pin(self, case_id: str) -> str:
        if self.prompt_sha256_by_case:
            return str(self.prompt_sha256_by_case.get(case_id) or "")
        return self.prompt_sha256

    def describe(self) -> dict[str, Any]:
        return {
            "send_enabled": self.send_enabled,
            "run_id": self.run_id,
            "provider": PROVIDER,
            "model": self.model,
            "code_version": self.code_version,
            "prompt_sha256": self.prompt_sha256,
            "prompt_sha256_by_case": dict(self.prompt_sha256_by_case),
            "tools_sha256": self.tools_sha256,
            "case_ids": sorted(self.case_ids),
            "request_limit": self.request_limit,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cost_usd": self.cost_usd,
            "wall_seconds": self.wall_seconds,
            "input_usd_per_mtok": self.input_usd_per_mtok,
            "output_usd_per_mtok": self.output_usd_per_mtok,
        }


@dataclass
class LiveReservation:
    request_id: str
    agent_role: str
    case_id: str
    context_id: str
    model: str
    prompt_sha256: str
    tools_sha256: str
    input_upper_bound: int
    max_output_tokens: int
    reserved_cost_usd: float
    started_at: float
    deadline: float


class LiveUsageLedger:
    """Append-only JSONL ledger; one file may be shared by every agent role."""

    def __init__(
        self,
        policy: LivePilotPolicy,
        path: str | Path | None = None,
    ) -> None:
        self.policy = policy
        self.path = Path(path) if path else None
        self._lock = threading.RLock()
        self._records: dict[str, dict[str, Any]] = {}
        self._stopped = False
        self._stop_reason = ""
        if self.path is not None and self.path.exists():
            self._load()

    def _load(self) -> None:
        for line in self.path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            event = json.loads(line)
            kind = event.get("event")
            if kind == "request_started":
                record = dict(event["record"])
                self._records[record["request_id"]] = record
            elif kind == "request_settled":
                record = self._records.get(event["request_id"])
                if record is None:
                    raise LiveUsageError("ledger settle without start")
                record.update(event["record"])
            elif kind == "ledger_stopped":
                self._stopped = True
                self._stop_reason = str(event.get("reason") or "")

    def _append(self, event: dict[str, Any]) -> None:
        if self.path is None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(
                json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n"
            )
            handle.flush()
            os.fsync(handle.fileno())

    def stop(self, reason: str) -> None:
        with self._lock:
            if not self._stopped:
                self._stopped = True
                self._stop_reason = reason
                self._append({"event": "ledger_stopped", "reason": reason})

    @property
    def stopped(self) -> bool:
        return self._stopped

    def _totals(self) -> dict[str, float]:
        totals = {
            "requests": 0,
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
            "cost_usd": 0.0,
            "reserved_input": 0,
            "reserved_output": 0,
            "reserved_cost_usd": 0.0,
        }
        for record in self._records.values():
            totals["requests"] += 1
            if record.get("status") == "started":
                totals["reserved_input"] += int(record["input_upper_bound"])
                totals["reserved_output"] += int(record["max_output_tokens"])
                totals["reserved_cost_usd"] += float(record["reserved_cost_usd"])
            if record.get("usage_available"):
                totals["prompt_tokens"] += int(record["prompt_tokens"])
                totals["completion_tokens"] += int(record["completion_tokens"])
                totals["total_tokens"] += int(record["total_tokens"])
                totals["cost_usd"] += float(record["cost_usd"])
        return totals

    def remaining(self) -> dict[str, float]:
        totals = self._totals()
        return {
            "requests": self.policy.request_limit - totals["requests"],
            "input_tokens": (
                self.policy.input_tokens
                - totals["prompt_tokens"]
                - totals["reserved_input"]
            ),
            "output_tokens": (
                self.policy.output_tokens
                - totals["completion_tokens"]
                - totals["reserved_output"]
            ),
            "cost_usd": (
                self.policy.cost_usd
                - totals["cost_usd"]
                - totals["reserved_cost_usd"]
            ),
        }

    def _remaining_seconds(self) -> float:
        if not self._records:
            return self.policy.wall_seconds
        started = min(float(item["started_at"]) for item in self._records.values())
        return self.policy.wall_seconds - (time.time() - started)

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            totals = self._totals()
            return {
                "schema": "cad.live-pilot-usage-ledger.v1",
                "policy": self.policy.describe(),
                "records": [dict(item) for item in self._records.values()],
                "totals": totals,
                "remaining": self.remaining(),
                "stopped": self._stopped,
                "stop_reason": self._stop_reason,
            }

    def assert_can_send(
        self,
        *,
        run_id: str,
        case_id: str,
        model: str,
        code_version: str,
        prompt_sha256: str,
        tools_sha256: str,
    ) -> None:
        policy = self.policy
        if not policy.send_enabled:
            raise LiveSendBlocked("send_disabled")
        if self._stopped:
            raise LiveSendBlocked("ledger_stopped", self._stop_reason)
        if run_id != policy.run_id:
            raise LiveSendBlocked("run_id_mismatch")
        if case_id not in policy.case_ids:
            raise LiveSendBlocked("case_not_authorized", case_id)
        if model != policy.model:
            raise LiveSendBlocked("model_not_authorized", model)
        if code_version != policy.code_version:
            raise LiveSendBlocked("code_version_mismatch")
        if not hmac.compare_digest(prompt_sha256, policy.prompt_pin(case_id)):
            raise LiveSendBlocked("prompt_hash_mismatch")
        if not hmac.compare_digest(tools_sha256, policy.tools_sha256):
            raise LiveSendBlocked("tools_hash_mismatch")
        if self._remaining_seconds() <= 0:
            raise LiveSendBlocked("wall_time_exhausted")

    def start_request(
        self,
        *,
        agent_role: str,
        case_id: str,
        context_id: str,
        run_id: str,
        model: str,
        code_version: str,
        prompt_sha256: str,
        tools_sha256: str,
        input_upper_bound: int,
        max_output_tokens: int,
    ) -> LiveReservation:
        if agent_role not in ROLES:
            raise LiveSendBlocked("agent_role_not_authorized", agent_role)
        expected_prefix = (
            "generation:" if agent_role == "generator" else "verification:"
        )
        if not str(context_id).startswith(expected_prefix):
            raise LiveSendBlocked("context_role_mismatch", context_id)
        with self._lock:
            if any(
                item.get("context_id") == context_id
                and item.get("agent_role") != agent_role
                for item in self._records.values()
            ):
                raise LiveSendBlocked("context_shared_between_roles", context_id)
            self.assert_can_send(
                run_id=run_id,
                case_id=case_id,
                model=model,
                code_version=code_version,
                prompt_sha256=prompt_sha256,
                tools_sha256=tools_sha256,
            )
            if input_upper_bound <= 0 or max_output_tokens <= 0:
                raise LiveSendBlocked("non_positive_reservation")
            totals = self._totals()
            if totals["requests"] >= self.policy.request_limit:
                raise LiveSendBlocked("request_quota_exhausted")
            if (
                totals["prompt_tokens"] + totals["reserved_input"]
                + input_upper_bound
                > self.policy.input_tokens
            ):
                raise LiveSendBlocked("input_token_quota_exceeded")
            if (
                totals["completion_tokens"] + totals["reserved_output"]
                + max_output_tokens
                > self.policy.output_tokens
            ):
                raise LiveSendBlocked("output_token_quota_exceeded")
            reserved_cost = (
                input_upper_bound * self.policy.input_usd_per_mtok
                + max_output_tokens * self.policy.output_usd_per_mtok
            ) / 1_000_000.0
            if (
                totals["cost_usd"]
                + totals["reserved_cost_usd"]
                + reserved_cost
                > self.policy.cost_usd + 1e-12
            ):
                raise LiveSendBlocked("cost_quota_exceeded")
            now = time.time()
            request_id = f"live-{uuid.uuid4().hex}"
            record = {
                "request_id": request_id,
                "agent_role": agent_role,
                "case_id": case_id,
                "context_id": context_id,
                "provider": self.policy.provider,
                "model": model,
                "prompt_sha256": prompt_sha256,
                "tools_sha256": tools_sha256,
                "input_upper_bound": int(input_upper_bound),
                "max_output_tokens": int(max_output_tokens),
                "reserved_cost_usd": reserved_cost,
                "started_at": now,
                "status": "started",
                "usage_available": False,
                "prompt_tokens": None,
                "completion_tokens": None,
                "total_tokens": None,
                "cached_tokens": None,
                "cost_basis": "actual_prompt_completion_tokens_x_frozen_price",
                "cost_usd": None,
                "elapsed_seconds": None,
            }
            self._records[request_id] = record
            self._append({"event": "request_started", "record": record})
            return LiveReservation(
                request_id=request_id,
                agent_role=agent_role,
                case_id=case_id,
                context_id=context_id,
                model=model,
                prompt_sha256=prompt_sha256,
                tools_sha256=tools_sha256,
                input_upper_bound=input_upper_bound,
                max_output_tokens=max_output_tokens,
                reserved_cost_usd=reserved_cost,
                started_at=now,
                deadline=now + max(0.0, self._remaining_seconds()),
            )

    def settle(
        self,
        reservation: LiveReservation,
        *,
        usage: Any,
        elapsed_seconds: float,
        response_model: str,
        finish_reason: str | None,
        status: str = "succeeded",
    ) -> dict[str, Any]:
        with self._lock:
            record = self._records.get(reservation.request_id)
            if record is None or record["status"] != "started":
                raise LiveUsageError("request_not_open")
            if response_model != reservation.model:
                self.stop("response_model_mismatch")
                self._settle_record(
                    record,
                    status="invalid_usage",
                    error="response_model_mismatch",
                    elapsed_seconds=elapsed_seconds,
                    finish_reason=finish_reason,
                )
                raise LiveUsageError("response_model_mismatch")
            try:
                normalized = self._validate_usage(usage, reservation)
            except LiveUsageError as error:
                self.stop(str(error))
                self._settle_record(
                    record,
                    status="invalid_usage",
                    error=str(error),
                    elapsed_seconds=elapsed_seconds,
                    finish_reason=finish_reason,
                )
                raise
            cost = (
                normalized["prompt_tokens"] * self.policy.input_usd_per_mtok
                + normalized["completion_tokens"]
                * self.policy.output_usd_per_mtok
            ) / 1_000_000.0
            self._settle_record(
                record,
                status=status,
                elapsed_seconds=elapsed_seconds,
                finish_reason=finish_reason,
                **normalized,
                cost_usd=cost,
            )
            return dict(record)

    def _settle_record(
        self,
        record: dict[str, Any],
        *,
        status: str,
        elapsed_seconds: float,
        finish_reason: str | None,
        error: str | None = None,
        prompt_tokens: int | None = None,
        completion_tokens: int | None = None,
        total_tokens: int | None = None,
        cached_tokens: int | None = None,
        cost_usd: float | None = None,
    ) -> None:
        record.update(
            {
                "status": status,
                "elapsed_seconds": float(elapsed_seconds),
                "finish_reason": finish_reason,
                "error": error,
                "usage_available": prompt_tokens is not None,
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "total_tokens": total_tokens,
                "cached_tokens": cached_tokens,
                "cost_usd": cost_usd,
                "settled_at": time.time(),
            }
        )
        self._append(
            {
                "event": "request_settled",
                "request_id": record["request_id"],
                "record": dict(record),
            }
        )

    def fail(
        self,
        reservation: LiveReservation,
        error: BaseException | str,
        *,
        elapsed_seconds: float,
    ) -> None:
        with self._lock:
            record = self._records.get(reservation.request_id)
            if record is None or record["status"] != "started":
                return
            self._settle_record(
                record,
                status="transport_error",
                error=str(error),
                elapsed_seconds=elapsed_seconds,
                finish_reason=None,
            )

    @staticmethod
    def _validate_usage(
        usage: Any, reservation: LiveReservation
    ) -> dict[str, int | None]:
        if not isinstance(usage, dict):
            raise LiveUsageError("usage_missing")
        values: dict[str, int] = {}
        for name in ("prompt_tokens", "completion_tokens", "total_tokens"):
            if name not in usage or usage[name] is None:
                raise LiveUsageError(f"usage_{name}_missing")
            value = usage[name]
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                raise LiveUsageError(f"usage_{name}_invalid")
            values[name] = value
        if values["total_tokens"] != values["prompt_tokens"] + values["completion_tokens"]:
            raise LiveUsageError("usage_total_mismatch")
        if values["completion_tokens"] > reservation.max_output_tokens:
            raise LiveUsageError("usage_completion_over_reservation")
        if values["prompt_tokens"] > reservation.input_upper_bound:
            raise LiveUsageError("usage_prompt_over_reservation")
        cached = usage.get("prompt_cache_hit_tokens")
        if cached is not None and (
            not isinstance(cached, int)
            or isinstance(cached, bool)
            or cached < 0
            or cached > values["prompt_tokens"]
        ):
            raise LiveUsageError("usage_cached_tokens_invalid")
        return {
            "prompt_tokens": values["prompt_tokens"],
            "completion_tokens": values["completion_tokens"],
            "total_tokens": values["total_tokens"],
            "cached_tokens": cached,
        }


class ProviderTransport(Protocol):
    def open(self, payload: dict[str, Any]) -> Any: ...

    def unpack(self, result: Any) -> tuple[Any, Any]: ...

    def read_body(self, response: Any, connection: Any, deadline: float) -> str: ...

    def close(self, connection: Any, response: Any) -> None: ...


def _default_timeout_for(kind: str, default: float) -> float:
    raw = os.getenv(f"DEEPSEEK_{kind.upper()}_TIMEOUT_SECONDS", "")
    try:
        value = float(raw)
    except ValueError:
        return default
    return value if value > 0 else default


def build_request_payload(
    *,
    model: str,
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]] | None,
    max_output_tokens: int,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "stream": False,
        "max_tokens": max_output_tokens,
    }
    if tools:
        payload["tools"] = tools
        payload["tool_choice"] = "auto"
    return payload


def parse_structured_output(
    response: dict[str, Any],
    *,
    allowed_tools: frozenset[str] | set[str],
) -> dict[str, Any]:
    """Extract a structured action without exposing hidden chain-of-thought."""

    choices = response.get("choices")
    if not isinstance(choices, list) or len(choices) != 1:
        raise ModelOutputRejected("single_choice_required")
    choice = choices[0]
    message = choice.get("message") if isinstance(choice, dict) else None
    if not isinstance(message, dict):
        raise ModelOutputRejected("message_missing")
    raw_calls = message.get("tool_calls") or []
    if not isinstance(raw_calls, list):
        raise ModelOutputRejected("tool_calls_invalid")
    actions: list[dict[str, Any]] = []
    for call in raw_calls:
        if not isinstance(call, dict):
            raise ModelOutputRejected("tool_call_invalid")
        function = call.get("function")
        if not isinstance(function, dict):
            raise ModelOutputRejected("tool_call_function_missing")
        name = function.get("name")
        if not isinstance(name, str) or name not in allowed_tools:
            raise ModelOutputRejected(f"tool_not_allowlisted:{name}")
        arguments = function.get("arguments")
        if isinstance(arguments, str):
            try:
                arguments = json.loads(arguments)
            except json.JSONDecodeError as error:
                raise ModelOutputRejected("tool_arguments_not_json") from error
        if not isinstance(arguments, dict):
            raise ModelOutputRejected("tool_arguments_not_object")
        actions.append(
            {"type": "tool_call", "tool_id": name, "arguments": arguments}
        )
    content = message.get("content")
    if not actions:
        if not isinstance(content, str) or not content.strip():
            raise ModelOutputRejected("empty_model_output")
        actions.append({"type": "message", "content": content})
    return {
        "finish_reason": choice.get("finish_reason"),
        "actions": actions,
        "content": content if isinstance(content, str) else "",
    }


class DeepSeekLiveAdapter:
    """Live adapter whose default construction cannot perform network I/O."""

    def __init__(
        self,
        *,
        policy: LivePilotPolicy,
        ledger: LiveUsageLedger,
        transport: ProviderTransport | None = None,
        api_key: str | None = None,
        environ: Mapping[str, str] | None = None,
    ) -> None:
        self.policy = policy
        self.ledger = ledger
        self._transport = transport
        self._api_key = api_key
        self._env = os.environ if environ is None else environ

    def _get_transport(self) -> ProviderTransport:
        if self._transport is not None:
            return self._transport
        key = self._api_key or self._env.get("DEEPSEEK_API_KEY", "")
        if not key:
            raise LiveSendBlocked("provider_credential_missing")
        require_external_model_calls_permitted(self._env)
        self._transport = DeepSeekTransport(
            api_key=key,
            timeout_for=_default_timeout_for,
            # A retry must be a new adapter send so it consumes a new ledger
            # reservation. The transport must never retry invisibly.
            max_attempts=1,
        )
        return self._transport

    def send(
        self,
        *,
        agent_role: str,
        case_id: str,
        context_id: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None,
        max_output_tokens: int,
        allowed_tools: frozenset[str] | set[str],
        run_id: str,
        code_version: str,
    ) -> dict[str, Any]:
        # Check the frozen switch before hashing, credentials or transport.
        if not self.policy.send_enabled:
            raise LiveSendBlocked("send_disabled")
        if not set(allowed_tools).issubset(GENERATOR_TOOL_IDS | VERIFIER_TOOL_IDS):
            raise ModelOutputRejected("tool_allowlist_exceeds_role_scope")
        payload = build_request_payload(
            model=self.policy.model,
            messages=messages,
            tools=tools,
            max_output_tokens=max_output_tokens,
        )
        prompt_sha = canonical_hash(messages)
        tools_sha = canonical_hash(tools or [])
        bound = int(input_token_upper_bound(payload)["upper_bound"])
        reservation = self.ledger.start_request(
            agent_role=agent_role,
            case_id=case_id,
            context_id=context_id,
            run_id=run_id,
            model=self.policy.model,
            code_version=code_version,
            prompt_sha256=prompt_sha,
            tools_sha256=tools_sha,
            input_upper_bound=bound,
            max_output_tokens=max_output_tokens,
        )
        transport: ProviderTransport | None = None
        connection: Any = None
        response: Any = None
        started = time.monotonic()
        try:
            transport = self._get_transport()
            result = transport.open(payload)
            connection, response = transport.unpack(result)
            body = transport.read_body(
                response, connection, reservation.deadline
            )
            data = json.loads(body)
            if not isinstance(data, dict):
                raise LiveUsageError("response_not_object")
            elapsed = time.monotonic() - started
            choices = data.get("choices")
            choice = (
                choices[0]
                if isinstance(choices, list) and len(choices) == 1
                and isinstance(choices[0], dict)
                else {}
            )
            rejection: ModelOutputRejected | None = None
            try:
                structured = parse_structured_output(
                    data, allowed_tools=allowed_tools
                )
            except ModelOutputRejected as error:
                structured = None
                rejection = error
            self.ledger.settle(
                reservation,
                usage=data.get("usage"),
                elapsed_seconds=elapsed,
                response_model=str(data.get("model") or ""),
                finish_reason=choice.get("finish_reason"),
                status="output_rejected" if rejection else "succeeded",
            )
            if rejection is not None:
                raise rejection
            result = dict(data)
            result["structured_output"] = structured
            return result
        except BaseException as error:
            elapsed = time.monotonic() - started
            if isinstance(error, (LiveUsageError, ModelOutputRejected)):
                raise
            self.ledger.fail(reservation, error, elapsed_seconds=elapsed)
            raise
        finally:
            if transport is not None and (connection is not None or response is not None):
                transport.close(connection, response)


def default_ledger_path(environ: Mapping[str, str] | None = None) -> str | None:
    env = os.environ if environ is None else environ
    value = str(env.get(LEDGER_PATH_ENV) or "").strip()
    return value or None


__all__ = [
    "DeepSeekLiveAdapter",
    "LivePilotPolicy",
    "LiveReservation",
    "LiveSendBlocked",
    "LiveUsageError",
    "LiveUsageLedger",
    "ModelOutputRejected",
    "PROVIDER",
    "ROLES",
    "build_request_payload",
    "canonical_hash",
    "default_ledger_path",
    "parse_structured_output",
]
