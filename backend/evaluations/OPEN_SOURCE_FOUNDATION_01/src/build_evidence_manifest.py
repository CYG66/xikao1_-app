"""Build the evidence manifest with both worktree and Git-blob hashes.

Git stores the committed blob after end-of-line normalization (LF), while a
Windows worktree may contain CRLF.  A single SHA-256 over the worktree file is
therefore not the same as the hash of the bytes Git actually stores.  This
script records both and makes the difference explicit.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "evidence_manifest.md"
EXCLUDE_NAMES = {"evidence_manifest.md"}
EXCLUDE_PARTS = {"__pycache__", ".pytest_cache"}


def git_blob_sha1(data: bytes) -> str:
    header = f"blob {len(data)}\0".encode("ascii")
    return hashlib.sha1(header + data).hexdigest()


def main() -> None:
    rows: list[tuple[str, int, str, int, str, str, str]] = []
    for path in sorted(p for p in ROOT.rglob("*") if p.is_file()):
        rel = path.relative_to(ROOT).as_posix()
        if path.name in EXCLUDE_NAMES or any(part in EXCLUDE_PARTS for part in path.parts):
            continue
        if "pytest_iso" in rel:
            continue
        raw = path.read_bytes()
        if b"\0" in raw:
            blob = raw
            eol = "binary"
        else:
            blob = raw.replace(b"\r\n", b"\n")
            eol = "CRLF->LF" if blob != raw else "LF"
        rows.append(
            (
                rel,
                len(raw),
                hashlib.sha256(raw).hexdigest(),
                len(blob),
                git_blob_sha1(blob),
                hashlib.sha256(blob).hexdigest(),
                eol,
            )
        )

    crlf_count = sum(1 for row in rows if row[1] != row[3])
    lines = [
        "# 证据文件哈希清单",
        "",
        "- 生成日期：2026-11-29",
        "- 算法：Git blob SHA-1（提交对象原始字节）+ SHA-256（工作区原始字节与提交 blob 字节）",
        "- 说明：Git 在 Windows 上通常把 CRLF 归一化为 LF；`worktree_bytes` 与 `git_blob_bytes` 的差异不是内容不一致。",
        f"- 文件数：{len(rows)}；字节数发生 CRLF/LF 差异的文件：{crlf_count}",
        "- `docs/evidence_manifest.md` 自身不纳入清单，避免自引用。",
        "",
        "| 文件 | 工作区字节 | 工作区 SHA-256（CRLF） | Git blob 字节 | Git blob SHA-1 | Git blob SHA-256（LF） | EOL |",
        "| --- | ---: | --- | ---: | --- | --- | --- |",
    ]
    for rel, wb, wh, gb, g1, g256, eol in rows:
        lines.append(f"| `{rel}` | {wb} | `{wh}` | {gb} | `{g1}` | `{g256}` | {eol} |")
    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {OUT}: {len(rows)} files, {crlf_count} CRLF/LF byte differences")


if __name__ == "__main__":
    main()
