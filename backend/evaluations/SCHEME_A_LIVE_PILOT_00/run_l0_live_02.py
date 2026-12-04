"""Second-run entry for ``SCHEME-A-L0-20261203-02``.

This is a thin, frozen wrapper around the original one-shot runner.  It does
not change the original entry point or its historical constants; it only
rebinds the run id, manifest, workspace and record paths before delegating.

The wrapper is intentionally not self-authorizing: ``main`` still requires an
``authorization_manifest_02.json`` with ``real_send_authorized == true`` and a
master-granted L0 authorization.  Until then it exits with
``real_send_not_authorized`` without opening a socket.
"""
from __future__ import annotations

import hashlib
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1]))

import run_l0_live as base  # noqa: E402

RUN_ID = "SCHEME-A-L0-20261203-02"

base.RUN_ID = RUN_ID
base.MANIFEST = HERE / "authorization_manifest_02.json"
base.WORKSPACE = HERE / "l0_live_workspace_SCHEME-A-L0-20261203-02"
base.PREFLIGHT = HERE / "l0_live_preflight_02.json"
base.RECORD = HERE / "l0_live_record_02.json"
base.CODE_FILES = (
    "backend/app/scheme_a/live_provider.py",
    "backend/app/scheme_a/live_runtime.py",
    "backend/app/scheme_a/a3_generator.py",
    "backend/app/scheme_a/a4_verifier.py",
    "backend/app/scheme_a/a5_budget.py",
    "backend/app/scheme_a/a5_orchestrator.py",
    "backend/evaluations/SCHEME_A_LIVE_PILOT_00/run_l0_live.py",
    "backend/evaluations/SCHEME_A_LIVE_PILOT_00/run_l0_live_02.py",
)


def code_sha256() -> str:
    """Hash canonical LF content, independent of checkout line endings."""
    digest = hashlib.sha256()
    for relative in base.CODE_FILES:
        data = (base.ROOT.parent / relative).read_bytes().replace(b"\r\n", b"\n")
        digest.update(relative.encode("utf-8") + b"\0" + data + b"\0")
    return digest.hexdigest()


base.code_sha256 = code_sha256

if __name__ == "__main__":
    raise SystemExit(base.main())
