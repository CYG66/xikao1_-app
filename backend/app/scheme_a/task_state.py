"""Deterministic task-state and construction idempotency for A3.

A provider call id is not a logical operation identity: a model can retry the
same construction under a new id.  This ledger keys successful constructions by
canonical tool arguments and reports the real existing objects instead of
silently adding another entity.

Explicit user multiplicity is honoured.  Counts are parsed from generic Chinese
and English quantity wording; no case-specific rule is used.
"""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any

_SCHEMA = "cad.a3-task-state.v1"
_CN_NUMBERS = {
    "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5,
    "六": 6, "七": 7, "八": 8, "九": 9, "十": 10,
}
_EN_NUMBERS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
}
_COUNT_RE = re.compile(
    r"(\d+|[一二两三四五六七八九十]+)\s*(?:个|条|根|段|份|处|只|张)"
)
_EN_COUNT_RE = re.compile(
    r"\b(\d+|one|two|three|four|five|six|seven|eight|nine|ten)\s+"
    r"(?:identical\s+)?(?:lines?|circles?|rectangles?|objects?|copies?)\b",
    re.IGNORECASE,
)
_SHAPE_TYPES = {
    "直线": "line", "线段": "line", "线": "line", "line": "line", "lines": "line",
    "圆": "circle", "circle": "circle", "circles": "circle",
    "矩形": "rectangle", "长方形": "rectangle", "rectangle": "rectangle",
    "椭圆": "ellipse", "ellipse": "ellipse",
    "圆弧": "arc", "弧": "arc", "arc": "arc",
    "多边形": "polyline", "折线": "polyline", "polyline": "polyline",
}
_CONSTRUCTION_RE = re.compile(r"画|绘制|创建|新建|添加|构造|draw|create|construct|add", re.IGNORECASE)
_MULTIPLICITY_RE = re.compile(
    r"相同|同样|重复|复制|阵列|重合|再画|再来|再加|再建|"
    r"identical|duplicate|copy|array|repeat|overlap",
    re.IGNORECASE,
)


def _count_before(prefix: str) -> int | None:
    """A count only when a measure word (or English noun adjacency) binds it."""
    matches = list(re.finditer(
        r"(\d+|[一二两三四五六七八九十]+)\s*(?:个|条|根|段|张|只)",
        prefix,
    ))
    if matches:
        value = _cn_number(matches[-1].group(1))
        if value:
            return value
    english = re.search(
        r"\b(\d+|one|two|three|four|five|six|seven|eight|nine|ten)\s+"
        r"(?:identical\s+)?$",
        prefix,
        re.IGNORECASE,
    )
    if english:
        token = english.group(1).lower()
        return int(token) if token.isdigit() else _EN_NUMBERS.get(token)
    return None


def requested_shape_counts(user_text: str) -> dict[str, int]:
    """Counts explicitly attached to a shape noun, e.g. 一条直线 / two circles."""
    text = str(user_text or "")
    results: dict[str, int] = {}
    consumed: list[tuple[int, int]] = []
    for noun in sorted(_SHAPE_TYPES, key=len, reverse=True):
        geometry_type = _SHAPE_TYPES[noun]
        for match in re.finditer(re.escape(noun), text, re.IGNORECASE):
            if any(start <= match.start() < end for start, end in consumed):
                continue
            consumed.append((match.start(), match.end()))
            count = _count_before(text[max(0, match.start() - 24):match.start()])
            if count:
                results[geometry_type] = max(results.get(geometry_type, 0), count)
    return results


def _cn_number(token: str) -> int | None:
    if token.isdigit():
        return int(token)
    if token in _CN_NUMBERS:
        return _CN_NUMBERS[token]
    if token.startswith("十") and len(token) == 1:
        return 10
    if len(token) == 2 and token[0] == "十":
        return 10 + _CN_NUMBERS.get(token[1], 0)
    if len(token) == 2 and token[1] == "十":
        return _CN_NUMBERS.get(token[0], 0) * 10
    return None


def requested_multiplicity(user_text: str) -> dict[str, Any]:
    """Return the deterministic multiplicity allowance for a request."""
    text = str(user_text or "")
    explicit = bool(_MULTIPLICITY_RE.search(text))
    counts: list[int] = []
    for match in _COUNT_RE.finditer(text):
        value = _cn_number(match.group(1))
        if value:
            counts.append(value)
    for match in _EN_COUNT_RE.finditer(text):
        token = match.group(1).lower()
        value = int(token) if token.isdigit() else _EN_NUMBERS.get(token)
        if value:
            counts.append(value)
    count = max(counts) if counts else (2 if explicit else 1)
    if count < 1:
        count = 1
    return {
        "explicit": explicit or count > 1,
        "count": count,
        "source": "deterministic_text_scan",
    }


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


