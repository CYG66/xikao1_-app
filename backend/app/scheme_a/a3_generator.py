"""A3 LLM-First generation agent candidate route.

This module is deliberately independent of the legacy deterministic route.
It accepts the user's raw text, lets an injected model choose every CAD task
and tool call, executes those calls through the real A1/A2 registry, returns
the real observations to the model, and stops at a read-only candidate.

No production entry point imports this module.  The only supported model
adapter in this phase is a scripted offline double; a real provider is blocked
before any request is made.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import secrets
import time
from dataclasses import dataclass
from typing import Any, Protocol

from .a3_handoff import TrustedCandidateRegistry
from .agent_control import (
    ControlSchemaError,
    action_for_tool_id,
    is_mutating_descriptor,
    provider_function_name,
    resolve_registered_tool_id,
    validate_control_call,
)
from .contracts import SceneContext, utc_now_iso
from .evidence import EvidenceLedger
from .scene import SceneContextService
from .task_state import TaskStateLedger
from .tools import CadToolPlatform
from .workspace import CandidateWorkspace


GENERATOR_SYSTEM_PROMPT = (
    "You are the A3 generation agent. The user's raw request is the "
    "only source of intent. Do not assume a task from a keyword. "
    "Use the real CAD tools; every observation must come from a tool "
    "call. You cannot mint evidence, issue roles, persist a candidate, "
    "or emit Python/Shell/SQL. "
    "The provider exposes two tool layers. (1) Ordinary CAD tools use "
    "their native tool names and arguments. (2) Agent control tools use "
    "the native names agent__query_scene, agent__query_tools, "
    "agent__execute_plan, agent__output_candidate, "
    "agent__regenerate_candidate, agent__clarify, agent__unsupported and "
    "agent__failure. Never invent or suffix-match a tool name. "
    "agent__output_candidate only requests the end of generation; the server "
    "decides whether the candidate is complete. agent__regenerate_candidate "
    "abandons local repair and may be used at most once. "
    "Do not mix a control tool and CAD tools in one turn. If a control "
    "request and CAD calls are mixed, the server rejects the whole batch "
    "without executing any CAD call. "
    "If the client cannot issue native function calls, one JSON action per "
    "turn remains supported for compatibility: query_scene, query_tools, "
    "clarify, tool_calls, execute_plan, output_candidate, "
    "regenerate_candidate, unsupported, or failure. A tool call is "
    '{"tool_id": "...", "arguments": {...}}. An execute_plan has '
    'tasks: [{"task_id": "...", "depends_on": [], "calls": [...], '
    '"contract": {"operation": "create|modify|delete|query|no_change", '
    '"source_text": "exact contiguous quote from the user request", '
    '"source_occurrence": 0, "quantity": 1, "scope": "objects|scene", '
    '"target_object_ids": []}}]. A direct tool_calls action may carry one '
    'action-level "task_contract" with the same fields and "task_id". '
    "The contract is the only basis for task quantity and logical-operation "
    "identity; do not rely on keywords or implicit reuse. When a structured "
    "task contract is required, submit every construction call through "
    "execute_plan with its contract; a direct CAD construction call without "
    "a contract is rejected. source_occurrence "
    "is the zero-based occurrence index when the same exact quote appears "
    "more than once. A repeated logical task must reuse its task_id; a "
    "different legal task must use a different task_id even if its geometry "
    "arguments are identical. "
    "An output_candidate may declare task_kind=query|no_change|modify|"
    "delete_all; completion is decided from real execution, not from "
    "the presence of this action."
)


class RealModelBlocked(RuntimeError):
    """Raised when a non-scripted provider is supplied to this phase."""


class ModelAdapter(Protocol):
    provider: str

    def respond(
        self,
        *,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        scene: dict[str, Any],
        budget_state: dict[str, Any],
    ) -> dict[str, Any]:
        ...


@dataclass(frozen=True)
class GenerationBudget:
    max_model_requests: int
    max_tool_calls: int
    max_candidate_operations: int
    max_input_tokens: int
    max_output_tokens: int
    max_cost_usd: float
    max_elapsed_seconds: float
    max_total_tokens: int = 0
    max_repairs: int = 2

    def __post_init__(self) -> None:
        for name in (
            "max_model_requests", "max_tool_calls", "max_candidate_operations",
            "max_input_tokens", "max_output_tokens", "max_repairs",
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
        if self.max_repairs != 2:
            raise ValueError("max_repairs is fixed at 2 for this phase")


@dataclass(frozen=True)
class GenerationRequest:
    project_id: str
    user_text: str
    authorized_project_ids: frozenset[str]
    version_id: str | None = None
    selected_object_ids: tuple[str, ...] = ()
    budget: GenerationBudget | None = None
    device_request: bool = False
    device_authorized: bool = False
    repair_feedback: dict[str, Any] | None = None
    repair_strategy: str = "regenerate_candidate"
    resume_workspace: CandidateWorkspace | None = None
    prior_candidate_ref: str | None = None
    prior_candidate_id: str | None = None
    prior_candidate_revision: int | None = None
    require_structured_task_contracts: bool = False


_ALLOWED_ACTIONS = {
    "query_scene",
    "query_tools",
    "clarify",
    "tool_calls",
    "execute_plan",
    "output_candidate",
    "regenerate_candidate",
    "unsupported",
    "failure",
    "protocol_error",
}
_ALLOWED_TASK_KINDS = {"query", "no_change", "modify", "delete_all"}
_CODE_KEYS = {"code", "python", "shell", "sql", "command", "script", "exec", "eval"}
_MAX_TEXT = 12000
_MAX_CALLS_PER_TURN = 50
_NO_PROGRESS_LIMIT = 3


class _Stop(Exception):
    def __init__(self, status: str, reason: str) -> None:
        super().__init__(reason)
        self.status = status
        self.reason = reason


class _ProtocolError(Exception):
    """A correctable protocol defect that must not terminate the stage."""

    def __init__(self, code: str, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}


class LLMFirstGenerator:
    """A real tool loop with an injected model and no legacy-route fallback."""

    def __init__(
        self,
        *,
        platform: CadToolPlatform,
        scene_service: SceneContextService,
        max_user_text: int = _MAX_TEXT,
        candidate_registry: TrustedCandidateRegistry | None = None,
    ) -> None:
        self.platform = platform
        self.scene_service = scene_service
        self.max_user_text = max_user_text
        self.candidate_registry = (
            candidate_registry
            if candidate_registry is not None
            else TrustedCandidateRegistry()
        )
        self.aborted_workspace_snapshot: dict[str, Any] | None = None
        descriptors = platform.registry.descriptors_json()
        self._descriptors = {
            item["tool_id"]: item for item in descriptors
            if item.get("status") == "available"
            and item["tool_id"] != "transaction.persist_candidate"
            and not item["tool_id"].startswith("transaction.")
        }
        self._catalog = [
            {
                "tool_id": item["tool_id"],
                "title": item["title"],
                "capability": item["capability"],
                "side_effects": item["side_effects"],
                "input_schema": item["input_schema"],
            }
            for item in sorted(self._descriptors.values(), key=lambda value: value["tool_id"])
        ]
        # In structured-contract mode every workspace mutation must pass
        # through agent__execute_plan.  Exposing a bare constructor next to it
        # creates two semantically different call paths for one capability.
        self._structured_catalog = [
            item for item in self._catalog
            if not is_mutating_descriptor(item)
        ]

    # ------------------------------------------------------------------ public
    def generate(
        self,
        request: GenerationRequest,
        model: ModelAdapter,
    ) -> dict[str, Any]:
        self.aborted_workspace_snapshot = None
        preflight = self._preflight(request, model)
        if preflight["status"] != "ok":
            return {
                "schema": "cad.a3-generation-result.v1",
                "status": preflight["status"],
                "reason": preflight["reason"],
                "route": "llm_first",
                "legacy_route_invoked": False,
                "preflight": preflight["checks"],
                "model_requests": 0,
                "tool_calls": 0,
                "candidate_operations": 0,
                "generation_loop_finished": False,
                "candidate_ready": False,
                "model_frozen": True,
                "deploy": "NO_GO",
            }

        base_scene = preflight["scene"]
        lifecycle = {
            "strategy": str(request.repair_strategy or "regenerate_candidate"),
            "candidate_origin": "generated",
            "prior_candidate_ref": request.prior_candidate_ref,
            "prior_candidate_id": request.prior_candidate_id,
            "prior_candidate_revision": request.prior_candidate_revision,
            "source_candidate_preserved": False,
            "regeneration_count": 0,
        }
        workspace = self._new_workspace(request, base_scene)
        if (
            request.repair_strategy == "repair_existing_candidate"
            and request.resume_workspace is not None
        ):
            workspace = self._resume_workspace(request, base_scene)
            lifecycle["candidate_origin"] = "repair_existing_candidate"
            lifecycle["source_candidate_preserved"] = True
        ledger = EvidenceLedger()
        structured_contracts = bool(request.require_structured_task_contracts)
        model_tools = (
            self._structured_catalog if structured_contracts else self._catalog
        )
        state = {
            "model_requests": 0,
            "tool_attempts": 0,
            "tool_executions": 0,
            "tool_calls": 0,
            "candidate_operations": 0,
            "tool_failures": 0,
            "repair_rounds": 0,
            "repairs": 0,
            "repair_cycle_open": False,
            "unresolved_failures": [],
            "workspace_mutations": 0,
            "read_observations": 0,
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
            "completed_tasks": [],
            "failed_tasks": [],
            "remaining_tasks": [],
            "task_ledger": TaskStateLedger(request.user_text),
            "diagnostics": [],
            "tool_log": [],
            "observations": [],
            "last_fingerprint": None,
            "repeat_count": 0,
            "last_effective_hash": None,
            "stalled_rounds": 0,
            "lifecycle": lifecycle,
            "_max_tool_calls": request.budget.max_tool_calls,
            "_max_candidate_operations": request.budget.max_candidate_operations,
            "_max_repairs": request.budget.max_repairs,
            "_trace": getattr(model, "trace", None),
            "_model": model,
            "_require_structured_task_contracts": bool(
                request.require_structured_task_contracts
            ),
            "protocol_corrections": 0,
            "max_protocol_corrections": 2,
        }
        state["task_ledger"].set_base_scene(base_scene)
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": GENERATOR_SYSTEM_PROMPT},
            {"role": "user", "content": request.user_text},
        ]
        if request.repair_feedback:
            messages.append({
                "role": "user",
                "content": (
                    "Bounded repair feedback from independent acceptance. The original "
                    "request above remains authoritative. Fix only the reported failures; "
                    "do not delete obligations, relax tolerances, or claim a pass. "
                    + json.dumps(request.repair_feedback, ensure_ascii=False, sort_keys=True)
                ),
            })
        if lifecycle["candidate_origin"] == "repair_existing_candidate":
            messages.append({
                "role": "user",
                "content": (
                    "A previous trusted candidate is already loaded with its formal parent, "
                    "object identities and correct geometry preserved. Modify only the "
                    "reported failed objects. Do not rebuild unrelated entities. If the "
                    "repair requires a fresh construction, return "
                    '{"action":"regenerate_candidate","reason":"..."} explicitly; the '
                    "server will record that as regeneration, never as a local edit. "
                    f"Prior candidate: {request.prior_candidate_ref} "
                    f"revision={request.prior_candidate_revision}."
                ),
            })

        try:
            for turn in range(1, request.budget.max_model_requests + 1):
                self._check_time(request.budget, state)
                current_scene = self._scene_summary(
                    workspace.scene(), phase="initial" if turn == 1 else "current", state=state
                )
                budget_state = self._budget_state(request.budget, state)
                estimated_input = self._estimate_input(
                    messages=messages,
                    tools=model_tools,
                    scene=current_scene,
                    budget_state=budget_state,
                )
                if state["input_tokens"] + estimated_input > request.budget.max_input_tokens:
                    raise _Stop("budget_exhausted", "max_input_tokens reached")
                if (
                    request.budget.max_total_tokens
                    and state["input_tokens"] + state["output_tokens"] + estimated_input
                    > request.budget.max_total_tokens
                ):
                    raise _Stop("budget_exhausted", "max_total_tokens reached before send")
                response = model.respond(
                    messages=copy.deepcopy(messages),
                    tools=copy.deepcopy(model_tools),
                    scene=copy.deepcopy(current_scene),
                    budget_state=copy.deepcopy(budget_state),
                )
                provider_message = (
                    response.pop("_live_provider_message", None)
                    if isinstance(response, dict)
                    else None
                )
                state["model_requests"] += 1
                state["input_tokens"] += estimated_input
                state["estimated_input_tokens"] += estimated_input
                self._record_usage(model, state)
                output_text = json.dumps(response, ensure_ascii=False, sort_keys=True)
                estimated_output = self._tokens(output_text)
                if state["output_tokens"] + estimated_output > request.budget.max_output_tokens:
                    raise _Stop("budget_exhausted", "max_output_tokens reached")
                state["output_tokens"] += estimated_output
                state["estimated_output_tokens"] += estimated_output
                if (
                    request.budget.max_total_tokens
                    and state["input_tokens"] + state["output_tokens"] > request.budget.max_total_tokens
                ):
                    raise _Stop("budget_exhausted", "max_total_tokens reached after response")
                estimated_cost = float(getattr(model, "cost_per_request", 0.0) or 0.0)
                state["estimated_cost_usd"] += estimated_cost
                state["cost_usd"] = (
                    state["actual_cost_usd"]
                    if state["usage_available"]
                    else state["estimated_cost_usd"]
                )
                if state["cost_usd"] > request.budget.max_cost_usd + 1e-12:
                    raise _Stop("budget_exhausted", "max_cost_usd reached")
                messages.append(
                    self._assistant_message(output_text, provider_message)
                )
                control_calls = response.get("control_calls") if isinstance(response, dict) else None
                if control_calls:
                    control_calls = list(control_calls)
                    if response.get("mixed_control_and_cad") or response.get("action") == "tool_calls":
                        diagnostic = {
                            "observation": "control_batch_rejected",
                            "status": "rejected",
                            "error_code": "MIXED_CONTROL_AND_CAD",
                            "message": (
                                "control tools and CAD tools may not be mixed in one turn; "
                                "no CAD call was executed. Choose one layer."
                            ),
                            "control_actions": [
                                item.get("action") for item in control_calls
                            ],
                            "cad_tool_ids": [
                                item.get("tool_id") for item in response.get("calls") or []
                            ],
                            "executed": False,
                        }
                        self._trace_control(
                            state, "control_rejection", control_calls,
                            status="rejected", error_code="MIXED_CONTROL_AND_CAD",
                            result=diagnostic,
                        )
                        state["diagnostics"].append(
                            "MIXED_CONTROL_AND_CAD: no CAD call executed"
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
                            "generator", control_action, control.get("arguments")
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
                if action == "regenerate_candidate":
                    if state["lifecycle"]["regeneration_count"] >= 1:
                        raise _Stop("failed", "regeneration_candidate may be selected only once")
                    state["lifecycle"]["regeneration_count"] += 1
                    state["lifecycle"]["strategy"] = "regenerate_candidate"
                    state["lifecycle"]["candidate_origin"] = "regenerated"
                    state["lifecycle"]["source_candidate_preserved"] = False
                    state["lifecycle"]["regeneration_reason"] = str(
                        response.get("reason") or "model selected explicit regeneration"
                    )
                    workspace = self._new_workspace(request, base_scene)
                    ledger = EvidenceLedger()
                    state["workspace_mutations"] = 0
                    state["read_observations"] = 0
                    state["completed_tasks"] = []
                    state["failed_tasks"] = []
                    state["remaining_tasks"] = []
                    state["task_ledger"] = TaskStateLedger(request.user_text)
                    state["unresolved_failures"] = []
                    state["last_fingerprint"] = None
                    state["repeat_count"] = 0
                    state["last_effective_hash"] = None
                    state["stalled_rounds"] = 0
                    self._append_observation(
                        messages,
                        provider_message,
                        json.dumps({
                            "observation": "candidate_regenerated",
                            "strategy": "regenerate_candidate",
                            "reason": state["lifecycle"]["regeneration_reason"],
                            "candidate_id": workspace.candidate_id,
                            "base_version_id": workspace.base_version_id,
                        }, ensure_ascii=False),
                    )
                    continue
                if action == "output_candidate":
                    return self._finish(
                        request, workspace, ledger, state, preflight, response
                    )
                if action == "clarify":
                    return self._terminal(
                        request, state, preflight, "needs_clarification",
                        str(response.get("message") or response.get("reason") or "clarification required"),
                    )
                if action == "unsupported":
                    return self._terminal(
                        request, state, preflight, "unsupported",
                        str(response.get("reason") or response.get("message") or "unsupported"),
                    )
                if action == "failure":
                    return self._terminal(
                        request, state, preflight, "failed",
                        str(response.get("reason") or "model reported failure"),
                    )
                if action == "protocol_error":
                    self._protocol_observation(
                        state, messages, provider_message,
                        _ProtocolError(
                            str(response.get("protocol_code") or "MODEL_PROTOCOL_ERROR"),
                            str(response.get("message") or "model protocol error"),
                            dict(response.get("details") or {}),
                        ),
                    )
                    continue
                if action == "query_scene":
                    result = self._query_scene(request, workspace, ledger, state, response)
                    self._append_observation(
                        messages, provider_message,
                        json.dumps(result, ensure_ascii=False),
                    )
                    state["observations"].append(result)
                    continue
                if action == "query_tools":
                    result = self._query_tools(response, state)
                    self._append_observation(
                        messages, provider_message,
                        json.dumps(result, ensure_ascii=False),
                    )
                    state["observations"].append(result)
                    state["read_observations"] += 1
                    self._note_read_progress(action, response, result, state)
                    continue
                if action == "tool_calls":
                    try:
                        calls = self._normalise_calls(
                            response.get("calls"),
                            protocol_mode=structured_contracts,
                        )
                        raw_contract = response.get("task_contract") or response.get("contract")
                        direct_task_id = response.get("task_id")
                        if structured_contracts and any(
                            is_mutating_descriptor(self._descriptors.get(call["tool_id"], {}))
                            for call in calls
                        ):
                            raise _ProtocolError(
                                "DIRECT_MUTATION_NOT_EXPOSED",
                                "workspace mutations must use agent__execute_plan "
                                "with a source-bound task contract",
                                {"tool_ids": [call["tool_id"] for call in calls]},
                            )
                        if (
                            structured_contracts
                            and raw_contract is None
                            and any(
                                str(call["tool_id"]).startswith("construct.")
                                for call in calls
                            )
                        ):
                            raise _ProtocolError(
                                "STRUCTURED_TASK_CONTRACT_REQUIRED",
                                "construction calls must declare a source-bound task contract",
                            )
                        if raw_contract is not None:
                            try:
                                contract = state["task_ledger"].register_contract(
                                    raw_contract, task_id=direct_task_id,
                                )
                            except ValueError as error:
                                raise _ProtocolError(
                                    "INVALID_TASK_CONTRACT",
                                    f"invalid task contract: {error}",
                                ) from error
                            direct_task_id = contract.task_id
                    except _ProtocolError as error:
                        self._protocol_observation(
                            state, messages, provider_message, error,
                        )
                        continue
                    batch = self._run_calls(
                        request, workspace, ledger, state, calls,
                        task_id=direct_task_id,
                        task_contract=raw_contract,
                    )
                    feedback = self._batch_feedback("tool_calls", batch, workspace, state)
                    per_call = self._per_call_observations(calls, batch)
                    self._append_observation(
                        messages, provider_message,
                        json.dumps(feedback, ensure_ascii=False),
                        per_call=per_call,
                    )
                    self._trace_tool_observations(state, calls, feedback)
                    state["observations"].append(feedback)
                    self._note_mutation_progress(action, calls, workspace, state)
                    self._note_cross_turn_progress(action, workspace, state)
                    continue
                if action == "execute_plan":
                    try:
                        plan_result = self._execute_plan(
                            request, workspace, ledger, state, response,
                        )
                    except _ProtocolError as error:
                        self._protocol_observation(
                            state, messages, provider_message, error,
                        )
                        continue
                    self._append_observation(
                        messages, provider_message,
                        json.dumps(plan_result, ensure_ascii=False),
                    )
                    state["observations"].append(plan_result)
                    self._note_mutation_progress(action, response.get("tasks") or [], workspace, state)
                    self._note_cross_turn_progress(action, workspace, state)
                    continue
                raise _Stop("failed", f"unknown action {action!r}")
            raise _Stop("budget_exhausted", "model request loop exhausted")
        except _Stop as stop:
            if stop.status in {"repair_budget_exhausted", "no_progress"}:
                state["diagnostics"].append(stop.reason)
            return self._terminal(request, state, preflight, stop.status, stop.reason)
        except RealModelBlocked as exc:
            return self._terminal(request, state, preflight, "blocked_real_provider", str(exc))
        except Exception as exc:
            self._capture_aborted_workspace(state, workspace, request, exc)
            raise

    def _capture_aborted_workspace(
        self,
        state: dict[str, Any],
        workspace: CandidateWorkspace,
        request: GenerationRequest,
        exc: Exception,
    ) -> None:
        """Keep the in-memory draft on an abnormal exit; never commit it."""
        try:
            snapshot = workspace.snapshot()
        except Exception:
            snapshot = None
        self.aborted_workspace_snapshot = {
            "schema": "cad.a5-draft-workspace-snapshot.v1",
            "candidate_id": workspace.candidate_id,
            "candidate_revision": workspace.revision,
            "candidate_state": "draft",
            "project_id": request.project_id,
            "base_version_id": workspace.base_version_id,
            "geometry_count": len(workspace.geometries),
            "geometry_hash": workspace.construction_record.get("geometry_hash"),
            "snapshot": snapshot,
            "reason": f"{type(exc).__name__}: {exc}",
            "committed": False,
        }
        trace = state.get("_trace")
        if trace is not None:
            trace.record(
                "draft_snapshot",
                agent_role="generator",
                turn=state.get("model_requests"),
                action="aborted_candidate_snapshot",
                tool_id=None,
                status="retained",
                error_code=type(exc).__name__,
                result={
                    "candidate_id": workspace.candidate_id,
                    "candidate_revision": workspace.revision,
                    "candidate_state": "draft",
                    "geometry_count": len(workspace.geometries),
                    "geometry_hash": workspace.construction_record.get("geometry_hash"),
                },
                workspace_revision=workspace.revision,
                geometry_hash=workspace.construction_record.get("geometry_hash"),
            )

    # --------------------------------------------------------------- lifecycle
    def _new_workspace(self, request: GenerationRequest, base_scene: SceneContext) -> CandidateWorkspace:
        return CandidateWorkspace(
            service=self.scene_service,
            project_id=request.project_id,
            base_scene=base_scene,
            candidate_id=f"cand:a3:{secrets.token_hex(6)}",
        )

    def _resume_workspace(self, request: GenerationRequest, base_scene: SceneContext) -> CandidateWorkspace:
        """Clone the previous trusted candidate instead of rebuilding it.

        The clone keeps the formal parent scene, all existing geometry and
        logical identities, and the previous revision as its starting point.
        The new candidate and reference are fresh, and the revision is advanced
        so no stale acceptance plan can authorize it.
        """
        prior = request.resume_workspace
        if prior is None:
            raise _Stop("failed", "repair_existing_candidate requires a trusted prior workspace")
        if prior.project_id != request.project_id:
            raise _Stop("failed", "prior candidate belongs to another project")
        workspace = CandidateWorkspace(
            service=self.scene_service,
            project_id=request.project_id,
            base_scene=prior.base_scene,
            candidate_id=f"cand:a3:{secrets.token_hex(6)}",
        )
        workspace.restore(prior.snapshot())
        workspace.version_id = workspace.candidate_id
        workspace.revision = int(prior.revision) + 1
        workspace.operations.append({
            "operation": "repair_resume",
            "schema": "cad.a5-candidate-lifecycle.v1",
            "prior_candidate_id": prior.candidate_id,
            "prior_candidate_revision": prior.revision,
            "prior_candidate_ref": request.prior_candidate_ref,
            "preserved_object_ids": [
                str(item.get("object_id") or item.get("id") or "")
                for item in workspace.logical_objects
            ],
            "base_version_id": workspace.base_version_id,
            "original_request": request.user_text,
        })
        workspace.construction_record = {
            **workspace.construction_record,
            "candidate_lifecycle": {
                "strategy": "repair_existing_candidate",
                "prior_candidate_id": prior.candidate_id,
                "prior_candidate_revision": prior.revision,
                "base_version_id": workspace.base_version_id,
            },
        }
        return workspace

    # --------------------------------------------------------------- preflight
    def _preflight(self, request: GenerationRequest, model: ModelAdapter) -> dict[str, Any]:
        checks = {
            "permission": "unknown",
            "project_state": "unknown",
            "request_legality": "unknown",
            "budget": "unknown",
            "device_scope": "unknown",
            "intent_inferred": False,
        }
        if request.project_id not in request.authorized_project_ids:
            checks["permission"] = "denied"
            return {"status": "permission_denied", "reason": "project is not authorized", "checks": checks}
        checks["permission"] = "allowed"
        if getattr(model, "provider", None) != "scripted":
            # A real provider is accepted only through the fail-closed LIVE
            # adapter, which proves the send switch, frozen case/system/tool
            # pins and the role assignment.  Anything else stays frozen.
            if not (
                getattr(model, "provider", None) == "deepseek"
                and getattr(model, "live_gate_verified", False) is True
                and getattr(model, "agent_role", None) == "generator"
                and getattr(model, "usage_accounted", False) is True
            ):
                checks["budget"] = "real_provider_blocked"
                return {
                    "status": "blocked_real_provider",
                    "reason": "only a live-gated generator adapter is allowed; MODEL_FROZEN",
                    "checks": checks,
                }
            checks["real_provider"] = "live_gated"
        if request.budget is None:
            checks["budget"] = "missing"
            return {"status": "budget_missing", "reason": "an explicit budget is required", "checks": checks}
        checks["budget"] = "present"
        text = request.user_text
        if not isinstance(text, str) or not text.strip() or len(text) > self.max_user_text or "\x00" in text:
            checks["request_legality"] = "invalid"
            return {"status": "invalid_request", "reason": "raw request is empty, too long, or invalid", "checks": checks}
        checks["request_legality"] = "valid"
        if request.device_request:
            checks["device_scope"] = (
                "separate_authorization_granted" if request.device_authorized
                else "separate_authorization_required"
            )
        else:
            checks["device_scope"] = "not_requested"
        try:
            scene = self.scene_service.get_scene(
                request.project_id,
                version_id=request.version_id,
                selected_object_ids=list(request.selected_object_ids),
            )
        except (KeyError, ValueError, PermissionError) as exc:
            checks["project_state"] = "invalid"
            return {"status": "project_state_invalid", "reason": str(exc), "checks": checks}
        checks["project_state"] = scene.candidate_state
        return {"status": "ok", "reason": "", "checks": checks, "scene": scene}

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _tokens(value: str) -> int:
        """Offline estimate only; never presented as provider usage."""
        return max(1, len(value) // 4)

    def _estimate_input(
        self,
        *,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        scene: dict[str, Any],
        budget_state: dict[str, Any],
    ) -> int:
        """Estimate every payload actually sent to the model adapter."""
        return self._tokens(
            json.dumps(
                {
                    "messages": messages,
                    "tools": tools,
                    "scene": scene,
                    "budget_state": budget_state,
                },
                ensure_ascii=False,
                sort_keys=True,
            )
        )

    def _trace_control(
        self,
        state: dict[str, Any],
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
                agent_role="generator",
                turn=state.get("model_requests"),
                provider_tool_call_id=item.get("provider_call_id"),
                action=item.get("action"),
                tool_id=item.get("tool_id"),
                arguments=item.get("arguments"),
                status=status,
                error_code=error_code,
                result=result,
                workspace_revision=state.get("workspace_revision"),
            )

    def _trace_tool_observations(
        self,
        state: dict[str, Any],
        calls: list[dict[str, Any]],
        feedback: Any,
    ) -> None:
        trace = state.get("_trace")
        if trace is None:
            return
        for call in calls:
            trace.record(
                "tool_observation",
                agent_role="generator",
                turn=state.get("model_requests"),
                provider_tool_call_id=call.get("provider_call_id"),
                action="cad_tool_observation",
                tool_id=call.get("tool_id"),
                arguments=call.get("arguments"),
                status="observed",
                result=feedback,
            )

    def _record_usage(self, model: ModelAdapter, state: dict[str, Any]) -> None:
        usage = getattr(model, "last_usage", None)
        if not isinstance(usage, dict):
            return
        input_tokens = usage.get("input_tokens")
        output_tokens = usage.get("output_tokens")
        cost = usage.get("cost_usd")
        if (
            type(input_tokens) is int and input_tokens >= 0
            and type(output_tokens) is int and output_tokens >= 0
            and isinstance(cost, (int, float)) and math.isfinite(float(cost)) and float(cost) >= 0
        ):
            state["usage_available"] = True
            state["actual_input_tokens"] += input_tokens
            state["actual_output_tokens"] += output_tokens
            state["actual_cost_usd"] += float(cost)

    def _budget_state(self, budget: GenerationBudget, state: dict[str, Any]) -> dict[str, Any]:
        return {
            "model_requests": state["model_requests"],
            "max_model_requests": budget.max_model_requests,
            "tool_attempts": state["tool_attempts"],
            "max_tool_calls": budget.max_tool_calls,
            "candidate_operations": state["candidate_operations"],
            "max_candidate_operations": budget.max_candidate_operations,
            "input_tokens": state["input_tokens"],
            "max_input_tokens": budget.max_input_tokens,
            "output_tokens": state["output_tokens"],
            "max_output_tokens": budget.max_output_tokens,
            "cost_usd": state["cost_usd"],
            "max_cost_usd": budget.max_cost_usd,
            "repairs": state["repair_rounds"],
            "max_repairs": budget.max_repairs,
            "usage_available": state["usage_available"],
        }

    def _check_time(self, budget: GenerationBudget, state: dict[str, Any]) -> None:
        if time.monotonic() - state["started"] > budget.max_elapsed_seconds:
            raise _Stop("budget_exhausted", "max_elapsed_seconds reached")

    def _action(self, response: Any) -> str:
        if not isinstance(response, dict):
            raise _Stop("failed", "model response must be a JSON object")
        action = response.get("action")
        if action not in _ALLOWED_ACTIONS:
            raise _Stop("failed", f"unsupported model action {action!r}")
        if self._contains_code(response):
            raise _Stop("failed", "model response contains an executable-code payload")
        return str(action)

    def _contains_code(self, value: Any) -> bool:
        if isinstance(value, dict):
            for key, item in value.items():
                if str(key).lower() in _CODE_KEYS:
                    return True
                if self._contains_code(item):
                    return True
        elif isinstance(value, list):
            return any(self._contains_code(item) for item in value)
        return False

    def _protocol_observation(
        self,
        state: dict[str, Any],
        messages: list[dict[str, Any]],
        provider_message: Any,
        error: _ProtocolError,
    ) -> None:
        """Return a structured, non-destructive correction to the same stage."""
        state["protocol_corrections"] += 1
        if state["protocol_corrections"] > state["max_protocol_corrections"]:
            raise _Stop("failed", "PROTOCOL_CORRECTION_LIMIT_EXCEEDED")
        diagnostic = {
            "observation": "protocol_error",
            "status": "correctable",
            "error_code": error.code,
            "message": error.message,
            "details": error.details,
            "executed": False,
            "workspace_preserved": True,
            "protocol_correction": state["protocol_corrections"],
            "turn": state["model_requests"],
        }
        self._append_observation(
            messages, provider_message,
            json.dumps(diagnostic, ensure_ascii=False),
        )
        state["observations"].append(diagnostic)
        state["diagnostics"].append(
            f"protocol_error:{error.code}:{state['protocol_corrections']}"
        )

    def _normalise_calls(
        self, value: Any, *, protocol_mode: bool = False,
    ) -> list[dict[str, Any]]:
        def reject(code: str, message: str) -> None:
            if protocol_mode:
                raise _ProtocolError(code, message)
            raise _Stop("failed", message)

        if not isinstance(value, list) or not value or len(value) > _MAX_CALLS_PER_TURN:
            reject("CALLS_INVALID", "calls must be a non-empty bounded list")
        result = []
        for index, call in enumerate(value):
            if not isinstance(call, dict):
                reject("CALL_INVALID", "each call must be an object")
            tool_id = call.get("tool_id")
            arguments = call.get("arguments")
            if not isinstance(tool_id, str) or not tool_id:
                reject("CALL_TOOL_ID_INVALID", "call.tool_id must be a string")
            if not isinstance(arguments, dict):
                reject("CALL_ARGUMENTS_INVALID", "call.arguments must be an object")
            if self._contains_code(arguments):
                reject("CALL_CODE_REJECTED", "tool arguments may not contain executable code")
            if protocol_mode:
                resolved = resolve_registered_tool_id(tool_id, self._descriptors)
                if resolved is None:
                    raise _ProtocolError(
                        "UNKNOWN_CAD_TOOL",
                        f"tool {tool_id!r} is not in the frozen CAD registry",
                        {"known_provider_names": sorted(
                            provider_function_name(item["tool_id"])
                            for item in self._catalog
                        )},
                    )
                tool_id = resolved
            result.append({
                "call_id": str(call.get("call_id") or f"call:{index + 1}"),
                "tool_id": tool_id,
                "arguments": arguments,
                "provider_call_id": (
                    call.get("provider_call_id")
                    if isinstance(call.get("provider_call_id"), str)
                    else None
                ),
            })
        return result

    def _query_scene(self, request, workspace, ledger, state, response) -> dict[str, Any]:
        selected = response.get("selected_object_ids")
        if selected is not None and not isinstance(selected, list):
            raise _Stop("failed", "selected_object_ids must be a list")
        params = {
            "project_id": request.project_id,
            "include_draft": True,
        }
        if selected:
            params["selected_object_ids"] = [str(item) for item in selected]
        outcome = self._invoke("scene.get", params, workspace, ledger, state, None)
        state["read_observations"] += 1
        result = {
            "observation": "scene",
            "tool_result": outcome,
            "scene": self._scene_summary(workspace.scene(), phase="current", state=state),
        }
        self._note_read_progress(
            "query_scene",
            response,
            {
                "status": outcome.get("status"),
                "scene": result["scene"],
            },
            state,
        )
        return result

    def _tool_view(self, descriptor: dict[str, Any], *, structured: bool) -> dict[str, Any]:
        internal = str(descriptor["tool_id"])
        view = copy.deepcopy(descriptor)
        view["internal_tool_id"] = internal
        view["tool_id"] = provider_function_name(internal)
        view["invocation"] = (
            "agent__execute_plan" if is_mutating_descriptor(descriptor)
            else "direct_provider_function"
        )
        view["direct_mutation_allowed"] = not (
            structured and is_mutating_descriptor(descriptor)
        )
        return view

    def _query_tools(self, response, state=None) -> dict[str, Any]:
        ids = response.get("tool_ids")
        structured = bool((state or {}).get("_require_structured_task_contracts"))
        # Capability discovery always reports the full role-authorised CAD
        # registry.  In structured mode mutating entries are marked as reachable
        # only through ``agent__execute_plan``; their schemas remain discoverable
        # without exposing a second callable mutation path.
        catalog = self._catalog
        if ids is None:
            return {
                "observation": "tool_catalog",
                "tools": [
                    self._tool_view(item, structured=structured) for item in catalog
                ],
            }
        if not isinstance(ids, list):
            raise _Stop("failed", "tool_ids must be a list")
        selected = []
        missing = []
        for tool_id in ids:
            internal = resolve_registered_tool_id(tool_id, self._descriptors)
            item = self._descriptors.get(internal) if internal else None
            if item is None:
                missing.append(str(tool_id))
            else:
                selected.append(self._tool_view(item, structured=structured))
        return {"observation": "tool_catalog", "tools": selected, "unsupported": missing}

    def _invoke(
        self, tool_id, params, workspace, ledger, state, call_id,
        task_id=None, task_contract=None,
    ) -> dict[str, Any]:
        state["tool_attempts"] += 1
        trace = state.get("_trace")
        if trace is not None:
            trace.record(
                "tool_attempt",
                agent_role="generator",
                turn=state.get("model_requests"),
                provider_tool_call_id=call_id,
                action="cad_tool_call",
                tool_id=tool_id,
                arguments=params,
                status="attempted",
                workspace_revision=workspace.revision,
                geometry_hash=workspace.scene().geometry_hash,
            )
        if state["tool_attempts"] > state.get("_max_tool_calls", 10**9):
            raise _Stop("budget_exhausted", "max_tool_calls reached")
        if tool_id not in self._descriptors:
            entry = {
                "turn": state["model_requests"],
                "call_id": call_id,
                "tool_id": tool_id,
                "status": "rejected",
                "error_code": "TOOL_NOT_EXPOSED",
                "message": "tool is not model-facing in A3",
                "result": {},
                "evidence": None,
                "executed": False,
                "candidate_revision": workspace.revision,
                "scene_version": workspace.version_id,
                "geometry_hash": workspace.scene().geometry_hash,
            }
            state["tool_log"].append(entry)
            if trace is not None:
                trace.record(
                    "tool_rejection",
                    agent_role="generator",
                    turn=state.get("model_requests"),
                    provider_tool_call_id=call_id,
                    action="cad_tool_call",
                    tool_id=tool_id,
                    arguments=params,
                    status="rejected",
                    error_code="TOOL_NOT_EXPOSED",
                    result=entry,
                    workspace_revision=workspace.revision,
                    geometry_hash=workspace.scene().geometry_hash,
                )
            self._record_failure(state, entry, count_repair=False)
            return entry
        descriptor = self._descriptors[tool_id]
        if descriptor.get("side_effects") == "workspace_only":
            if state["candidate_operations"] >= state.get("_max_candidate_operations", 10**9):
                raise _Stop("budget_exhausted", "max_candidate_operations reached")
            duplicate = state["task_ledger"].check_duplicate(
                tool_id=tool_id,
                arguments=params or {},
                task_id=task_id,
                scene=workspace.scene(),
                workspace=workspace,
            )
            if duplicate is not None:
                entry = {
                    "turn": state["model_requests"],
                    "call_id": call_id,
                    "task_id": task_id,
                    "tool_id": tool_id,
                    "executed": False,
                    "candidate_revision": workspace.revision,
                    "scene_version": workspace.version_id,
                    "geometry_hash": workspace.scene().geometry_hash,
                    "evidence": None,
                    "result": {},
                    "task_state": state["task_ledger"].summary(),
                    **duplicate,
                }
                state["tool_log"].append(entry)
                state["diagnostics"].append(
                    f"DUPLICATE_CONSTRUCTION: {tool_id} replay of existing objects "
                    f"{duplicate['existing_object_ids']}"
                )
                if trace is not None:
                    trace.record(
                        "tool_duplicate",
                        agent_role="generator",
                        turn=state.get("model_requests"),
                        provider_tool_call_id=call_id,
                        action="cad_tool_call",
                        tool_id=tool_id,
                        arguments=params,
                        status="duplicate_detected",
                        error_code="DUPLICATE_CONSTRUCTION",
                        result=duplicate,
                        workspace_revision=workspace.revision,
                        geometry_hash=workspace.scene().geometry_hash,
                    )
                return entry
        state["tool_executions"] += 1
        state["tool_calls"] += 1
        if descriptor.get("side_effects") == "workspace_only":
            state["candidate_operations"] += 1
        try:
            context = self.platform.context(
                workspace.project_id, workspace=workspace, ledger=ledger, role="generator"
            )
            result = self.platform.registry.invoke(
                tool_id, params, context=context, role="generator"
            )
            payload = result.model_dump(mode="json")
        except _Stop:
            raise
        except Exception as exc:  # tool exceptions enter a controlled failure path
            payload = {
                "tool_id": tool_id,
                "status": "error",
                "error_code": "TOOL_EXCEPTION",
                "message": str(exc),
                "result": {},
                "evidence": None,
            }
        entry = {
            "turn": state["model_requests"],
            "call_id": call_id,
            "tool_id": tool_id,
            "executed": True,
            "candidate_revision": workspace.revision,
            "scene_version": workspace.version_id,
            "geometry_hash": workspace.scene().geometry_hash,
            **payload,
        }
        state["tool_log"].append(entry)
        if trace is not None:
            trace.record(
                "tool_execution",
                agent_role="generator",
                turn=state.get("model_requests"),
                provider_tool_call_id=call_id,
                action="cad_tool_call",
                tool_id=tool_id,
                arguments=params,
                status=str(payload.get("status") or "unknown"),
                error_code=payload.get("error_code"),
                result={
                    "status": payload.get("status"),
                    "error_code": payload.get("error_code"),
                    "message": payload.get("message"),
                    "result": payload.get("result"),
                },
                evidence_ids=payload.get("evidence"),
                workspace_revision=workspace.revision,
                geometry_hash=workspace.scene().geometry_hash,
            )
        if payload.get("status") == "ok":
            if descriptor.get("side_effects") == "workspace_only":
                if state["task_ledger"].is_construction(tool_id):
                    state["task_ledger"].record(
                        tool_id=tool_id,
                        arguments=params or {},
                        task_id=task_id,
                        result=payload,
                        scene=workspace.scene(),
                        workspace=workspace,
                    )
                state["workspace_mutations"] += 1
                if trace is not None:
                    trace.record(
                        "candidate_operation",
                        agent_role="generator",
                        turn=state.get("model_requests"),
                        provider_tool_call_id=call_id,
                        action="candidate_mutation",
                        tool_id=tool_id,
                        arguments=params,
                        status="executed",
                        workspace_revision=workspace.revision,
                        geometry_hash=workspace.scene().geometry_hash,
                    )
            elif descriptor.get("side_effects") == "none":
                state["read_observations"] += 1
            self._resolve_failures(state, entry)
        else:
            self._record_failure(state, entry, count_repair=True)
        return entry

    def _record_failure(self, state, entry, *, count_repair: bool) -> None:
        state["tool_failures"] += 1
        state["diagnostics"].append(
            f"{entry.get('tool_id')}: {entry.get('error_code')}: {entry.get('message')}"
        )
        state["unresolved_failures"].append({
            "call_id": entry.get("call_id"),
            "tool_id": entry.get("tool_id"),
            "error_code": entry.get("error_code"),
            "candidate_revision": entry.get("candidate_revision"),
        })
        if count_repair:
            state["repair_rounds"] += 1
            state["repair_cycle_open"] = True
            if state["repair_rounds"] > state.get("_max_repairs", 2):
                raise _Stop("repair_budget_exhausted", "max_repairs reached")

    @staticmethod
    def _resolve_failures(state, entry) -> None:
        if not state["unresolved_failures"]:
            return
        for failure in state["unresolved_failures"]:
            failure["resolved_by"] = entry.get("call_id")
            failure["resolved_revision"] = entry.get("candidate_revision")
        state["unresolved_failures"] = []
        state["repair_cycle_open"] = False

    @staticmethod
    def _assistant_message(content: str, provider_message: Any) -> dict[str, Any]:
        """Replay the provider-native assistant turn when one is available.

        A provider ``tool_calls`` assistant message must be echoed verbatim and
        followed by one ``tool`` message per ``tool_call_id``.  Content-only
        actions cannot be followed by a ``tool`` role message, so callers use a
        plain user observation instead.
        """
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
            # A ``tool`` role message is legal only as the direct answer to an
            # assistant ``tool_calls`` message.  Internal JSON actions therefore
            # use a user-role observation.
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
    def _per_call_observations(calls, batch) -> list[str]:
        by_call: dict[str, dict[str, Any]] = {}
        for item in batch.get("results") or []:
            by_call[str(item.get("call_id"))] = item
        for item in batch.get("skipped") or []:
            by_call[str(item.get("call_id"))] = item
        return [
            json.dumps(
                by_call.get(str(call.get("call_id")), {
                    "call_id": call.get("call_id"),
                    "tool_id": call.get("tool_id"),
                    "status": "skipped",
                    "executed": False,
                    "reason": "missing observation",
                }),
                ensure_ascii=False,
            )
            for call in calls
        ]

    def _run_calls(
        self, request, workspace, ledger, state, calls, task_id=None,
        task_contract=None,
    ) -> dict[str, Any]:
        results: list[dict[str, Any]] = []
        skipped: list[dict[str, Any]] = []
        ok = True
        for index, call in enumerate(calls):
            self._check_time(request.budget, state)
            try:
                outcome = self._invoke(
                    call["tool_id"], call["arguments"], workspace, ledger, state,
                    call.get("provider_call_id") or call["call_id"], task_id=task_id,
                    task_contract=task_contract,
                )
            except _Stop:
                raise
            except Exception as exc:  # defensive: tool boundary should already catch
                outcome = {
                    "turn": state["model_requests"],
                    "call_id": call["call_id"],
                    "tool_id": call["tool_id"],
                    "status": "error",
                    "error_code": "TOOL_EXCEPTION",
                    "message": str(exc),
                    "result": {},
                    "evidence": None,
                    "executed": False,
                    "candidate_revision": workspace.revision,
                    "scene_version": workspace.version_id,
                    "geometry_hash": workspace.scene().geometry_hash,
                }
                state["tool_log"].append(outcome)
                self._record_failure(state, outcome, count_repair=True)
            results.append(outcome)
            if outcome.get("status") not in {"ok", "duplicate_detected"}:
                ok = False
                for pending in calls[index + 1:]:
                    skipped.append({
                        "call_id": pending["call_id"],
                        "tool_id": pending["tool_id"],
                        "status": "skipped",
                        "executed": False,
                        "reason": "previous call failed",
                        "candidate_revision": workspace.revision,
                    })
                break
        return {"ok": ok, "results": results, "skipped": skipped}

    def _batch_feedback(self, action, batch, workspace, state) -> dict[str, Any]:
        return {
            "observation": action,
            "status": "ok" if batch["ok"] else "failed",
            "results": batch["results"],
            "skipped": batch["skipped"],
            "candidate_revision": workspace.revision,
            "scene_version": workspace.version_id,
            "geometry_hash": workspace.scene().geometry_hash,
            "turn": state["model_requests"],
            "task_state": state["task_ledger"].summary(),
        }

    def _execute_plan(self, request, workspace, ledger, state, response) -> dict[str, Any]:
        protocol_mode = bool(state.get("_require_structured_task_contracts"))

        def reject(code: str, message: str) -> None:
            if protocol_mode:
                raise _ProtocolError(code, message)
            raise _Stop("failed", message)

        tasks = response.get("tasks")
        if not isinstance(tasks, list) or not tasks or len(tasks) > 20:
            reject("TASKS_INVALID", "tasks must be a non-empty bounded list")
        normalised = {}
        for task in tasks:
            if not isinstance(task, dict):
                reject("TASK_INVALID", "each task must be an object")
            task_id = task.get("task_id")
            if not isinstance(task_id, str) or not task_id:
                reject("TASK_ID_INVALID", "task_id must be a string")
            depends = task.get("depends_on") or []
            if not isinstance(depends, list):
                reject("TASK_DEPENDS_INVALID", "depends_on must be a list")
            calls = self._normalise_calls(
                task.get("calls"), protocol_mode=protocol_mode,
            )
            if task_id in normalised:
                reject("DUPLICATE_TASK_ID", f"duplicate task_id {task_id}")
            normalised[task_id] = {
                "depends_on": [str(item) for item in depends],
                "calls": calls,
                "goal": str(task.get("goal") or task.get("intent") or ""),
                "contract": task.get("contract"),
            }
        for task_id, item in normalised.items():
            if (
                protocol_mode
                and item["contract"] is None
                and any(
                    is_mutating_descriptor(self._descriptors.get(call["tool_id"], {}))
                    for call in item["calls"]
                )
            ):
                raise _ProtocolError(
                    "STRUCTURED_TASK_CONTRACT_REQUIRED",
                    f"task {task_id} construction requires a source-bound contract",
                    {"task_id": task_id},
                )
        if any(dep not in normalised for item in normalised.values() for dep in item["depends_on"]):
            reject("UNKNOWN_TASK_DEPENDENCY", "task depends on an unknown task")
        pending = set(normalised)
        while pending:
            ready = {
                task_id for task_id in pending
                if all(dep not in pending for dep in normalised[task_id]["depends_on"])
            }
            if not ready:
                raise _ProtocolError(
                    "PLAN_DEPENDENCY_CYCLE",
                    "plan contains a dependency cycle; no task was executed",
                    {"blocked": sorted(pending)},
                )
            pending -= ready
        # Register contracts only after the plan shape is known to be safe, so
        # a rejected cycle cannot leave task identities behind in the ledger.
        for task_id, item in normalised.items():
            if item["contract"] is not None:
                try:
                    state["task_ledger"].register_contract(
                        item["contract"], task_id=task_id,
                    )
                except ValueError as error:
                    raise _ProtocolError(
                        "INVALID_TASK_CONTRACT",
                        f"invalid task contract: {error}",
                        {"task_id": task_id},
                    ) from error
        status: dict[str, str] = {}
        task_results: list[dict[str, Any]] = []
        call_results: list[dict[str, Any]] = []
        skipped_calls: list[dict[str, Any]] = []
        while len(status) < len(normalised):
            ready = [
                task_id for task_id, item in normalised.items()
                if task_id not in status
                and all(status.get(dep) == "done" for dep in item["depends_on"])
            ]
            if not ready:
                blocked = [
                    task_id for task_id in normalised if task_id not in status
                ]
                for task_id in blocked:
                    status[task_id] = "blocked"
                    state["failed_tasks"].append(task_id)
                task_results.append({"status": "deadlock", "blocked": blocked})
                break
            for task_id in ready:
                item = normalised[task_id]
                if any(status.get(dep) != "done" for dep in item["depends_on"]):
                    status[task_id] = "blocked"
                    state["failed_tasks"].append(task_id)
                    task_results.append({"task_id": task_id, "status": "blocked"})
                    continue
                batch = self._run_calls(
                    request, workspace, ledger, state, item["calls"], task_id=task_id,
                    task_contract=item.get("contract"),
                )
                call_results.extend(batch["results"])
                skipped_calls.extend(batch["skipped"])
                status[task_id] = "done" if batch["ok"] else "failed"
                if batch["ok"]:
                    state["completed_tasks"].append(task_id)
                else:
                    state["failed_tasks"].append(task_id)
                task_results.append({
                    "task_id": task_id,
                    "status": status[task_id],
                    "calls": [entry.get("call_id") for entry in batch["results"]],
                })
        state["remaining_tasks"] = [
            task_id for task_id, value in status.items() if value != "done"
        ]
        return {
            "observation": "plan",
            "status": "plan_completed" if all(value == "done" for value in status.values()) else "plan_incomplete",
            "tasks": task_results,
            "call_results": call_results,
            "skipped_calls": skipped_calls,
            "revision": workspace.revision,
            "scene_version": workspace.version_id,
            "geometry_hash": workspace.scene().geometry_hash,
        }

    # --------------------------------------------------------- progress checks
    def _note_read_progress(self, action, payload, result, state) -> None:
        """Detect a repeated identical read observation, not legal re-measurement."""
        fingerprint = self._fingerprint(action, payload, result)
        if fingerprint == state["last_fingerprint"]:
            state["repeat_count"] += 1
        else:
            state["last_fingerprint"] = fingerprint
            state["repeat_count"] = 1
        if state["repeat_count"] >= _NO_PROGRESS_LIMIT:
            raise _Stop("no_progress", "identical observation repeated without progress")

    def _note_mutation_progress(self, action, payload, workspace, state) -> None:
        """Only a mutating action that leaves revision/hash unchanged is a loop."""
        if action == "execute_plan":
            calls = [
                call for task in payload
                for call in (task.get("calls") or [])
                if self._descriptors.get(str(call.get("tool_id")), {}).get("side_effects") == "workspace_only"
            ]
        else:
            calls = [
                call for call in payload
                if self._descriptors.get(str(call.get("tool_id")), {}).get("side_effects") == "workspace_only"
            ]
        if not calls:
            return
        fingerprint = self._fingerprint(
            action, payload, {"revision": workspace.revision, "geometry_hash": workspace.scene().geometry_hash}
        )
        if fingerprint == state["last_fingerprint"]:
            state["repeat_count"] += 1
        else:
            state["last_fingerprint"] = fingerprint
            state["repeat_count"] = 1
        if state["repeat_count"] >= _NO_PROGRESS_LIMIT + 1:
            raise _Stop("no_progress", "mutating action repeated without revision change")

    def _note_cross_turn_progress(self, action, workspace, state) -> None:
        """Cross-round stall detection; query/mutation alternation cannot reset it."""
        geometry_hash = workspace.scene().geometry_hash
        previous = state.get("last_effective_hash")
        if geometry_hash != previous:
            state["last_effective_hash"] = geometry_hash
            state["stalled_rounds"] = 0
            return
        state["stalled_rounds"] += 1
        if state["stalled_rounds"] >= _NO_PROGRESS_LIMIT + 2:
            raise _Stop(
                "no_progress",
                "no effective geometry progress across alternating actions",
            )

    @staticmethod
    def _fingerprint(action, payload, observation) -> str:
        body = json.dumps(
            {
                "action": action,
                "payload": LLMFirstGenerator._stable(payload),
                "observation": LLMFirstGenerator._stable(observation),
            },
            sort_keys=True,
            ensure_ascii=False,
            default=str,
        )
        return hashlib.sha256(body.encode("utf-8")).hexdigest()

    @staticmethod
    def _stable(value):
        """Drop per-round envelope fields so a repeated observation is comparable."""
        if isinstance(value, dict):
            return {
                key: LLMFirstGenerator._stable(item)
                for key, item in value.items()
                if key not in {"turn"}
            }
        if isinstance(value, list):
            return [LLMFirstGenerator._stable(item) for item in value]
        return value

    # --------------------------------------------------------------- finishing
    def _scene_summary(self, scene: SceneContext, *, phase: str = "current", state=None) -> dict[str, Any]:
        summary = {
            "scene_phase": phase,
            "project_id": scene.project_id,
            "version_id": scene.version_id,
            "candidate_id": scene.candidate_id,
            "candidate_revision": scene.candidate_revision,
            "candidate_state": scene.candidate_state,
            "geometry_hash": scene.geometry_hash,
            "native_geometry_ids": list(scene.native_geometry_ids),
            "logical_object_ids": list(scene.logical_object_ids),
            "objects": [item.model_dump(mode="json") for item in scene.objects],
            "selected_object_ids": list(scene.selected_object_ids),
            "active_constraints": list(scene.active_constraints),
            "effective_requirements": scene.effective_requirements,
        }
        if state is not None:
            ledger = state.get("task_ledger")
            summary["task_state"] = ledger.summary() if ledger is not None else {}
        return summary

    def _terminal(
        self,
        request: GenerationRequest,
        state: dict[str, Any],
        preflight: dict[str, Any],
        status: str,
        reason: str,
    ) -> dict[str, Any]:
        trace = state.get("_trace")
        return {
            "schema": "cad.a3-generation-result.v1",
            "status": status,
            "reason": reason,
            "route": "llm_first",
            "legacy_route_invoked": False,
            "original_request": request.user_text,
            "preflight": preflight.get("checks", {}),
            "observations": state["observations"],
            "tool_log": state["tool_log"],
            "completed_tasks": state["completed_tasks"],
            "failed_tasks": state["failed_tasks"],
            "remaining_tasks": state["remaining_tasks"],
            "diagnostics": state["diagnostics"],
            "protocol_corrections": int(state.get("protocol_corrections") or 0),
            "model_requests": state["model_requests"],
            "tool_attempts": state["tool_attempts"],
            "tool_executions": state["tool_executions"],
            "tool_calls": state["tool_calls"],
            "candidate_operations": state["candidate_operations"],
            "tool_failures": state["tool_failures"],
            "repair_rounds": state["repair_rounds"],
            "repairs": state["repair_rounds"],
            "unresolved_failures": state["unresolved_failures"],
            "workspace_mutations": state["workspace_mutations"],
            "read_observations": state["read_observations"],
            "estimated_input_tokens": state["estimated_input_tokens"],
            "estimated_output_tokens": state["estimated_output_tokens"],
            "input_tokens": state["input_tokens"],
            "output_tokens": state["output_tokens"],
            "estimated_cost_usd": state["estimated_cost_usd"],
            "actual_input_tokens": state["actual_input_tokens"],
            "actual_output_tokens": state["actual_output_tokens"],
            "actual_cost_usd": state["actual_cost_usd"],
            "usage_available": state["usage_available"],
            "usage_accounted": bool(state.get("usage_accounted", False)),
            "cost_usd": state["cost_usd"],
            "no_progress_repeat_count": state["repeat_count"],
            "candidate_lifecycle": dict(state["lifecycle"]),
            "generation_loop_finished": False,
            "candidate_ready": False,
            "timeout_hard_interrupt": False,
            "model_frozen": True,
            "deploy": "NO_GO",
            "execution_trace": trace.summary() if trace is not None else None,
        }

    def _finish(
        self,
        request: GenerationRequest,
        workspace: CandidateWorkspace,
        ledger: EvidenceLedger,
        state: dict[str, Any],
        preflight: dict[str, Any],
        response: dict[str, Any],
    ) -> dict[str, Any]:
        claimed = response.get("task_kind")
        state["lifecycle"]["finish_reason"] = str(response.get("reason") or "")
        if claimed is not None and claimed not in _ALLOWED_TASK_KINDS:
            result = self._terminal(
                request, state, preflight, "incomplete",
                f"unknown task_kind {claimed!r}; candidate is not ready",
            )
            result["generation_loop_finished"] = True
            result["candidate_ready"] = False
            return result
        scene = workspace.scene()
        candidate_ready, task_kind, reasons = self._assess_completion(
            workspace, scene, state, claimed
        )
        artifact = workspace.artifact(ledger=ledger, status="draft")
        records = ledger.to_records()
        status = "completed" if candidate_ready else "incomplete"
        trace = state.get("_trace")
        if trace is not None:
            trace.record(
                "candidate_draft",
                agent_role="generator",
                turn=state.get("model_requests"),
                provider_tool_call_id=response.get("provider_call_id"),
                action="candidate_draft",
                tool_id="output_candidate",
                status=artifact.status,
                result={
                    "candidate_id": artifact.candidate_id,
                    "candidate_revision": artifact.candidate_revision,
                    "geometry_hash": artifact.geometry_hash,
                    "geometry_count": len(artifact.geometries),
                    "candidate_ready": candidate_ready,
                    "finish_reason": state["lifecycle"].get("finish_reason"),
                },
                workspace_revision=artifact.candidate_revision,
                geometry_hash=artifact.geometry_hash,
            )
        reason = (
            "read-only candidate produced"
            if candidate_ready
            else "; ".join(reasons) or "generation loop finished without a complete candidate"
        )
        result = self._terminal(request, state, preflight, status, reason)
        result.update({
            "generation_loop_finished": True,
            "candidate_ready": candidate_ready,
            "completion": {
                "task_kind": task_kind,
                "candidate_ready": candidate_ready,
                "mutated": state["workspace_mutations"] > 0,
                "geometry_changed": scene.geometry_hash != workspace.base_geometry_hash,
                "read_observations": state["read_observations"],
                "unresolved_failures": len(state["unresolved_failures"]),
                "failed_tasks": list(state["failed_tasks"]),
                "remaining_tasks": list(state["remaining_tasks"]),
                "reasons": reasons,
            },
            "candidate_artifact": artifact.model_dump(mode="json"),
            "candidate_artifact_is_authority": False,
            "candidate": {
                "candidate_id": artifact.candidate_id,
                "project_id": artifact.project_id,
                "base_version_id": artifact.base_version_id,
                "scene_version": artifact.scene_version,
                "candidate_revision": artifact.candidate_revision,
                "geometry_hash": artifact.geometry_hash,
                "geometry_count": len(artifact.geometries),
                "status": artifact.status,
                "candidate_origin": state["lifecycle"]["candidate_origin"],
                "prior_candidate_ref": state["lifecycle"]["prior_candidate_ref"],
            },
            "candidate_handoff": None,
            "a4_interface": {
                "schema": "cad.a4-generator-handoff.v1",
                "original_request": {
                    "text": request.user_text,
                    "project_id": request.project_id,
                    "version_id": request.version_id,
                },
                "candidate": {
                    "candidate_id": artifact.candidate_id,
                    "scene_version": artifact.scene_version,
                    "candidate_revision": artifact.candidate_revision,
                    "geometry_hash": artifact.geometry_hash,
                },
                "trusted_candidate_ref": None,
                "completed_tasks": list(state["completed_tasks"]),
                "remaining_tasks": list(state["remaining_tasks"]),
                "diagnostics": list(state["diagnostics"]),
                "evidence_ids": [item.evidence_id for item in records],
                "read_only": True,
                "acceptance_verdict": None,
            },
            "evidence_ids": [item.evidence_id for item in records],
        })
        if candidate_ready:
            reference = self.candidate_registry.register(
                workspace=workspace,
                ledger=ledger,
                original_request=request.user_text,
                request_version_id=request.version_id,
                selected_object_ids=request.selected_object_ids,
                base_scene=preflight["scene"],
            )
            result["candidate_handoff"] = {
                "schema": "cad.a3-trusted-candidate-ref.v1",
                "reference": reference,
                "candidate_revision": artifact.candidate_revision,
                "geometry_hash": artifact.geometry_hash,
                "issuer": "server_candidate_registry",
            }
            if trace is not None:
                trace.record(
                    "candidate_handoff",
                    agent_role="generator",
                    turn=state.get("model_requests"),
                    provider_tool_call_id=response.get("provider_call_id"),
                    action="trusted_candidate_handoff",
                    tool_id="output_candidate",
                    status="issued",
                    result={
                        "reference": reference,
                        "candidate_revision": artifact.candidate_revision,
                        "geometry_hash": artifact.geometry_hash,
                        "issuer": "server_candidate_registry",
                    },
                    workspace_revision=artifact.candidate_revision,
                    geometry_hash=artifact.geometry_hash,
                )
            result["a4_interface"]["trusted_candidate_ref"] = reference
        return result

    def _assess_completion(
        self,
        workspace: CandidateWorkspace,
        scene: SceneContext,
        state: dict[str, Any],
        claimed: str | None,
    ) -> tuple[bool, str, list[str]]:
        reasons: list[str] = []
        mutated = state["workspace_mutations"] > 0
        changed = scene.geometry_hash != workspace.base_geometry_hash
        if state["failed_tasks"] or state["remaining_tasks"]:
            reasons.append("one or more planned subtasks did not complete")
        if state["unresolved_failures"]:
            reasons.append("unresolved tool failures remain")
        if state["tool_executions"] == 0:
            reasons.append("no real CAD tool was executed")
        if state["read_observations"] == 0 and not mutated:
            reasons.append("no real observation supports the candidate")
        reasons.extend(state["task_ledger"].consistency_issues(scene, workspace))
        if state.get("_require_structured_task_contracts"):
            construction_tasks = {
                task_id for task_id, record in state["task_ledger"].operations.items()
            }
            missing = state["task_ledger"].require_contracts_for(
                sorted(construction_tasks)
            )
            if missing:
                reasons.append(
                    "STRUCTURED_TASK_CONTRACT_MISSING for " + ", ".join(missing)
                )
        kind = claimed
        if kind is None:
            if mutated and not workspace.geometries:
                kind = "delete_all"
            elif mutated:
                kind = "modify"
            elif state["read_observations"] > 0:
                kind = "query"
            else:
                kind = "modify"
        if kind == "modify":
            if not mutated:
                reasons.append("modify task produced no successful workspace mutation")
            if not changed:
                reasons.append("modify task did not change the candidate geometry")
        elif kind == "delete_all":
            if not mutated:
                reasons.append("delete task produced no successful workspace mutation")
            if workspace.geometries:
                reasons.append("delete_all task left geometry in the candidate")
        elif kind == "query":
            if mutated:
                reasons.append("query task mutated geometry instead of remaining read-only")
            if state["read_observations"] == 0:
                reasons.append("query task produced no real read observation")
        elif kind == "no_change":
            if mutated or changed:
                reasons.append("no_change task changed the candidate")
            if state["read_observations"] == 0:
                reasons.append("no_change task produced no real observation")
        return not reasons, kind, reasons


__all__ = [
    "GenerationBudget",
    "GenerationRequest",
    "LLMFirstGenerator",
    "ModelAdapter",
    "RealModelBlocked",
]
