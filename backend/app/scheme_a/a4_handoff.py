"""Trusted server-side acceptance handoff for A4 -> A5.

An A4 JSON document is diagnostic output, not a transaction authority.  Only a
reference minted here can be resolved by the A5 coordinator, and resolution
re-checks the live candidate, the request/context fingerprint and the
deterministic plan status.  The stored objects are server-owned copies of the
existing ``AcceptancePlan`` and ``EvidenceLedger``; this module does not create
a second CAD database.
"""
from __future__ import annotations

import hashlib
import json
import secrets
from copy import deepcopy
from dataclasses import dataclass
from typing import Any

from .contracts import AcceptancePlan, utc_now_iso
from .evidence import EvidenceLedger


class AcceptanceReferenceError(LookupError):
    """Unknown, forged, expired or context-mismatched acceptance reference."""


class StaleAcceptanceReference(AcceptanceReferenceError):
    """The candidate, plan or context changed after verification."""


def _fingerprint(project_id: str, request: str, history, selected, base_version, base_hash, candidate_ref: str) -> str:
    payload = {
        "project_id": project_id,
        "original_request": request,
        "history": list(history),
        "selected": list(selected),
        "base_version_id": base_version,
        "base_geometry_hash": base_hash,
        "candidate_ref": candidate_ref,
    }
    return hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()


@dataclass(frozen=True)
class AcceptanceSession:
    reference: str
    project_id: str
    original_request: str
    history_requirements: tuple[str, ...]
    selected_object_ids: tuple[str, ...]
    base_version_id: str | None
    base_geometry_hash: str
    candidate_ref: str
    candidate_id: str
    candidate_revision: int
    scene_version: str
    geometry_hash: str
    plan: AcceptancePlan
    ledger: EvidenceLedger
    status: str
    reason: str
    coverage: dict[str, Any]
    obligations: tuple[dict[str, Any], ...]
    unsupported: tuple[dict[str, Any], ...]
    full_task_verified: bool
    extracted_all_verified: bool
    context_fingerprint: str
    created_at: str

    @property
    def complete(self) -> bool:
        return (
            self.status == "verified"
            and self.full_task_verified
            and self.coverage.get("status") == "complete"
            and not self.unsupported
            and all(
                item.get("status") == "verified" for item in self.obligations
            )
        )

    def summary(self) -> dict[str, Any]:
        return {
            "reference": self.reference,
            "project_id": self.project_id,
            "candidate_ref": self.candidate_ref,
            "candidate_id": self.candidate_id,
            "candidate_revision": self.candidate_revision,
            "scene_version": self.scene_version,
            "geometry_hash": self.geometry_hash,
            "status": self.status,
            "coverage_status": self.coverage.get("status"),
            "full_task_verified": self.full_task_verified,
            "extracted_all_verified": self.extracted_all_verified,
            "unsupported_count": len(self.unsupported),
            "context_fingerprint": self.context_fingerprint,
            "created_at": self.created_at,
        }


@dataclass
class TrustedAcceptance:
    session: AcceptanceSession

    def plan(self) -> AcceptancePlan:
        return deepcopy(self.session.plan)

    def ledger(self) -> EvidenceLedger:
        return self.session.ledger


