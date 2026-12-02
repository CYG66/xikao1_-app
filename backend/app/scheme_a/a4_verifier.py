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
import json
import math
import re
import secrets
import time
from dataclasses import dataclass
from typing import Any, Protocol

from .acceptance import AcceptancePlanner, AcceptanceVerifier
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
    max_model_requests: int = 6
    max_measurements: int = 32
    max_input_tokens: int = 200000
    max_output_tokens: int = 200000
    max_cost_usd: float = 1.0
    max_elapsed_seconds: float = 30.0

    def __post_init__(self) -> None:
        for name in ("max_model_requests", "max_measurements", "max_input_tokens", "max_output_tokens"):
            value = getattr(self, name)
            if type(value) is not int or value <= 0:
                raise ValueError(f"{name} must be a positive integer")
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
    budget: VerificationBudget | None = None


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
_PROPERTY_SPECS: dict[str, dict[str, Any]] = {
    "radius_mm": {"unit": "mm", "tools": ("measure.radius",), "args": "object_id"},
    "diameter_mm": {"unit": "mm", "tools": ("measure.diameter",), "args": "object_id"},
    "length_mm": {"unit": "mm", "tools": ("measure.length",), "args": "object_id"},
    "distance_mm": {"unit": "mm", "tools": ("measure.distance",), "args": "object_id"},
    "center_distance_mm": {"unit": "mm", "tools": ("measure.center_distance",), "args": "pair"},
    "boundary_distance_mm": {"unit": "mm", "tools": ("measure.boundary_distance",), "args": "pair"},
    "angle_deg": {"unit": "deg", "tools": ("measure.angle",), "args": "pair"},
    "width_mm": {"unit": "mm", "tools": ("measure.width_height",), "args": "geometry_id"},
    "height_mm": {"unit": "mm", "tools": ("measure.height",), "args": "geometry_id"},
    "area_mm2": {"unit": "mm2", "tools": ("measure.area",), "args": "object_id"},
    "geometry_count": {"unit": "count", "tools": ("scene.get",), "args": "count"},
    "geometry_exists": {"unit": "count", "tools": ("scene.get",), "args": "exists"},
    "center_x_mm": {"unit": "mm", "tools": ("measure.center",), "args": "center_x"},
    "center_y_mm": {"unit": "mm", "tools": ("measure.center",), "args": "center_y"},
    "start_x_mm": {"unit": "mm", "tools": ("measure.endpoints",), "args": "start_x"},
    "start_y_mm": {"unit": "mm", "tools": ("measure.endpoints",), "args": "start_y"},
    "end_x_mm": {"unit": "mm", "tools": ("measure.endpoints",), "args": "end_x"},
    "end_y_mm": {"unit": "mm", "tools": ("measure.endpoints",), "args": "end_y"},
    "constraint_residual": {"unit": None, "tools": ("constraint.verify",), "args": "constraint"},
}
_TOLERANCE_RE = re.compile(
    r"(?:\u00b1|\+/-|\u6b63\u8d1f)\s*([0-9]+(?:\.[0-9]+)?)\s*(?:mm|\u6beb\u7c73)"
    r"|\u516c\u5dee\s*([0-9]+(?:\.[0-9]+)?)\s*(?:mm|\u6beb\u7c73)",
    re.IGNORECASE,
)


