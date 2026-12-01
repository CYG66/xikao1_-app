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
    status: str = "draft"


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
        unsupported = False

        for subtask in contract.topo_order():
            subtask.state = "running"
            if subtask.kind in {"unsupported", "clarify"}:
                subtask.state = "unsupported" if subtask.kind == "unsupported" else "blocked"
                unsupported = unsupported or subtask.kind == "unsupported"
                continue
            for operation in subtask.operations:
                context = ToolContext(
                    project_id=contract.project_id,
                    scene=workspace.scene(),
                    workspace=workspace,
                    ledger=ledger,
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
                    break
                if subtask.kind == "query":
                    query_results.append(
                        {"subtask_id": subtask.subtask_id, "tool_id": operation.tool_id, "result": result.result}
                    )
                if subtask.kind == "measure" and result.evidence is None:
                    subtask.state = "failed"
                    failed = True
                    break
            if subtask.state == "running":
                subtask.state = "done"

        if failed:
            contract.status = "failed"
        elif unsupported:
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
        execution.candidate.acceptance_plan = plan.model_dump(mode="json")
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
        scene = execution.workspace.scene()
        decision = acceptance_plan.assert_deliverable(scene.version_id)
        if not decision["allowed"]:
            raise PermissionError(
                "transaction refused: acceptance plan is not verified for this scene: "
                + ", ".join(decision["reasons"])
            )
        verifier = AcceptanceVerifier()
        summary = verifier.acceptance_summary(
            plan=acceptance_plan,
            scene=scene,
            ledger=execution.ledger,
        )
        if summary.get("status") != "passed":
            raise PermissionError("transaction refused: acceptance summary is not passed")
        context = ToolContext(
            project_id=execution.contract.project_id,
            scene=scene,
            workspace=execution.workspace,
            ledger=execution.ledger,
        )
        result = self.platform.registry.invoke(
            "transaction.persist_candidate",
            {
                "candidate": execution.candidate.to_json(),
                "acceptance_summary": summary,
            },
            context=context,
            role=role,
        )
        if result.status == "ok":
            execution.candidate.status = "committed"
            execution.status = "committed"
        return result


def mark_contract(contract: TaskContract, state: TaskState) -> None:
    contract.status = state


__all__ = ["TaskExecutor", "ExecutionResult"]
