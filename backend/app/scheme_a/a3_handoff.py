"""Trusted, server-owned candidate handoff for A3 -> A4.

The generator result is a diagnostic envelope.  It is not authority.  Only a
reference minted by :class:`TrustedCandidateRegistry` can be resolved, and the
registry returns the frozen candidate geometry, the original request and the
attested evidence ledger that belong to that exact revision.

This module intentionally keeps no second drawing database: the session is a
read-only snapshot derived from the existing ``CandidateWorkspace``.  The live
workspace reference is retained only long enough to prove that the candidate was
not changed or replaced after registration.
"""
from __future__ import annotations

import secrets
from copy import deepcopy
from dataclasses import dataclass
from typing import Any

from .contracts import SceneContext, utc_now_iso
from .evidence import EvidenceLedger
from .scene import SceneContextService
from .workspace import CandidateWorkspace


class CandidateReferenceError(LookupError):
    """The supplied reference is unknown, forged or outside its scope."""


class StaleCandidateReference(CandidateReferenceError):
    """The candidate revision, geometry or evidence no longer matches."""


@dataclass(frozen=True)
class CandidateSession:
    """Frozen server-side view of one generated candidate."""

    reference: str
    project_id: str
    original_request: str
    request_version_id: str | None
    base_version_id: str | None
    base_geometry_hash: str
    candidate_id: str
    candidate_revision: int
    scene_version: str
    geometry_hash: str
    geometries: tuple[dict[str, Any], ...]
    logical_objects: tuple[dict[str, Any], ...]
    topology: dict[str, Any]
    construction_record: dict[str, Any]
    operations: tuple[dict[str, Any], ...]
    effective_requirements: dict[str, Any]
    selected_object_ids: tuple[str, ...]
    created_at: str

    def bundle(self) -> dict[str, Any]:
        return {
            "project_id": self.project_id,
            "version_id": self.scene_version,
            "geometries": deepcopy(list(self.geometries)),
            "logical_objects": deepcopy(list(self.logical_objects)),
            "topology": deepcopy(self.topology),
            "construction_record": deepcopy(self.construction_record),
        }

    def scene(self, service: SceneContextService) -> SceneContext:
        return service.context_from_bundle(
            project_id=self.project_id,
            version_id=self.scene_version,
            geometries=deepcopy(list(self.geometries)),
            logical_objects=deepcopy(list(self.logical_objects)),
            candidate_id=self.candidate_id,
            candidate_revision=self.candidate_revision,
            native_version_id=self.base_version_id,
            candidate_state="draft",
            selected_object_ids=list(self.selected_object_ids),
            effective_requirements=deepcopy(self.effective_requirements),
            construction_record=deepcopy(self.construction_record),
        )


@dataclass
class TrustedCandidate:
    """What A4 may consume.  The reference, not a JSON field, is authority."""

    session: CandidateSession
    ledger: EvidenceLedger
    _workspace: CandidateWorkspace | None = None

    def view(self, service: SceneContextService) -> "ReadOnlyCandidateView":
        return ReadOnlyCandidateView(self.session, service)

    def commit_workspace(self) -> CandidateWorkspace:
        """Return the live workspace only for a trusted server-side transaction.

        This is deliberately a method, not a public field: the caller still has
        to pass the live workspace through the transaction role gate, and the
        snapshot is re-checked immediately before it is handed over.
        """
        if self._workspace is None:
            raise CandidateReferenceError("candidate workspace is not available for commit")
        current = self._workspace.scene()
        if (
            current.candidate_id != self.session.candidate_id
            or current.candidate_revision != self.session.candidate_revision
            or current.version_id != self.session.scene_version
            or current.geometry_hash != self.session.geometry_hash
        ):
            raise StaleCandidateReference("candidate changed before commit handoff")
        return self._workspace