class IndependentAcceptanceVerifier:
    """A4 candidate verification with read-only authority and deterministic gates."""

    def __init__(
        self,
        *,
        platform: CadToolPlatform,
        candidate_registry: TrustedCandidateRegistry,
    ) -> None:
        self.platform = platform
        self.candidate_registry = candidate_registry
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

    # ------------------------------------------------------------------ public
    def verify(
        self,
        request: VerificationRequest,
        model: VerificationModel,
    ) -> dict[str, Any]:
        preflight = self._preflight(request, model)
        if preflight["status"] != "ok":
            return self._error_result(request, preflight["status"], preflight["reason"])
        trusted = preflight["trusted"]
        scene = preflight["scene"]
        view = trusted.view(self.platform.scene_service)
        ledger = EvidenceLedger()
        state = {
            "model_requests": 0,
            "measurements": 0,
            "measurements_executed": 0,
            "input_tokens": 0,
            "output_tokens": 0,
            "estimated_input_tokens": 0,
            "estimated_output_tokens": 0,
            "estimated_cost_usd": 0.0,
            "actual_input_tokens": 0,
            "actual_output_tokens": 0,
            "actual_cost_usd": 0.0,
            "usage_available": False,
            "cost_usd": 0.0,
            "started": time.monotonic(),
            "tool_attempts": 0,
            "tool_rejections": [],
            "observations": [],
            "diagnostics": [],
            "unresolved_failures": [],
        }
        messages = self._initial_messages(request, scene)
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
                    "tools": self._catalog,
                    "candidate": candidate,
                    "budget_state": budget_state,
                }
                estimated_input = self._tokens(json.dumps(payload, ensure_ascii=False, sort_keys=True))
                if state["input_tokens"] + estimated_input > (request.budget or VerificationBudget()).max_input_tokens:
                    raise _A4Stop("budget_exhausted", "max_input_tokens reached")
                try:
                    response = model.respond(
                        messages=copy.deepcopy(messages),
                        tools=copy.deepcopy(self._catalog),
                        candidate=copy.deepcopy(candidate),
                        budget_state=copy.deepcopy(budget_state),
                    )
                except Exception as exc:
                    raise _A4Stop("failed", f"verifier model adapter failed: {exc}")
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
                state["estimated_cost_usd"] += float(getattr(model, "cost_per_request", 0.0) or 0.0)
                state["cost_usd"] = (
                    state["actual_cost_usd"] if state["usage_available"]
                    else state["estimated_cost_usd"]
                )
                if state["cost_usd"] > (request.budget or VerificationBudget()).max_cost_usd + 1e-12:
                    raise _A4Stop("budget_exhausted", "max_cost_usd reached")
                messages.append({"role": "assistant", "content": response_text})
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
                    if plan is not None:
                        raise _A4Stop("failed", "acceptance plan was submitted more than once")
                    plan, unsupported, plan_errors = self._build_plan(request, scene, response)
                    state["diagnostics"].extend(plan_errors)
                    state["observations"].append({
                        "observation": "acceptance_plan",
                        "obligation_count": len(plan.obligations) if plan else 0,
                        "unsupported_count": len(unsupported),
                        "candidate_revision": scene.candidate_revision,
                        "geometry_hash": scene.geometry_hash,
                    })
                    messages.append({
                        "role": "tool",
                        "content": json.dumps({
                            "observation": "acceptance_plan_accepted",
                            "obligations": [
                                item.model_dump(mode="json") for item in plan.obligations
                            ] if plan else [],
                            "unsupported": unsupported,
                            "diagnostics": plan_errors,
                        }, ensure_ascii=False),
                    })
                    continue
                if action == "measure":
                    if plan is None:
                        raise _A4Stop("failed", "measurement requested before an acceptance plan")
                    measurements = response.get("measurements")
                    if not isinstance(measurements, list) or not measurements:
                        raise _A4Stop("failed", "measure must carry a non-empty measurements list")
                    for item in measurements:
                        self._check_time(request.budget, state)
                        observation = self._measure(view, ledger, plan, item, state, request.budget)
                        state["observations"].append(observation)
                    messages.append({
                        "role": "tool",
                        "content": json.dumps({
                            "observation": "measurements",
                            "results": state["observations"][-len(measurements):],
                            "candidate_revision": scene.candidate_revision,
                            "geometry_hash": scene.geometry_hash,
                        }, ensure_ascii=False),
                    })
                    continue
                if action == "finish":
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
            return {
                "status": "blocked_real_provider",
                "reason": "only a scripted offline verifier is allowed; MODEL_FROZEN",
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
        return {"status": "ok", "reason": "", "trusted": trusted, "scene": scene}

    def _initial_messages(self, request: VerificationRequest, scene) -> list[dict[str, Any]]:
        return [
            {
                "role": "system",
                "content": (
                    "You are the independent A4 acceptance verifier. You did not generate "
                    "this candidate and you must not trust any generator claim. Extract "
                    "acceptance obligations from the user's original wording and the "
                    "explicit history requirements only. Return JSON actions: "
                    "acceptance_plan, measure, finish, clarify, failure. An "
                    "acceptance_plan must contain obligations with requirement_id, "
                    "text_span [start,end], source (user|history), source_text, "
                    "property, expected_value, unit, tolerance, object_ids, and "
                    "candidate_revision. Never lower a user-specified tolerance. Use only "
                    "the read-only tools shown. You cannot construct, edit, solve, persist, "
                    "issue evidence, issue roles, or execute code. A prose assertion that "
                    "something passed is never evidence."
                ),
            },
            {
                "role": "user",
                "content": json.dumps({
                    "original_user_request": request.user_text,
                    "effective_history_requirements": list(request.history_requirements),
                    "user_selected_object_ids": list(request.selected_object_ids),
                    "original_project_and_base_version": {
                        "project_id": request.project_id,
                        "base_version_id": request.base_version_id or scene.native_version_id,
                    },
                    "candidate": self._candidate_envelope(scene),
                }, ensure_ascii=False),
            },
        ]

    # --------------------------------------------------------------- plan parse
    def _build_plan(self, request, scene, response):
        raw = response.get("obligations")
        if not isinstance(raw, list) or not raw:
            raise _A4Stop("failed", "acceptance_plan needs a non-empty obligations list")
        requirements: list[AcceptanceRequirement] = []
        unsupported: list[dict[str, Any]] = []
        diagnostics: list[str] = []
        seen: set[str] = set()
        for index, item in enumerate(raw):
            if not isinstance(item, dict):
                raise _A4Stop("failed", "each obligation must be an object")
            requirement_id = str(item.get("requirement_id") or f"r{index + 1}")
            if requirement_id in seen:
                raise _A4Stop("failed", f"duplicate requirement_id {requirement_id}")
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
            source_text = item.get("source_text")
            if not isinstance(source_text, str) or not source_text.strip():
                source_text = self._span_text(request, item.get("text_span"))
            if not source_text:
                raise _A4Stop("failed", f"obligation {requirement_id} has no source text")
            source_kind = str(item.get("source") or "user")
            if source_kind not in {"user", "history"}:
                raise _A4Stop("failed", f"obligation {requirement_id} has an invalid source")
            claimed_revision = item.get("candidate_revision")
            if claimed_revision is not None and str(claimed_revision) != str(scene.candidate_revision):
                raise _A4Stop(
                    "stale",
                    f"obligation {requirement_id} targets revision {claimed_revision}, "
                    f"current is {scene.candidate_revision}",
                )
            span_text = self._span_text(request, item.get("text_span"))
            if span_text and span_text != source_text:
                raise _A4Stop(
                    "failed",
                    f"obligation {requirement_id} source_text does not match its text_span",
                )
            if source_kind == "history" and source_text not in request.history_requirements:
                raise _A4Stop("failed", f"obligation {requirement_id} cites text absent from history")
            if source_kind == "user" and source_text not in request.user_text:
                raise _A4Stop("failed", f"obligation {requirement_id} cites text absent from the user request")
            object_ids = item.get("object_ids") or []
            if not isinstance(object_ids, list):
                raise _A4Stop("failed", f"obligation {requirement_id} object_ids must be a list")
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
                raise _A4Stop("failed", f"obligation {requirement_id} has a non-numeric expected value")
            spec = _PROPERTY_SPECS[prop]
            unit = str(item.get("unit") or spec["unit"] or "mm")
            if spec["unit"] is not None and unit != spec["unit"]:
                raise _A4Stop("failed", f"obligation {requirement_id} has the wrong unit")
            tolerance = self._tolerance(request, item, source_text, prop)
            if prop == "geometry_exists" and len(object_ids) != 1:
                raise _A4Stop("failed", "geometry_exists needs exactly one object id")
            if prop == "geometry_count" and not object_ids and expected_value < 0:
                raise _A4Stop("failed", "geometry_count cannot be negative")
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
        if unsupported:
            diagnostics.append("unsupported obligations were retained and cannot pass")
        try:
            plan = AcceptancePlanner().build(
                task_id=f"a4:{secrets.token_hex(8)}",
                scene=scene,
                requirements=requirements,
            )
        except ValueError as exc:
            return None, unsupported, diagnostics + [f"plan build rejected: {exc}"]
        return plan, unsupported, diagnostics

    def _tolerance(self, request, item, source_text: str, prop: str) -> float:
        raw = item.get("tolerance", item.get("tolerance_mm", DEFAULT_TOLERANCE_MM))
        try:
            tolerance = float(raw)
        except (TypeError, ValueError):
            raise _A4Stop("failed", "tolerance must be numeric")
        if not math.isfinite(tolerance) or tolerance < 0:
            raise _A4Stop("failed", "tolerance must be finite and non-negative")
        explicit = self._explicit_tolerances(request.user_text)
        if explicit:
            # A user-stated tolerance replaces the model proposal exactly; the
            # verifier may not tighten or loosen it.
            tolerance = min(explicit)
        if prop in {"geometry_count", "geometry_exists"}:
            tolerance = min(tolerance, 0.0)
        return tolerance

    @staticmethod
    def _explicit_tolerances(text: str) -> list[float]:
        values = []
        for match in _TOLERANCE_RE.finditer(text):
            value = match.group(1) or match.group(2)
            if value:
                values.append(float(value))
        return values

    # --------------------------------------------------------------- measure
    def _measure(self, view, ledger, plan, item, state, budget=None) -> dict[str, Any]:
        if not isinstance(item, dict):
            raise _A4Stop("failed", "measurement entry must be an object")
        state["tool_attempts"] += 1
        state["measurements"] += 1
        if state["measurements"] > (budget or VerificationBudget()).max_measurements:
            raise _A4Stop("budget_exhausted", "max_measurements reached")
        requirement_id = str(item.get("requirement_id") or "")
        obligation = plan.obligation(requirement_id)
        if obligation is None:
            raise _A4Stop("failed", f"measurement references unknown obligation {requirement_id}")
        tool_id = str(item.get("tool_id") or "")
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
        return self._result(
            request, scene, state, plan, self._plan_obligations(plan), unsupported,
            clarifications, status, self._status_reason(status, plan),
        )

    def _result(self, request, scene, state, plan, obligations, unsupported, clarifications, status, reason):
        coverage = self._coverage(request, obligations or [], unsupported)
        evidence_ids = list(dict.fromkeys(
            evidence_id
            for obligation in (plan.obligations if plan is not None else [])
            for evidence_id in obligation.evidence_ids
        ))
        failed = [item for item in obligations if item.get("status") == "failed"]
        unverified = [item for item in obligations if item.get("status") in {"unverified", "pending"}]
        unsupported_items = list(unsupported) + [
            item for item in obligations if item.get("status") == "unsupported"
        ]
        for item in obligations:
            source_text = str(item.get("source_text") or "")
            if source_text:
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
        uncovered_history = [
            value for value in request.history_requirements if value not in history_cited
        ]
        coverage["history"] = {
            "required": list(request.history_requirements),
            "covered": [value for value in request.history_requirements if value in history_cited],
            "uncovered": uncovered_history,
        }
        result = {
            "schema": "cad.a4-independent-verification.v1",
            "status": status,
            "reason": reason,
            "original_request_ref": {
                "text": request.user_text,
                "source": "independent_user_request",
                "project_id": request.project_id,
                "base_version_id": request.base_version_id,
            },
            "effective_history_requirements": list(request.history_requirements),
            "candidate_ref": request.candidate_ref,
            "candidate_revision": scene.candidate_revision,
            "geometry_hash": scene.geometry_hash,
            "scene_version": scene.version_id,
            "candidate_id": scene.candidate_id,
            "acceptance_plan": plan.model_dump(mode="json") if plan is not None else None,
            "requirements": obligations,
            "requirement_coverage": coverage,
            "coverage_status": coverage["status"],
            "semantic_completeness_proven": False,
            "evidence_ids": evidence_ids,
            "measurements": [item for item in state["observations"] if item.get("observation") == "measurement"],
            "failed_obligations": failed,
            "unverified_obligations": unverified,
            "unsupported_obligations": unsupported_items,
            "clarifications": clarifications,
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
        }
        if result["status"] == "verified" and (
            coverage["status"] != "complete" or uncovered_history
        ):
            result["status"] = "unverified"
            result["reason"] = (
                "requirement coverage is incomplete; a verified obligation subset "
                "does not prove the whole request"
            )
        return result

    def _coverage(self, request, obligations, unsupported):
        spans = []
        for item in list(obligations) + list(unsupported):
            source_text = str(item.get("source_text") or "")
            if not source_text:
                continue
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
            "status": "complete" if not uncovered and obligations else "partial",
            "source": "user",
            "covered_spans": [{"start": start, "end": end} for start, end in merged],
            "unexplained_spans": uncovered,
            "unexplained_span_count": len(uncovered),
            "semantic_completeness_proven": False,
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
    def _action(response) -> str:
        if not isinstance(response, dict):
            raise _A4Stop("failed", "verifier response must be a JSON object")
        action = response.get("action")
        if action not in {"acceptance_plan", "measure", "finish", "clarify", "failure"}:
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
