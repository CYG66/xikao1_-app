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

import hashlib
import json
import math
import re
import secrets
import time
from dataclasses import dataclass, field
from typing import Any, Protocol

from .contracts import SceneContext, utc_now_iso
from .evidence import EvidenceLedger
from .scene import SceneContextService
from .tools import CadToolPlatform
from .workspace import CandidateWorkspace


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
    max_repairs: int = 2

    def __post_init__(self) -> None:
        for name in (
            "max_model_requests", "max_tool_calls", "max_candidate_operations",
            "max_input_tokens", "max_output_tokens", "max_elapsed_seconds",
        ):
            if int(getattr(self, name)) <= 0:
                raise ValueError(f"{name} must be positive")
        if not math.isfinite(float(self.max_cost_usd)) or float(self.max_cost_usd) < 0:
            raise ValueError("max_cost_usd must be finite and non-negative")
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


_ALLOWED_ACTIONS = {
    "query_scene",
    "query_tools",
    "clarify",
    "tool_calls",
    "execute_plan",
    "output_candidate",
    "unsupported",
    "failure",
}
_CODE_KEYS = {"code", "python", "shell", "sql", "command", "script", "exec", "eval"}
_MAX_TEXT = 12000
_MAX_CALLS_PER_TURN = 50


class _Stop(Exception):
    def __init__(self, status: str, reason: str) -> None:
        super().__init__(reason)
        self.status = status
        self.reason = reason


