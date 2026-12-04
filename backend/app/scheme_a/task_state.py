"""Model-declared task contracts and deterministic construction idempotency.

Natural language is *not* parsed for task counts or operation identity.  The
model declares a structured contract bound to an exact quotation of the user's
request; the server resolves that quotation with the same source resolver used
by acceptance.  A tool-call signature is only a hint for a possible duplicate;
it never proves that two calls are the same logical task.

The ledger itself stays deterministic.  It records what the server actually
executed, and it refuses to replay a completed operation when the objects it
produced no longer exist or have changed.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any

from .source_resolution import SourceResolutionError, resolve_source

_SCHEMA = "cad.a3-task-state.v2"
_OPERATIONS = frozenset({"create", "modify", "delete", "query", "no_change"})


def canonical_arguments(tool_id: str, arguments: dict[str, Any]) -> dict[str, Any]:
    """Canonical semantic arguments; presentation labels are not identity."""
    def normalise(value: Any) -> Any:
        if isinstance(value, dict):
            return {
                str(key): normalise(item)
                for key, item in value.items()
                if key not in {"label", "provider_call_id", "call_id"}
            }
        if isinstance(value, list):
            return [normalise(item) for item in value]
        if isinstance(value, float):
            return round(value, 9)
        return value

    return normalise(dict(arguments or {}))


def operation_signature(tool_id: str, arguments: dict[str, Any]) -> str:
    body = json.dumps(
        {"tool_id": tool_id, "arguments": canonical_arguments(tool_id, arguments)},
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def _native_geometry_fingerprints(workspace: Any) -> dict[str, str]:
    """Fingerprint native geometry by id, ignoring collection order."""
    result: dict[str, str] = {}
    geometries = getattr(workspace, "geometries", None) or []
    for item in geometries:
        if not isinstance(item, dict):
            continue
        object_id = item.get("id")
        if object_id is None:
            continue
        body = json.dumps(item, sort_keys=True, ensure_ascii=False, default=str)
        result[str(object_id)] = hashlib.sha256(body.encode("utf-8")).hexdigest()
    return result


def _visible_identity_map(scene: Any) -> dict[str, str]:
    """Map every native geometry id to its visible owner identity.

    A native member aggregated into a logical object is not a top-level scene
    object.  Task records and consistency checks must use the same identity
    level, otherwise a successfully aggregated object looks missing.
    """
    result: dict[str, str] = {}
    for item in getattr(scene, "objects", []) or []:
        object_type = str(getattr(item, "object_type", "") or "")
        object_id = str(getattr(item, "object_id", "") or "")
        if not object_id:
            continue
        if object_type == "logical_object":
            result[object_id] = object_id
            for native_id in getattr(item, "native_geometry_ids", []) or []:
                result[str(native_id)] = object_id
        elif object_type == "geometry":
            result.setdefault(object_id, object_id)
    return result


def _object_fingerprints(scene: Any, workspace: Any) -> dict[str, str]:
    """A bounded, per-object state snapshot for idempotency checks."""
    native = _native_geometry_fingerprints(workspace)
    result: dict[str, str] = {}
    for item in getattr(scene, "objects", []) or []:
        object_id = str(getattr(item, "object_id", "") or "")
        if not object_id:
            continue
        native_ids = [
            str(value) for value in (getattr(item, "native_geometry_ids", []) or [])
        ]
        members = {key: native[key] for key in native_ids if key in native}
        payload = {
            "object_type": getattr(item, "object_type", None),
            "geometry_type": getattr(item, "geometry_type", None),
            "logical_object_id": getattr(item, "logical_object_id", None),
            "metadata": getattr(item, "metadata", None),
            "native_members": members,
        }
        body = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
        result[object_id] = hashlib.sha256(body.encode("utf-8")).hexdigest()
    return result


def _visible_object_ids(scene: Any) -> list[str]:
    """Top-level objects: logical objects plus ungrouped native geometries."""
    IDs: list[str] = []
    grouped_native: set[str] = set()
    for item in getattr(scene, "objects", []) or []:
        object_type = str(getattr(item, "object_type", "") or "")
        object_id = str(getattr(item, "object_id", "") or "")
        if not object_id:
            continue
        if object_type == "logical_object":
            IDs.append(object_id)
            grouped_native.update(
                str(value) for value in (getattr(item, "native_geometry_ids", []) or [])
            )
        elif object_type == "geometry":
            IDs.append(object_id)
    if any(
        str(getattr(item, "object_type", "") or "") == "logical_object"
        for item in getattr(scene, "objects", []) or []
    ):
        IDs = [
            item for item in IDs
            if item not in grouped_native
        ]
    return IDs


@dataclass
class TaskContract:
    task_id: str
    operation: str
    source_text: str
    source_occurrence: int | None
    quantity: int
    scope: str
    target_object_ids: list[str]
    text_span: list[int]
    binding: dict[str, Any] = field(default_factory=dict)

    def summary(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "operation": self.operation,
            "source_text": self.source_text,
            "source_occurrence": self.source_occurrence,
            "quantity": self.quantity,
            "scope": self.scope,
            "target_object_ids": list(self.target_object_ids),
            "text_span": list(self.text_span),
            "authority": self.binding.get("authority"),
        }


class TaskStateLedger:
    """Tracks model-declared tasks, never inferred natural-language semantics."""

    def __init__(self, user_text: str) -> None:
        self.user_text = str(user_text or "")
        self.contracts: dict[str, TaskContract] = {}
        self.operations: dict[str, dict[str, Any]] = {}
        self.completed_tasks: list[str] = []
        self.failed_tasks: list[str] = []
        self.remaining_tasks: list[str] = []
        self.last_operation_result: dict[str, Any] | None = None
        self.signature_hints: list[dict[str, Any]] = []
        self.diagnostics: list[dict[str, Any]] = []

    # ------------------------------------------------------------- contracts
    def register_contract(self, raw: Any, *, task_id: str | None = None) -> TaskContract:
        if not isinstance(raw, dict):
            raise ValueError("task contract must be an object")
        declared_id = raw.get("task_id")
        contract_id = str(task_id or declared_id or "")
        if not contract_id:
            raise ValueError("task contract requires task_id")
        if declared_id is not None and str(declared_id) != contract_id:
            raise ValueError("task contract task_id mismatch")
        operation = str(raw.get("operation") or raw.get("task_kind") or "")
        if operation not in _OPERATIONS:
            raise ValueError("task contract operation is invalid")
        source_text = raw.get("source_text")
        if not isinstance(source_text, str) or not source_text.strip():
            raise ValueError("task contract requires an exact source_text quote")
        occurrence = raw.get("source_occurrence")
        if occurrence is not None and (
            type(occurrence) is not int or occurrence < 0
        ):
            raise ValueError("source_occurrence must be a non-negative integer")
        quantity = raw.get("quantity", 1)
        if type(quantity) is not int or not 1 <= quantity <= 20:
            raise ValueError("quantity must be an integer between 1 and 20")
        scope = str(raw.get("scope") or "objects")
        if scope not in {"objects", "scene"}:
            raise ValueError("scope must be objects or scene")
        targets = raw.get("target_object_ids") or []
        if not isinstance(targets, list) or not all(isinstance(x, str) and x for x in targets):
            raise ValueError("target_object_ids must be a list of non-empty strings")
        if operation in {"modify", "delete"} and not targets:
            raise ValueError(f"{operation} contract requires target_object_ids")
        existing = self.contracts.get(contract_id)
        if existing is not None:
            candidate = {
                "operation": operation,
                "source_text": source_text,
                "source_occurrence": occurrence,
                "quantity": quantity,
                "scope": scope,
                "target_object_ids": [str(item) for item in targets],
            }
            current = {
                "operation": existing.operation,
                "source_text": existing.source_text,
                "source_occurrence": existing.source_occurrence,
                "quantity": existing.quantity,
                "scope": existing.scope,
                "target_object_ids": list(existing.target_object_ids),
            }
            if candidate != current:
                raise ValueError(
                    f"task identity conflict for {contract_id}: the same task_id "
                    "was registered with a different contract"
                )
            return existing
        try:
            binding = resolve_source(
                quote=source_text,
                user_text=self.user_text,
                history=[],
                source_kind="user",
                occurrence=occurrence,
            )
        except SourceResolutionError as error:
            raise ValueError(f"source binding rejected: {error.code}") from error
        contract = TaskContract(
            task_id=contract_id,
            operation=operation,
            source_text=source_text,
            source_occurrence=occurrence,
            quantity=quantity,
            scope=scope,
            target_object_ids=[str(item) for item in targets],
            text_span=list(binding["text_span"]),
            binding=binding,
        )
        self.contracts[contract_id] = contract
        return contract

    def require_contracts_for(self, task_ids: list[str]) -> list[str]:
        return [item for item in task_ids if item not in self.contracts]

    def get_contract(self, task_id: str | None) -> TaskContract | None:
        if not task_id:
            return None
        return self.contracts.get(str(task_id))

    # ------------------------------------------------------------ duplicate
    def is_construction(self, tool_id: str) -> bool:
        return str(tool_id).startswith("construct.")

    def check_duplicate(
        self,
        *,
        tool_id: str,
        arguments: dict[str, Any],
        task_id: str | None,
        scene: Any,
        workspace: Any = None,
    ) -> dict[str, Any] | None:
        if not self.is_construction(tool_id):
            return None
        signature = operation_signature(tool_id, arguments)
        contract = self.get_contract(task_id)
        if contract is None:
            # A signature is only a hint.  Without an explicit logical task
            # identity the server must not claim that two calls are the same.
            self._note_signature_hint(signature, tool_id, task_id)
            return None
        record = self.operations.get(contract.task_id)
        if record is None:
            self._note_signature_hint(signature, tool_id, task_id)
            return None
        if record.get("signature") != signature:
            return {
                "status": "task_identity_conflict",
                "observation": "task_identity_conflict",
                "error_code": "TASK_IDENTITY_CONFLICT",
                "task_id": contract.task_id,
                "idempotent_replay": False,
                "executed": False,
                "existing_object_ids": list(record.get("object_ids") or []),
                "message": (
                    "The same logical task id was submitted with different "
                    "operation parameters. The new operation was not executed."
                ),
            }
        if int(record.get("count") or 0) < contract.quantity:
            return None
        stale = self._stale_reason(record, scene, workspace)
        if stale:
            self.diagnostics.append({
                "diagnostic": "STALE_OPERATION_RECORD",
                "task_id": contract.task_id,
                "reason": stale,
            })
            return None
        return {
            "status": "duplicate_detected",
            "observation": "duplicate_construction",
            "error_code": "DUPLICATE_CONSTRUCTION",
            "task_id": contract.task_id,
            "tool_id": tool_id,
            "idempotent_replay": True,
            "executed": False,
            "existing_object_ids": list(record.get("object_ids") or []),
            "existing_task_ids": [contract.task_id],
            "declared_quantity": contract.quantity,
            "observed_count": int(record.get("count") or 0),
            "candidate_revision": getattr(scene, "candidate_revision", None),
            "geometry_hash": getattr(scene, "geometry_hash", None),
            "message": (
                "The declared logical operation already completed and its "
                "objects are still present. No new object was created."
            ),
        }

    def _note_signature_hint(self, signature: str, tool_id: str, task_id: str | None) -> None:
        for record in self.operations.values():
            if record.get("signature") == signature and record.get("task_id") != task_id:
                hint = {
                    "diagnostic": "POSSIBLE_DUPLICATE_SIGNATURE",
                    "tool_id": tool_id,
                    "task_id": task_id,
                    "existing_task_id": record.get("task_id"),
                    "executed": True,
                }
                if hint not in self.signature_hints:
                    self.signature_hints.append(hint)
                return

    def _stale_reason(self, record: dict[str, Any], scene: Any, workspace: Any) -> str | None:
        live_fingerprints = _object_fingerprints(scene, workspace)
        for object_id in record.get("object_ids") or []:
            if object_id not in live_fingerprints:
                return f"object {object_id} no longer exists"
            if live_fingerprints[object_id] != (
                record.get("object_fingerprints") or {}
            ).get(object_id):
                return f"object {object_id} changed after the recorded operation"
        return None

    def record(
        self,
        *,
        tool_id: str,
        arguments: dict[str, Any],
        task_id: str | None,
        result: dict[str, Any],
        scene: Any,
        workspace: Any = None,
    ) -> None:
        contract = self.get_contract(task_id)
        if contract is None:
            return
        signature = operation_signature(tool_id, arguments)
        record = self.operations.setdefault(contract.task_id, {
            "task_id": contract.task_id,
            "signature": signature,
            "tool_id": tool_id,
            "object_ids": [],
            "object_fingerprints": {},
            "count": 0,
        })
        record["count"] = int(record.get("count") or 0) + 1
        payload = result.get("result") if isinstance(result, dict) else {}
        ids: list[str] = []
        if isinstance(payload, dict):
            ids = [str(item) for item in payload.get("geometry_ids") or []]
            if not ids and payload.get("geometry_id") is not None:
                ids = [str(payload["geometry_id"])]
            if not ids and payload.get("logical_object_id") is not None:
                ids = [str(payload["logical_object_id"])]
        fingerprints = _object_fingerprints(scene, workspace)
        identity = _visible_identity_map(scene)
        for object_id in ids:
            visible_id = identity.get(object_id, object_id)
            if visible_id not in record["object_ids"]:
                record["object_ids"].append(visible_id)
            if visible_id in fingerprints:
                record["object_fingerprints"][visible_id] = fingerprints[visible_id]
        record["last_revision"] = getattr(scene, "candidate_revision", None)
        record["last_geometry_hash"] = getattr(scene, "geometry_hash", None)
        self.last_operation_result = {
            "tool_id": tool_id,
            "task_id": contract.task_id,
            "signature": signature,
            "object_ids": list(record["object_ids"]),
            "status": "executed",
        }

    def set_base_scene(self, scene: Any) -> None:
        self.base_object_ids = set(_visible_object_ids(scene))

    # ----------------------------------------------------------- completion
    def consistency_issues(self, scene: Any, workspace: Any = None) -> list[str]:
        """Check only model-declared, source-bound contracts."""
        issues: list[str] = []
        visible = _visible_object_ids(scene)
        live = set(visible)
        fingerprints = _object_fingerprints(scene, workspace)
        for contract in self.contracts.values():
            record = self.operations.get(contract.task_id)
            if contract.operation == "create":
                if contract.scope == "scene":
                    observed = len(visible)
                else:
                    observed = sum(
                        1 for object_id in (record or {}).get("object_ids", [])
                        if object_id in live
                    )
                expected = contract.quantity
                if observed != expected:
                    issues.append(
                        "AIM_OBJECT_CARDINALITY_MISMATCH: declared task "
                        f"{contract.task_id} expects {expected} object(s); "
                        f"scene contains {observed} live object(s) from that task"
                    )
                if record:
                    for object_id in record.get("object_ids", []):
                        if object_id not in live:
                            issues.append(
                                f"AIM_OBJECT_MISSING: task {contract.task_id} "
                                f"produced object {object_id} which is no longer present"
                            )
                        elif (
                            object_id in fingerprints
                            and object_id in record.get("object_fingerprints", {})
                            and fingerprints[object_id]
                            != record["object_fingerprints"][object_id]
                        ):
                            issues.append(
                                f"AIM_OBJECT_CHANGED: task {contract.task_id} "
                                f"produced object {object_id} which changed afterwards"
                            )
            elif contract.operation == "modify":
                missing = [item for item in contract.target_object_ids if item not in live]
                if missing:
                    issues.append(
                        f"AIM_TARGET_MISSING: modify task {contract.task_id} "
                        f"lost target object(s) {missing}"
                    )
            elif contract.operation == "delete":
                remaining = [item for item in contract.target_object_ids if item in live]
                if remaining:
                    issues.append(
                        f"AIM_DELETE_INCOMPLETE: delete task {contract.task_id} "
                        f"left object(s) {remaining}"
                    )
        return issues

    def summary(self) -> dict[str, Any]:
        return {
            "schema": _SCHEMA,
            "contracts": [item.summary() for item in self.contracts.values()],
            "completed_tasks": list(self.completed_tasks),
            "failed_tasks": list(self.failed_tasks),
            "remaining_tasks": list(self.remaining_tasks),
            "operations": [
                {
                    "task_id": item["task_id"],
                    "signature": item["signature"],
                    "tool_id": item["tool_id"],
                    "object_ids": list(item["object_ids"]),
                    "count": item["count"],
                }
                for item in self.operations.values()
            ],
            "signature_hints": list(self.signature_hints),
            "diagnostics": list(self.diagnostics),
            "last_operation_result": self.last_operation_result,
        }


__all__ = [
    "TaskContract",
    "TaskStateLedger",
    "canonical_arguments",
    "operation_signature",
]
