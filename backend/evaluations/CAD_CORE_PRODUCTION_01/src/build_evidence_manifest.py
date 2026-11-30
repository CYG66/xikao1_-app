"""Build the CAD-CORE-PRODUCTION-01 evidence manifest.

Two distinct identifiers are recorded and never conflated:

* workspace SHA-256: the bytes currently on disk, including any uncommitted
  edits and the platform's line endings;
* Git blob id: read from the Git object database through ``git ls-tree`` for
  the recorded HEAD, so it is the object Git actually stores.

Files that are not tracked in the recorded HEAD are marked ``uncommitted``
instead of pretending their workspace bytes are a committed blob.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "docs" / "evidence_manifest.md"
GIT = os.environ.get("GIT_EXECUTABLE") or shutil.which("git") or "git"
REPO = Path(subprocess.check_output(
    [GIT, "rev-parse", "--show-toplevel"], cwd=ROOT, text=True,
).strip())
HEAD = subprocess.check_output(
    [GIT, "rev-parse", "HEAD"], cwd=REPO, text=True,
).strip()


def head_blobs() -> dict[str, str]:
    output = subprocess.check_output(
        [GIT, "ls-tree", "-r", "-z", HEAD], cwd=REPO,
    )
    result: dict[str, str] = {}
    for record in output.split(b"\0"):
        if not record:
            continue
        metadata, path = record.split(b"\t", 1)
        _mode, _kind, blob = metadata.decode("ascii").split(" ")
        result[path.decode("utf-8")] = blob
    return result


def main() -> None:
    blobs = head_blobs()
    rows = []
    for path in sorted(ROOT.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(ROOT).as_posix()
        if relative in {"docs/evidence_manifest.md"} or relative.endswith(".pyc"):
            continue
        data = path.read_bytes()
        repo_path = path.relative_to(REPO).as_posix()
        rows.append((
            relative,
            len(data),
            hashlib.sha256(data).hexdigest(),
            blobs.get(repo_path, "uncommitted"),
        ))
    lines = [
        "# 证据清单",
        "",
        f"记录的 Git HEAD：`{HEAD}`。",
        "",
        "`工作区 SHA-256` 是当前磁盘字节（未做 Git 规范化）；"
        "`Git blob` 通过 `git ls-tree` 从该 HEAD 的 Git 对象库读取，"
        "未跟踪文件记为 `uncommitted`。两者不是同一种哈希。",
        "",
        "| 文件 | 字节 | 工作区 SHA-256 | Git blob (HEAD) |",
        "| --- | ---: | --- | --- |",
    ]
    for relative, size, sha256, blob in rows:
        lines.append(f"| `{relative}` | {size} | `{sha256}` | `{blob}` |")
    lines += [
        "",
        f"文件数：{len(rows)}",
        "",
        "## 说明",
        "",
        "- `results/evidence.json` 由 `src/produce_evidence.py` 生成。",
        "- `results/cad_gate.xml` 是 pytest JUnit 原始输出，可能包含绝对路径；不影响结论。",
        "- `results/regression_full.txt` 为全量离线回归原始输出。",
        "- 本清单不包含自身，避免自引用哈希。",
        "- 证据包提交后重新运行本脚本，即可把证据文件自身的已提交 blob 记录到下一版清单。",
        "",
    ]
    OUTPUT.write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    main()