class ReadOnlyCandidateView:
    """Minimal workspace-shaped view for verifier-only tool contexts.

    It cannot construct, edit or persist.  ``snapshot`` deliberately returns
    ``None`` so the registry's rollback hook cannot mutate it.
    """

    def __init__(self, session: CandidateSession, service: SceneContextService) -> None:
        self._session = session
        self._service = service

    @property
    def project_id(self) -> str:
        return self._session.project_id

    @property
    def candidate_id(self) -> str:
        return self._session.candidate_id

    @property
    def revision(self) -> int:
        return self._session.candidate_revision

    @property
    def version_id(self) -> str:
        return self._session.scene_version

    @property
    def base_version_id(self) -> str | None:
        return self._session.base_version_id

    @property
    def base_geometry_hash(self) -> str:
        return self._session.base_geometry_hash

    @property
    def topology(self) -> dict[str, Any]:
        return deepcopy(self._session.topology)

    @property
    def construction_record(self) -> dict[str, Any]:
        return deepcopy(self._session.construction_record)

    @property
    def operations(self) -> list[dict[str, Any]]:
        return deepcopy(list(self._session.operations))

    @property
    def geometries(self) -> list[dict[str, Any]]:
        return deepcopy(list(self._session.geometries))

    @property
    def logical_objects(self) -> list[dict[str, Any]]:
        return deepcopy(list(self._session.logical_objects))

    def scene(self) -> SceneContext:
        return self._session.scene(self._service)

    def snapshot(self) -> None:
        return None

    def restore(self, snapshot: Any) -> None:
        raise PermissionError("the A4 candidate view is read-only")


class TrustedCandidateRegistry:
    """Lifecycle owner for generated candidates used by independent verification."""

    def __init__(self) -> None:
        self._entries: dict[str, tuple[CandidateSession, EvidenceLedger, CandidateWorkspace]] = {}

    def register(
        self,
        *,
        workspace: CandidateWorkspace,
        ledger: EvidenceLedger,
        original_request: str,
        request_version_id: str | None = None,
        selected_object_ids: list[str] | tuple[str, ...] = (),
        base_scene: SceneContext,
    ) -> str:
        scene = workspace.scene()
        reference = f"candref:{secrets.token_urlsafe(32)}"
        session = CandidateSession(
            reference=reference,
            project_id=workspace.project_id,
            original_request=original_request,
            request_version_id=request_version_id,
            base_version_id=workspace.base_version_id,
            base_geometry_hash=workspace.base_geometry_hash,
            candidate_id=workspace.candidate_id,
            candidate_revision=workspace.revision,
            scene_version=workspace.version_id,
            geometry_hash=scene.geometry_hash,
            geometries=tuple(deepcopy(workspace.geometries)),
            logical_objects=tuple(deepcopy(workspace.logical_objects)),
            topology=deepcopy(workspace.topology),
            construction_record=deepcopy(workspace.construction_record),
            operations=tuple(deepcopy(workspace.operations)),
            effective_requirements=deepcopy(base_scene.effective_requirements),
            selected_object_ids=tuple(str(item) for item in selected_object_ids),
            created_at=utc_now_iso(),
        )
        self._entries[reference] = (session, ledger, workspace)
        return reference

    def read(
        self,
        reference: str,
        *,
        project_id: str | None = None,
        expected_request: str | None = None,
    ) -> TrustedCandidate:
        entry = self._entries.get(str(reference))
        if entry is None:
            raise CandidateReferenceError("unknown or expired candidate reference")
        session, ledger, live_workspace = entry
        if project_id is not None and session.project_id != project_id:
            raise CandidateReferenceError("candidate reference belongs to another project")
        if expected_request is not None and session.original_request != expected_request:
            raise CandidateReferenceError("candidate reference belongs to another request")
        current = live_workspace.scene()
        if (
            current.geometry_hash != session.geometry_hash
            or current.candidate_revision != session.candidate_revision
            or current.candidate_id != session.candidate_id
            or current.version_id != session.scene_version
        ):
            raise StaleCandidateReference(
                "candidate geometry/revision changed after registration"
            )
        return TrustedCandidate(session=session, ledger=ledger, _workspace=live_workspace)

    def invalidate(self, reference: str) -> None:
        self._entries.pop(str(reference), None)

    def __len__(self) -> int:
        return len(self._entries)


__all__ = [
    "CandidateReferenceError",
    "CandidateSession",
    "ReadOnlyCandidateView",
    "StaleCandidateReference",
    "TrustedCandidate",
    "TrustedCandidateRegistry",
]
