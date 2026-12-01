"""Scheme A / A1 foundation contracts.

This package is additive.  It does not replace the legacy HTTP/Agent route,
does not select a new production entry point, and does not call a model.

The modules expose versioned, read-mostly contracts over existing CAD state:
scene context, task/operation contracts, independent acceptance obligations,
evidence binding, and a minimal tool registry.
"""

from .contracts import (
    ACCEPTANCE_PLAN_SCHEMA,
    CANDIDATE_SCHEMA,
    EVIDENCE_SCHEMA,
    OPERATION_SCHEMA,
    SCENE_SCHEMA,
    TASK_SCHEMA,
    TOOL_RESULT_SCHEMA,
    AcceptanceObligation,
    AcceptancePlan,
    AcceptanceRequirement,
    ExpectedResult,
    OperationSpec,
    SceneContext,
    Subtask,
    SubtaskKind,
    TaskContract,
    TaskScope,
)
from .scene import SceneContextService
from .evidence import EvidenceRecord, EvidenceLedger

__all__ = [
    "ACCEPTANCE_PLAN_SCHEMA",
    "CANDIDATE_SCHEMA",
    "EVIDENCE_SCHEMA",
    "OPERATION_SCHEMA",
    "SCENE_SCHEMA",
    "TASK_SCHEMA",
    "TOOL_RESULT_SCHEMA",
    "AcceptanceObligation",
    "AcceptancePlan",
    "AcceptanceRequirement",
    "ExpectedResult",
    "OperationSpec",
    "SceneContext",
    "Subtask",
    "SubtaskKind",
    "TaskContract",
    "TaskScope",
    "SceneContextService",
    "EvidenceRecord",
    "EvidenceLedger",
]