class LLMFirstGenerator:
    """A real tool loop with an injected model and no legacy-route fallback."""

    def __init__(
        self,
        *,
        platform: CadToolPlatform,
        scene_service: SceneContextService,
        max_user_text: int = _MAX_TEXT,
    ) -> None:
        self.platform = platform
        self.scene_service = scene_service
        self.max_user_text = max_user_text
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

    # ------------------------------------------------------------------ public
    def generate(
        self,
        request: GenerationRequest,
        model: ModelAdapter,
    ) -> dict[str, Any]:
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
                "model_frozen": True,
                "deploy": "NO_GO",
            }

        base_scene = preflight["scene"]
        workspace = CandidateWorkspace(
            service=self.scene_service,
            project_id=request.project_id,
            base_scene=base_scene,
            candidate_id=f"cand:a3:{secrets.token_hex(6)}",
        )
        ledger = EvidenceLedger()
        state = {
            "model_requests": 0,
            "tool_calls": 0,
            "candidate_operations": 0,
            "input_tokens": 0,
            "output_tokens": 0,
            "cost_usd": 0.0,
            "repairs": 0,
            "started": time.monotonic(),
            "completed_tasks": [],
            "failed_tasks": [],
            "remaining_tasks": [],
            "diagnostics": [],
            "tool_log": [],
            "observations": [],
            "last_fingerprint": None,
            "repeat_count": 0,
            "_max_tool_calls": request.budget.max_tool_calls,
            "_max_candidate_operations": request.budget.max_candidate_operations,
            "_max_repairs": request.budget.max_repairs,
        }
        model_tools = [item["tool_id"] for item in self._catalog]
        scene_summary = self._scene_summary(base_scene)
        system = {
            "role": "system",
            "content": (
                "You are the A3 generation agent. The user's raw request is the "
                "only source of intent. Do not assume a task from a keyword. "
                "Use the real CAD tools; every observation must come from a tool "
                "call. You cannot mint evidence, issue roles, persist a candidate, "
                "or emit Python/Shell/SQL. Return one JSON action per turn: "
                "query_scene, query_tools, clarify, tool_calls, execute_plan, "
                "output_candidate, unsupported, or failure. A tool call is "
                '{"tool_id": "...", "arguments": {...}}. An execute_plan has '
                'tasks: [{"task_id": "...", "depends_on": [], "calls": [...]}]. '
                "Stop with output_candidate only after the real geometry is built."
            ),
        }
        messages: list[dict[str, Any]] = [
            system,
            {"role": "user", "content": request.user_text},
        ]

        try:
            for _turn in range(1, request.budget.max_model_requests + 1):
                self._check_time(request.budget, state)
                if state["model_requests"] >= request.budget.max_model_requests:
                    raise _Stop("budget_exhausted", "max_model_requests reached")
                input_text = json.dumps(messages, ensure_ascii=False, sort_keys=True)
                estimated_input = self._tokens(input_text)
                if state["input_tokens"] + estimated_input > request.budget.max_input_tokens:
                    raise _Stop("budget_exhausted", "max_input_tokens reached")
                response = model.respond(
                    messages=json.loads(json.dumps(messages)),
                    tools=json.loads(json.dumps(self._catalog)),
                    scene=json.loads(json.dumps(scene_summary)),
                    budget_state=self._budget_state(request.budget, state),
                )
                state["model_requests"] += 1
                state["input_tokens"] += estimated_input
                output_text = json.dumps(response, ensure_ascii=False, sort_keys=True)
                estimated_output = self._tokens(output_text)
                if state["output_tokens"] + estimated_output > request.budget.max_output_tokens:
                    raise _Stop("budget_exhausted", "max_output_tokens reached")
                state["output_tokens"] += estimated_output
                state["cost_usd"] += float(getattr(model, "cost_per_request", 0.0))
                if state["cost_usd"] > request.budget.max_cost_usd + 1e-12:
                    raise _Stop("budget_exhausted", "max_cost_usd reached")
                messages.append({"role": "assistant", "content": output_text})
                action = self._action(response)
                if action == "output_candidate":
                    return self._finish(request, workspace, ledger, state, preflight)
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
                if action == "query_scene":
                    result = self._query_scene(request, workspace, ledger, state, response)
                    messages.append({"role": "tool", "content": json.dumps(result, ensure_ascii=False)})
                    state["observations"].append(result)
                    continue
                if action == "query_tools":
                    result = self._query_tools(response)
                    messages.append({"role": "tool", "content": json.dumps(result, ensure_ascii=False)})
                    state["observations"].append(result)
                    continue
                if action == "tool_calls":
                    calls = self._normalise_calls(response.get("calls"))
                    self._run_calls(request, workspace, ledger, state, calls)
                    messages.append({
                        "role": "tool",
                        "content": json.dumps(state["tool_log"][-len(calls):], ensure_ascii=False),
                    })
                    continue
                if action == "execute_plan":
                    plan_result = self._execute_plan(request, workspace, ledger, state, response)
                    messages.append({"role": "tool", "content": json.dumps(plan_result, ensure_ascii=False)})
                    state["observations"].append(plan_result)
                    if plan_result.get("status") == "plan_completed":
                        continue
                    continue
                raise _Stop("failed", f"unknown action {action!r}")
            raise _Stop("budget_exhausted", "model request loop exhausted")
        except _Stop as stop:
            if stop.status == "repair_budget_exhausted":
                state["diagnostics"].append(stop.reason)
            return self._terminal(request, state, preflight, stop.status, stop.reason)
        except RealModelBlocked as exc:
            return self._terminal(request, state, preflight, "blocked_real_provider", str(exc))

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
            checks["budget"] = "real_provider_blocked"
            return {
                "status": "blocked_real_provider",
                "reason": "only a scripted offline model is allowed; MODEL_FROZEN",
                "checks": checks,
            }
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
        return max(1, len(value) // 4)

    def _budget_state(self, budget: GenerationBudget, state: dict[str, Any]) -> dict[str, Any]:
        return {
            "model_requests": state["model_requests"],
            "max_model_requests": budget.max_model_requests,
            "tool_calls": state["tool_calls"],
            "max_tool_calls": budget.max_tool_calls,
            "candidate_operations": state["candidate_operations"],
            "max_candidate_operations": budget.max_candidate_operations,
            "input_tokens": state["input_tokens"],
            "max_input_tokens": budget.max_input_tokens,
            "output_tokens": state["output_tokens"],
            "max_output_tokens": budget.max_output_tokens,
            "cost_usd": state["cost_usd"],
            "max_cost_usd": budget.max_cost_usd,
            "repairs": state["repairs"],
            "max_repairs": budget.max_repairs,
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

    def _normalise_calls(self, value: Any) -> list[dict[str, Any]]:
        if not isinstance(value, list) or not value or len(value) > _MAX_CALLS_PER_TURN:
            raise _Stop("failed", "calls must be a non-empty bounded list")
        result = []
        for index, call in enumerate(value):
            if not isinstance(call, dict):
                raise _Stop("failed", "each call must be an object")
            tool_id = call.get("tool_id")
            arguments = call.get("arguments")
            if not isinstance(tool_id, str) or not tool_id:
                raise _Stop("failed", "call.tool_id must be a string")
            if not isinstance(arguments, dict):
                raise _Stop("failed", "call.arguments must be an object")
            if self._contains_code(arguments):
                raise _Stop("failed", "tool arguments may not contain executable code")
            result.append({
                "call_id": str(call.get("call_id") or f"call:{index + 1}"),
                "tool_id": tool_id,
                "arguments": arguments,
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
        outcome = self._invoke("scene.get", params, workspace, ledger, state)
        return {
            "observation": "scene",
            "tool_result": outcome,
            "scene": self._scene_summary(workspace.scene()),
        }

    def _query_tools(self, response) -> dict[str, Any]:
        ids = response.get("tool_ids")
        if ids is None:
            return {"observation": "tool_catalog", "tools": self._catalog}
        if not isinstance(ids, list):
            raise _Stop("failed", "tool_ids must be a list")
        selected = []
        missing = []
        for tool_id in ids:
            item = self._descriptors.get(str(tool_id))
            if item is None:
                missing.append(str(tool_id))
            else:
                selected.append(item)
        return {"observation": "tool_catalog", "tools": selected, "unsupported": missing}

    def _invoke(self, tool_id, params, workspace, ledger, state) -> dict[str, Any]:
        if tool_id not in self._descriptors:
            error = {
                "tool_id": tool_id, "status": "rejected",
                "error_code": "TOOL_NOT_EXPOSED",
                "message": "tool is not model-facing in A3",
                "result": {}, "evidence": None,
            }
            state["tool_log"].append({"turn": state["model_requests"], **error})
            return error
        descriptor = self._descriptors[tool_id]
        if descriptor.get("side_effects") == "workspace_only":
            if state["candidate_operations"] >= state.get("_max_candidate_operations", 10**9):
                raise _Stop("budget_exhausted", "max_candidate_operations reached")
        if state["tool_calls"] >= state.get("_max_tool_calls", 10**9):
            raise _Stop("budget_exhausted", "max_tool_calls reached")
        if descriptor.get("side_effects") == "workspace_only":
            state["candidate_operations"] += 1
        state["tool_calls"] += 1
        context = self.platform.context(
            workspace.project_id, workspace=workspace, ledger=ledger, role="generator"
        )
        result = self.platform.registry.invoke(
            tool_id, params, context=context, role="generator"
        )
        payload = result.model_dump(mode="json")
        entry = {
            "turn": state["model_requests"],
            **payload,
        }
        state["tool_log"].append(entry)
        if result.status != "ok":
            state["repairs"] += 1
            state["diagnostics"].append(f"{tool_id}: {result.error_code}: {result.message}")
            if state["repairs"] > state.get("_max_repairs", 2):
                raise _Stop("repair_budget_exhausted", "max_repairs reached")
        return entry

    def _run_calls(self, request, workspace, ledger, state, calls) -> bool:
        for call in calls:
            self._check_time(request.budget, state)
            outcome = self._invoke(call["tool_id"], call["arguments"], workspace, ledger, state)
            if outcome.get("status") != "ok":
                return False
        return True

    def _execute_plan(self, request, workspace, ledger, state, response) -> dict[str, Any]:
        tasks = response.get("tasks")
        if not isinstance(tasks, list) or not tasks or len(tasks) > 20:
            raise _Stop("failed", "tasks must be a non-empty bounded list")
        normalised = {}
        for task in tasks:
            if not isinstance(task, dict):
                raise _Stop("failed", "each task must be an object")
            task_id = task.get("task_id")
            if not isinstance(task_id, str) or not task_id:
                raise _Stop("failed", "task_id must be a string")
            depends = task.get("depends_on") or []
            if not isinstance(depends, list):
                raise _Stop("failed", "depends_on must be a list")
            calls = self._normalise_calls(task.get("calls"))
            if task_id in normalised:
                raise _Stop("failed", f"duplicate task_id {task_id}")
            normalised[task_id] = {"depends_on": [str(item) for item in depends], "calls": calls}
        if any(dep not in normalised for item in normalised.values() for dep in item["depends_on"]):
            raise _Stop("failed", "task depends on an unknown task")
        status: dict[str, str] = {}
        results: list[dict[str, Any]] = []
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
                results.append({"status": "deadlock", "blocked": blocked})
                break
            for task_id in ready:
                item = normalised[task_id]
                if any(status.get(dep) != "done" for dep in item["depends_on"]):
                    status[task_id] = "blocked"
                    state["failed_tasks"].append(task_id)
                    results.append({"task_id": task_id, "status": "blocked"})
                    continue
                ok = self._run_calls(request, workspace, ledger, state, item["calls"])
                status[task_id] = "done" if ok else "failed"
                if ok:
                    state["completed_tasks"].append(task_id)
                else:
                    state["failed_tasks"].append(task_id)
                results.append({"task_id": task_id, "status": status[task_id]})
        state["remaining_tasks"] = [
            task_id for task_id, value in status.items() if value != "done"
        ]
        return {
            "observation": "plan",
            "status": "plan_completed" if all(value == "done" for value in status.values()) else "plan_incomplete",
            "tasks": results,
            "revision": workspace.revision,
        }

    def _scene_summary(self, scene: SceneContext) -> dict[str, Any]:
        return {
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

    def _terminal(
        self,
        request: GenerationRequest,
        state: dict[str, Any],
        preflight: dict[str, Any],
        status: str,
        reason: str,
    ) -> dict[str, Any]:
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
            "model_requests": state["model_requests"],
            "tool_calls": state["tool_calls"],
            "candidate_operations": state["candidate_operations"],
            "input_tokens": state["input_tokens"],
            "output_tokens": state["output_tokens"],
            "cost_usd": state["cost_usd"],
            "repairs": state["repairs"],
            "timeout_hard_interrupt": False,
            "model_frozen": True,
            "deploy": "NO_GO",
        }

    def _finish(
        self,
        request: GenerationRequest,
        workspace: CandidateWorkspace,
        ledger: EvidenceLedger,
        state: dict[str, Any],
        preflight: dict[str, Any],
    ) -> dict[str, Any]:
        artifact = workspace.artifact(ledger=ledger, status="draft")
        records = ledger.to_records()
        result = self._terminal(
            request, state, preflight, "completed", "read-only candidate produced"
        )
        result.update({
            "candidate": {
                "candidate_id": artifact.candidate_id,
                "project_id": artifact.project_id,
                "base_version_id": artifact.base_version_id,
                "scene_version": artifact.scene_version,
                "candidate_revision": artifact.candidate_revision,
                "geometry_hash": artifact.geometry_hash,
                "geometry_count": len(artifact.geometries),
                "status": artifact.status,
            },
            "candidate_artifact": artifact.model_dump(mode="json"),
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
                "completed_tasks": list(state["completed_tasks"]),
                "remaining_tasks": list(state["remaining_tasks"]),
                "diagnostics": list(state["diagnostics"]),
                "evidence_ids": [item.evidence_id for item in records],
                "read_only": True,
                "acceptance_verdict": None,
            },
            "evidence_ids": [item.evidence_id for item in records],
        })
        return result


__all__ = [
    "GenerationBudget",
    "GenerationRequest",
    "LLMFirstGenerator",
    "ModelAdapter",
    "RealModelBlocked",
]