class TaskStateLedger:
    """Tracks logical operations, not provider call ids."""

    def __init__(self, user_text: str) -> None:
        self.user_text = str(user_text or "")
        self.multiplicity = requested_multiplicity(self.user_text)
        self.operations: dict[str, dict[str, Any]] = {}
        self.completed_tasks: list[str] = []
        self.failed_tasks: list[str] = []
        self.remaining_tasks: list[str] = []
        self.task_goals: list[dict[str, Any]] = []
        self.base_counts: dict[str, int] = {}
        self.base_logical_counts: dict[str, int] = {}
        self.last_operation_result: dict[str, Any] | None = None

    def is_construction(self, tool_id: str) -> bool:
        return str(tool_id).startswith("construct.")

    def check_duplicate(
        self,
        *,
        tool_id: str,
        arguments: dict[str, Any],
        task_id: str | None,
        scene: Any,
    ) -> dict[str, Any] | None:
        if not self.is_construction(tool_id):
            return None
        signature = operation_signature(tool_id, arguments)
        record = self.operations.get(signature)
        allowed = max(1, int(self.multiplicity["count"]))
        if record is None:
            return None
        if int(record.get("count") or 0) < allowed:
            return None
        return {
            "status": "duplicate_detected",
            "observation": "duplicate_construction",
            "error_code": "DUPLICATE_CONSTRUCTION",
            "task_id": task_id,
            "tool_id": tool_id,
            "idempotent_replay": True,
            "executed": False,
            "existing_object_ids": list(record.get("object_ids") or []),
            "existing_task_ids": list(record.get("task_ids") or []),
            "allowed_by_user_count": allowed,
            "observed_count": int(record.get("count") or 0),
            "candidate_revision": getattr(scene, "candidate_revision", None),
            "geometry_hash": getattr(scene, "geometry_hash", None),
            "message": (
                "An equivalent construction already exists. No new object was "
                "created. Use the existing object ids, or choose a different "
                "legal operation if the user explicitly requested another object."
            ),
        }

    def record(
        self,
        *,
        tool_id: str,
        arguments: dict[str, Any],
        task_id: str | None,
        result: dict[str, Any],
        scene: Any,
    ) -> None:
        signature = operation_signature(tool_id, arguments)
        record = self.operations.setdefault(signature, {
            "signature": signature,
            "tool_id": tool_id,
            "task_ids": [],
            "object_ids": [],
            "count": 0,
        })
        record["count"] = int(record.get("count") or 0) + 1
        if task_id and task_id not in record["task_ids"]:
            record["task_ids"].append(task_id)
        payload = result.get("result") if isinstance(result, dict) else {}
        ids = []
        if isinstance(payload, dict):
            ids = [str(item) for item in payload.get("geometry_ids") or []]
            if not ids and payload.get("geometry_id") is not None:
                ids = [str(payload["geometry_id"])]
        for object_id in ids:
            if object_id not in record["object_ids"]:
                record["object_ids"].append(object_id)
        record["last_revision"] = getattr(scene, "candidate_revision", None)
        record["last_geometry_hash"] = getattr(scene, "geometry_hash", None)
        self.last_operation_result = {
            "tool_id": tool_id,
            "task_id": task_id,
            "signature": signature,
            "object_ids": list(record["object_ids"]),
            "status": "executed",
        }

    def set_base_scene(self, scene: Any) -> None:
        self.base_counts = {}
        self.base_logical_counts = {}
        for item in getattr(scene, "objects", []) or []:
            geometry_type = str(getattr(item, "geometry_type", "") or "")
            if not geometry_type:
                continue
            if str(getattr(item, "object_type", "geometry")) == "geometry":
                self.base_counts[geometry_type] = self.base_counts.get(geometry_type, 0) + 1
            elif str(getattr(item, "object_type", "")) == "logical_object":
                self.base_logical_counts[geometry_type] = (
                    self.base_logical_counts.get(geometry_type, 0) + 1
                )

    def consistency_issues(self, scene: Any) -> list[str]:
        """Deterministic check of aims the model itself established against scene facts."""
        issues: list[str] = []
        goals = [goal for goal in self.task_goals if str(goal.get("kind") or "") == "construct"]
        if not goals and not _CONSTRUCTION_RE.search(self.user_text):
            return issues
        expected = requested_shape_counts(self.user_text)
        if not expected:
            return issues
        native: dict[str, int] = {}
        logical: dict[str, int] = {}
        for item in getattr(scene, "objects", []) or []:
            geometry_type = str(getattr(item, "geometry_type", "") or "")
            if not geometry_type:
                continue
            object_type = str(getattr(item, "object_type", "geometry"))
            if object_type == "geometry":
                native[geometry_type] = native.get(geometry_type, 0) + 1
            elif object_type == "logical_object":
                logical[geometry_type] = logical.get(geometry_type, 0) + 1
        for geometry_type, count in expected.items():
            # Composite shapes (e.g. a rectangle) have one native polyline and
            # one logical object of the requested type.  Counting both would
            # double the same user-visible object.
            observed = max(
                native.get(geometry_type, 0), logical.get(geometry_type, 0)
            )
            if observed != count:
                issues.append(
                    f"AIM_OBJECT_CARDINALITY_MISMATCH: user asked for {count} "
                    f"{geometry_type} object(s); scene contains {observed}"
                )
        return issues

    def summary(self) -> dict[str, Any]:
        return {
            "schema": _SCHEMA,
            "user_multiplicity": dict(self.multiplicity),
            "completed_tasks": list(self.completed_tasks),
            "failed_tasks": list(self.failed_tasks),
            "remaining_tasks": list(self.remaining_tasks),
            "operations": [
                {
                    "signature": item["signature"],
                    "tool_id": item["tool_id"],
                    "task_ids": list(item["task_ids"]),
                    "object_ids": list(item["object_ids"]),
                    "count": item["count"],
                }
                for item in self.operations.values()
            ],
            "last_operation_result": self.last_operation_result,
        }


__all__ = [
    "TaskStateLedger",
    "canonical_arguments",
    "operation_signature",
    "requested_multiplicity",
]
