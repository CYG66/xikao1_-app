"""Cross-round obligation ledger for the A5 dual-agent loop.

The verifier result is evidence for one revision, not a replacement for the
requirements already established in earlier repairs.  This ledger keeps every
obligation it has seen, including failed, unverified and unsupported ones, and
rejects a later revision that silently drops, re-binds, weakens or downgrades
one of them.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


def _number(value: Any) -> float | None:
    try:
        return round(float(value), 9)
    except (TypeError, ValueError):
        return None


def _tuple(values: Any) -> tuple[str, ...]:
    return tuple(str(value) for value in (values or []))


def obligation_identity(item: dict[str, Any]) -> dict[str, Any]:
    """Identity fields that must remain stable across repair rounds."""
    return {
        "requirement_id": str(item.get("requirement_id") or ""),
        "source_kind": str(item.get("source_kind") or item.get("source") or "user"),
        "source_text": str(item.get("source_text") or "").strip(),
        "object_ids": _tuple(item.get("object_ids")),
        "property": str(item.get("property") or ""),
        "expected_value": _number(item.get("expected_value", item.get("expected"))),
        "unit": str(item.get("unit") or ""),
        "tolerance": _number(item.get("tolerance_mm", item.get("tolerance"))),
        "constraint_id": str(item.get("constraint_id") or ""),
        "relation": str(item.get("relation") or ""),
    }


def _identity_key(identity: dict[str, Any]) -> tuple:
    return (
        identity["requirement_id"],
        identity["source_kind"],
        identity["source_text"],
        identity["object_ids"],
        identity["property"],
        identity["expected_value"],
        identity["unit"],
        identity["tolerance"],
        identity["constraint_id"],
        identity["relation"],
    )


@dataclass
class ObligationRecord:
    identity: dict[str, Any]
    status: str
    first_seen_round: int
    last_seen_round: int
    history: list[dict[str, Any]] = field(default_factory=list)

    @property
    def key(self) -> tuple:
        return _identity_key(self.identity)

    @property
    def requirement_id(self) -> str:
        return self.identity["requirement_id"]

    def snapshot(self) -> dict[str, Any]:
        return {
            **self.identity,
            "status": self.status,
            "first_seen_round": self.first_seen_round,
            "last_seen_round": self.last_seen_round,
            "history": list(self.history),
        }


class ObligationLedger:
    """Monotonic, cross-revision obligation memory."""

    def __init__(self) -> None:
        self._records: dict[str, ObligationRecord] = {}
        self.round = 0

    def all(self) -> list[dict[str, Any]]:
        return [item.snapshot() for item in self._records.values()]

    def check(self, result: dict[str, Any]) -> list[dict[str, Any]]:
        """Compare the new verifier result with every prior obligation.

        Corrections are not silently accepted: a changed identity, a weaker
        tolerance, a missing obligation or a downgraded pass is returned as a
        structured violation for the repair gate.
        """
        current = self._current_by_id(result)
        violations: list[dict[str, Any]] = []
        for requirement_id, previous in self._records.items():
            present = current.get(requirement_id)
            if present is None:
                violations.append(self._violation(
                    "missing_obligation", previous,
                    "previous obligation is absent from the new verifier result",
                ))
                continue
            new_identity = obligation_identity(present)
            changed = [
                key for key in new_identity
                if new_identity[key] != previous.identity.get(key)
            ]
            if changed:
                old_tolerance = previous.identity.get("tolerance")
                new_tolerance = new_identity.get("tolerance")
                if (
                    set(changed) == {"tolerance"}
                    and old_tolerance is not None
                    and new_tolerance is not None
                    and float(new_tolerance) > float(old_tolerance) + 1e-12
                ):
                    violations.append(self._violation(
                        "tolerance_relaxed", previous,
                        "new round widened the previously established tolerance",
                        current=new_identity,
                    ))
                else:
                    violations.append(self._violation(
                        "obligation_identity_changed", previous,
                        "requirement_id was re-bound to a different source, object, "
                        "property, target, unit, tolerance or relation",
                        current=new_identity,
                    ))
                    continue
            if previous.status == "verified" and str(present.get("status")) != "verified":
                violations.append(self._violation(
                    "verified_obligation_regressed", previous,
                    "a previously verified obligation is no longer verified",
                    current=new_identity,
                ))
            if previous.status == "failed" and str(present.get("status")) in {
                "unverified", "unsupported", "pending", "unknown",
            }:
                violations.append(self._violation(
                    "failed_obligation_downgraded", previous,
                    "a failed obligation was replaced by a weaker unresolved status",
                    current=new_identity,
                ))
            if previous.status == "unsupported" and str(present.get("status")) != "unsupported":
                violations.append(self._violation(
                    "unsupported_obligation_changed", previous,
                    "an unsupported obligation disappeared or changed status without "
                    "independent correction evidence",
                    current=new_identity,
                ))
        return violations

    def merge(self, result: dict[str, Any], *, round_number: int | None = None) -> None:
        if round_number is not None:
            self.round = int(round_number)
        current = self._current_by_id(result)
        for requirement_id, item in current.items():
            identity = obligation_identity(item)
            status = str(item.get("status") or "unverified")
            previous = self._records.get(requirement_id)
            if previous is None:
                self._records[requirement_id] = ObligationRecord(
                    identity=identity,
                    status=status,
                    first_seen_round=self.round,
                    last_seen_round=self.round,
                    history=[{
                        "round": self.round,
                        "status": status,
                        "identity": identity,
                    }],
                )
                continue
            if _identity_key(identity) != previous.key:
                # Never overwrite the authoritative identity with a blocked
                # re-binding.  Keep both the old record and an audit note.
                previous.history.append({
                    "round": self.round,
                    "status": "identity_change_rejected",
                    "identity": identity,
                })
                continue
            previous.status = status
            previous.last_seen_round = self.round
            previous.history.append({
                "round": self.round,
                "status": status,
                "identity": identity,
            })

    def _current_by_id(self, result: dict[str, Any]) -> dict[str, dict[str, Any]]:
        current: dict[str, dict[str, Any]] = {}
        for item in result.get("requirements") or []:
            if isinstance(item, dict):
                rid = str(item.get("requirement_id") or "")
                if rid:
                    current[rid] = item
        for item in result.get("unsupported_obligations") or []:
            if isinstance(item, dict):
                rid = str(item.get("requirement_id") or "")
                if rid and rid not in current:
                    current[rid] = item
        return current

    @staticmethod
    def _violation(
        kind: str,
        previous: ObligationRecord,
        reason: str,
        *,
        current: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        return {
            "kind": kind,
            "requirement_id": previous.requirement_id,
            "reason": reason,
            "previous": previous.snapshot(),
            "current": current,
            "requires_repair": True,
            "automatic_correction_allowed": False,
        }


def obligation_feedback(violations: list[dict[str, Any]], request) -> dict[str, Any]:
    requirements = []
    for item in violations:
        previous = item.get("previous") or {}
        requirements.append({
            "requirement_id": previous.get("requirement_id"),
            "original_requirement": previous.get("source_text"),
            "source_kind": previous.get("source_kind"),
            "target_object_ids": list(previous.get("object_ids") or []),
            "property": previous.get("property"),
            "expected_value": previous.get("expected_value"),
            "unit": previous.get("unit"),
            "tolerance": previous.get("tolerance"),
            "failure_category": item.get("kind"),
            "violation": item.get("reason"),
            "candidate_revision": None,
            "allowed_scope": {
                "modify_object_ids": list(previous.get("object_ids") or []),
                "must_not_modify_object_ids": list(getattr(request, "protected_object_ids", ()) or ()),
            },
            "must_protect_object_ids": list(getattr(request, "protected_object_ids", ()) or ()),
        })
    return {
        "schema": "cad.a5-repair-feedback.v1",
        "category": "obligation_ledger_violation",
        "reason": "repair changed or dropped a previously established obligation",
        "requirements": requirements,
        "violations": violations,
        "missing_obligation_ids": [
            item["requirement_id"] for item in violations
            if item.get("kind") == "missing_obligation"
        ],
        "must_protect_object_ids": list(getattr(request, "protected_object_ids", ()) or ()),
        "repair_round_limit": 2,
    }


__all__ = [
    "ObligationLedger",
    "ObligationRecord",
    "obligation_feedback",
    "obligation_identity",
]
