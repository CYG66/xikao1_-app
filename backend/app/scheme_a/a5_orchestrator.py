"""A5 dual-agent CAD closed loop.

The coordinator owns the task session, the global budget, candidate lifecycle,
repair count, independent acceptance handoff and the only formal transaction
authority.  Neither model can declare the task complete.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import time
from dataclasses import dataclass
from typing import Any

from .a3_generator import GenerationBudget, GenerationRequest, LLMFirstGenerator
from .a5_budget import BudgetLimits, SharedBudgetLedger
from .failure_routing import classify_acceptance_failure
from .a5_obligations import ObligationLedger, obligation_feedback
from .a3_handoff import (
    CandidateReferenceError,
    StaleCandidateReference,
    TrustedCandidateRegistry,
)
from .a4_handoff import (
    AcceptanceReferenceError,
    StaleAcceptanceReference,
    TrustedAcceptanceRegistry,
)
from .a4_verifier import (
    IndependentAcceptanceVerifier,
    VerificationBudget,
    VerificationRequest,
)
from .tools import CadToolPlatform


class DualAgentStopped(RuntimeError):
    def __init__(self, status: str, reason: str) -> None:
        super().__init__(reason)
        self.status = status
        self.reason = reason


@dataclass(frozen=True)
class DualAgentBudget:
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

    def __post_init__(self) -> None:
        for name in (
            "max_model_requests", "max_generation_requests",
            "max_verification_requests", "max_tool_calls",
            "max_candidate_operations", "max_input_tokens",
            "max_output_tokens", "max_total_tokens", "max_repairs",
        ):
            value = getattr(self, name)
            if type(value) is not int or value <= 0:
                raise ValueError(f"{name} must be a positive integer")
        if self.max_repairs != 2:
            raise ValueError("max_repairs is fixed at 2 for this phase")
        if not math.isfinite(float(self.max_cost_usd)) or float(self.max_cost_usd) < 0:
            raise ValueError("max_cost_usd must be finite and non-negative")
        if not math.isfinite(float(self.max_elapsed_seconds)) or float(self.max_elapsed_seconds) <= 0:
            raise ValueError("max_elapsed_seconds must be finite and positive")
        for name in (
            "max_initial_generation_requests",
            "max_initial_verification_requests",
            "max_repair_requests",
        ):
            value = getattr(self, name)
            if type(value) is not int or value < 0:
                raise ValueError(f"{name} must be a non-negative integer")


@dataclass(frozen=True)
class DualAgentRequest:
    project_id: str
    user_text: str
    authorized_project_ids: frozenset[str]
    version_id: str | None = None
    selected_object_ids: tuple[str, ...] = ()
    protected_object_ids: tuple[str, ...] = ()
    preview_only: bool = False
    device_request: bool = False
    device_authorized: bool = False
    budget: DualAgentBudget | None = None
    require_structured_task_contracts: bool = False


@dataclass
class _Usage:
    model_requests: int = 0
    generation_requests: int = 0
    verification_requests: int = 0
    tool_calls: int = 0
    candidate_operations: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    elapsed_seconds: float = 0.0


class DualAgentOrchestrator:
    """Trusted coordinator for generator -> candidate -> verifier -> commit."""

    def __init__(
        self,
        *,
        platform: CadToolPlatform,
        max_repairs: int = 2,
    ) -> None:
        self.platform = platform
        self.max_repairs = max_repairs
        if max_repairs != 2:
            raise ValueError("the A5 coordinator fixes bounded repair at 2")
        self.candidate_registry = TrustedCandidateRegistry()
        self.acceptance_registry = TrustedAcceptanceRegistry()
        self.generator = LLMFirstGenerator(
            platform=platform,
            scene_service=platform.scene_service,
            candidate_registry=self.candidate_registry,
        )
        self.verifier = IndependentAcceptanceVerifier(
            platform=platform,
            candidate_registry=self.candidate_registry,
            acceptance_registry=self.acceptance_registry,
        )

    # ------------------------------------------------------------------ public
    def run(self, request: DualAgentRequest, generator_model, verifier_model) -> dict[str, Any]:
        started = time.monotonic()
        budget = request.budget or DualAgentBudget()
        state = {
            "status": "running",
            "reason": "",
            "repairs": 0,
            "verification_retries": 0,
            "pending_verification": None,
            "failure_matrix": [],
            "attempts": [],
            "candidate_refs": [],
            "acceptance_refs": [],
            "failures": [],
            "prior_verified_obligations": {},
            "obligations": ObligationLedger(),
            "usage": SharedBudgetLedger(
                limits=BudgetLimits(
                    max_model_requests=budget.max_model_requests,
                    max_generation_requests=budget.max_generation_requests,
                    max_verification_requests=budget.max_verification_requests,
                    max_tool_calls=budget.max_tool_calls,
                    max_candidate_operations=budget.max_candidate_operations,
                    max_input_tokens=budget.max_input_tokens,
                    max_output_tokens=budget.max_output_tokens,
                    max_total_tokens=budget.max_total_tokens,
                    max_cost_usd=budget.max_cost_usd,
                    max_elapsed_seconds=budget.max_elapsed_seconds,
                    max_repairs=budget.max_repairs,
                    max_initial_generation_requests=budget.max_initial_generation_requests,
                    max_initial_verification_requests=budget.max_initial_verification_requests,
                    max_repair_requests=budget.max_repair_requests,
                ),
            ),
            "budget_boundary": "ok",
            "preview_only": bool(request.preview_only),
            "formal_submission": False,
            "candidate_preserved": False,
            "transaction": None,
            "readback": None,
            "started": started,
            "provider_route": str(getattr(generator_model, "provider", "scripted")),
            "live_usage_accounted": bool(
                getattr(generator_model, "usage_accounted", False)
            ),
            "_trace": getattr(generator_model, "trace", None),
        }
        try:
            # Every live adapter must spend from this exact ledger.  Binding is
            # done before preflight so a mismatched or unbound adapter cannot
            # reach the send path.
            for role, model in (
                ("generator", generator_model),
                ("verifier", verifier_model),
            ):
                binder = getattr(model, "bind_budget", None)
                if callable(binder):
                    binder(state["usage"])
            preflight = self._preflight(
                request, budget, generator_model, verifier_model, state["usage"],
            )
            if preflight:
                return self._result("preflight_rejected", preflight, state, request)
            while state["repairs"] <= budget.max_repairs:
                self._check_global(request, budget, state, started)
                pending = state.get("pending_verification")
                if pending:
                    # A/B/C correction path: same trusted candidate, same
                    # revision and geometry hash, new acceptance process only.
                    candidate_ref = pending["candidate_ref"]
                    repair_feedback = pending.get("feedback")
                    verification_feedback = pending.get("feedback")
                    state["attempts"].append({
                        "phase": "verification_retry",
                        "verification_retry": True,
                        "candidate_ref": candidate_ref,
                    })
                else:
                    repair_feedback = state["failures"][-1]["feedback"] if state["failures"] else None
                    generation = self._generate(request, budget, state, generator_model, repair_feedback)
                    state["attempts"].append({
                        "phase": "initial" if state["repairs"] == 0 else f"repair_{state['repairs']}",
                        "generation": generation,
                    })
                    if generation.get("status") != "completed" or not generation.get("candidate_handoff"):
                        self._record_generation_failure(state, generation, repair_feedback, started)
                        # R04: a failed initial generation has no trusted
                        # candidate revision/hash.  It is not a geometry repair.
                        # Keep the draft, do not consume repair capacity, and
                        # do not start a second generation stage.
                        return self._result(
                            "generation_failed",
                            str(generation.get("reason") or "generation did not produce a trusted candidate"),
                            state, request,
                        )
                    candidate_ref = generation["candidate_handoff"]["reference"]
                    state["candidate_refs"].append(candidate_ref)
                    verification_feedback = None
                verification = self._verify(
                    request, budget, state, verifier_model, candidate_ref,
                    verification_feedback=verification_feedback,
                )
                state["attempts"][-1]["verification"] = verification
                state["acceptance_refs"].append(verification.get("acceptance_ref"))
                if pending:
                    if (
                        verification.get("candidate_revision") != pending.get("revision")
                        or verification.get("geometry_hash") != pending.get("geometry_hash")
                    ):
                        return self._result(
                            "acceptance_protocol_failed",
                            "trusted candidate changed while correcting the acceptance protocol",
                            state, request,
                        )
                state["pending_verification"] = None
                self._record_verified(state, verification)
                violations = state["obligations"].check(verification)
                if violations:
                    if pending:
                        # This branch used to regenerate geometry after a
                        # same-candidate acceptance retry.  A protocol/coverage
                        # regression on the unchanged candidate must never
                        # escape the A/B/C protection and trigger a redraw.
                        return self._result(
                            "acceptance_protocol_failed",
                            "cross-round obligation regression persisted on the "
                            "same trusted candidate; geometry was not regenerated",
                            state, request,
                        )
                    state["failures"].append({
                        "category": "requirement_regression",
                        "ledger_violation_kinds": sorted({
                            str(item.get("kind")) for item in violations
                        }),
                        "reason": "repair changed, dropped or weakened a previously established obligation",
                        "violations": violations,
                        "feedback": obligation_feedback(violations, request),
                    })
                    state["obligations"].merge(
                        verification, round_number=state["repairs"] + 1,
                    )
                    self._check_global(request, budget, state, started)
                    if state["repairs"] >= budget.max_repairs:
                        return self._result(
                            "repair_exhausted",
                            "cross-round obligation ledger violation persisted",
                            state, request,
                        )
                    state["repairs"] += 1
                    continue
                state["obligations"].merge(
                    verification, round_number=state["repairs"] + 1,
                )
                self._check_global(request, budget, state, started)
                if verification.get("status") == "verified" and verification.get("full_task_verified"):
                    regression = self._regression_check(state, verification)
                    if regression:
                        if pending:
                            return self._result(
                                "acceptance_protocol_failed",
                                "independent verification regressed on the same "
                                "trusted candidate; geometry was not regenerated",
                                state, request,
                            )
                        state["failures"].append({
                            "category": "requirement_regression",
                            "reason": regression,
                            "feedback": self._regression_feedback(
                                regression,
                                verification,
                                request,
                            ),
                        })
                        if state["repairs"] >= budget.max_repairs:
                            return self._result(
                                "repair_exhausted",
                                "independent verification omitted previously verified requirements",
                                state, request,
                            )
                        state["repairs"] += 1
                        continue
                    state["candidate_preserved"] = True
                    if request.preview_only:
                        return self._result(
                            "preview_ready",
                            "candidate passed independent full-task acceptance; preview only, not committed",
                            state, request,
                        )
                    commit = self._commit(request, state, candidate_ref, verification)
                    state["transaction"] = commit
                    state["formal_submission"] = bool(commit.get("ok"))
                    if not commit.get("ok"):
                        return self._result(
                            "transaction_failed", str(commit.get("reason") or "transaction failed"),
                            state, request,
                        )
                    state["readback"] = commit.get("readback")
                    return self._result(
                        "committed", "candidate passed independent acceptance and was committed",
                        state, request,
                    )
                # A verified JSON without full-task coverage is not a pass.
                if verification.get("status") == "verified" and not verification.get("full_task_verified"):
                    verification = dict(verification)
                    verification["status"] = "unverified"
                    verification["reason"] = (
                        "extracted obligations passed but complete request coverage was not established"
                    )
                    state["attempts"][-1]["verification"] = verification
                failure = self._acceptance_failure(verification, request)
                classification = classify_acceptance_failure(
                    verification,
                    coverage_status=verification.get("coverage_status"),
                    measurement_attempts=int(verification.get("measurement_attempts") or 0),
                    measurements_executed=int(verification.get("measurements_executed") or 0),
                )
                failure["failure_type"] = classification["failure_type"]
                failure["routing"] = classification
                failure["feedback"]["failure_type"] = classification["failure_type"]
                failure["feedback"]["routing"] = classification["routing"]
                failure["candidate_revision"] = verification.get("candidate_revision")
                failure["geometry_hash"] = verification.get("geometry_hash")
                state["failure_matrix"].append({
                    "candidate_ref": candidate_ref,
                    "candidate_revision": verification.get("candidate_revision"),
                    "geometry_hash": verification.get("geometry_hash"),
                    **classification,
                })
                state["failures"].append(failure)
                if classification["failure_type"] in {"A", "B", "C"}:
                    # Same trusted candidate: repair the acceptance process, not
                    # the geometry.  One bounded retry, never a regeneration.
                    if state["verification_retries"] < 1:
                        state["verification_retries"] += 1
                        state["pending_verification"] = {
                            "candidate_ref": candidate_ref,
                            "feedback": failure["feedback"],
                            "revision": verification.get("candidate_revision"),
                            "geometry_hash": verification.get("geometry_hash"),
                            "failure_type": classification["failure_type"],
                        }
                        continue
                    return self._result(
                        "acceptance_protocol_failed",
                        f"failure type {classification['failure_type']} persisted on the "
                        "same trusted candidate; geometry was not regenerated",
                        state, request,
                    )
                if classification["failure_type"] == "D":
                    state["pending_verification"] = None
                    prior_workspace = state.get("last_candidate_workspace")
                    if (
                        prior_workspace is None
                        or not verification.get("candidate_revision")
                        or not verification.get("geometry_hash")
                    ):
                        return self._result(
                            "acceptance_evidence_unbound",
                            "geometry repair requires trusted evidence bound to the "
                            "current candidate revision and geometry hash",
                            state, request,
                        )
                    usage = state["usage"]
                    for stage in ("repair_generation", "repair_verification"):
                        remaining = usage.stage_remaining(stage)
                        if remaining is not None and remaining < 2:
                            return self._result(
                                "budget_exhausted",
                                f"insufficient {stage} capacity for a repair and its "
                                "mandatory re-verification; geometry was not regenerated",
                                state, request,
                            )
                    if state["repairs"] >= budget.max_repairs:
                        return self._result(
                            "repair_exhausted",
                            "independent acceptance still fails after two bounded repairs",
                            state, request,
                        )
                    state["repairs"] += 1
                    continue
                if classification["failure_type"] == "E":
                    return self._result(
                        "needs_clarification",
                        classification["detail"], state, request,
                    )
                if classification["failure_type"] == "F":
                    return self._result(
                        "unsupported", classification["detail"], state, request,
                    )
                return self._result(
                    "budget_exhausted", classification["detail"], state, request,
                )
            return self._result("repair_exhausted", "bounded repair budget exhausted", state, request)
        except DualAgentStopped as stop:
            return self._result(stop.status, stop.reason, state, request)
        except (ValueError, KeyError, TypeError) as exc:
            return self._result("failed", f"controlled dual-agent failure: {exc}", state, request)
        except Exception as exc:
            return self._result("failed", f"dual-agent exception: {exc}", state, request)

    # ---------------------------------------------------------------- preflight
    def _preflight(self, request, budget, generator_model, verifier_model, usage=None) -> str:
        if request.project_id not in request.authorized_project_ids:
            return "project is not authorized"
        generator_provider = getattr(generator_model, "provider", None)
        verifier_provider = getattr(verifier_model, "provider", None)
        if generator_provider not in {"scripted", "deepseek"}:
            return "only scripted or live-gated generator providers are allowed; MODEL_FROZEN"
        if verifier_provider not in {"scripted", "deepseek"}:
            return "only scripted or live-gated verifier providers are allowed; MODEL_FROZEN"
        if generator_provider != verifier_provider:
            return "generator and verifier must use the same frozen provider route"
        if generator_provider == "deepseek":
            gate_error = self._live_preflight(
                request, generator_model, verifier_model, usage,
            )
            if gate_error:
                return gate_error
        if not isinstance(request.user_text, str) or not request.user_text.strip():
            return "original user request is empty"
        if request.device_request and not request.device_authorized:
            return "physical device execution requires a separate authorization boundary"
        if request.device_request:
            return "CAD/device authorization separation: this A5 loop does not execute devices"
        if request.budget is None:
            return "an explicit global dual-agent budget is required"
        return ""

    def _live_preflight(self, request, generator_model, verifier_model, usage) -> str:
        """Fail closed unless both adapters are the same frozen live experiment."""
        for role, model in (
            ("generator", generator_model),
            ("verifier", verifier_model),
        ):
            if getattr(model, "live_gate_verified", False) is not True:
                return f"{role} live gate is not verified; MODEL_FROZEN"
            if getattr(model, "agent_role", None) != role:
                return f"{role} adapter is bound to the wrong role"
            if getattr(model, "usage_accounted", False) is not True:
                return f"{role} adapter does not account provider usage"
            if usage is not None and getattr(model, "_budget", None) is not usage:
                return f"{role} adapter is not bound to the A5 shared budget"
        if getattr(generator_model, "policy", None) is not getattr(verifier_model, "policy", None):
            return "generator and verifier must share one frozen live policy"
        if getattr(generator_model, "run_id", None) != getattr(verifier_model, "run_id", None):
            return "generator and verifier run_id differ"
        if getattr(generator_model, "case_id", None) != getattr(verifier_model, "case_id", None):
            return "generator and verifier case_id differ"
        case_text = getattr(generator_model, "case_text", None)
        if not isinstance(case_text, str) or case_text != request.user_text:
            return "live case text is not the request under test"
        if getattr(verifier_model, "case_text", None) != case_text:
            return "verifier received a different case text"
        return ""

    def _check_global(self, request, budget, state, started) -> None:
        usage = state["usage"]
        usage.elapsed_seconds = time.monotonic() - started
        boundary = usage.check()
        state["budget_boundary"] = boundary["status"]
        if boundary["status"] == "over":
            raise DualAgentStopped(
                "budget_exceeded",
                "shared budget exceeded: "
                + ", ".join(
                    f"{item['limit']}={item['used']}>{item['limit_value']}"
                    for item in boundary["over"]
                ),
            )

    def _require_capacity(self, request, state, *, role: str) -> None:
        usage = state["usage"]
        required = (
            ("max_model_requests", usage.remaining("max_model_requests")),
            ("max_input_tokens", usage.remaining("max_input_tokens")),
            ("max_output_tokens", usage.remaining("max_output_tokens")),
            ("max_total_tokens", usage.remaining("max_total_tokens")),
            ("max_cost_usd", usage.remaining("max_cost_usd")),
            ("max_tool_calls", usage.remaining("max_tool_calls")),
        )
        if role == "generator":
            required += (("max_generation_requests", usage.remaining("max_generation_requests")),)
        else:
            required += (("max_verification_requests", usage.remaining("max_verification_requests")),)
        empty = [name for name, amount in required if amount <= 0]
        if empty:
            state["budget_boundary"] = "exact"
            raise DualAgentStopped(
                "budget_exhausted",
                f"shared {role} capacity exhausted at the exact boundary: {', '.join(empty)}",
            )

    # ---------------------------------------------------------------- generate
    def _generate(self, request, budget, state, model, repair_feedback):
        usage = state["usage"]
        self._require_capacity(request, state, role="generator")
        stage = "initial_generation" if state["repairs"] == 0 else "repair_generation"
        if hasattr(model, "stage"):
            model.stage = stage
        stage_remaining = usage.stage_remaining(stage)
        global_remaining = int(usage.remaining("max_model_requests"))
        if stage_remaining is not None:
            if stage_remaining <= 0:
                raise DualAgentStopped(
                    "budget_exhausted",
                    f"stage {stage} has no remaining model requests",
                )
            global_remaining = min(global_remaining, int(stage_remaining))
        if global_remaining <= 0:
            raise DualAgentStopped(
                "budget_exhausted", "no remaining model requests",
            )
        prior_workspace = state.get("last_candidate_workspace")
        prior_ref = state["candidate_refs"][-1] if state["candidate_refs"] else None
        resume = (
            prior_workspace is not None
            and state["repairs"] > 0
            and self._should_resume_candidate(prior_workspace)
        )
        generation_budget = GenerationBudget(
            max_model_requests=global_remaining,
            max_tool_calls=max(1, int(usage.remaining("max_tool_calls"))),
            max_candidate_operations=max(1, int(usage.remaining("max_candidate_operations"))),
            max_input_tokens=max(1, int(usage.remaining("max_input_tokens"))),
            max_output_tokens=max(1, int(usage.remaining("max_output_tokens"))),
            max_total_tokens=max(1, int(usage.remaining("max_total_tokens"))),
            max_cost_usd=max(0.0, float(usage.remaining("max_cost_usd"))),
            max_elapsed_seconds=max(0.1, budget.max_elapsed_seconds - usage.elapsed_seconds),
        )
        try:
            result = self.generator.generate(
                GenerationRequest(
                    project_id=request.project_id,
                    user_text=request.user_text,
                    authorized_project_ids=request.authorized_project_ids,
                    version_id=request.version_id,
                    selected_object_ids=request.selected_object_ids,
                    budget=generation_budget,
                    repair_feedback=copy.deepcopy(repair_feedback),
                    repair_strategy=(
                        "repair_existing_candidate" if resume else "regenerate_candidate"
                    ),
                    resume_workspace=prior_workspace if resume else None,
                    prior_candidate_ref=prior_ref if resume else None,
                    prior_candidate_id=(
                        prior_workspace.candidate_id if resume and prior_workspace is not None else None
                    ),
                    prior_candidate_revision=(
                        prior_workspace.revision if resume and prior_workspace is not None else None
                    ),
                    require_structured_task_contracts=(
                        request.require_structured_task_contracts
                    ),
                ),
                model,
            )
        except Exception as exc:
            trace = getattr(model, "trace", None)
            summary = trace.summary() if trace is not None else None
            draft_snapshot = getattr(self.generator, "aborted_workspace_snapshot", None)
            usage.record_aborted_phase(
                "generator", summary, reason=f"{type(exc).__name__}: {exc}"
            )
            state["draft_snapshot"] = draft_snapshot
            state["attempts"].append({
                "phase": "initial" if state["repairs"] == 0 else f"repair_{state['repairs']}",
                "generation": {
                    "status": "failed",
                    "reason": f"generator raised: {type(exc).__name__}: {exc}",
                    "candidate_state": "draft" if draft_snapshot else None,
                },
                "draft_snapshot": draft_snapshot,
                "execution_trace": summary,
            })
            state["execution_trace"] = summary
            raise
        usage.record_generation(result)
        handoff = result.get("candidate_handoff") or {}
        if handoff.get("reference"):
            try:
                state["last_candidate_workspace"] = self.candidate_registry.read(
                    handoff["reference"],
                    project_id=request.project_id,
                    expected_request=request.user_text,
                ).commit_workspace()
            except Exception:
                state["last_candidate_workspace"] = None
        return result

    @staticmethod
    def _should_resume_candidate(workspace) -> bool:
        """Use local repair when rebuilding unrelated geometry is costly.

        A single primitive is cheaper to regenerate and keeps the legacy repair
        semantics.  Multi-entity candidates are resumed from the trusted
        snapshot so correct entities are not reconstructed.
        """
        objects = getattr(workspace, "logical_objects", None) or []
        geometries = getattr(workspace, "geometries", None) or []
        return len(objects) >= 3 or len(geometries) >= 4

    def _record_generation_usage(self, state, result) -> None:
        """Compatibility shim: the shared ledger owns all counters."""
        return None

    def _record_generation_failure(self, state, result, repair_feedback, started) -> None:
        state["failures"].append({
            "category": "generation_failed",
            "reason": str(result.get("reason") or result.get("status") or "generation failed"),
            "feedback": {
                "schema": "cad.a5-repair-feedback.v1",
                "category": "generation_failed",
                "reason": str(result.get("reason") or result.get("status")),
                "requirements": [],
                "previous_feedback": repair_feedback,
                "failed_tasks": list(result.get("failed_tasks") or []),
                "diagnostics": list(result.get("diagnostics") or []),
                "candidate_ref": None,
                "revision": None,
                "geometry_hash": None,
                "coverage_status": None,
                "uncovered": [],
                "must_protect_object_ids": [],
                "repair_round_limit": 2,
            },
        })

    # ---------------------------------------------------------------- verify
    def _verify(self, request, budget, state, model, candidate_ref, verification_feedback=None):
        usage = state["usage"]
        self._require_capacity(request, state, role="verifier")
        stage = "initial_verification" if state["repairs"] == 0 else "repair_verification"
        if hasattr(model, "stage"):
            model.stage = stage
        stage_remaining = usage.stage_remaining(stage)
        global_remaining = int(usage.remaining("max_model_requests"))
        if stage_remaining is not None:
            if stage_remaining <= 0:
                raise DualAgentStopped(
                    "budget_exhausted",
                    f"stage {stage} has no remaining model requests",
                )
            global_remaining = min(global_remaining, int(stage_remaining))
        if global_remaining <= 0:
            raise DualAgentStopped(
                "budget_exhausted", "no remaining model requests",
            )
        verification_budget = VerificationBudget(
            max_model_requests=global_remaining,
            max_measurements=max(1, min(32, int(usage.remaining("max_tool_calls")))),
            max_queries=max(1, min(16, int(usage.remaining("max_tool_calls")))),
            max_input_tokens=max(1, int(usage.remaining("max_input_tokens"))),
            max_output_tokens=max(1, int(usage.remaining("max_output_tokens"))),
            max_total_tokens=max(1, int(usage.remaining("max_total_tokens"))),
            max_cost_usd=max(0.0, float(usage.remaining("max_cost_usd"))),
            max_elapsed_seconds=max(
                0.1, budget.max_elapsed_seconds - usage.elapsed_seconds,
            ),
        )
        try:
            result = self.verifier.verify(
                VerificationRequest(
                    project_id=request.project_id,
                    user_text=request.user_text,
                    candidate_ref=candidate_ref,
                    authorized_project_ids=request.authorized_project_ids,
                    history_requirements=(),
                    selected_object_ids=tuple(request.selected_object_ids),
                    base_version_id=request.version_id,
                    protected_object_ids=tuple(request.protected_object_ids),
                    budget=verification_budget,
                    verification_feedback=copy.deepcopy(verification_feedback),
                ),
                model,
            )
        except Exception as exc:
            trace = getattr(model, "trace", None)
            summary = trace.summary() if trace is not None else None
            usage.record_aborted_phase(
                "verifier", summary, reason=f"{type(exc).__name__}: {exc}"
            )
            state["attempts"].append({
                "phase": "initial" if state["repairs"] == 0 else f"repair_{state['repairs']}",
                "verification": {
                    "status": "failed",
                    "reason": f"verifier raised: {type(exc).__name__}: {exc}",
                },
                "execution_trace": summary,
            })
            state["execution_trace"] = summary
            raise
        usage.record_verification(result)
        return result

    # -------------------------------------------------------------- acceptance
    def _acceptance_failure(self, result, request) -> dict[str, Any]:
        failed = list(result.get("failed_obligations") or [])
        unverified = list(result.get("unverified_obligations") or [])
        unsupported = list(result.get("unsupported_obligations") or [])
        measurements = {
            str(item.get("requirement_id")): item
            for item in (result.get("measurements") or [])
            if isinstance(item, dict)
        }
        obligations = []
        for item in failed + unverified + unsupported:
            requirement_id = str(item.get("requirement_id") or "")
            measurement = measurements.get(requirement_id, {})
            obligations.append({
                "requirement_id": requirement_id,
                "original_requirement": item.get("source_text"),
                "source_kind": item.get("source_kind"),
                "target_object_ids": list(item.get("object_ids") or []),
                "property": item.get("property"),
                "expected_value": item.get("expected_value"),
                "unit": item.get("unit"),
                "tolerance": item.get("tolerance_mm"),
                "actual_measurement": measurement.get("result"),
                "error_bound": item.get("deviation"),
                "failure_category": item.get("status"),
                "candidate_revision": result.get("candidate_revision"),
                "allowed_scope": {
                    "modify_object_ids": list(item.get("object_ids") or []),
                    "must_not_modify_object_ids": list(request.protected_object_ids),
                },
                "must_protect_object_ids": list(request.protected_object_ids),
            })
        coverage = result.get("requirement_coverage") or {}
        review = coverage.get("review") or {}
        return {
            "category": result.get("status"),
            "reason": result.get("reason"),
            "candidate_ref": result.get("candidate_ref"),
            "revision": result.get("candidate_revision"),
            "geometry_hash": result.get("geometry_hash"),
            "coverage_status": result.get("coverage_status"),
            "full_task_verified": bool(result.get("full_task_verified")),
            "feedback": {
                "schema": "cad.a5-repair-feedback.v1",
                "category": result.get("status"),
                "reason": result.get("reason"),
                "requirements": obligations,
                "candidate_ref": result.get("candidate_ref"),
                "revision": result.get("candidate_revision"),
                "geometry_hash": result.get("geometry_hash"),
                "coverage_status": result.get("coverage_status"),
                "uncovered": review.get("uncovered", []),
                "missing_obligation_ids": review.get("missing_obligation_ids", []),
                "must_protect_object_ids": list(request.protected_object_ids),
                "repair_round_limit": 2,
            },
        }

    def _regression_feedback(self, regression, verification, request) -> dict[str, Any]:
        requirements = []
        for item in regression:
            object_ids = list(item.get("object_ids") or [])
            requirements.append({
                "requirement_id": item.get("requirement_id"),
                "original_requirement": item.get("source_text"),
                "target_object_ids": object_ids,
                "property": item.get("property"),
                "expected_value": item.get("expected_value"),
                "unit": item.get("unit"),
                "tolerance": item.get("tolerance"),
                "actual_measurement": None,
                "failure_category": "requirement_regression",
                "candidate_revision": verification.get("candidate_revision"),
                "allowed_scope": {
                    "modify_object_ids": object_ids,
                    "must_not_modify_object_ids": list(request.protected_object_ids),
                },
                "must_protect_object_ids": list(request.protected_object_ids),
            })
        return {
            "schema": "cad.a5-repair-feedback.v1",
            "category": "requirement_regression",
            "reason": "previously verified obligations are absent from the new verifier result",
            "requirements": requirements,
            "missing_obligation_ids": [
                item.get("requirement_id") for item in regression
            ],
            "candidate_ref": verification.get("candidate_ref"),
            "revision": verification.get("candidate_revision"),
            "geometry_hash": verification.get("geometry_hash"),
            "coverage_status": verification.get("coverage_status"),
            "uncovered": [],
            "must_protect_object_ids": list(request.protected_object_ids),
            "repair_round_limit": 2,
        }

    def _record_verified(self, state, result) -> None:
        previous = state["prior_verified_obligations"]
        for item in result.get("requirements") or []:
            if item.get("status") != "verified":
                continue
            previous[self._obligation_signature(item)] = {
                "requirement_id": item.get("requirement_id"),
                "source_text": item.get("source_text"),
                "property": item.get("property"),
                "expected_value": item.get("expected_value"),
                "unit": item.get("unit"),
                "object_ids": item.get("object_ids"),
            }

    def _regression_check(self, state, result):
        previous = state["prior_verified_obligations"]
        if not previous:
            return []
        current = {
            self._obligation_signature(item): item
            for item in (result.get("requirements") or [])
            if item.get("status") == "verified"
        }
        return [item for signature, item in previous.items() if signature not in current]

    @staticmethod
    def _obligation_signature(item) -> tuple:
        expected = item.get("expected_value")
        try:
            expected = round(float(expected), 9)
        except (TypeError, ValueError):
            pass
        return (
            str(item.get("source_kind") or ""),
            str(item.get("source_text") or "").strip(),
            str(item.get("property") or ""),
            expected,
            str(item.get("unit") or ""),
            tuple(str(value) for value in (item.get("object_ids") or [])),
        )

    # ------------------------------------------------------------------ commit
    def _commit(self, request, state, candidate_ref, verification):
        acceptance_ref = verification.get("acceptance_ref")
        if not acceptance_ref:
            return {"ok": False, "reason": "no trusted acceptance reference; JSON is not authority"}
        try:
            acceptance = self.acceptance_registry.require_complete(
                acceptance_ref,
                project_id=request.project_id,
                expected_request=request.user_text,
                expected_history=None,
                expected_selected=tuple(request.selected_object_ids),
                expected_base_version_id=request.version_id,
                candidate_registry=self.candidate_registry,
            )
            candidate = self.candidate_registry.read(
                candidate_ref,
                project_id=request.project_id,
                expected_request=request.user_text,
            )
            workspace = candidate.commit_workspace()
        except (AcceptanceReferenceError, StaleAcceptanceReference, CandidateReferenceError, StaleCandidateReference) as exc:
            return {"ok": False, "reason": f"trusted handoff rejected before commit: {exc}"}
        scene = workspace.scene()
        plan = acceptance.plan()
        project = self.platform.store.get(request.project_id)
        if not isinstance(project, dict):
            return {"ok": False, "reason": "project head cannot be read before commit"}
        variants = [item for item in (project.get("variants") or []) if isinstance(item, dict)]
        head_variant = str(project.get("selected_variant_id") or project.get("design_base_variant_id") or "")
        if not head_variant and variants:
            head_variant = str(variants[-1].get("id") or "")
        base_version = str(workspace.base_version_id or "")
        if base_version:
            if head_variant and head_variant != base_version:
                return {
                    "ok": False,
                    "reason": "project parent version moved after generation; stale candidate cannot overwrite the new head",
                    "base_version_id": base_version,
                    "head_variant_id": head_variant,
                }
        elif variants:
            return {
                "ok": False,
                "reason": "project already has a committed version; a root candidate cannot replace its head",
                "head_variant_id": head_variant,
            }
        if (
            plan.candidate_id != scene.candidate_id
            or plan.candidate_revision != scene.candidate_revision
            or plan.geometry_hash != scene.geometry_hash
            or plan.scene_version != scene.version_id
            or scene.geometry_hash != acceptance.session.geometry_hash
        ):
            return {"ok": False, "reason": "acceptance plan no longer matches the live candidate"}
        context = self.platform.issue_context(
            request.project_id,
            role="transaction",
            workspace=workspace,
            ledger=acceptance.ledger(),
            acceptance_plan=plan,
        )
        try:
            result = self.platform.registry.invoke(
                "transaction.persist_candidate",
                {
                    "candidate_id": scene.candidate_id,
                    "acceptance_plan_id": plan.acceptance_plan_id,
                    "expected_geometry_hash": scene.geometry_hash,
                    "expected_scene_revision": scene.scene_revision,
                    "expected_candidate_revision": scene.candidate_revision,
                    "expected_head_variant_id": head_variant,
                },
                context=context,
                role="transaction",
            ).model_dump(mode="json")
        except Exception as exc:
            side_effects = self._detect_side_effects(
                request.project_id, scene.candidate_id, scene.geometry_hash,
            )
            return {
                "ok": False,
                "reason": f"transaction rejected: {exc}",
                "side_effects": side_effects,
                "formal_submission": False,
            }
        payload = result.get("result") or {}
        variant = payload.get("variant") or {}
        variant_id = str(variant.get("id") or "")
        if payload.get("ok") is not True or payload.get("persisted") is not True or not variant_id:
            return {
                "ok": False,
                "reason": str(payload.get("message") or "candidate store did not confirm a write"),
                "transaction_payload": payload,
                "side_effects": self._detect_side_effects(
                    request.project_id, scene.candidate_id, scene.geometry_hash,
                ),
                "formal_submission": False,
            }
        readback = self._readback(
            request.project_id,
            variant_id,
            acceptance.session.geometry_hash,
            workspace.logical_objects,
            expected_source_mapping=workspace._source_mapping(),
        )
        if not readback.get("ok"):
            return {
                "ok": False,
                "reason": readback.get("reason"),
                "variant_id": variant_id,
                "formal_submission": False,
                "side_effects": self._detect_side_effects(
                    request.project_id, scene.candidate_id, scene.geometry_hash,
                ),
            }
        if str(variant.get("parent_id") or variant.get("parent_variant_id") or "") not in {
            "", str(workspace.base_version_id)
        }:
            return {
                "ok": False,
                "reason": "persisted variant parent does not match the candidate base version",
                "variant_id": variant_id,
                "formal_submission": False,
                "side_effects": self._detect_side_effects(
                    request.project_id, scene.candidate_id, scene.geometry_hash,
                ),
            }
        return {
            "ok": True,
            "variant_id": variant_id,
            "candidate_ref": candidate_ref,
            "acceptance_ref": acceptance_ref,
            "geometry_hash": acceptance.session.geometry_hash,
            "parent_version_id": workspace.base_version_id,
            "readback": readback,
        }

    def _detect_side_effects(self, project_id: str, candidate_id: str,
                             geometry_hash: str) -> dict[str, Any]:
        from .scene import geometry_evidence_hash

        project = self.platform.store.get(project_id)
        variants = (project or {}).get("variants") or [] if isinstance(project, dict) else []
        matched = [
            str(item.get("id") or "")
            for item in variants
            if isinstance(item, dict)
            and (
                str(item.get("geometry_hash") or "") == str(geometry_hash)
                or geometry_evidence_hash(item.get("geometries") or [])
                == str(geometry_hash)
            )
        ]
        return {
            "formal_variants_written": bool(matched),
            "variant_ids": matched,
            "variant_count": len(variants),
            "project_modified": bool(matched),
            "candidate_id_recorded": any(
                str(((item.get("execution_context") or {}) if isinstance(item.get("execution_context"), dict) else {}).get("scheme_a_candidate_id") or "")
                == str(candidate_id)
                for item in variants if isinstance(item, dict)
            ),
        }

    def _readback(
        self,
        project_id: str,
        variant_id: str,
        expected_hash: str,
        expected_logical_objects=None,
        expected_source_mapping: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        project = self.platform.store.get(project_id)
        if not isinstance(project, dict):
            return {"ok": False, "reason": "committed project cannot be read back"}
        variant = next(
            (item for item in (project.get("variants") or []) if str(item.get("id")) == variant_id),
            None,
        )
        if variant is None:
            return {"ok": False, "reason": "committed variant is absent from the project store"}
        from .scene import geometry_evidence_hash

        actual = geometry_evidence_hash(variant.get("geometries") or [])
        if actual != expected_hash:
            return {
                "ok": False,
                "reason": "persisted geometry hash differs from the accepted candidate",
                "actual_geometry_hash": actual,
            }
        variant_ids = {
            str(item.get("id") or "")
            for item in (project.get("variants") or [])
            if isinstance(item, dict)
        }
        parent_id = str(variant.get("parent_variant_id") or "")
        if parent_id and parent_id not in variant_ids:
            return {
                "ok": False,
                "reason": "persisted formal parent is absent from the project",
                "parent_variant_id": parent_id,
            }
        context = variant.get("execution_context") or {}
        record = context.get("construction_record") if isinstance(context, dict) else None
        mapping = (record or {}).get("source_mapping") if isinstance(record, dict) else {}
        if isinstance(mapping, dict) and mapping.get("status") == "bound":
            if str(mapping.get("project_id") or "") != str(project_id):
                return {"ok": False, "reason": "persisted source mapping points to another project"}
            if str(mapping.get("variant_id") or "") not in {"", str(variant_id)}:
                return {"ok": False, "reason": "persisted source mapping points to another variant"}
            if str(mapping.get("geometry_hash") or "") not in {"", actual}:
                return {"ok": False, "reason": "persisted source mapping carries another geometry hash"}
        if (
            isinstance(expected_source_mapping, dict)
            and str(expected_source_mapping.get("status") or "") == "bound"
            and str((mapping or {}).get("variant_id") or "") != str(variant_id)
        ):
            return {"ok": False, "reason": "expected bound source mapping is missing after commit"}
        expected_ids = sorted(
            str(item.get("object_id") or item.get("id") or "")
            for item in (expected_logical_objects or [])
            if isinstance(item, dict)
        )
        actual_ids = sorted(
            str(item.get("object_id") or item.get("id") or "")
            for item in (variant.get("logical_objects") or [])
            if isinstance(item, dict)
        )
        if expected_ids != actual_ids:
            return {
                "ok": False,
                "reason": "persisted logical objects differ from the accepted candidate",
                "expected_object_ids": expected_ids,
                "actual_object_ids": actual_ids,
            }
        acceptance_summary = variant.get("acceptance_summary") or {}
        if acceptance_summary.get("status") != "passed":
            return {
                "ok": False,
                "reason": "persisted variant does not carry a passed acceptance summary",
            }
        logical_validation = variant.get("logical_object_validation") or {}
        if logical_validation.get("verified") is not True:
            return {
                "ok": False,
                "reason": "persisted variant failed logical-object validation",
            }
        return {
            "ok": True,
            "variant_id": variant_id,
            "variant_ids": [item.get("id") for item in project.get("variants") or []],
            "geometry_hash": actual,
            "parent_variant_id": parent_id,
            "source_mapping_checked": bool(mapping or expected_source_mapping),
            "logical_object_ids": actual_ids,
            "acceptance_status": acceptance_summary.get("status"),
            "logical_validation_verified": True,
            "geometry_count": len(variant.get("geometries") or []),
            "parent_version_id": variant.get("parent_id") or variant.get("parent_variant_id"),
            "logical_object_count": len(variant.get("logical_objects") or []),
        }

    # ------------------------------------------------------------------ result
    def _result(self, status: str, reason: str, state, request) -> dict[str, Any]:
        usage = state["usage"]
        usage.elapsed_seconds = time.monotonic() - state["started"]
        if state.get("_trace") is not None:
            state["execution_trace"] = state["_trace"].summary()
        return {
            "schema": "cad.a5-dual-agent-result.v1",
            "status": status,
            "reason": reason,
            "project_id": request.project_id,
            "original_request": request.user_text,
            "repair_rounds": state["repairs"],
            "max_repairs": self.max_repairs,
            "attempts": state["attempts"],
            "candidate_refs": list(state["candidate_refs"]),
            "acceptance_refs": list(state["acceptance_refs"]),
            "failures": list(state["failures"]),
            "failure_matrix": list(state["failure_matrix"]),
            "verification_retries": state["verification_retries"],
            "candidate_preserved": state["candidate_preserved"],
            "preview_only": state["preview_only"],
            "formal_submission": state["formal_submission"],
            "transaction": state["transaction"],
            "readback": state["readback"],
            "global_usage": {
                **usage.snapshot(),
                "elapsed_seconds": usage.elapsed_seconds,
                "boundary": state.get("budget_boundary", "ok"),
                "limits": {
                    "max_model_requests": usage.limits.max_model_requests,
                    "max_generation_requests": usage.limits.max_generation_requests,
                    "max_verification_requests": usage.limits.max_verification_requests,
                    "max_tool_calls": usage.limits.max_tool_calls,
                    "max_candidate_operations": usage.limits.max_candidate_operations,
                    "max_input_tokens": usage.limits.max_input_tokens,
                    "max_output_tokens": usage.limits.max_output_tokens,
                    "max_total_tokens": usage.limits.max_total_tokens,
                    "max_cost_usd": usage.limits.max_cost_usd,
                    "max_repairs": usage.limits.max_repairs,
                },
            },
            "obligation_ledger": state["obligations"].all(),
            "usage_available": bool(usage.usage_available),
            "usage_accounted": bool(
                state.get("live_usage_accounted", False)
            ),
            "provider_route": state.get("provider_route", "scripted"),
            "execution_trace": state.get("execution_trace"),
            "draft_snapshot": state.get("draft_snapshot"),
            "model_frozen": True,
            "deploy": "NO_GO",
        }


__all__ = [
    "DualAgentBudget",
    "DualAgentOrchestrator",
    "DualAgentRequest",
    "DualAgentStopped",
]
