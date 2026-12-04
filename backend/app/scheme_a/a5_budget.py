"""Shared, server-owned budget ledger for the A5 dual-agent loop.

Generator and verifier never receive independent remaining balances.  Both are
sized from one ledger, and every settled phase is counted once.  The ledger also
keeps a reservation API for the later real-provider send gate: a request is
admitted only after its estimated tokens and cost are reserved and the whole
task still fits.
"""
from __future__ import annotations

import math
import secrets
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class BudgetLimits:
    max_model_requests: int = 20
    max_generation_requests: int = 20
    max_verification_requests: int = 20
    max_tool_calls: int = 80
    max_candidate_operations: int = 80
    max_input_tokens: int = 300000
    max_output_tokens: int = 40000
    max_total_tokens: int = 340000
    max_cost_usd: float = 0.30
    max_elapsed_seconds: float = 300.0
    max_repairs: int = 2
    max_initial_generation_requests: int = 8
    max_initial_verification_requests: int = 8
    max_repair_requests: int = 4


@dataclass
class BudgetReservation:
    reservation_id: str
    role: str
    requests: int
    input_tokens: int
    output_tokens: int
    cost_usd: float
    stage: str = ""
    settled: bool = False
    attempt_counted: bool = False
    outcome: str = "reserved"


@dataclass
class SharedBudgetLedger:
    limits: BudgetLimits
    agent_rounds: int = 0
    model_requests: int = 0
    model_send_attempts: int = 0
    generator_model_requests: int = 0
    verifier_model_requests: int = 0
    settled_requests: int = 0
    successful_responses: int = 0
    failed_responses: int = 0
    usage_known_requests: int = 0
    usage_unknown_requests: int = 0
    generation_requests: int = 0
    verification_requests: int = 0
    initial_generation_requests: int = 0
    initial_verification_requests: int = 0
    repair_generation_requests: int = 0
    repair_verification_requests: int = 0
    tool_attempts: int = 0
    tool_executions: int = 0
    tool_rejections: int = 0
    tool_calls: int = 0
    candidate_operations: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    estimated_input_tokens: int = 0
    estimated_output_tokens: int = 0
    actual_input_tokens: int = 0
    actual_output_tokens: int = 0
    cached_input_tokens: int = 0
    usage_available: bool = False
    estimated_cost_usd: float = 0.0
    actual_cost_usd: float = 0.0
    cost_usd: float = 0.0
    elapsed_seconds: float = 0.0
    repairs: int = 0
    entries: list[dict[str, Any]] = field(default_factory=list)
    reservations: list[BudgetReservation] = field(default_factory=list)
    stage_transfers: list[dict[str, Any]] = field(default_factory=list)

    # ------------------------------------------------------------- accounting
    _FIELD_BY_LIMIT = {
        "max_model_requests": "model_requests",
        "max_generation_requests": "generation_requests",
        "max_verification_requests": "verification_requests",
        "max_tool_calls": "tool_calls",
        "max_candidate_operations": "candidate_operations",
        "max_input_tokens": "input_tokens",
        "max_output_tokens": "output_tokens",
        "max_cost_usd": "cost_usd",
        "max_elapsed_seconds": "elapsed_seconds",
    }

    def remaining(self, name: str) -> int | float:
        if name == "max_total_tokens":
            return self.remaining_total_tokens()
        field_name = self._FIELD_BY_LIMIT.get(name)
        if field_name is None:
            raise KeyError(f"unknown budget limit: {name}")
        return max(0, getattr(self.limits, name) - getattr(self, field_name, 0))

    def stage_usage(self, stage: str) -> int:
        return {
            "initial_generation": self.initial_generation_requests,
            "initial_verification": self.initial_verification_requests,
            "repair_generation": self.repair_generation_requests,
            "repair_verification": self.repair_verification_requests,
        }.get(stage, 0)

    def stage_remaining(self, stage: str) -> int | None:
        limit = self.stage_limit(stage)
        if limit is None:
            return None
        used = self.stage_usage(stage)
        if stage in {"repair_generation", "repair_verification"}:
            used = self.repair_generation_requests + self.repair_verification_requests
        outstanding = sum(
            item.requests
            for item in self.reservations
            if not item.settled and not item.attempt_counted
            and item.stage == stage
        )
        return max(0, limit - used - outstanding)

    def stage_limit(self, stage: str) -> int | None:
        if stage == "initial_generation":
            limit = self.limits.max_initial_generation_requests
        elif stage == "initial_verification":
            limit = self.limits.max_initial_verification_requests
        elif stage in {"repair_generation", "repair_verification"}:
            limit = self.limits.max_repair_requests
        else:
            return None
        if limit <= 0:
            return None
        for transfer in self.stage_transfers:
            if transfer["source"] == stage:
                limit -= int(transfer["requests"])
            elif transfer["target"] == stage:
                limit += int(transfer["requests"])
        return max(0, limit)

    def transfer_stage_capacity(
        self, source: str, target: str, requests: int, *, reason: str,
    ) -> dict[str, Any]:
        """Move unused initial capacity between generation and verification.

        Repair capacity is a hard reserve and is neither a source nor a target.
        The transfer is admitted only when the source still covers everything
        already used or reserved there, so a later request can never replay
        capacity that was already spent.
        """
        if type(requests) is not int or requests <= 0:
            raise ValueError("transfer requests must be a positive integer")
        if source not in {"initial_generation", "initial_verification"}:
            raise ValueError("only unused initial capacity can be transferred")
        if target not in {"initial_generation", "initial_verification"}:
            raise ValueError("only initial generation/verification can receive capacity")
        if source == target:
            raise ValueError("transfer source and target must differ")
        limit = self.stage_limit(source)
        if limit is None:
            raise ValueError("transfer source has no configured stage limit")
        used = self.stage_usage(source) + sum(
            item.requests
            for item in self.reservations
            if not item.settled and not item.attempt_counted
            and item.stage == source
        )
        if used + requests > limit:
            raise ValueError("transfer would consume capacity already used or reserved")
        entry = {
            "source": source,
            "target": target,
            "requests": requests,
            "reason": str(reason or "controlled_stage_transfer"),
        }
        self.stage_transfers.append(entry)
        self.entries.append({"role": "budget", "status": "stage_transfer", **entry})
        return dict(entry)

    def reserved_totals(self) -> dict[str, float]:
        active = [
            item for item in self.reservations
            if not item.settled and not item.outcome.startswith("risk_retained")
        ]
        risk = [
            item for item in self.reservations
            if item.outcome.startswith("risk_retained")
        ]
        return {
            "requests": sum(
                item.requests for item in self.reservations
                if not item.settled and not item.attempt_counted
            ),
            "input_tokens": sum(item.input_tokens for item in active)
            + sum(item.input_tokens for item in risk),
            "output_tokens": sum(item.output_tokens for item in active)
            + sum(item.output_tokens for item in risk),
            "cost_usd": sum(item.cost_usd for item in active)
            + sum(item.cost_usd for item in risk),
            "retained_requests": sum(item.requests for item in risk),
            "retained_risk_cost_usd": sum(item.cost_usd for item in risk),
        }

    def remaining_total_tokens(self) -> int:
        return max(0, self.limits.max_total_tokens - self.input_tokens - self.output_tokens)

    def snapshot(self) -> dict[str, Any]:
        return {
            "agent_rounds": self.agent_rounds,
            "model_requests": self.model_requests,
            "model_send_attempts": self.model_send_attempts,
            "actual_send_attempts": self.model_send_attempts,
            "generator_requests": self.generator_model_requests,
            "verifier_requests": self.verifier_model_requests,
            "settled_requests": self.settled_requests,
            "successful_responses": self.successful_responses,
            "failed_responses": self.failed_responses,
            "usage_known_requests": self.usage_known_requests,
            "usage_unknown_requests": self.usage_unknown_requests,
            "confirmed_token_usage": self.actual_input_tokens + self.actual_output_tokens,
            "confirmed_cost_estimate": self.actual_cost_usd,
            "reserved_requests": int(
                self.reserved_totals()["requests"]
                + self.reserved_totals()["retained_requests"]
            ),
            "retained_risk_exposure": float(
                self.reserved_totals()["retained_risk_cost_usd"]
            ),
            "all_usage_available": (
                self.model_send_attempts > 0
                and self.usage_known_requests == self.model_send_attempts
                and self.usage_unknown_requests == 0
            ),
            "generation_requests": self.generation_requests,
            "verification_requests": self.verification_requests,
            "initial_generation_requests": self.initial_generation_requests,
            "initial_verification_requests": self.initial_verification_requests,
            "repair_generation_requests": self.repair_generation_requests,
            "repair_verification_requests": self.repair_verification_requests,
            "stage_limits": {
                "initial_generation": self.stage_limit("initial_generation"),
                "initial_verification": self.stage_limit("initial_verification"),
                "repair": self.stage_limit("repair_generation"),
            },
            "stage_transfers": list(self.stage_transfers),
            "tool_attempts": self.tool_attempts,
            "tool_executions": self.tool_executions,
            "tool_rejections": self.tool_rejections,
            "tool_calls": self.tool_calls,
            "candidate_operations": self.candidate_operations,
            "estimated_input_tokens": self.estimated_input_tokens,
            "estimated_output_tokens": self.estimated_output_tokens,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "total_tokens": self.input_tokens + self.output_tokens,
            "actual_input_tokens": self.actual_input_tokens,
            "actual_output_tokens": self.actual_output_tokens,
            "cached_input_tokens": self.cached_input_tokens,
            "usage_available": self.usage_available,
            "estimated_cost_usd": self.estimated_cost_usd,
            "actual_cost_usd": self.actual_cost_usd,
            "cost_usd": self.cost_usd,
            "elapsed_seconds": self.elapsed_seconds,
            "repairs": self.repairs,
            "entries": list(self.entries),
            "reservations": [
                {
                    "reservation_id": item.reservation_id,
                    "role": item.role,
                    "requests": item.requests,
                    "input_tokens": item.input_tokens,
                    "output_tokens": item.output_tokens,
                    "cost_usd": item.cost_usd,
                    "settled": item.settled,
                    "attempt_counted": item.attempt_counted,
                    "outcome": item.outcome,
                }
                for item in self.reservations
            ],
        }

    def record_generation(self, result: dict[str, Any], *, estimated_cost: float = 0.0) -> None:
        self.agent_rounds += 1
        self.generation_requests += 1
        accounted = result.get("usage_accounted") is True
        if not accounted:
            self.model_requests += int(result.get("model_requests") or 0)
            self.model_send_attempts += int(result.get("model_requests") or 0)
        attempts = int(result.get("tool_attempts") or 0)
        executions = int(result.get("tool_executions") or 0)
        self.tool_attempts += attempts
        self.tool_executions += executions
        self.tool_rejections += max(0, attempts - executions)
        self.tool_calls += int(result.get("tool_calls") or executions)
        self.candidate_operations += int(result.get("candidate_operations") or 0)
        if not accounted:
            self._record_tokens_and_cost(result, estimated_cost=estimated_cost)
        self.entries.append(self._entry("generator", result))

    def record_verification(self, result: dict[str, Any], *, estimated_cost: float = 0.0) -> None:
        self.agent_rounds += 1
        self.verification_requests += 1
        accounted = result.get("usage_accounted") is True
        if not accounted:
            self.model_requests += int(result.get("model_requests") or 0)
            self.model_send_attempts += int(result.get("model_requests") or 0)
        measurement_attempts = int(result.get("measurement_attempts") or 0)
        measurements_executed = int(result.get("measurements_executed") or 0)
        query_attempts = int(result.get("query_attempts") or 0)
        queries_executed = int(result.get("queries_executed") or 0)
        self.tool_attempts += measurement_attempts + query_attempts
        self.tool_executions += measurements_executed + queries_executed
        self.tool_rejections += max(
            0,
            (measurement_attempts - measurements_executed)
            + (query_attempts - queries_executed),
        )
        self.tool_calls += measurements_executed + queries_executed
        if not accounted:
            self._record_tokens_and_cost(result, estimated_cost=estimated_cost)
        self.entries.append(self._entry("verifier", result))

    def record_aborted_phase(
        self,
        role: str,
        summary: dict[str, Any] | None,
        *,
        reason: str = "",
    ) -> None:
        """Backfill observable counters when an agent raises before returning.

        Send attempts and token/cost settlement are already owned by the live
        ledger.  This method only fills the phase/tool counters from the
        event-level trace, so an exception cannot make real CAD attempts look
        like zero.
        """
        summary = dict(summary or {})
        self.agent_rounds += 1
        if role == "generator":
            self.generation_requests += 1
        elif role == "verifier":
            self.verification_requests += 1
        else:
            raise ValueError(f"unknown role {role!r}")
        self.tool_attempts += int(summary.get("tool_attempts") or 0)
        self.tool_executions += int(summary.get("tool_executions") or 0)
        self.tool_rejections += int(summary.get("tool_rejections") or 0)
        self.tool_calls += int(summary.get("tool_calls") or 0)
        self.candidate_operations += int(summary.get("candidate_operations") or 0)
        self.entries.append(
            {
                "role": role,
                "status": "aborted",
                "reason": str(reason),
                "model_requests": int(summary.get("model_requests") or 0),
                "tool_attempts": int(summary.get("tool_attempts") or 0),
                "tool_executions": int(summary.get("tool_executions") or 0),
                "usage_available": self.usage_available,
                "cost_usd": self.actual_cost_usd,
                "trace_sha256": summary.get("trace_sha256"),
            }
        )

    def _record_tokens_and_cost(self, result: dict[str, Any], *, estimated_cost: float) -> None:
        estimated_input = int(
            result.get("estimated_input_tokens")
            if result.get("estimated_input_tokens") is not None
            else result.get("input_tokens") or 0
        )
        estimated_output = int(
            result.get("estimated_output_tokens")
            if result.get("estimated_output_tokens") is not None
            else result.get("output_tokens") or 0
        )
        self.estimated_input_tokens += estimated_input
        self.estimated_output_tokens += estimated_output
        # The scripted path uses deterministic estimates.  Actual provider
        # usage replaces the estimate only when the adapter explicitly attests
        # it; missing usage is never recorded as zero.
        if result.get("usage_available") is True:
            actual_input = int(result.get("actual_input_tokens") or 0)
            actual_output = int(result.get("actual_output_tokens") or 0)
            self.usage_available = True
            self.actual_input_tokens += actual_input
            self.actual_output_tokens += actual_output
            self.input_tokens += actual_input
            self.output_tokens += actual_output
            self.actual_cost_usd += float(result.get("actual_cost_usd") or 0.0)
            self.cost_usd = self.actual_cost_usd
        else:
            self.input_tokens += estimated_input
            self.output_tokens += estimated_output
            self.estimated_cost_usd += float(
                estimated_cost
                or result.get("estimated_cost_usd")
                or 0.0
            )
            self.cost_usd = self.estimated_cost_usd

    def _entry(self, role: str, result: dict[str, Any]) -> dict[str, Any]:
        return {
            "role": role,
            "status": result.get("status"),
            "model_requests": int(result.get("model_requests") or 0),
            "tool_attempts": int(
                result.get("tool_attempts") or result.get("measurement_attempts") or 0
            ),
            "tool_executions": int(
                result.get("tool_executions") or result.get("measurements_executed") or 0
            ),
            "input_tokens": int(
                result.get("actual_input_tokens")
                if result.get("usage_available") is True
                else result.get("estimated_input_tokens")
                or result.get("input_tokens")
                or 0
            ),
            "output_tokens": int(
                result.get("actual_output_tokens")
                if result.get("usage_available") is True
                else result.get("estimated_output_tokens")
                or result.get("output_tokens")
                or 0
            ),
            "usage_available": result.get("usage_available") is True,
            "cost_usd": float(
                result.get("actual_cost_usd")
                if result.get("usage_available") is True
                else result.get("estimated_cost_usd") or 0.0
            ),
            "reservation_id": result.get("reservation_id"),
        }

    # -------------------------------------------------------------- admission
    def check(self) -> dict[str, Any]:
        """Return the exact boundary state without raising.

        Outstanding reservations are counted as already consumed.  A request is
        never admitted twice against the same remaining capacity, even before
        its usage settles.
        """
        limits = self.limits
        reserved = self.reserved_totals()
        checks = (
            ("max_model_requests", self.model_requests + reserved["requests"]),
            ("max_generation_requests", self.generation_requests),
            ("max_verification_requests", self.verification_requests),
            ("max_tool_calls", self.tool_calls),
            ("max_candidate_operations", self.candidate_operations),
            (
                "max_input_tokens",
                self.input_tokens + reserved["input_tokens"],
            ),
            (
                "max_output_tokens",
                self.output_tokens + reserved["output_tokens"],
            ),
            (
                "max_total_tokens",
                self.input_tokens + self.output_tokens
                + reserved["input_tokens"] + reserved["output_tokens"],
            ),
            ("max_cost_usd", self.cost_usd + reserved["cost_usd"]),
            ("max_elapsed_seconds", self.elapsed_seconds),
        )
        over = []
        exact = []
        for name, used in checks:
            limit = getattr(limits, name)
            if used > limit + 1e-12:
                over.append({"limit": name, "used": used, "limit_value": limit})
            elif abs(used - limit) <= 1e-12:
                exact.append({"limit": name, "used": used, "limit_value": limit})
        return {
            "status": "over" if over else ("exact" if exact else "ok"),
            "over": over,
            "exact": exact,
        }

    def admit_request(
        self,
        *,
        role: str,
        input_tokens: int,
        output_tokens: int,
        cost_usd: float,
        requests: int = 1,
        stage: str = "",
    ) -> tuple[BudgetReservation | None, dict[str, Any]]:
        """Reserve one future request or explain why it is not admitted.

        ``exact`` means the request can be admitted and would consume the last
        unit; ``over`` means it is refused because it would exceed the ledger.
        Every numeric input is validated: NaN, infinity, booleans, negative
        values and non-integers are refused rather than silently coerced.
        """
        if role not in {"generator", "verifier"}:
            return None, {
                "status": "refused", "boundary": "invalid_role", "role": role,
            }
        if type(requests) is not int or requests <= 0:
            return None, {
                "status": "refused", "boundary": "invalid_requests",
            }
        if stage and stage not in {
            "initial_generation", "initial_verification",
            "repair_generation", "repair_verification",
        }:
            return None, {
                "status": "refused", "boundary": "invalid_stage", "stage": stage,
            }
        expected_role = {
            "initial_generation": "generator",
            "repair_generation": "generator",
            "initial_verification": "verifier",
            "repair_verification": "verifier",
        }.get(stage)
        if expected_role and expected_role != role:
            return None, {
                "status": "refused", "boundary": "stage_role_mismatch", "stage": stage,
            }
        for name, value in (
            ("input_tokens", input_tokens),
            ("output_tokens", output_tokens),
        ):
            if type(value) is not int or value <= 0:
                return None, {
                    "status": "refused",
                    "boundary": f"invalid_{name}",
                    "value": repr(value),
                }
        if (
            not isinstance(cost_usd, (int, float))
            or isinstance(cost_usd, bool)
            or not math.isfinite(float(cost_usd))
            or float(cost_usd) < 0
        ):
            return None, {
                "status": "refused",
                "boundary": "invalid_cost",
                "value": repr(cost_usd),
            }
        state = self.check()
        if state["status"] == "over":
            return None, {"status": "refused", "boundary": "already_over", **state}
        requested_total = input_tokens + output_tokens
        reserved = self.reserved_totals()
        if stage:
            remaining_stage = self.stage_remaining(stage)
            if remaining_stage is not None and remaining_stage < requests:
                return None, {
                    "status": "refused",
                    "boundary": f"stage:{stage}",
                    "stage": stage,
                    "stage_remaining": remaining_stage,
                    **state,
                }
            if stage == "initial_generation":
                repair_reserve = self.limits.max_repair_requests
                if repair_reserve > 0 and (
                    self.model_requests + reserved["requests"] + requests + repair_reserve
                    > self.limits.max_model_requests
                ):
                    return None, {
                        "status": "refused",
                        "boundary": "repair_reserve_protected",
                        "stage": stage,
                        **state,
                    }
        if self.model_requests + reserved["requests"] + requests > self.limits.max_model_requests:
            return None, {"status": "refused", "boundary": "request_limit", **state}
        if self.input_tokens + reserved["input_tokens"] + input_tokens > self.limits.max_input_tokens:
            return None, {"status": "refused", "boundary": "input_tokens", **state}
        if self.output_tokens + reserved["output_tokens"] + output_tokens > self.limits.max_output_tokens:
            return None, {"status": "refused", "boundary": "output_tokens", **state}
        if (
            self.input_tokens + self.output_tokens
            + reserved["input_tokens"] + reserved["output_tokens"] + requested_total
            > self.limits.max_total_tokens
        ):
            return None, {"status": "refused", "boundary": "total_tokens", **state}
        if self.cost_usd + reserved["cost_usd"] + float(cost_usd) > self.limits.max_cost_usd + 1e-12:
            return None, {"status": "refused", "boundary": "cost", **state}
        reservation = BudgetReservation(
            reservation_id=f"bres:{secrets.token_hex(8)}",
            role=role,
            requests=requests,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost_usd=float(cost_usd),
            stage=stage,
        )
        self.reservations.append(reservation)
        boundary = (
            "exact"
            if self.model_requests + requests == self.limits.max_model_requests
            or self.input_tokens + self.output_tokens + requested_total == self.limits.max_total_tokens
            else "ok"
        )
        return reservation, {"status": "admitted", "boundary": boundary, **state}

    def record_send_attempt(self, reservation: BudgetReservation) -> None:
        """Count a real provider send attempt before its outcome is known.

        The live ledger has already appended ``request_started`` at this point.
        Counting here prevents a later failure from erasing an actual request.
        """
        if reservation.attempt_counted:
            return
        reservation.attempt_counted = True
        self.model_requests += reservation.requests
        self.model_send_attempts += reservation.requests
        if reservation.role == "generator":
            self.generator_model_requests += reservation.requests
        elif reservation.role == "verifier":
            self.verifier_model_requests += reservation.requests
        if reservation.stage == "initial_generation":
            self.initial_generation_requests += reservation.requests
        elif reservation.stage == "initial_verification":
            self.initial_verification_requests += reservation.requests
        elif reservation.stage == "repair_generation":
            self.repair_generation_requests += reservation.requests
        elif reservation.stage == "repair_verification":
            self.repair_verification_requests += reservation.requests

    def settle_request(
        self,
        reservation: BudgetReservation,
        *,
        input_tokens: int,
        output_tokens: int,
        cost_usd: float,
        outcome: str = "succeeded",
    ) -> None:
        """Consume an admitted request with actual provider usage.

        The reservation is released and the actual usage is written into the
        shared counters exactly once.  Invalid actual usage is refused instead
        of being recorded as zero.
        """
        if reservation.settled:
            raise ValueError("reservation already settled")
        for name, value in (
            ("input_tokens", input_tokens),
            ("output_tokens", output_tokens),
        ):
            if type(value) is not int or value < 0:
                raise ValueError(f"{name} must be a non-negative integer")
        if input_tokens > reservation.input_tokens:
            raise ValueError("actual input exceeds reservation")
        if output_tokens > reservation.output_tokens:
            raise ValueError("actual output exceeds reservation")
        if (
            not isinstance(cost_usd, (int, float))
            or isinstance(cost_usd, bool)
            or not math.isfinite(float(cost_usd))
            or float(cost_usd) < 0
        ):
            raise ValueError("cost_usd must be finite and non-negative")
        if float(cost_usd) > reservation.cost_usd + 1e-12:
            raise ValueError("actual cost exceeds reservation")
        self.record_send_attempt(reservation)
        reservation.settled = True
        reservation.outcome = outcome
        self.settled_requests += 1
        self.usage_known_requests += 1
        if outcome == "succeeded":
            self.successful_responses += 1
        else:
            self.failed_responses += 1
        self.input_tokens += input_tokens
        self.output_tokens += output_tokens
        self.actual_input_tokens += input_tokens
        self.actual_output_tokens += output_tokens
        self.actual_cost_usd += float(cost_usd)
        self.cost_usd = self.actual_cost_usd
        self.usage_available = True
        self.entries.append({
            "role": reservation.role,
            "status": outcome,
            "reservation_id": reservation.reservation_id,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "usage_available": True,
            "cost_usd": float(cost_usd),
        })

    def retain_risk_reservation(
        self, reservation: BudgetReservation, *, reason: str,
    ) -> None:
        """Keep the worst-case reservation after an unknown/partial usage.

        A sent request whose usage cannot be established must never release
        its budget: the experiment is frozen and the reserved amount stays
        consumed for any later admission check.
        """
        if reservation.settled or reservation.outcome.startswith("risk_retained"):
            reservation.outcome = f"risk_retained:{reason}"
            return
        reservation.outcome = f"risk_retained:{reason}"
        self.usage_unknown_requests += 1
        self.failed_responses += 1
        # Deliberately leave ``settled=False`` so the reservation remains in
        # ``reserved_totals`` and continues to block new requests.

    def settle(self, reservation: BudgetReservation, *, outcome: str = "completed") -> None:
        reservation.settled = True
        reservation.outcome = outcome


def positive_int(value: Any, name: str) -> int:
    if type(value) is not int or value <= 0:
        raise ValueError(f"{name} must be a positive integer")
    return value


def finite_nonnegative(value: Any, name: str) -> float:
    if not isinstance(value, (int, float)) or not math.isfinite(float(value)) or float(value) < 0:
        raise ValueError(f"{name} must be finite and non-negative")
    return float(value)