class TrustedAcceptanceRegistry:
    """Lifecycle owner for verified/failed A4 acceptance results."""

    def __init__(self) -> None:
        self._entries: dict[str, AcceptanceSession] = {}

    def register(
        self,
        *,
        candidate_ref: str,
        project_id: str,
        original_request: str,
        history_requirements,
        selected_object_ids,
        base_version_id,
        base_geometry_hash,
        candidate_id: str,
        candidate_revision: int,
        scene_version: str,
        geometry_hash: str,
        plan: AcceptancePlan,
        ledger: EvidenceLedger | None,
        status: str,
        reason: str,
        coverage: dict[str, Any],
        obligations: list[dict[str, Any]],
        unsupported: list[dict[str, Any]],
        full_task_verified: bool,
        extracted_all_verified: bool,
    ) -> str:
        if ledger is None:
            raise AcceptanceReferenceError("acceptance handoff needs the independent evidence ledger")
        reference = f"accref:{secrets.token_urlsafe(32)}"
        history = tuple(str(item) for item in history_requirements)
        selected = tuple(str(item) for item in selected_object_ids)
        fingerprint = _fingerprint(
            project_id, original_request, history, selected,
            base_version_id, base_geometry_hash, candidate_ref,
        )
        session = AcceptanceSession(
            reference=reference,
            project_id=project_id,
            original_request=original_request,
            history_requirements=history,
            selected_object_ids=selected,
            base_version_id=base_version_id,
            base_geometry_hash=base_geometry_hash,
            candidate_ref=candidate_ref,
            candidate_id=candidate_id,
            candidate_revision=candidate_revision,
            scene_version=scene_version,
            geometry_hash=geometry_hash,
            plan=plan,
            ledger=ledger,
            status=status,
            reason=reason,
            coverage=deepcopy(coverage),
            obligations=tuple(deepcopy(obligations)),
            unsupported=tuple(deepcopy(unsupported)),
            full_task_verified=bool(full_task_verified),
            extracted_all_verified=bool(extracted_all_verified),
            context_fingerprint=fingerprint,
            created_at=utc_now_iso(),
        )
        self._entries[reference] = session
        return reference

    def read(
        self,
        reference: str,
        *,
        project_id: str | None = None,
        expected_request: str | None = None,
        expected_history=None,
        expected_selected=None,
        expected_base_version_id: str | None = None,
        candidate_registry: Any | None = None,
    ) -> TrustedAcceptance:
        session = self._entries.get(str(reference))
        if session is None:
            raise AcceptanceReferenceError("unknown or expired acceptance reference")
        if project_id is not None and session.project_id != project_id:
            raise AcceptanceReferenceError("acceptance reference belongs to another project")
        if expected_request is not None and session.original_request != expected_request:
            raise AcceptanceReferenceError("acceptance reference belongs to another request")
        if expected_history is not None:
            if tuple(str(item) for item in expected_history) != session.history_requirements:
                raise StaleAcceptanceReference("acceptance history context changed")
        if expected_selected is not None:
            if tuple(str(item) for item in expected_selected) != session.selected_object_ids:
                raise StaleAcceptanceReference("acceptance selection context changed")
        if (
            expected_base_version_id is not None
            and str(expected_base_version_id) != str(session.base_version_id)
        ):
            raise StaleAcceptanceReference("acceptance base version changed")
        if candidate_registry is not None:
            try:
                candidate = candidate_registry.read(
                    session.candidate_ref,
                    project_id=session.project_id,
                    expected_request=session.original_request,
                )
            except Exception as exc:
                raise StaleAcceptanceReference(
                    f"acceptance candidate is stale or unavailable: {exc}"
                ) from exc
            live = candidate.session
            if (
                live.candidate_id != session.candidate_id
                or live.candidate_revision != session.candidate_revision
                or live.scene_version != session.scene_version
                or live.geometry_hash != session.geometry_hash
                or live.base_version_id != session.base_version_id
                or live.base_geometry_hash != session.base_geometry_hash
            ):
                raise StaleAcceptanceReference(
                    "candidate identity or geometry changed after acceptance"
                )
        return TrustedAcceptance(session=session)

    def require_complete(
        self,
        reference: str,
        *,
        project_id: str,
        expected_request: str,
        expected_history=None,
        expected_selected=None,
        expected_base_version_id: str | None = None,
        candidate_registry: Any,
    ) -> TrustedAcceptance:
        trusted = self.read(
            reference,
            project_id=project_id,
            expected_request=expected_request,
            expected_history=expected_history,
            expected_selected=expected_selected,
            expected_base_version_id=expected_base_version_id,
            candidate_registry=candidate_registry,
        )
        session = trusted.session
        if session.status != "verified":
            raise AcceptanceReferenceError(
                f"acceptance is not verified: {session.status} ({session.reason})"
            )
        if not session.full_task_verified or session.coverage.get("status") != "complete":
            raise AcceptanceReferenceError(
                "extracted obligations passed, but complete request coverage is not proven"
            )
        if session.unsupported:
            raise AcceptanceReferenceError("acceptance contains unsupported obligations")
        if any(item.get("status") != "verified" for item in session.obligations):
            raise AcceptanceReferenceError("acceptance contains unverified or failed obligations")
        return trusted

    def invalidate(self, reference: str) -> None:
        self._entries.pop(str(reference), None)

    def __len__(self) -> int:
        return len(self._entries)


__all__ = [
    "AcceptanceReferenceError",
    "AcceptanceSession",
    "StaleAcceptanceReference",
    "TrustedAcceptance",
    "TrustedAcceptanceRegistry",
]
