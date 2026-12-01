"""Offline task execution over the real CAD operations.

The executor is deliberately small: it starts from a version snapshot, applies
registered operations in an isolated workspace, records evidence, and returns a
candidate.  Verification and commit are separate calls with separate roles.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .acceptance import AcceptancePlanner, AcceptanceVerifier
from .contracts import AcceptancePlan, TaskContract, TaskState
from .evidence import EvidenceLedger
from .scene import SceneContextService
from .tools import CadToolPlatform, ToolContext, ToolResult
from .workspace import CandidateArtifact, CandidateWorkspace


@dataclass
class ExecutionResult:
    contract: TaskContract
    workspace: CandidateWorkspace
    candidate: CandidateArtifact
    ledger: EvidenceLedger
    tool_results: list[ToolResult] = field(default_factory=list)
    query_results: list[dict[str, Any]] = field(default_factory=list)
    dependency_events: list[dict[str, Any]] = field(default_factory=list)
    status: str = "draft"
    verified_plan: AcceptancePlan | None = None
    verified_scene_revision: str | None = None
    verified_geometry_hash: str | None = None
    verified_candidate_revision: int | None = None


class TaskExecutor:
    def __init__(self, platform: CadToolPlatform):
        self.platform = platform
        self.scene_service: SceneContextService = platform.scene_service

    def execute(
        self,
        contract: TaskContract,
        *,
        role: str = "generator",
        base_version_id: str | None = None,
    ) -> ExecutionResult:
        if role != "generator":
            raise PermissionError("only the generator role may execute construction/edit tasks")
        base = self.scene_service.get_scene(
            contract.project_id,
            version_id=base_version_id or contract.scene_version,
            include_draft=True,
        )
        workspace = CandidateWorkspace(
            service=self.scene_service,
            project_id=contract.project_id,
            base_scene=base,
        )
        ledger = EvidenceLedger()
        tool_results: list[ToolResult] = []
        query_results: list[dict[str, Any]] = []
        failed = False
        blocked = False
        states: dict[str, str] = {}
        dependency_events: list[dict[str, Any]] = []
        prior_blocking: list[str] = []

        for subtask in contract.topo_order():
            dependency_states = [states.get(dep, "planned") for dep in subtask.depends_on]
            if any(state != "done" for state in dependency_states):
                subtask.state = "blocked"
                states[subtask.subtask_id] = "blocked"
                blocked = True
                dependency_events.append(
                    {
                        "subtask_id": subtask.subtask_id,
                        "event": "blocked_by_dependency",
                        "dependency_states": dict(zip(subtask.depends_on, dependency_states)),
                    }
                )
                prior_blocking.append(subtask.subtask_id)
                continue
            if prior_blocking and not subtask.depends_on:
                dependency_events.append(
                    {
                        "subtask_id": subtask.subtask_id,
                        "event": "independent_continued_after_failure",
                        "blocked_subtasks": list(prior_blocking),
                        "condition": "no dependency on a failed or blocked subtask",
                    }
                )
            subtask.state = "running"
            if subtask.kind in {"unsupported", "clarify"}:
                subtask.state = "unsupported" if subtask.kind == "unsupported" else "blocked"
                states[subtask.subtask_id] = subtask.state
                blocked = True
                dependency_events.append(
                    {
                        "subtask_id": subtask.subtask_id,
                        "event": "terminal_subtask",
                        "kind": subtask.kind,
                        "state": subtask.state,
                    }
                )
                prior_blocking.append(subtask.subtask_id)
                continue
            for operation in subtask.operations:
                context = self.platform.context(
                    contract.project_id,
                    workspace=workspace,
                    ledger=ledger,
                    role=role,
                )
                result = self.platform.registry.invoke(
                    operation.tool_id,
                    operation.parameters,
                    context=context,
                    role=role,
                )
                tool_results.append(result)
                if result.status != "ok":
                    subtask.state = "failed"
                    failed = True
                    dependency_events.append(
                        {
                            "subtask_id": subtask.subtask_id,
                            "event": "operation_failed",
                            "tool_id": operation.tool_id,
                            "error_code": result.error_code,
                        }
                    )
                    break
                if subtask.kind == "query":
                    query_results.append(
                        {"subtask_id": subtask.subtask_id, "tool_id": operation.tool_id, "result": result.result}
                    )
                if subtask.kind == "measure" and result.evidence is None:
                    subtask.state = "failed"
                    failed = True
                    dependency_events.append(
                        {
                            "subtask_id": subtask.subtask_id,
                            "event": "measurement_without_evidence",
                            "tool_id": operation.tool_id,
                        }
                    )
                    break
            if subtask.state == "running":
                subtask.state = "done"
            states[subtask.subtask_id] = subtask.state
            if subtask.state != "done":
                prior_blocking.append(subtask.subtask_id)

        if failed:
            contract.status = "failed"
        elif blocked:
            contract.status = "blocked"
        else:
            contract.status = "done"
        candidate = workspace.artifact(ledger=ledger, status="draft")
        return ExecutionResult(
            contract=contract,
            workspace=workspace,
            candidate=candidate,
            ledger=ledger,
            tool_results=tool_results,
            query_results=query_results,
            dependency_events=dependency_events,
            status=contract.status,
        )

    def verify(
        self,
        execution: ExecutionResult,
        *,
        requirements: list[Any],
        role: str = "verifier",
    ) -> AcceptancePlan:
        if role != "verifier":
            raise PermissionError("only the verifier role may build and verify acceptance")
        if execution.contract.status != "done":
            raise PermissionError(
                f"verification refused: task contract is {execution.contract.status}, not done"
            )
        scene = execution.workspace.scene()
        planner = AcceptancePlanner()
        plan = planner.build(
            task_id=execution.contract.task_id,
            scene=scene,
            requirements=requirements,
        )
        planner.bind_evidence(plan=plan, scene=scene, ledger=execution.ledger, role=role)
        verifier = AcceptanceVerifier()
        verifier.verify(plan=plan, scene=scene, ledger=execution.ledger, role=role)
        execution.verified_plan = plan
        execution.verified_scene_revision = scene.scene_revision
        execution.verified_geometry_hash = scene.geometry_hash
        execution.verified_candidate_revision = scene.candidate_revision
        execution.candidate = execution.workspace.artifact(
            ledger=execution.ledger, acceptance_plan=plan, status="verified"
        )
        return plan

    def commit(
        self,
        execution: ExecutionResult,
        *,
        acceptance_plan: AcceptancePlan,
        role: str = "transaction",
    ) -> ToolResult:
        if role != "transaction":
            raise PermissionError("only the transaction role may write a candidate")
        if execution.status == "committed":
            raise PermissionError("transaction refused: this candidate was already committed")
        if execution.contract.allow_partial_delivery and execution.contract.status != "done":
            raise PermissionError(
                "transaction refused: this A1 contract cannot authorize partial delivery; "
                "all subtasks must be done"
            )
        if execution.contract.status != "done":
            raise PermissionError(
                "transaction refused: task is not completely done "
                f"({execution.contract.status}); partial delivery is not authorized"
            )
        verified = execution.verified_plan
        if verified is None:
            raise PermissionError("transaction refused: candidate was not independently verified")
        if verified.task_id != execution.contract.task_id:
            raise PermissionError(
                "transaction refused: acceptance plan belongs to a different task"
            )
        if verified.project_id != execution.contract.project_id:
            raise PermissionError(
                "transaction refused: acceptance plan belongs to a different project"
            )
        if verified.candidate_id != execution.workspace.candidate_id:
            raise PermissionError(
                "transaction refused: acceptance plan belongs to a different candidate"
            )
        if acceptance_plan.acceptance_plan_id != verified.acceptance_plan_id:
            raise PermissionError(
                "transaction refused: acceptance plan is not the plan verified for this execution"
            )
        if acceptance_plan is not verified and acceptance_plan != verified:
            raise PermissionError(
                "transaction refused: a substituted acceptance plan is not the verified snapshot"
            )
        scene = execution.workspace.scene()
        if (
            execution.candidate.candidate_id != scene.candidate_id
            or execution.candidate.candidate_revision != scene.candidate_revision
            or execution.candidate.geometry_hash != scene.geometry_hash
        ):
            raise PermissionError(
                "transaction refused: candidate artifact and server workspace disagree"
            )
        if (
            execution.verified_scene_revision != scene.scene_revision
            or execution.verified_geometry_hash != scene.geometry_hash
            or execution.verified_candidate_revision != scene.candidate_revision
        ):
            raise PermissionError(
                "transaction refused: candidate changed after acceptance verification"
            )
        decision = verified.assert_deliverable(
            scene.version_id,
            current_project_id=scene.project_id,
            current_candidate_id=scene.candidate_id,
            current_scene_revision=scene.scene_revision,
            current_geometry_hash=scene.geometry_hash,
            current_candidate_revision=scene.candidate_revision,
        )
        if not decision["allowed"]:
            raise PermissionError(
                "transaction refused: acceptance plan is not verified for this scene: "
                + ", ".join(decision["reasons"])
            )
        verifier = AcceptanceVerifier()
        summary = verifier.acceptance_summary(
            plan=verified,
            scene=scene,
            ledger=execution.ledger,
        )
        if summary.get("status") != "passed":
            raise PermissionError("transaction refused: acceptance summary is not passed")
        context = self.platform.context(
            execution.contract.project_id,
            workspace=execution.workspace,
            ledger=execution.ledger,
            role=role,
            acceptance_plan=verified,
        )
        result = self.platform.registry.invoke(
            "transaction.persist_candidate",
            {
                "candidate_id": execution.workspace.candidate_id,
                "acceptance_plan_id": verified.acceptance_plan_id,
                "expected_geometry_hash": scene.geometry_hash,
                "expected_scene_revision": scene.scene_revision,
                "expected_candidate_revision": scene.candidate_revision,
            },
            context=context,
            role=role,
        )
        if result.status != "ok":
            execution.status = "commit_failed"
            execution.candidate = execution.workspace.artifact(
                ledger=execution.ledger, acceptance_plan=verified, status="commit_failed"
            )
            return result
        execution.candidate = execution.workspace.artifact(
            ledger=execution.ledger, acceptance_plan=verified, status="committed"
        )
        execution.status = "committed"
        return result


def mark_contract(contract: TaskContract, state: TaskState) -> None:
    contract.status = state


__all__ = ["TaskExecutor", "ExecutionResult"]
