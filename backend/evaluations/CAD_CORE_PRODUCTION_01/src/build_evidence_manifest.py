"""Build the CAD-CORE-PRODUCTION-01 evidence manifest.

SHA-256 is computed over the file bytes on disk.  The Git blob SHA-1 is the
raw-byte object id that Git would store for the same bytes, without CRLF
normalisation; this keeps the two hashes distinguishable.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "docs" / "evidence_manifest.md"


def git_blob_sha1(data: bytes) -> str:
    header = f"blob {len(data)}\0".encode("ascii")
    return hashlib.sha1(header + data).hexdigest()


def main() -> None:
    rows = []
    for path in sorted(ROOT.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(ROOT).as_posix()
        if relative in {"docs/evidence_manifest.md"} or relative.endswith(".pyc"):
            continue
        data = path.read_bytes()
        rows.append((
            relative,
            len(data),
            hashlib.sha256(data).hexdigest(),
            git_blob_sha1(data),
        ))
    lines = [
        "# 证据清单",
        "",
        "SHA-256 为工作区原始字节；Git blob SHA-1 为 Git 对象库中的原始字节哈希。",
        "两者均未做 CRLF 规范化。",
        "",
        "| 文件 | 字节 | SHA-256 | Git blob SHA-1 |",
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
        "",
    ]
    OUTPUT.write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    main()
