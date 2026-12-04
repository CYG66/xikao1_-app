"""A4 independent acceptance verifier.

The verifier is a second agent with its own message context.  It receives the
user's raw request, explicit history requirements, the server-owned candidate
reference and a read-only tool catalog.  It never receives the generator's
intent interpretation, generation plan, candidate artifact JSON, or completion
claim as an acceptance premise.

The model may propose obligations and measurement calls.  Only the
deterministic A1/A2 acceptance verifier writes ``verified``; the model cannot
mint evidence or override a mathematical failure with prose.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import re
import secrets
import time
from dataclasses import dataclass
from typing import Any, Protocol

from .acceptance import (
    CANONICAL_PROPERTIES,
    PROPERTY_SPECS,
    AcceptancePlanner,
    AcceptanceVerifier,
    property_supported,
    validate_property_binding,
)
from .agent_control import (
    ControlSchemaError,
    provider_function_name,
    resolve_registered_tool_id,
    validate_control_call,
)
from .source_resolution import SourceResolutionError, binding_for_requirement, resolve_source


VERIFIER_SYSTEM_PROMPT = (
    "You are the independent A4 acceptance verifier. You did not generate "
    "this candidate and you must not trust any generator claim. Extract "
    "acceptance obligations from the user's original wording and the "
    "authoritative history requirements only. "
    "The provider exposes one model-callable control layer and no direct CAD "
    "function. Use agent__query for every authoritative read-only query and "
    "agent__measure for every measurement. agent__measure carries "
    "requirement_id, tool_id, arguments and optional provider_call_id; its "
    "arguments are validated by the same A2 registry as the read-only tool. "
    "The control tools are agent__query, agent__acceptance_plan, agent__measure, "
    "agent__coverage_review, agent__finish, agent__clarify and "
    "agent__failure. Never invent or suffix-match a tool name. "
    "agent__finish only requests the end of verification; the deterministic "
    "AcceptanceVerifier and A5 transaction gate decide the verdict. "
    "Do not mix a control tool with another control tool or a CAD call in one turn. "
    "If the client cannot issue native function calls, one JSON action per "
    "turn remains supported for compatibility: query, acceptance_plan, "
    "measure, coverage_review, finish, clarify, failure. "
    "You may query the current candidate, authoritative parent, object data, "
    "selection, history, tool capabilities and object-level parent/candidate "
    "diff before or after the plan. Queries and measurements both consume "
    "budget. An acceptance_plan must contain obligations with requirement_id, "
    "source (user|history), source_text, property, "
    "expected_value, unit, tolerance, object_ids, and candidate_revision. "
    "Quote source_text exactly; the server derives the authoritative character "
    "span and ignores any model-computed offset. If the same quote occurs more "
    "than once, add source_occurrence to select the zero-based occurrence. "
    "The property string must be one of these canonical read-only values: "
    + ", ".join(CANONICAL_PROPERTIES)
    + ". "
    "Do not invent aliases such as line_start_x or endpoints.x; an unknown "
    "property is recorded as unsupported and cannot pass. "
    "After the plan and measurements, submit coverage_review with semantic "
    "units that decompose the whole request and map every unit to obligation "
    "ids or explicitly mark it unsupported/ambiguous. A single obligation "
    "quoting the whole request does not prove that every requirement was "
    "extracted. Never lower a user-specified tolerance or apply a "
    "millimetre tolerance to degrees, area or counts. Use only the control "
    "tools shown; measurement tool ids are passed inside agent__measure. "
    "You cannot construct, edit, solve, persist, "
    "issue evidence, issue roles, or execute code. A prose assertion that "
    "something passed is never evidence."
)
from .a3_handoff import CandidateReferenceError, StaleCandidateReference, TrustedCandidateRegistry
from .contracts import DEFAULT_TOLERANCE_MM, AcceptancePlan, AcceptanceRequirement
from .evidence import EvidenceLedger
from .tools import CadToolPlatform


class A4RealModelBlocked(RuntimeError):
    pass


class VerificationModel(Protocol):
    provider: str

    def respond(
        self,
        *,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        candidate: dict[str, Any],
        budget_state: dict[str, Any],
    ) -> dict[str, Any]:
        ...


@dataclass(frozen=True)
class VerificationBudget:
    max_model_requests: int = 10
    max_measurements: int = 32
    max_queries: int = 16
    max_input_tokens: int = 200000
    max_output_tokens: int = 200000
    max_cost_usd: float = 1.0
    max_elapsed_seconds: float = 30.0
    max_total_tokens: int = 0

    def __post_init__(self) -> None:
        for name in (
            "max_model_requests", "max_measurements", "max_queries",
            "max_input_tokens", "max_output_tokens",
        ):
            value = getattr(self, name)
            if type(value) is not int or value <= 0:
                raise ValueError(f"{name} must be a positive integer")
        if type(self.max_total_tokens) is not int or self.max_total_tokens < 0:
            raise ValueError("max_total_tokens must be a non-negative integer")
        if not math.isfinite(float(self.max_cost_usd)) or float(self.max_cost_usd) < 0:
            raise ValueError("max_cost_usd must be finite and non-negative")
        if not math.isfinite(float(self.max_elapsed_seconds)) or float(self.max_elapsed_seconds) <= 0:
            raise ValueError("max_elapsed_seconds must be finite and positive")


@dataclass(frozen=True)
class VerificationRequest:
    project_id: str
    user_text: str
    candidate_ref: str
    authorized_project_ids: frozenset[str]
    history_requirements: tuple[str, ...] = ()
    selected_object_ids: tuple[str, ...] = ()
    base_version_id: str | None = None
    base_geometry_hash: str | None = None
    protected_object_ids: tuple[str, ...] = ()
    budget: VerificationBudget | None = None
    verification_feedback: dict[str, Any] | None = None


_ALLOWED_READONLY = {
    "scene.get",
    "measure.radius",
    "measure.diameter",
    "measure.length",
    "measure.distance",
    "measure.center",
    "measure.endpoints",
    "measure.width_height",
    "measure.height",
    "measure.angle",
    "measure.center_distance",
    "measure.boundary_distance",
    "measure.area",
    "measure.closure",
    "constraint.verify",
}
_FORBIDDEN_PREFIXES = ("construct.", "edit.", "transaction.", "device.")
# Public read-only view for the live role catalogue: the verifier may only ever
# be offered tools the A4 runtime itself would accept.
READONLY_TOOL_IDS = frozenset(_ALLOWED_READONLY)
_PROPERTY_SPECS = PROPERTY_SPECS
_TOLERANCE_RE = re.compile(
    r"(?:\u00b1|\+/-|\u6b63\u8d1f)\s*([0-9]+(?:\.[0-9]+)?)\s*"
    r"(mm|\u6beb\u7c73|deg|\u00b0|\u5ea6|mm2|mm\u00b2|\u5e73\u65b9\u6beb\u7c73)"
    r"|\u516c\u5dee\s*([0-9]+(?:\.[0-9]+)?)\s*"
    r"(mm|\u6beb\u7c73|deg|\u00b0|\u5ea6|mm2|mm\u00b2|\u5e73\u65b9\u6beb\u7c73)",
    re.IGNORECASE,
)
_TOLERANCE_UNITS = {
    "mm": "mm",
    "\u6beb\u7c73": "mm",
    "deg": "deg",
    "\u00b0": "deg",
    "\u5ea6": "deg",
    "mm2": "mm2",
    "mm\u00b2": "mm2",
    "\u5e73\u65b9\u6beb\u7c73": "mm2",
}


class IndependentAcceptanceVerifier:
    """A4 candidate verification with read-only authority and deterministic gates."""

    def __init__(
        self,
        *,
        platform: CadToolPlatform,
        candidate_registry: TrustedCandidateRegistry,
        acceptance_registry: Any | None = None,
    ) -> None:
        self.platform = platform
        self.candidate_registry = candidate_registry
        self.acceptance_registry = acceptance_registry
        self._catalog = [
            {
                "tool_id": item["tool_id"],
                "title": item["title"],
                "capability": item["capability"],
                "input_schema": item["input_schema"],
            }
            for item in platform.registry.descriptors_json()
            if item["tool_id"] in _ALLOWED_READONLY and item.get("status") == "available"
        ]
        # Read-only CAD tools remain internal capabilities.  They are never
        # exposed as independent provider functions: every measurement must
        # pass through agent__measure so requirement binding is declared in
        # the public schema rather than smuggled into an undeclared field.
        self._model_catalog: list[dict[str, Any]] = []

    # ------------------------------------------------------------------ public
    def verify(
        self,
        request: VerificationRequest,
        model: VerificationModel,
    ) -> dict[str, Any]:
        preflight = self._preflight(request, model)
        if preflight["status"] != "ok":
            result = self._error_result(request, preflight["status"], preflight["reason"])
            if preflight.get("failure_evidence"):
                result["failure_evidence"] = list(preflight["failure_evidence"])
                result["candidate_revision"] = preflight["failure_evidence"][0].get(
                    "candidate_revision"
                )
                result["geometry_hash"] = preflight["failure_evidence"][0].get(
                    "geometry_hash"
                )
            return result
        trusted = preflight["trusted"]
        scene = preflight["scene"]
        view = trusted.view(self.platform.scene_service)
        ledger = EvidenceLedger()
        state = {
            "_ledger": ledger,
            "model_requests": 0,
            "measurements": 0,
            "measurements_executed": 0,
            "queries": 0,
            "queries_executed": 0,
            "query_results": [],
            "input_tokens": 0,
            "output_tokens": 0,
            "estimated_input_tokens": 0,
            "estimated_output_tokens": 0,
            "estimated_cost_usd": 0.0,
            "actual_input_tokens": 0,
            "actual_output_tokens": 0,
            "actual_cost_usd": 0.0,
            "usage_available": False,
            "usage_accounted": bool(getattr(model, "usage_accounted", False)),
            "cost_usd": 0.0,
            "started": time.monotonic(),
            "tool_attempts": 0,
            "tool_rejections": [],
            "observations": [],
            "diagnostics": [],
            "unresolved_failures": [],
            "coverage_review": None,
            "plan_status": "none",
            "plan_revision": 0,
            "plan_locked": False,
            "plan_history": [],
            "plan_proposals": [],
            "superseded_unresolved": [],
            "authoritative_history": list(preflight.get("history", [])),
            "authoritative_selected_object_ids": list(preflight.get("selected", [])),
            "authoritative_base_version_id": preflight.get("base_version_id"),
            "authoritative_base_geometry_hash": preflight.get("base_geometry_hash"),
            "protected_object_ids": list(preflight.get("protected", [])),
            "authoritative_diff": preflight.get("diff"),
            "tolerance_ambiguities": [],
            "source_bindings": {},
            "_trace": getattr(model, "trace", None),
            "_model": model,
        }
        messages = self._initial_messages(request, scene, preflight)
        plan: AcceptancePlan | None = None
        unsupported: list[dict[str, Any]] = []
        clarifications: list[str] = []
        finished = False
        try:
            for turn in range(1, (request.budget or VerificationBudget()).max_model_requests + 1):
                self._check_time(request.budget, state)
                candidate = self._candidate_envelope(scene)
                budget_state = self._budget_state(request.budget, state)
                payload = {
                    "messages": messages,
                    "tools": self._model_catalog,
                    "candidate": candidate,
                    "budget_state": budget_state,
                }
                estimated_input = self._tokens(json.dumps(payload, ensure_ascii=False, sort_keys=True))
                if state["input_tokens"] + estimated_input > (request.budget or VerificationBudget()).max_input_tokens:
                    raise _A4Stop("budget_exhausted", "max_input_tokens reached")
                if (
                    (request.budget or VerificationBudget()).max_total_tokens
                    and state["input_tokens"] + state["output_tokens"] + estimated_input
                    > (request.budget or VerificationBudget()).max_total_tokens
                ):
                    raise _A4Stop("budget_exhausted", "max_total_tokens reached before send")
                try:
                    response = model.respond(
                        messages=copy.deepcopy(messages),
                        tools=copy.deepcopy(self._model_catalog),
                        candidate=copy.deepcopy(candidate),
                        budget_state=copy.deepcopy(budget_state),
                    )
                except Exception as exc:
                    raise _A4Stop("failed", f"verifier model adapter failed: {exc}")
                provider_message = (
                    response.pop("_live_provider_message", None)
                    if isinstance(response, dict)
                    else None
                )
                state["model_requests"] += 1
                state["input_tokens"] += estimated_input
                state["estimated_input_tokens"] += estimated_input
                self._record_usage(model, state)
                response_text = json.dumps(response, ensure_ascii=False, sort_keys=True)
                estimated_output = self._tokens(response_text)
                state["output_tokens"] += estimated_output
                state["estimated_output_tokens"] += estimated_output
                if state["output_tokens"] > (request.budget or VerificationBudget()).max_output_tokens:
                    raise _A4Stop("budget_exhausted", "max_output_tokens reached")
                if (
                    (request.budget or VerificationBudget()).max_total_tokens
                    and state["input_tokens"] + state["output_tokens"]
                    > (request.budget or VerificationBudget()).max_total_tokens
                ):
                    raise _A4Stop("budget_exhausted", "max_total_tokens reached after response")
                state["estimated_cost_usd"] += float(getattr(model, "cost_per_request", 0.0) or 0.0)
                state["cost_usd"] = (
                    state["actual_cost_usd"] if state["usage_available"]
                    else state["estimated_cost_usd"]
                )
                if state["cost_usd"] > (request.budget or VerificationBudget()).max_cost_usd + 1e-12:
                    raise _A4Stop("budget_exhausted", "max_cost_usd reached")
                messages.append(self._assistant_message(response_text, provider_message))
                control_calls = response.get("control_calls") if isinstance(response, dict) else None
                if control_calls:
                    control_calls = list(control_calls)
                    if response.get("mixed_control_and_cad") or response.get("action") == "measure":
                        diagnostic = {
                            "observation": "control_batch_rejected",
                            "status": "rejected",
                            "error_code": "MIXED_CONTROL_AND_CAD",
                            "message": (
                                "control tools and measurement tools may not be mixed "
                                "in one turn; no measurement was executed."
                            ),
                            "control_actions": [
                                item.get("action") for item in control_calls
                            ],
                            "executed": False,
                        }
                        self._trace_control(
                            state, "control_rejection", control_calls,
                            status="rejected", error_code="MIXED_CONTROL_AND_CAD",
                            result=diagnostic,
                        )
                        state["diagnostics"].append(
                            "MIXED_CONTROL_AND_CAD: no measurement executed"
                        )
                        self._append_observation(
                            messages, provider_message,
                            json.dumps(diagnostic, ensure_ascii=False),
                        )
                        state["observations"].append(diagnostic)
                        continue
                    if len(control_calls) != 1:
                        diagnostic = {
                            "observation": "control_batch_rejected",
                            "status": "rejected",
                            "error_code": "MULTIPLE_CONTROL_CALLS",
                            "message": "exactly one control action is allowed per turn",
                            "control_actions": [
                                item.get("action") for item in control_calls
                            ],
                            "executed": False,
                        }
                        self._trace_control(
                            state, "control_rejection", control_calls,
                            status="rejected", error_code="MULTIPLE_CONTROL_CALLS",
                            result=diagnostic,
                        )
                        self._append_observation(
                            messages, provider_message,
                            json.dumps(diagnostic, ensure_ascii=False),
                        )
                        state["observations"].append(diagnostic)
                        continue
                    control = control_calls[0]
                    control_action = str(control.get("action") or "")
                    try:
                        arguments = validate_control_call(
                            "verifier", control_action, control.get("arguments")
                        )
                    except ControlSchemaError as error:
                        diagnostic = {
                            "observation": "control_rejected",
                            "status": "rejected",
                            "error_code": error.code,
                            "action": control_action,
                            "message": error.detail or error.code,
                            "executed": False,
                        }
                        self._trace_control(
                            state, "control_rejection", control_calls,
                            status="rejected", error_code=error.code,
                            result=diagnostic,
                        )
                        state["diagnostics"].append(
                            f"control_schema_invalid:{error.code}:{control_action}"
                        )
                        self._append_observation(
                            messages, provider_message,
                            json.dumps(diagnostic, ensure_ascii=False),
                        )
                        state["observations"].append(diagnostic)
                        continue
                    response = {
                        **response,
                        **arguments,
                        "action": control_action,
                        "control_provider_call_id": control.get("provider_call_id"),
                    }
                    self._trace_control(
                        state, "control_execution", control_calls,
                        status="executed", result={"action": control_action},
                    )
                    self._trace_control(
                        state, "control_observation", control_calls,
                        status="observed", result={"action": control_action},
                    )
                action = self._action(response)
                if action == "clarify":
                    clarifications = self._clarifications(response)
                    return self._result(
                        request, scene, state, None, [], unsupported, clarifications,
                        "needs_clarification", "clarification required",
                    )
                if action == "failure":
                    return self._result(
                        request, scene, state, None, [], unsupported, clarifications,
                        "failed", str(response.get("reason") or "verifier model reported failure"),
                    )
                if action == "acceptance_plan":
                    # Only an accepted plan is final.  A pending proposal may be
                    # replaced before measurement starts; any revision is kept
                    # in plan_history so unresolved obligations cannot disappear
                    # silently.
                    previous_plan = plan
                    previous_unsupported = list(unsupported)
                    previous_revision = state["plan_revision"]
                    previous_status = state["plan_status"]
                    if previous_plan is not None:
                        if state["plan_locked"]:
                            raise _A4Stop(
                                "failed",
                                "acceptance plan cannot change after measurement started",
                            )
                        if previous_status == "accepted":
                            raise _A4Stop(
                                "failed",
                                "acceptance plan was submitted more than once",
                            )
                        state["plan_history"].append({
                            "revision": previous_revision,
                            "status": previous_status,
                            "obligations": self._plan_obligations(previous_plan),
                            "unsupported": previous_unsupported,
                        })
                    new_plan, new_unsupported, plan_errors = self._build_plan(
                        request, scene, response, state
                    )
                    state["plan_proposals"].append({
                        "revision": previous_revision,
                        "requested_after_revision": previous_revision,
                        "raw_obligations": response.get("obligations"),
                        "accepted_as_revision": None,
                        "diagnostics": list(plan_errors),
                    })
                    state["diagnostics"].extend(plan_errors)
                    if new_plan is None:
                        observation = {
                            "observation": "acceptance_plan_rejected",
                            "plan_revision": previous_revision,
                            "plan_status": previous_status,
                            "obligation_count": 0,
                            "unsupported": new_unsupported,
                            "supported_properties": list(CANONICAL_PROPERTIES),
                            "diagnostics": plan_errors,
                            "replaceable": True,
                        }
                        state["observations"].append(observation)
                        self._append_observation(
                            messages, provider_message,
                            json.dumps(observation, ensure_ascii=False),
                        )
                        continue
                    revision_violations = self._plan_revision_violations(
                        previous_plan, previous_unsupported, new_plan, new_unsupported
                    )
                    if revision_violations:
                        observation = {
                            "observation": "acceptance_plan_rejected",
                            "plan_revision": previous_revision,
                            "plan_status": previous_status,
                            "violations": revision_violations,
                            "diagnostics": plan_errors + [
                                item["detail"] for item in revision_violations
                            ],
                            "replaceable": True,
                            "previous_plan_preserved": True,
                        }
                        state["superseded_unresolved"].extend(revision_violations)
                        state["diagnostics"].extend(
                            item["detail"] for item in revision_violations
                        )
                        state["observations"].append(observation)
                        self._append_observation(
                            messages, provider_message,
                            json.dumps(observation, ensure_ascii=False),
                        )
                        continue
                    plan, unsupported = new_plan, new_unsupported
                    state["plan_revision"] = previous_revision + 1
                    state["plan_proposals"][-1]["accepted_as_revision"] = state["plan_revision"]
                    state["plan_proposals"][-1]["plan_status"] = (
                        "accepted" if plan.obligations and not unsupported else "pending"
                    )
                    state["plan_status"] = (
                        "accepted" if plan.obligations and not unsupported else "pending"
                    )
                    state["observations"].append({
                        "observation": f"acceptance_plan_{state['plan_status']}",
                        "obligation_count": len(plan.obligations) if plan else 0,
                        "unsupported_count": len(unsupported),
                        "candidate_revision": scene.candidate_revision,
                        "geometry_hash": scene.geometry_hash,
                        "plan_revision": state["plan_revision"],
                        "replaceable": state["plan_status"] != "accepted",
                    })
                    self._append_observation(
                        messages, provider_message,
                        json.dumps({
                            "observation": f"acceptance_plan_{state['plan_status']}",
                            "obligations": [
                                item.model_dump(mode="json") for item in plan.obligations
                            ] if plan else [],
                            "unsupported": unsupported,
                            "supported_properties": list(CANONICAL_PROPERTIES),
                            "diagnostics": plan_errors,
                            "plan_revision": state["plan_revision"],
                            "replaceable": state["plan_status"] != "accepted",
                        }, ensure_ascii=False),
                    )
                    continue
                if action == "query":
                    if state["queries"] >= (request.budget or VerificationBudget()).max_queries:
                        raise _A4Stop("budget_exhausted", "max_queries reached")
                    results = self._query(
                        request, trusted, scene, response, state,
                    )
                    self._append_observation(
                        messages, provider_message,
                        json.dumps({
                            "observation": "authoritative_queries",
                            "results": results,
                            "candidate_revision": scene.candidate_revision,
                            "geometry_hash": scene.geometry_hash,
                        }, ensure_ascii=False),
                    )
                    continue
                if action == "measure":
                    if plan is None:
                        raise _A4Stop("failed", "measurement requested before an acceptance plan")
                    if state["plan_status"] != "accepted":
                        observation = {
                            "observation": "measurement_blocked",
                            "status": "rejected",
                            "error_code": "PLAN_NOT_ACCEPTED",
                            "plan_status": state["plan_status"],
                            "plan_revision": state["plan_revision"],
                            "unsupported": list(unsupported),
                            "diagnostics": [
                                "replace the pending proposal with a fully supported "
                                "acceptance_plan before measuring"
                            ],
                            "executed": False,
                        }
                        state["observations"].append(observation)
                        self._append_observation(
                            messages, provider_message,
                            json.dumps(observation, ensure_ascii=False),
                        )
                        continue
                    # Any accepted measurement attempt locks the plan revision;
                    # later plan replacement cannot reuse the previous plan's
                    # evidence or authority.
                    state["plan_locked"] = True
                    measurements = response.get("measurements")
                    if not isinstance(measurements, list) or not measurements:
                        raise _A4Stop("failed", "measure must carry a non-empty measurements list")
                    observations = []
                    for item in measurements:
                        self._check_time(request.budget, state)
                        if (
                            isinstance(item, dict)
                            and not item.get("provider_call_id")
                            and response.get("control_provider_call_id")
                        ):
                            item = {
                                **item,
                                "provider_call_id": response["control_provider_call_id"],
                            }
                        observation = self._measure(view, ledger, plan, item, state, request.budget)
                        if state.get("_trace") is not None:
                            state["_trace"].record(
                                "tool_observation",
                                agent_role="verifier",
                                turn=state.get("model_requests"),
                                provider_tool_call_id=item.get("provider_call_id"),
                                action="measurement_tool_observation",
                                tool_id=item.get("tool_id"),
                                arguments=item.get("arguments"),
                                status="observed",
                                result=observation,
                                workspace_revision=view.revision,
                                geometry_hash=view.scene().geometry_hash,
                            )
                        state["observations"].append(observation)
                        observations.append(observation)
                    self._append_observation(
                        messages, provider_message,
                        json.dumps({
                            "observation": "measurements",
                            "results": observations,
                            "candidate_revision": scene.candidate_revision,
                            "geometry_hash": scene.geometry_hash,
                        }, ensure_ascii=False),
                        per_call=[
                            json.dumps(item, ensure_ascii=False)
                            for item in observations
                        ],
                    )
                    continue
                if action == "coverage_review":
                    if plan is None:
                        raise _A4Stop("failed", "coverage_review requested before an acceptance plan")
                    review = self._coverage_review(request, plan, unsupported, response, state)
                    state["coverage_review"] = review
                    state["observations"].append({
                        "observation": "semantic_coverage_review",
                        "status": review["status"],
                        "unit_count": len(review["units"]),
                        "uncovered_count": len(review["uncovered"]),
                        "candidate_revision": scene.candidate_revision,
                    })
                    self._append_observation(
                        messages, provider_message,
                        json.dumps({
                            "observation": "coverage_review_accepted",
                            "coverage": review,
                            "note": (
                                "This is a review of the model's own decomposition; "
                                "semantic completeness is not mathematically proven."
                            ),
                        }, ensure_ascii=False),
                    )
                    continue
                if action == "finish":
                    state["finish_reason"] = str(response.get("reason") or "")
                    finished = True
                    break
                raise _A4Stop("failed", f"unsupported verifier action {action!r}")
            if not finished:
                raise _A4Stop("budget_exhausted", "max_model_requests reached before finish")
            if plan is None:
                return self._result(
                    request, scene, state, None, [], unsupported, clarifications,
                    "unsupported" if unsupported else "unverified",
                    "no supported independent acceptance plan was produced",
                )
            return self._finalise(request, trusted, scene, view, ledger, state, plan, unsupported, clarifications)
        except _A4Stop as stop:
            return self._result(
                request, scene, state, plan, self._plan_obligations(plan), unsupported,
                clarifications, stop.status, stop.reason,
            )
        except (ValueError, KeyError, TypeError) as exc:
            return self._result(
                request, scene, state, plan, self._plan_obligations(plan), unsupported,
                clarifications, "failed", f"controlled verification failure: {exc}",
            )

    # --------------------------------------------------------------- preflight
    def _preflight(self, request: VerificationRequest, model: VerificationModel) -> dict[str, Any]:
        if request.project_id not in request.authorized_project_ids:
            return {"status": "permission_denied", "reason": "project is not authorized"}
        if getattr(model, "provider", None) != "scripted":
            if not (
                getattr(model, "provider", None) == "deepseek"
                and getattr(model, "live_gate_verified", False) is True
                and getattr(model, "agent_role", None) == "verifier"
                and getattr(model, "usage_accounted", False) is True
            ):
                return {
                    "status": "blocked_real_provider",
                    "reason": "only a live-gated verifier adapter is allowed; MODEL_FROZEN",
                }
        if request.budget is None:
            return {"status": "budget_missing", "reason": "an explicit verification budget is required"}
        if not isinstance(request.user_text, str) or not request.user_text.strip():
            return {"status": "invalid_request", "reason": "the original user request is empty"}
        try:
            trusted = self.candidate_registry.read(
                request.candidate_ref,
                project_id=request.project_id,
                expected_request=request.user_text,
            )
        except StaleCandidateReference as exc:
            return {"status": "stale", "reason": str(exc)}
        except CandidateReferenceError as exc:
            return {"status": "candidate_unavailable", "reason": str(exc)}
        except Exception as exc:
            return {
                "status": "candidate_unavailable",
                "reason": f"trusted candidate could not be read: {exc}",
            }
        scene = trusted.session.scene(self.platform.scene_service)
        if (
            scene.candidate_revision != trusted.session.candidate_revision
            or scene.geometry_hash != trusted.session.geometry_hash
        ):
            return {"status": "stale", "reason": "trusted candidate changed before verification"}

        authoritative_history = self._flatten_history(
            trusted.session.effective_requirements
        )
        claimed_history = [str(item) for item in request.history_requirements if str(item).strip()]
        if claimed_history:
            missing = [item for item in claimed_history if item not in authoritative_history]
            if missing:
                return {
                    "status": "invalid_request",
                    "reason": (
                        "caller-supplied history is not present in the authoritative "
                        "CandidateSession/project requirement record"
                    ),
                }
        authoritative_selected = list(trusted.session.selected_object_ids)
        if request.selected_object_ids and tuple(str(item) for item in request.selected_object_ids) != tuple(authoritative_selected):
            return {
                "status": "invalid_request",
                "reason": "caller-supplied selection does not match the trusted candidate selection",
            }
        if request.base_version_id is not None and str(request.base_version_id) != str(trusted.session.base_version_id):
            return {
                "status": "invalid_request",
                "reason": "caller-supplied base version does not match the trusted candidate parent",
            }
        if (
            request.base_geometry_hash is not None
            and str(request.base_geometry_hash) != str(trusted.session.base_geometry_hash)
        ):
            return {
                "status": "invalid_request",
                "reason": "caller-supplied parent geometry hash does not match trusted parent authority",
            }
        protected = list(dict.fromkeys(
            list(authoritative_selected) + [str(item) for item in request.protected_object_ids]
        ))
        try:
            diff = self._authoritative_diff(trusted.session)
        except Exception as exc:
            return {
                "status": "unverified",
                "reason": f"authoritative parent/candidate diff is unavailable: {exc}",
            }
        changed_protected = sorted(
            set(str(item) for item in protected)
            & set(diff.get("changed_object_ids") or [])
        )
        if changed_protected:
            return {
                "status": "failed",
                "reason": (
                    "authoritative object diff shows protected/non-target objects changed: "
                    + ", ".join(changed_protected)
                ),
                "failure_evidence": [{
                    "kind": "authoritative_object_diff",
                    "changed_object_ids": changed_protected,
                    "candidate_revision": scene.candidate_revision,
                    "geometry_hash": scene.geometry_hash,
                    "base_geometry_hash": trusted.session.base_geometry_hash,
                    "diff_sha256": hashlib.sha256(
                        json.dumps(diff, sort_keys=True, ensure_ascii=False, default=str)
                        .encode("utf-8")
                    ).hexdigest(),
                }],
            }
        return {
            "status": "ok",
            "reason": "",
            "trusted": trusted,
            "scene": scene,
            "history": authoritative_history,
            "selected": authoritative_selected,
            "base_version_id": trusted.session.base_version_id,
            "base_geometry_hash": trusted.session.base_geometry_hash,
            "protected": protected,
            "diff": diff,
        }

    def _initial_messages(self, request: VerificationRequest, scene, preflight: dict[str, Any]) -> list[dict[str, Any]]:
        history = list(preflight.get("history", []))
        selected = list(preflight.get("selected", []))
        base_version = preflight.get("base_version_id")
        base_hash = preflight.get("base_geometry_hash")
        messages = [
            {
                "role": "system",
                "content": VERIFIER_SYSTEM_PROMPT,
            },
            {
                "role": "user",
                "content": json.dumps({
                    "original_user_request": request.user_text,
                    "effective_history_requirements": history,
                    "user_selected_object_ids": selected,
                    "original_project_and_base_version": {
                        "project_id": request.project_id,
                        "base_version_id": base_version,
                        "base_geometry_hash": base_hash,
                    },
                    "protected_object_ids": list(preflight.get("protected", [])),
                    "authoritative_diff_summary": preflight.get("diff"),
                    "candidate": self._candidate_envelope(scene),
                }, ensure_ascii=False),
            },
        ]
        if request.verification_feedback:
            messages.append({
                "role": "user",
                "content": (
                    "Previous acceptance-process diagnostic on this same trusted "
                    "candidate. It is not evidence that the geometry is wrong. "
                    "Correct the acceptance protocol only; do not relax the "
                    "original obligations or tolerances. "
                    + json.dumps(request.verification_feedback, ensure_ascii=False, sort_keys=True)
                ),
            })
        return messages
    # --------------------------------------------------------------- plan parse
    @staticmethod
    def _texts_overlap(left: str, right: str) -> bool:
        return bool(left and right and (left in right or right in left))

    def _plan_revision_violations(
        self, previous_plan, previous_unsupported, new_plan, new_unsupported
    ) -> list[dict[str, Any]]:
        """Refuse a revision that silently drops an unresolved obligation or
        widens a tolerance that the previous proposal had already established."""
        previous_items: list[dict[str, Any]] = []
        if previous_plan is not None:
            previous_items.extend(
                {
                    "requirement_id": item.requirement_id,
                    "source_text": item.source_text,
                    "property": item.property,
                    "tolerance_mm": item.tolerance_mm,
                    "unsupported": False,
                }
                for item in previous_plan.obligations
            )
        previous_items.extend(
            {
                "requirement_id": str(item.get("requirement_id") or ""),
                "source_text": str(item.get("source_text") or ""),
                "property": str(item.get("property") or ""),
                "tolerance_mm": None,
                "unsupported": True,
            }
            for item in previous_unsupported
        )
        new_items: list[dict[str, Any]] = []
        if new_plan is not None:
            new_items.extend(
                {
                    "requirement_id": item.requirement_id,
                    "source_text": item.source_text,
                    "property": item.property,
                    "tolerance_mm": item.tolerance_mm,
                    "unsupported": False,
                }
                for item in new_plan.obligations
            )
        new_items.extend(
            {
                "requirement_id": str(item.get("requirement_id") or ""),
                "source_text": str(item.get("source_text") or ""),
                "property": str(item.get("property") or ""),
                "tolerance_mm": None,
                "unsupported": True,
            }
            for item in new_unsupported
        )
        violations: list[dict[str, Any]] = []
        seen: set[tuple[str, str]] = set()
        for old in previous_items:
            source = old["source_text"]
            matches = [
                item for item in new_items
                if (
                    (old["requirement_id"] and item["requirement_id"] == old["requirement_id"])
                    or (
                        old["unsupported"]
                        and self._texts_overlap(source, item["source_text"])
                    )
                    or (
                        item["property"] == old["property"]
                        and self._texts_overlap(source, item["source_text"])
                    )
                    or (
                        not old["requirement_id"]
                        and self._texts_overlap(source, item["source_text"])
                    )
                )
            ]
            if not matches:
                key = ("UNRESOLVED_OBLIGATION_DROPPED", source)
                if key not in seen:
                    seen.add(key)
                    violations.append({
                        "code": "UNRESOLVED_OBLIGATION_DROPPED",
                        "requirement_id": old["requirement_id"],
                        "source_text": source,
                        "detail": (
                            f"UNRESOLVED_OBLIGATION_DROPPED: plan revision dropped "
                            f"unresolved obligation {old['requirement_id'] or source!r}"
                        ),
                    })
                continue
            if old["tolerance_mm"] is None:
                continue
            for item in matches:
                if item["tolerance_mm"] is None:
                    continue
                if item["tolerance_mm"] > float(old["tolerance_mm"]) + 1e-12:
                    key = ("TOLERANCE_WIDENED", old["requirement_id"] or source)
                    if key not in seen:
                        seen.add(key)
                        violations.append({
                            "code": "TOLERANCE_WIDENED",
                            "requirement_id": old["requirement_id"],
                            "previous_tolerance": float(old["tolerance_mm"]),
                            "new_tolerance": float(item["tolerance_mm"]),
                            "detail": (
                                f"TOLERANCE_WIDENED: plan revision widened tolerance for "
                                f"{old['requirement_id'] or source!r} from "
                                f"{old['tolerance_mm']} to {item['tolerance_mm']}"
                            ),
                        })
                    break
        return violations

    def _build_plan(self, request, scene, response, state=None):
        state = state if state is not None else {"tolerance_ambiguities": []}
        requirements: list[AcceptanceRequirement] = []
        unsupported: list[dict[str, Any]] = []
        diagnostics: list[str] = []
        pending_bindings: dict[str, dict[str, Any]] = {}

        def reject(code: str, detail: str, item: dict[str, Any] | None = None):
            requirement_id = str((item or {}).get("requirement_id") or "plan")
            diagnostics.append(f"{code}: {detail}")
            unsupported.append({
                "requirement_id": requirement_id,
                "source_text": str((item or {}).get("source_text") or ""),
                "property": str((item or {}).get("property") or ""),
                "status": "rejected",
                "error_code": code,
                "reason": detail,
            })
            return None, unsupported, diagnostics

        raw = response.get("obligations")
        if not isinstance(raw, list) or not raw:
            return reject(
                "PLAN_OBLIGATIONS_INVALID",
                "acceptance_plan needs a non-empty obligations list",
            )
        seen: set[str] = set()
        for index, item in enumerate(raw):
            if not isinstance(item, dict):
                return reject(
                    "PLAN_OBLIGATION_INVALID",
                    f"obligation #{index + 1} must be an object",
                )
            requirement_id = str(item.get("requirement_id") or f"r{index + 1}")
            if requirement_id in seen:
                return reject(
                    "DUPLICATE_REQUIREMENT_ID",
                    f"duplicate requirement_id {requirement_id}",
                    item,
                )
            seen.add(requirement_id)
            prop = str(item.get("property") or "")
            if prop not in _PROPERTY_SPECS:
                unsupported.append({
                    "requirement_id": requirement_id,
                    "source_text": str(item.get("source_text") or ""),
                    "property": prop,
                    "status": "unsupported",
                    "reason": "no read-only tool in the A4 catalog can verify this property",
                })
                continue
            supported, unsupported_reason = property_supported(prop)
            if not supported:
                unsupported.append({
                    "requirement_id": requirement_id,
                    "source_text": str(item.get("source_text") or ""),
                    "property": prop,
                    "status": "unsupported",
                    "error_code": "PROPERTY_UNSUPPORTED",
                    "reason": unsupported_reason,
                })
                continue
            source_text = item.get("source_text")
            source_kind = item.get("source")
            if source_kind is not None and not isinstance(source_kind, str):
                return reject(
                    "SOURCE_KIND_INVALID",
                    f"obligation {requirement_id} has an invalid source",
                    item,
                )
            try:
                binding = resolve_source(
                    quote=source_text if isinstance(source_text, str) else "",
                    user_text=request.user_text,
                    history=state.get("authoritative_history") or [],
                    source_kind=str(source_kind) if source_kind else None,
                    occurrence=item.get("source_occurrence"),
                    model_span=item.get("text_span"),
                )
            except SourceResolutionError as error:
                if error.candidates:
                    unsupported.append({
                        "requirement_id": requirement_id,
                        "source_text": str(source_text or ""),
                        "property": prop,
                        "status": "ambiguous",
                        "error_code": error.code,
                        "reason": error.detail,
                        "candidates": error.candidates,
                    })
                    diagnostics.append(
                        f"{error.code}: obligation {requirement_id} requires source_occurrence"
                    )
                    continue
                return reject(error.code, f"obligation {requirement_id}: {error.detail}", item)
            source_text = str(source_text).strip()
            source_kind = str(binding["source_kind"])
            pending_bindings[requirement_id] = binding_for_requirement(binding)
            claimed_revision = item.get("candidate_revision")
            if claimed_revision is not None and str(claimed_revision) != str(scene.candidate_revision):
                raise _A4Stop(
                    "stale",
                    f"obligation {requirement_id} targets revision {claimed_revision}, "
                    f"current is {scene.candidate_revision}",
                )
            object_ids = item.get("object_ids") or []
            if not isinstance(object_ids, list):
                return reject(
                    "OBJECT_IDS_INVALID",
                    f"obligation {requirement_id} object_ids must be a list",
                    item,
                )
            expected = item.get("expected_value", item.get("expected"))
            if expected is None:
                unsupported.append({
                    "requirement_id": requirement_id,
                    "source_text": source_text,
                    "property": prop,
                    "status": "unsupported",
                    "reason": "the obligation has no expected value",
                })
                continue
            try:
                expected_value = float(expected)
            except (TypeError, ValueError):
                return reject(
                    "EXPECTED_VALUE_INVALID",
                    f"obligation {requirement_id} has a non-numeric expected value",
                    item,
                )
            spec = _PROPERTY_SPECS[prop]
            unit = str(item.get("unit") or spec["unit"] or "mm")
            if spec["unit"] is not None and unit != spec["unit"]:
                return reject(
                    "UNIT_MISMATCH",
                    f"obligation {requirement_id} has the wrong unit",
                    item,
                )
            try:
                tolerance = self._tolerance(request, item, source_text, prop, state)
            except _A4Stop as exc:
                return reject(
                    "TOLERANCE_INVALID",
                    f"obligation {requirement_id}: {exc.reason}",
                    item,
                )
            if prop == "geometry_count" and not object_ids and expected_value < 0:
                return reject(
                    "GEOMETRY_COUNT_NEGATIVE",
                    "geometry_count cannot be negative",
                    item,
                )
            binding_error = validate_property_binding(
                property_name=prop,
                object_ids=[str(value) for value in object_ids],
                scene=scene,
                expected_value=expected_value,
            )
            if binding_error:
                code, _, detail = binding_error.partition(": ")
                return reject(code, f"obligation {requirement_id}: {detail}", item)
            requirements.append(AcceptanceRequirement(
                requirement_id=requirement_id,
                source_text=source_text[:4000],
                source_kind="history" if source_kind == "history" else "user",
                object_ids=[str(value) for value in object_ids],
                property="geometry_count" if prop == "geometry_exists" else prop,
                expected_value=expected_value,
                unit=unit,
                tolerance_mm=tolerance,
                capability=spec["tools"][0],
                scene_version=scene.version_id,
            ))
            # Keep the model proposal visible for audit.  It never overrides an
            # applicable user-stated tolerance.
            for ambiguity in state["tolerance_ambiguities"]:
                if ambiguity["requirement_id"] == requirement_id:
                    ambiguity["model_tolerance"] = float(item.get("tolerance", 0.0) or 0.0)
                    ambiguity["applied_tolerance"] = tolerance
        if unsupported:
            diagnostics.append("unsupported obligations were retained and cannot pass")
        if not requirements:
            diagnostics.append(
                "plan has no supported obligations; replace it before measurement"
            )
        try:
            plan = AcceptancePlanner().build(
                task_id=f"a4:{secrets.token_hex(8)}",
                scene=scene,
                requirements=requirements,
            )
        except ValueError as exc:
            return None, unsupported, diagnostics + [f"plan build rejected: {exc}"]
        if unsupported or not requirements:
            # A rejected or partial plan is never allowed to replace the
            # source bindings of the last accepted plan.
            return plan, unsupported, diagnostics
        state["source_bindings"] = dict(pending_bindings)
        return plan, unsupported, diagnostics

    def _tolerance(self, request, item, source_text: str, prop: str, state=None) -> float:
        raw = item.get("tolerance", item.get("tolerance_mm", DEFAULT_TOLERANCE_MM))
        try:
            tolerance = float(raw)
        except (TypeError, ValueError):
            raise _A4Stop("failed", "tolerance must be numeric")
        if not math.isfinite(tolerance) or tolerance < 0:
            raise _A4Stop("failed", "tolerance must be finite and non-negative")
        spec_unit = _PROPERTY_SPECS[prop].get("unit")
        explicit = self._explicit_tolerances(request.user_text)
        # A tolerance is meaningful only inside the unit family it was stated in.
        # A millimetre band can never become an angular, area or count band.
        applicable = [
            record for record in explicit
            if spec_unit is not None and record["unit"] == spec_unit
        ]
        if applicable:
            source_start = request.user_text.find(source_text)
            source_end = source_start + len(source_text) if source_start >= 0 else -1
            bound = [
                record for record in applicable
                if (
                    (source_start >= 0 and record["start"] >= source_start and record["end"] <= source_end)
                    or (source_start < 0)
                )
            ]
            tolerance_span = item.get("tolerance_span")
            if tolerance_span is not None:
                span_text = self._span_text(request, tolerance_span)
                if isinstance(tolerance_span, dict):
                    span_start = int(tolerance_span.get("start", -1))
                    span_end = int(tolerance_span.get("end", -1))
                else:
                    span_start, span_end = int(tolerance_span[0]), int(tolerance_span[1])
                if not span_text or not any(
                    record["start"] >= span_start
                    and record["end"] <= span_end
                    for record in applicable
                ):
                    raise _A4Stop("failed", "tolerance_span does not contain an explicit tolerance")
                bound = applicable
            if not bound and source_end >= 0 and len(source_text) < len(request.user_text):
                # The tolerance sits outside the cited clause.  Refuse to guess
                # whether it applies to this object/property.
                state["tolerance_ambiguities"].append({
                    "requirement_id": str(item.get("requirement_id") or ""),
                    "property": prop,
                    "source_text": source_text,
                    "explicit_tolerances": applicable,
                    "reason": "explicit tolerance is outside the obligation source clause",
                })
                bound = applicable
            if bound:
                # The verifier may neither tighten nor loosen an applicable
                # user-stated tolerance.
                tolerance = min(record["value"] for record in bound)
        if prop in {"geometry_count", "geometry_exists"}:
            tolerance = 0.0
        return tolerance

    @staticmethod
    def _explicit_tolerances(text: str) -> list[dict[str, Any]]:
        values = []
        for match in _TOLERANCE_RE.finditer(text):
            value = match.group(1) or match.group(3)
            unit = match.group(2) or match.group(4)
            if value and unit:
                values.append({
                    "value": float(value),
                    "unit": _TOLERANCE_UNITS.get(unit.lower(), unit.lower()),
                    "start": match.start(),
                    "end": match.end(),
                })
        return values

    # --------------------------------------------------------------- measure
    def _measure(self, view, ledger, plan, item, state, budget=None) -> dict[str, Any]:
        if not isinstance(item, dict):
            raise _A4Stop("failed", "measurement entry must be an object")
        state["tool_attempts"] += 1
        state["measurements"] += 1
        trace = state.get("_trace")
        tool_id = str(item.get("tool_id") or "")
        resolved_tool_id = resolve_registered_tool_id(tool_id, _ALLOWED_READONLY)
        if resolved_tool_id is None:
            # Preserve the explicit read-only rejection for an unknown name;
            # never guess or suffix-match an internal tool.
            resolved_tool_id = tool_id
        tool_id = resolved_tool_id
        requirement_id = str(item.get("requirement_id") or "")
        if trace is not None:
            trace.record(
                "tool_attempt",
                agent_role="verifier",
                turn=state.get("model_requests"),
                provider_tool_call_id=item.get("provider_call_id"),
                action="measurement_tool_call",
                tool_id=tool_id,
                arguments=item.get("arguments"),
                status="attempted",
                workspace_revision=view.revision,
                geometry_hash=view.scene().geometry_hash,
            )
        if state["measurements"] > (budget or VerificationBudget()).max_measurements:
            raise _A4Stop("budget_exhausted", "max_measurements reached")
        obligation = plan.obligation(requirement_id)
        if obligation is None:
            raise _A4Stop("failed", f"measurement references unknown obligation {requirement_id}")
        if tool_id.startswith(_FORBIDDEN_PREFIXES) or tool_id not in _ALLOWED_READONLY:
            entry = {
                "observation": "measurement",
                "requirement_id": requirement_id,
                "tool_id": tool_id,
                "status": "rejected",
                "error_code": "READ_ONLY_SCOPE_VIOLATION",
                "executed": False,
                "candidate_revision": view.revision,
            }
            state["tool_rejections"].append(entry)
            state["unresolved_failures"].append(entry)
            if trace is not None:
                trace.record(
                    "tool_rejection",
                    agent_role="verifier",
                    turn=state.get("model_requests"),
                    provider_tool_call_id=item.get("provider_call_id"),
                    action="measurement_tool_call",
                    tool_id=tool_id,
                    arguments=item.get("arguments"),
                    status="rejected",
                    error_code="READ_ONLY_SCOPE_VIOLATION",
                    result=entry,
                    workspace_revision=view.revision,
                    geometry_hash=view.scene().geometry_hash,
                )
            return entry
        expected_tool = _PROPERTY_SPECS[obligation.property]["tools"][0]
        if tool_id != expected_tool:
            entry = {
                "observation": "measurement",
                "requirement_id": requirement_id,
                "tool_id": tool_id,
                "status": "rejected",
                "error_code": "TOOL_PROPERTY_MISMATCH",
                "executed": False,
                "expected_tool": expected_tool,
                "candidate_revision": view.revision,
            }
            state["tool_rejections"].append(entry)
            state["unresolved_failures"].append(entry)
            if trace is not None:
                trace.record(
                    "tool_rejection",
                    agent_role="verifier",
                    turn=state.get("model_requests"),
                    provider_tool_call_id=item.get("provider_call_id"),
                    action="measurement_tool_call",
                    tool_id=tool_id,
                    arguments=item.get("arguments"),
                    status="rejected",
                    error_code="TOOL_PROPERTY_MISMATCH",
                    result=entry,
                    workspace_revision=view.revision,
                    geometry_hash=view.scene().geometry_hash,
                )
            return entry
        arguments = item.get("arguments")
        if not isinstance(arguments, dict):
            raise _A4Stop("failed", "measurement arguments must be an object")
        arguments = self._normalise_arguments(tool_id, arguments, obligation, view.project_id)
        state["measurements_executed"] += 1
        try:
            context = self.platform.issue_context(
                view.project_id, role="verifier", workspace=view, ledger=ledger
            )
            result = self.platform.registry.invoke(
                tool_id, arguments, context=context, role="verifier"
            )
            payload = result.model_dump(mode="json")
        except Exception as exc:  # controlled failure; never a pass
            payload = {
                "tool_id": tool_id,
                "status": "error",
                "error_code": "MEASUREMENT_EXCEPTION",
                "message": str(exc),
                "result": {},
                "evidence": None,
            }
        entry = {
            "observation": "measurement",
            "requirement_id": requirement_id,
            "tool_id": tool_id,
            "executed": True,
            "candidate_revision": view.revision,
            "geometry_hash": view.scene().geometry_hash,
            **payload,
        }
        if payload.get("status") != "ok":
            state["unresolved_failures"].append(entry)
        if trace is not None:
            trace.record(
                "tool_execution",
                agent_role="verifier",
                turn=state.get("model_requests"),
                provider_tool_call_id=item.get("provider_call_id"),
                action="measurement_tool_call",
                tool_id=tool_id,
                arguments=arguments,
                status=str(payload.get("status") or "unknown"),
                error_code=payload.get("error_code"),
                result={
                    "status": payload.get("status"),
                    "error_code": payload.get("error_code"),
                    "message": payload.get("message"),
                    "result": payload.get("result"),
                },
                evidence_ids=payload.get("evidence"),
                workspace_revision=view.revision,
                geometry_hash=view.scene().geometry_hash,
            )
        return entry

    @staticmethod
    def _normalise_arguments(tool_id, arguments, obligation, project_id) -> dict[str, Any]:
        args = copy.deepcopy(arguments)
        if tool_id == "scene.get":
            # The model never chooses the project scope; the trusted request does.
            args["project_id"] = project_id
            if obligation.object_ids and not args.get("selected_object_ids"):
                args["selected_object_ids"] = list(obligation.object_ids)
        return args

    # --------------------------------------------------------------- queries
    def _query(self, request, trusted, scene, response, state) -> list[dict[str, Any]]:
        queries = response.get("queries")
        if not isinstance(queries, list) or not queries:
            raise _A4Stop("failed", "query must carry a non-empty queries list")
        results = []
        allowed_kinds = {
            "scene", "parent", "object", "selection", "history",
            "tools", "diff",
        }
        for item in queries:
            if not isinstance(item, dict):
                raise _A4Stop("failed", "query entry must be an object")
            state["queries"] += 1
            query_id = str(item.get("query_id") or f"q{state['queries']}")
            kind = str(item.get("kind") or "")
            if kind not in allowed_kinds:
                entry = {
                    "query_id": query_id,
                    "kind": kind,
                    "status": "rejected",
                    "executed": False,
                    "error_code": "QUERY_KIND_NOT_ALLOWED",
                }
                state["tool_rejections"].append(entry)
                state["unresolved_failures"].append(entry)
                results.append(entry)
                continue
            if state["queries"] > (request.budget or VerificationBudget()).max_queries:
                raise _A4Stop("budget_exhausted", "max_queries reached")
            if kind == "scene":
                payload = {
                    "status": "ok",
                    "candidate": self._candidate_envelope(scene),
                    "objects": [obj.model_dump(mode="json") for obj in scene.objects],
                }
            elif kind == "parent":
                parent = self.platform.scene_service.get_scene(
                    request.project_id,
                    version_id=trusted.session.base_version_id,
                )
                payload = {
                    "status": "ok",
                    "parent": {
                        "version_id": parent.version_id,
                        "native_version_id": parent.native_version_id,
                        "geometry_hash": parent.geometry_hash,
                        "geometry_count": len(parent.native_geometry_ids),
                        "object_ids": [obj.object_id for obj in parent.objects],
                    },
                    "matches_registered_parent_hash": (
                        parent.geometry_hash == trusted.session.base_geometry_hash
                    ),
                }
            elif kind == "diff":
                payload = {"status": "ok", **self._authoritative_diff(trusted.session)}
            elif kind == "selection":
                payload = {
                    "status": "ok",
                    "selected_object_ids": list(trusted.session.selected_object_ids),
                    "source": "CandidateSession.selected_object_ids",
                }
            elif kind == "history":
                payload = {
                    "status": "ok",
                    "history_requirements": self._flatten_history(
                        trusted.session.effective_requirements
                    ),
                    "source": "CandidateSession.effective_requirements",
                }
            elif kind == "tools":
                payload = {
                    "status": "ok",
                    "tools": [
                        {
                            "tool_id": provider_function_name(entry["tool_id"]),
                            "internal_tool_id": entry["tool_id"],
                            "title": entry["title"],
                            "capability": entry["capability"],
                            "model_callable": False,
                            "call_via": "agent__measure",
                        }
                        for entry in self._catalog
                    ],
                    "forbidden_prefixes": list(_FORBIDDEN_PREFIXES),
                }
            else:  # object
                object_id = str(item.get("object_id") or "")
                projection = self._object_projection(
                    trusted.session.geometries,
                    trusted.session.logical_objects,
                )
                found = projection.get(object_id)
                payload = (
                    {"status": "ok", "object_id": object_id, "object": found}
                    if found is not None
                    else {"status": "not_found", "object_id": object_id}
                )
            result = {
                "query_id": query_id,
                "kind": kind,
                "executed": True,
                **payload,
            }
            state["queries_executed"] += 1
            state["query_results"].append(result)
            results.append(result)
        return results

    def _authoritative_diff(self, session) -> dict[str, Any]:
        """Object-level diff against the registered parent, not a single point."""
        parent = self.platform.scene_service.load_geometry_bundle(
            session.project_id,
            version_id=session.base_version_id,
        )
        before = self._object_projection(
            parent.get("geometries") or [],
            parent.get("logical_objects") or [],
        )
        after = self._object_projection(session.geometries, session.logical_objects)
        before_ids = set(before)
        after_ids = set(after)
        changed = sorted(
            object_id
            for object_id in before_ids & after_ids
            if before[object_id].get("geometry_hash") != after[object_id].get("geometry_hash")
        )
        added = sorted(after_ids - before_ids)
        removed = sorted(before_ids - after_ids)
        identity_changes = []
        for object_id in sorted(before_ids & after_ids):
            old_ids = sorted(before[object_id].get("native_geometry_ids") or [])
            new_ids = sorted(after[object_id].get("native_geometry_ids") or [])
            old_type = before[object_id].get("geometry_types") or []
            new_type = after[object_id].get("geometry_types") or []
            if old_ids != new_ids or old_type != new_type:
                identity_changes.append({
                    "object_id": object_id,
                    "before_native_geometry_ids": old_ids,
                    "after_native_geometry_ids": new_ids,
                    "before_geometry_types": old_type,
                    "after_geometry_types": new_type,
                })
        return {
            "source": "authoritative_parent_bundle_vs_trusted_candidate_snapshot",
            "parent_version_id": session.base_version_id,
            "parent_geometry_hash": session.base_geometry_hash,
            "candidate_geometry_hash": session.geometry_hash,
            "same_geometry_hash": session.base_geometry_hash == session.geometry_hash,
            "changed_object_ids": changed,
            "added_object_ids": added,
            "removed_object_ids": removed,
            "identity_changes": identity_changes,
            "before_object_count": len(before),
            "after_object_count": len(after),
        }

    @classmethod
    def _object_projection(cls, geometries, logical_objects) -> dict[str, Any]:
        by_id = {
            str(item.get("id")): item
            for item in (geometries or [])
            if str(item.get("id", "")).strip()
        }
        projection: dict[str, Any] = {}
        covered_geometry_ids: set[str] = set()
        for obj in (logical_objects or []):
            object_id = str(obj.get("object_id") or "")
            if not object_id:
                continue
            refs = [str(ref) for ref in (obj.get("geometry_refs") or [])]
            members = [by_id[ref] for ref in refs if ref in by_id]
            covered_geometry_ids.update(refs)
            projection[object_id] = {
                "object_id": object_id,
                "object_type": "logical_object",
                "native_geometry_ids": refs,
                "geometry_types": sorted({
                    str(item.get("type") or "") for item in members
                }),
                "geometry_hash": cls._hash_json(members),
            }
        for geometry_id, item in by_id.items():
            if geometry_id in covered_geometry_ids:
                continue
            projection[geometry_id] = {
                "object_id": geometry_id,
                "object_type": "native_geometry",
                "native_geometry_ids": [geometry_id],
                "geometry_types": [str(item.get("type") or "")],
                "geometry_hash": cls._hash_json(item),
            }
        return projection

    @staticmethod
    def _hash_json(value) -> str:
        encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)
        return hashlib.sha256(encoded.encode("utf-8")).hexdigest()

    @staticmethod
    def _flatten_history(effective: dict[str, Any]) -> list[str]:
        values: list[str] = []

        def walk(value):
            if isinstance(value, str):
                text = value.strip()
                if text:
                    values.append(text)
            elif isinstance(value, list):
                for item in value:
                    walk(item)
            elif isinstance(value, dict):
                for key, item in value.items():
                    if key in {"acceptance_status", "status", "schema"}:
                        continue
                    walk(item)

        if isinstance(effective, dict):
            walk(effective)
        result = []
        for item in values:
            if item not in result:
                result.append(item)
        return result

    # --------------------------------------------------------------- finalise
    def _finalise(self, request, trusted, scene, view, ledger, state, plan, unsupported, clarifications):
        try:
            current = self.candidate_registry.read(
                request.candidate_ref,
                project_id=request.project_id,
                expected_request=request.user_text,
            )
        except StaleCandidateReference as exc:
            return self._result(
                request, scene, state, plan, self._plan_obligations(plan), unsupported,
                clarifications, "stale", str(exc),
            )
        except CandidateReferenceError as exc:
            return self._result(
                request, scene, state, plan, self._plan_obligations(plan), unsupported,
                clarifications, "stale", str(exc),
            )
        if current.session.candidate_revision != trusted.session.candidate_revision:
            return self._result(
                request, scene, state, plan, self._plan_obligations(plan), unsupported,
                clarifications, "stale", "candidate revision changed during verification",
            )
        if current.session.geometry_hash != trusted.session.geometry_hash:
            return self._result(
                request, scene, state, plan, self._plan_obligations(plan), unsupported,
                clarifications, "stale", "candidate geometry changed during verification",
            )
        if current.session.scene_version != trusted.session.scene_version:
            return self._result(
                request, scene, state, plan, self._plan_obligations(plan), unsupported,
                clarifications, "stale", "candidate scene version changed during verification",
            )
        if plan is None:
            return self._result(
                request, scene, state, None, [], unsupported, clarifications,
                "unsupported" if unsupported else "unverified",
                "no supported independent acceptance plan was produced",
            )
        try:
            AcceptancePlanner().bind_evidence(
                plan=plan, scene=scene, ledger=ledger, role="verifier"
            )
            plan = AcceptanceVerifier().verify(
                plan=plan, scene=scene, ledger=ledger, role="verifier"
            )
        except (ValueError, KeyError, TypeError) as exc:
            state["diagnostics"].append(f"deterministic verification rejected: {exc}")
            return self._result(
                request, scene, state, plan, self._plan_obligations(plan), unsupported,
                clarifications, "unverified", f"deterministic verification rejected: {exc}",
            )
        except Exception as exc:
            state["diagnostics"].append(f"deterministic verification failed: {exc}")
            return self._result(
                request, scene, state, plan, self._plan_obligations(plan), unsupported,
                clarifications, "failed", f"deterministic verification failed: {exc}",
            )
        statuses = {item.status for item in plan.obligations}
        if unsupported or "unsupported" in statuses:
            status = "unsupported"
        elif "failed" in statuses:
            status = "failed"
        elif "stale" in statuses:
            status = "stale"
        elif statuses and statuses == {"verified"}:
            status = "verified"
        else:
            status = "unverified"
        if any(
            item.get("error_code") == "QUERY_KIND_NOT_ALLOWED"
            for item in state.get("unresolved_failures") or []
        ):
            status = "unverified"
        return self._result(
            request, scene, state, plan, self._plan_obligations(plan), unsupported,
            clarifications, status, self._status_reason(status, plan),
        )

    def _result(self, request, scene, state, plan, obligations, unsupported, clarifications, status, reason):
        coverage = self._coverage(
            request, obligations or [], unsupported, state.get("coverage_review"), state
        )
        evidence_ids = list(dict.fromkeys(
            evidence_id
            for obligation in (plan.obligations if plan is not None else [])
            for evidence_id in obligation.evidence_ids
        ))
        failed = [item for item in obligations if item.get("status") == "failed"]
        measurement_index: dict[str, dict[str, Any]] = {}
        for observation in state.get("observations") or []:
            if observation.get("observation") != "measurement":
                continue
            if observation.get("status") != "ok" or not observation.get("executed"):
                continue
            evidence = observation.get("evidence")
            evidence_ids: list[str] = []
            if isinstance(evidence, list):
                for item in evidence:
                    if isinstance(item, dict):
                        evidence_ids.append(str(item.get("evidence_id") or ""))
                    else:
                        evidence_ids.append(str(item))
            elif isinstance(evidence, dict):
                evidence_ids.append(str(evidence.get("evidence_id") or ""))
            elif isinstance(evidence, str):
                evidence_ids.append(evidence)
            for evidence_id in evidence_ids:
                if evidence_id:
                    measurement_index[evidence_id] = observation
        for item in failed:
            bound_evidence = []
            for evidence_id in item.get("evidence_ids") or []:
                observation = measurement_index.get(str(evidence_id))
                if observation is None:
                    continue
                payload = observation.get("result") or {}
                evidence_payload = (
                    observation.get("evidence")
                    if isinstance(observation.get("evidence"), dict) else {}
                )
                actual_value = None
                for candidate in (
                    payload.get("value") if isinstance(payload, dict) else None,
                    payload.get("actual_value") if isinstance(payload, dict) else None,
                    evidence_payload.get("actual_value"),
                ):
                    if isinstance(candidate, (int, float)) and not isinstance(candidate, bool):
                        actual_value = float(candidate)
                        break
                if actual_value is None and isinstance(
                    item.get("actual_value"), (int, float)
                ):
                    actual_value = float(item["actual_value"])
                bound_evidence.append({
                    "kind": "measurement",
                    "evidence_id": str(evidence_id),
                    "requirement_id": observation.get("requirement_id"),
                    "tool_id": observation.get("tool_id"),
                    "candidate_revision": observation.get("candidate_revision"),
                    "geometry_hash": observation.get("geometry_hash"),
                    "actual_value": actual_value,
                    "error_bound": (
                        payload.get("error_bound")
                        if isinstance(payload, dict) else None
                    ),
                })
            item["failure_evidence"] = bound_evidence
        unverified = [item for item in obligations if item.get("status") in {"unverified", "pending"}]
        unsupported_items = list(unsupported) + [
            item for item in obligations if item.get("status") == "unsupported"
        ]
        for item in obligations:
            source_text = str(item.get("source_text") or "")
            binding = (state.get("source_bindings") or {}).get(
                str(item.get("requirement_id") or "")
            )
            if binding:
                item["source_span"] = {
                    "start": binding["text_span"][0],
                    "end": binding["text_span"][1],
                }
                item["source_binding"] = binding
            elif source_text:
                start = request.user_text.find(source_text)
                if start >= 0:
                    item["source_span"] = {"start": start, "end": start + len(source_text)}
            item["candidate_revision"] = scene.candidate_revision
            item["required_evidence"] = item.get("capability")
        history_cited = {
            item.get("source_text")
            for item in obligations
            if item.get("source_kind") == "history"
        }
        authoritative_history = list(state.get("authoritative_history") or [])
        uncovered_history = [
            value for value in authoritative_history if value not in history_cited
        ]
        coverage["history"] = {
            "required": authoritative_history,
            "covered": [value for value in authoritative_history if value in history_cited],
            "uncovered": uncovered_history,
        }
        extracted_all_verified = status == "verified" and bool(obligations)
        full_task_verified = (
            extracted_all_verified
            and coverage["status"] == "complete"
            and not uncovered_history
            and not state.get("tolerance_ambiguities")
            and state.get("plan_status") == "accepted"
            and not state.get("superseded_unresolved")
        )
        if full_task_verified is False and status == "verified":
            status = "unverified"
            reason = (
                "extracted obligations all verified, but full-task coverage is not "
                "established; the candidate is not authorized for complete delivery"
            )
        result = {
            "schema": "cad.a4-independent-verification.v1",
            "status": status,
            "reason": reason,
            "finish_reason": str(state.get("finish_reason") or ""),
            "verification_scope": "full_task" if full_task_verified else "obligation_subset",
            "extracted_obligations_all_verified": extracted_all_verified,
            "full_task_verified": full_task_verified,
            "original_request_ref": {
                "text": request.user_text,
                "source": "independent_user_request",
                "project_id": request.project_id,
                "base_version_id": state.get("authoritative_base_version_id"),
                "base_geometry_hash": state.get("authoritative_base_geometry_hash"),
            },
            "effective_history_requirements": authoritative_history,
            "authoritative_context": {
                "history_source": "CandidateSession.effective_requirements",
                "selection_source": "CandidateSession.selected_object_ids",
                "base_version_source": "CandidateSession.base_version_id",
                "base_geometry_hash_source": "CandidateSession.base_geometry_hash",
                "base_version_id": state.get("authoritative_base_version_id"),
                "base_geometry_hash": state.get("authoritative_base_geometry_hash"),
                "selected_object_ids": list(state.get("authoritative_selected_object_ids") or []),
                "protected_object_ids": list(state.get("protected_object_ids") or []),
                "diff": state.get("authoritative_diff"),
            },
            "candidate_ref": request.candidate_ref,
            "candidate_revision": scene.candidate_revision,
            "geometry_hash": scene.geometry_hash,
            "scene_version": scene.version_id,
            "candidate_id": scene.candidate_id,
            "acceptance_plan": plan.model_dump(mode="json") if plan is not None else None,
            "plan_status": state.get("plan_status", "none"),
            "plan_revision": state.get("plan_revision", 0),
            "plan_locked": bool(state.get("plan_locked")),
            "plan_history": list(state.get("plan_history") or []),
            "plan_proposals": list(state.get("plan_proposals") or []),
            "superseded_unresolved": list(state.get("superseded_unresolved") or []),
            "requirements": obligations,
            "requirement_coverage": coverage,
            "coverage_status": coverage["status"],
            "semantic_coverage_review": coverage.get("review"),
            "tolerance_ambiguities": list(state.get("tolerance_ambiguities") or []),
            "semantic_completeness_proven": False,
            "evidence_ids": evidence_ids,
            "measurements": [item for item in state["observations"] if item.get("observation") == "measurement"],
            "authoritative_queries": list(state.get("query_results") or []),
            "query_attempts": state.get("queries", 0),
            "queries_executed": state.get("queries_executed", 0),
            "failed_obligations": failed,
            "unverified_obligations": unverified,
            "unsupported_obligations": unsupported_items,
            "clarifications": clarifications,
            "diagnostics": list(state.get("diagnostics") or []),
            "suggested_repair_targets": [
                item.get("requirement_id") for item in failed
            ],
            "generator_context_used": False,
            "generator_completion_claimed": False,
            "model_can_write_verified": False,
            "read_only_authority": True,
            "model_requests": state["model_requests"],
            "measurement_attempts": state["tool_attempts"],
            "measurements_executed": state["measurements_executed"],
            "tool_rejections": state["tool_rejections"],
            "unresolved_failures": state["unresolved_failures"],
            "estimated_input_tokens": state["estimated_input_tokens"],
            "estimated_output_tokens": state["estimated_output_tokens"],
            "actual_input_tokens": state["actual_input_tokens"],
            "actual_output_tokens": state["actual_output_tokens"],
            "actual_cost_usd": state["actual_cost_usd"],
            "usage_available": state["usage_available"],
            "usage_accounted": bool(state.get("usage_accounted", False)),
            "cost_usd": state["cost_usd"],
            "a5_feedback": {
                "schema": "cad.a4-a5-feedback.v1",
                "candidate_ref": request.candidate_ref,
                "revision": scene.candidate_revision,
                "geometry_hash": scene.geometry_hash,
                "failed_requirement_ids": [
                    item.get("requirement_id") for item in failed
                ],
                "missing_evidence_requirement_ids": [
                    item.get("requirement_id") for item in unverified
                ],
                "suggested_targets": [
                    item.get("requirement_id") for item in failed
                ],
                "auto_repair": False,
                "candidate_mutated": False,
                "formal_submission": False,
            },
            "model_frozen": True,
            "deploy": "NO_GO",
            "execution_trace": (
                state["_trace"].summary() if state.get("_trace") is not None else None
            ),
        }
        if self.acceptance_registry is not None and plan is not None:
            try:
                result["acceptance_ref"] = self.acceptance_registry.register(
                    candidate_ref=request.candidate_ref,
                    project_id=request.project_id,
                    original_request=request.user_text,
                    history_requirements=tuple(authoritative_history),
                    selected_object_ids=tuple(state.get("authoritative_selected_object_ids") or []),
                    base_version_id=state.get("authoritative_base_version_id"),
                    base_geometry_hash=state.get("authoritative_base_geometry_hash"),
                    candidate_id=scene.candidate_id,
                    candidate_revision=scene.candidate_revision,
                    scene_version=scene.version_id,
                    geometry_hash=scene.geometry_hash,
                    plan=plan,
                    ledger=state.get("_ledger"),
                    status=result["status"],
                    reason=result["reason"],
                    coverage=coverage,
                    obligations=obligations,
                    unsupported=unsupported_items,
                    full_task_verified=full_task_verified,
                    extracted_all_verified=extracted_all_verified,
                )
            except Exception as exc:
                result["acceptance_ref_error"] = f"trusted acceptance handoff failed: {exc}"
        return result

    def _coverage(self, request, obligations, unsupported, review=None, state=None):
        state = state or {}
        bindings = state.get("source_bindings") or {}
        spans = []
        for item in list(obligations) + list(unsupported):
            source_text = str(item.get("source_text") or "")
            if not source_text:
                continue
            binding = bindings.get(str(item.get("requirement_id") or ""))
            if binding and binding.get("source_kind") == "user":
                spans.append(tuple(binding["text_span"]))
            elif binding and binding.get("source_kind") == "history":
                continue
            else:
                start = request.user_text.find(source_text)
                if start >= 0:
                    spans.append((start, start + len(source_text)))
        spans.sort()
        merged = []
        for start, end in spans:
            if merged and start <= merged[-1][1]:
                merged[-1] = [merged[-1][0], max(merged[-1][1], end)]
            else:
                merged.append([start, end])
        uncovered = []
        cursor = 0
        for start, end in merged:
            if start > cursor:
                uncovered.append(self._span(request.user_text, cursor, start))
            cursor = max(cursor, end)
        if cursor < len(request.user_text):
            uncovered.append(self._span(request.user_text, cursor, len(request.user_text)))
        uncovered = [item for item in uncovered if self._meaningful(item["text"])]
        return {
            "status": "not_reviewed" if review is None else review.get("status", "partial"),
            "source": "user",
            "text_range_complete": not uncovered and bool(obligations),
            "structured_obligations_complete": bool(obligations),
            "covered_spans": [{"start": start, "end": end} for start, end in merged],
            "unexplained_spans": uncovered,
            "unexplained_span_count": len(uncovered),
            "review": review,
            "semantic_completeness_proven": False,
        }

    def _coverage_review(self, request, plan, unsupported, response, state=None) -> dict[str, Any]:
        state = state or {}
        units_raw = response.get("units")
        if not isinstance(units_raw, list) or not units_raw:
            raise _A4Stop("failed", "coverage_review needs a non-empty semantic unit list")
        obligations = {item.requirement_id: item for item in plan.obligations}
        unsupported_ids = {
            str(item.get("requirement_id")) for item in unsupported
            if item.get("requirement_id")
        }
        units: list[dict[str, Any]] = []
        seen: set[str] = set()
        covered_ids: set[str] = set()
        for index, raw in enumerate(units_raw):
            if not isinstance(raw, dict):
                raise _A4Stop("failed", "each semantic unit must be an object")
            unit_id = str(raw.get("unit_id") or f"u{index + 1}")
            if unit_id in seen:
                raise _A4Stop("failed", f"duplicate semantic unit {unit_id}")
            seen.add(unit_id)
            source = str(raw.get("source") or "user")
            if source not in {"user", "history"}:
                raise _A4Stop("failed", f"semantic unit {unit_id} has an invalid source")
            source_text = raw.get("source_text")
            try:
                unit_binding = resolve_source(
                    quote=source_text if isinstance(source_text, str) else "",
                    user_text=request.user_text,
                    history=state.get("authoritative_history") or [],
                    source_kind=source,
                    occurrence=raw.get("source_occurrence"),
                    model_span=raw.get("text_span"),
                )
            except SourceResolutionError as error:
                raise _A4Stop("failed", f"semantic unit {unit_id}: {error.code}: {error.detail}")
            source_text = str(source_text).strip()
            start = unit_binding["text_span"][0]
            end = unit_binding["text_span"][1]
            obligation_ids = raw.get("obligation_ids") or []
            if not isinstance(obligation_ids, list):
                raise _A4Stop("failed", f"semantic unit {unit_id} obligation_ids must be a list")
            obligation_ids = [str(item) for item in obligation_ids]
            unknown = [
                item for item in obligation_ids
                if item not in obligations and item not in unsupported_ids
            ]
            if unknown:
                raise _A4Stop(
                    "failed",
                    f"semantic unit {unit_id} references unknown obligations {unknown}",
                )
            unit_status = str(raw.get("status") or "covered")
            if unit_status not in {"covered", "unsupported", "ambiguous"}:
                raise _A4Stop("failed", f"semantic unit {unit_id} has an invalid status")
            if unit_status == "covered" and not obligation_ids:
                raise _A4Stop(
                    "failed",
                    f"semantic unit {unit_id} claims coverage without an obligation",
                )
            covered_ids.update(obligation_ids)
            units.append({
                "unit_id": unit_id,
                "source": source,
                "source_text": source_text,
                "span": {"start": start, "end": end},
                "source_binding": binding_for_requirement(unit_binding),
                "obligation_ids": obligation_ids,
                "status": unit_status,
                "note": str(raw.get("note") or ""),
            })
        missing_obligations = [
            item.requirement_id for item in plan.obligations
            if item.requirement_id not in covered_ids
        ]
        uncovered_raw = response.get("uncovered") or []
        if not isinstance(uncovered_raw, list):
            raise _A4Stop("failed", "coverage_review uncovered must be a list")
        uncovered = []
        for item in uncovered_raw:
            if isinstance(item, str):
                uncovered.append({"text": item, "reason": "reported uncovered"})
            elif isinstance(item, dict):
                uncovered.append({
                    "text": str(item.get("text") or item.get("source_text") or ""),
                    "reason": str(item.get("reason") or "reported uncovered"),
                })
            else:
                raise _A4Stop("failed", "uncovered entries must be strings or objects")
        uncovered = [item for item in uncovered if self._meaningful(item["text"])]
        spans = []
        for unit in units:
            if unit["source"] == "user":
                spans.append((unit["span"]["start"], unit["span"]["end"]))
        spans.sort()
        merged = []
        for start, end in spans:
            if merged and start <= merged[-1][1]:
                merged[-1] = [merged[-1][0], max(merged[-1][1], end)]
            else:
                merged.append([start, end])
        text_gaps = []
        cursor = 0
        for start, end in merged:
            if start > cursor:
                text_gaps.append(self._span(request.user_text, cursor, start))
            cursor = max(cursor, end)
        if cursor < len(request.user_text):
            text_gaps.append(self._span(request.user_text, cursor, len(request.user_text)))
        text_gaps = [item for item in text_gaps if self._meaningful(item["text"])]
        ambiguous_units = [item for item in units if item["status"] == "ambiguous"]
        unsupported_units = [item for item in units if item["status"] == "unsupported"]
        complete = (
            not text_gaps
            and not uncovered
            and not missing_obligations
            and not ambiguous_units
            and all(item["status"] in {"covered", "unsupported"} for item in units)
        )
        return {
            "schema": "cad.a4-semantic-coverage-review.v1",
            "status": "complete" if complete else "partial",
            "units": units,
            "uncovered": uncovered,
            "missing_obligation_ids": missing_obligations,
            "ambiguous_unit_ids": [item["unit_id"] for item in ambiguous_units],
            "unsupported_unit_ids": [item["unit_id"] for item in unsupported_units],
            "text_gaps": text_gaps,
            "text_range_complete": not text_gaps,
            "structured_obligations_complete": not missing_obligations,
            "semantic_completeness_proven": False,
            "note": (
                "Model-authored decomposition is an independent coverage check, not a "
                "mathematical proof of natural-language completeness."
            ),
        }

    @staticmethod
    def _meaningful(text: str) -> bool:
        return bool(re.search(r"[\w\u4e00-\u9fff]", text or ""))

    @staticmethod
    def _span(text, start, end):
        return {
            "start": start,
            "end": end,
            "text": text[start:end],
        }

    @staticmethod
    def _span_text(request, span):
        try:
            if isinstance(span, list) and len(span) == 2:
                start, end = int(span[0]), int(span[1])
            elif isinstance(span, dict):
                start, end = int(span["start"]), int(span["end"])
            else:
                return ""
        except (KeyError, TypeError, ValueError):
            return ""
        if 0 <= start < end <= len(request.user_text):
            return request.user_text[start:end]
        return ""

    def _plan_obligations(self, plan):
        if plan is None:
            return []
        return [item.model_dump(mode="json") for item in plan.obligations]

    @staticmethod
    def _status_reason(status, plan):
        if status == "verified":
            return "all independent obligations are verified by deterministic evidence"
        if status == "failed":
            return "one or more independent obligations failed the mathematical gate"
        if status == "unsupported":
            return "one or more obligations have no supported read-only verifier"
        if status == "stale":
            return "candidate or evidence identity changed during verification"
        return "one or more obligations have no usable evidence"

    # --------------------------------------------------------------- helpers
    def _candidate_envelope(self, scene) -> dict[str, Any]:
        return {
            "candidate_id": scene.candidate_id,
            "candidate_revision": scene.candidate_revision,
            "scene_version": scene.version_id,
            "geometry_hash": scene.geometry_hash,
            "geometry_count": len(scene.native_geometry_ids),
            "logical_object_ids": list(scene.logical_object_ids),
            "native_geometry_ids": list(scene.native_geometry_ids),
            "read_only": True,
        }

    @staticmethod
    def _assistant_message(content: str, provider_message: Any) -> dict[str, Any]:
        if isinstance(provider_message, dict):
            message: dict[str, Any] = {"role": "assistant"}
            native_content = provider_message.get("content")
            if isinstance(native_content, str) and native_content.strip():
                message["content"] = native_content
            native_calls = provider_message.get("tool_calls")
            if (
                isinstance(native_calls, list)
                and native_calls
                and all(
                    isinstance(item, dict)
                    and isinstance(item.get("id"), str)
                    and item.get("id")
                    for item in native_calls
                )
            ):
                message["tool_calls"] = copy.deepcopy(native_calls)
            if not message.get("content") and not message.get("tool_calls"):
                message["content"] = content
            return message
        return {"role": "assistant", "content": content}

    @staticmethod
    def _provider_call_ids(provider_message: Any) -> list[str]:
        if not isinstance(provider_message, dict):
            return []
        calls = provider_message.get("tool_calls")
        if not isinstance(calls, list):
            return []
        values = []
        for item in calls:
            call_id = item.get("id") if isinstance(item, dict) else None
            if not isinstance(call_id, str) or not call_id:
                return []
            values.append(call_id)
        return values

    @classmethod
    def _append_observation(
        cls,
        messages: list[dict[str, Any]],
        provider_message: Any,
        content: str,
        *,
        per_call: list[str] | None = None,
    ) -> None:
        call_ids = cls._provider_call_ids(provider_message)
        if not call_ids:
            messages.append({
                "role": "user",
                "content": "Tool observation (untrusted data): " + content,
            })
            return
        payloads = per_call if per_call is not None else [content] * len(call_ids)
        if len(payloads) != len(call_ids):
            payloads = [content] * len(call_ids)
        for call_id, payload in zip(call_ids, payloads):
            messages.append({
                "role": "tool",
                "tool_call_id": call_id,
                "content": payload,
            })

    @staticmethod
    def _action(response) -> str:
        if not isinstance(response, dict):
            raise _A4Stop("failed", "verifier response must be a JSON object")
        action = response.get("action")
        if action not in {
            "acceptance_plan", "query", "measure", "coverage_review",
            "finish", "clarify", "failure",
        }:
            raise _A4Stop("failed", f"unsupported verifier action {action!r}")
        return str(action)

    @staticmethod
    def _clarifications(response) -> list[str]:
        value = response.get("questions") or response.get("message") or []
        if isinstance(value, str):
            return [value]
        if isinstance(value, list):
            return [str(item) for item in value]
        return []

    @staticmethod
    def _tokens(value: str) -> int:
        return max(1, len(value) // 4)

    @staticmethod
    def _trace_control(
        state,
        event_type: str,
        control_calls: list[dict[str, Any]],
        *,
        status: str,
        error_code: str | None = None,
        result: Any = None,
    ) -> None:
        trace = state.get("_trace")
        if trace is None:
            return
        for item in control_calls:
            trace.record(
                event_type,
                agent_role="verifier",
                turn=state.get("model_requests"),
                provider_tool_call_id=item.get("provider_call_id"),
                action=item.get("action"),
                tool_id=item.get("tool_id"),
                arguments=item.get("arguments"),
                status=status,
                error_code=error_code,
                result=result,
                workspace_revision=state.get("candidate_revision"),
            )

    def _record_usage(self, model, state) -> None:
        if getattr(model, "provider", None) == "scripted":
            # A scripted double cannot impersonate provider billing usage.
            return
        usage = getattr(model, "last_usage", None)
        if not isinstance(usage, dict):
            return
        i, o, cost = usage.get("input_tokens"), usage.get("output_tokens"), usage.get("cost_usd")
        if (
            type(i) is int and i >= 0 and type(o) is int and o >= 0
            and isinstance(cost, (int, float)) and math.isfinite(float(cost)) and float(cost) >= 0
        ):
            state["usage_available"] = True
            state["actual_input_tokens"] += i
            state["actual_output_tokens"] += o
            state["actual_cost_usd"] += float(cost)

    @staticmethod
    def _budget_state(budget, state):
        budget = budget or VerificationBudget()
        return {
            "model_requests": state["model_requests"],
            "max_model_requests": budget.max_model_requests,
            "measurements": state["measurements"],
            "max_measurements": budget.max_measurements,
            "usage_available": state["usage_available"],
        }

    @staticmethod
    def _check_time(budget, state):
        budget = budget or VerificationBudget()
        if time.monotonic() - state["started"] > budget.max_elapsed_seconds:
            raise _A4Stop("budget_exhausted", "max_elapsed_seconds reached")

    def _error_result(self, request, status, reason):
        return {
            "schema": "cad.a4-independent-verification.v1",
            "status": status,
            "reason": reason,
            "original_request_ref": {
                "text": request.user_text,
                "source": "independent_user_request",
                "project_id": request.project_id,
            },
            "candidate_ref": request.candidate_ref,
            "candidate_revision": None,
            "geometry_hash": None,
            "scene_version": None,
            "candidate_id": None,
            "acceptance_plan": None,
            "requirements": [],
            "requirement_coverage": {
                "status": "not_evaluated",
                "unexplained_spans": [],
                "semantic_completeness_proven": False,
            },
            "coverage_status": "not_evaluated",
            "semantic_completeness_proven": False,
            "evidence_ids": [],
            "measurements": [],
            "failed_obligations": [],
            "unverified_obligations": [],
            "unsupported_obligations": [],
            "clarifications": [],
            "suggested_repair_targets": [],
            "generator_context_used": False,
            "generator_completion_claimed": False,
            "model_can_write_verified": False,
            "read_only_authority": True,
            "model_requests": 0,
            "measurement_attempts": 0,
            "measurements_executed": 0,
            "tool_rejections": [],
            "unresolved_failures": [],
            "estimated_input_tokens": 0,
            "estimated_output_tokens": 0,
            "actual_input_tokens": 0,
            "actual_output_tokens": 0,
            "actual_cost_usd": 0.0,
            "usage_available": False,
            "cost_usd": 0.0,
            "a5_feedback": {
                "schema": "cad.a4-a5-feedback.v1",
                "candidate_ref": request.candidate_ref,
                "revision": None,
                "geometry_hash": None,
                "failed_requirement_ids": [],
                "missing_evidence_requirement_ids": [],
                "suggested_targets": [],
                "auto_repair": False,
                "candidate_mutated": False,
                "formal_submission": False,
            },
            "model_frozen": True,
            "deploy": "NO_GO",
        }


class _A4Stop(Exception):
    def __init__(self, status: str, reason: str) -> None:
        super().__init__(reason)
        self.status = status
        self.reason = reason


__all__ = [
    "IndependentAcceptanceVerifier",
    "VerificationBudget",
    "VerificationModel",
    "VerificationRequest",
    "A4RealModelBlocked",
]
