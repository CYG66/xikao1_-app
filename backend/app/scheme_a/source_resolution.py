"""Deterministic, server-owned source resolution for acceptance obligations.

The model is allowed to quote text and state a semantic obligation.  It is not
allowed to decide where that quote lives.  This module is the single authority
for turning a quote into a bound character span; acceptance planning and
coverage review both call it instead of slicing a model-provided offset.

A binding contains the source identity (user message or history entry), the
message content hash, the exact quote hash and the half-open character span.
No fuzzy matching is performed: if the quote is absent or occurs more than once
the caller must reject or ask for an explicit occurrence.
"""
from __future__ import annotations

import hashlib
from typing import Any, Iterable

SCHEMA = "cad.source-binding.v1"


class SourceResolutionError(ValueError):
    """A quote cannot be bound to one authoritative source span."""

    def __init__(
        self,
        code: str,
        detail: str,
        *,
        candidates: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(detail)
        self.code = code
        self.detail = detail
        self.candidates = list(candidates or [])


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def message_identity(kind: str, index: int, text: str) -> str:
    """Stable identity for an authoritative message, not a model claim."""
    if kind == "user":
        return f"user:{_sha256(text)[:24]}"
    return f"history:{index}:{_sha256(text)[:24]}"


def _occurrences(text: str, quote: str) -> list[int]:
    starts: list[int] = []
    cursor = 0
    while True:
        found = text.find(quote, cursor)
        if found < 0:
            break
        starts.append(found)
        cursor = found + 1
    return starts


def _context(text: str, start: int, end: int, radius: int = 24) -> dict[str, Any]:
    return {
        "text_span": [start, end],
        "prefix": text[max(0, start - radius):start],
        "suffix": text[end:min(len(text), end + radius)],
    }


def resolve_source(
    *,
    quote: str,
    user_text: str,
    history: Iterable[str] = (),
    source_kind: str | None = None,
    occurrence: int | None = None,
    model_span: Any = None,
) -> dict[str, Any]:
    """Bind ``quote`` to exactly one authoritative message and character span.

    ``occurrence`` is the only way to disambiguate repeated quotes.  A
    model-supplied ``model_span`` is recorded as a diagnostic and is never used
    to choose a location.
    """
    if not isinstance(quote, str) or not quote:
        raise SourceResolutionError("SOURCE_TEXT_MISSING", "source_text is required")
    if source_kind not in {None, "user", "history"}:
        raise SourceResolutionError(
            "SOURCE_KIND_INVALID", f"unknown source kind {source_kind!r}"
        )
    if occurrence is not None and (
        type(occurrence) is not int or occurrence < 0
    ):
        raise SourceResolutionError(
            "SOURCE_OCCURRENCE_INVALID", "occurrence must be a non-negative integer"
        )

    history_values = [str(item) for item in history]
    pools: list[tuple[str, int, str]] = []
    if source_kind in {None, "user"}:
        pools.append(("user", -1, user_text))
    if source_kind in {None, "history"}:
        for index, value in enumerate(history_values):
            pools.append(("history", index, value))

    matches: list[dict[str, Any]] = []
    for kind, index, text in pools:
        for start in _occurrences(text, quote):
            matches.append({
                "source_kind": kind,
                "source_index": index,
                "source_text": text,
                "message_id": message_identity(kind, index, text),
                "message_sha256": _sha256(text),
                "quote_sha256": _sha256(quote),
                "text_span": [start, start + len(quote)],
                **{
                    key: value
                    for key, value in _context(text, start, start + len(quote)).items()
                    if key != "text_span"
                },
            })

    if not matches:
        raise SourceResolutionError(
            "SOURCE_NOT_AUTHORITATIVE",
            "quoted source_text does not occur in the authoritative source",
        )
    if len(matches) > 1:
        if occurrence is None:
            raise SourceResolutionError(
                "SOURCE_AMBIGUOUS",
                "source_text occurs more than once; an explicit occurrence is required",
                candidates=matches,
            )
        if occurrence >= len(matches):
            raise SourceResolutionError(
                "SOURCE_OCCURRENCE_OUT_OF_RANGE",
                f"occurrence {occurrence} is outside {len(matches)} matches",
                candidates=matches,
            )
        chosen = matches[occurrence]
    else:
        chosen = matches[0]

    chosen = dict(chosen)
    chosen["schema"] = SCHEMA
    chosen["authority"] = "server_exact_match"
    chosen["occurrence"] = occurrence if occurrence is not None else 0
    chosen["match_count"] = len(matches)
    chosen["candidates"] = [
        {
            "source_kind": item["source_kind"],
            "source_index": item["source_index"],
            "text_span": item["text_span"],
            "prefix": item["prefix"],
            "suffix": item["suffix"],
        }
        for item in matches
    ]
    if model_span is not None:
        chosen["model_span"] = model_span
        chosen["model_span_used"] = False
        chosen["model_span_agrees"] = list(model_span) == list(chosen["text_span"])
    else:
        chosen["model_span"] = None
        chosen["model_span_used"] = False
        chosen["model_span_agrees"] = None
    # The full message is not echoed into the plan; only its identity and hash
    # are retained.  The quote itself is the readable source binding.
    chosen.pop("source_text", None)
    return chosen


def binding_for_requirement(binding: dict[str, Any]) -> dict[str, Any]:
    """Return the JSON-safe subset stored with an acceptance proposal."""
    keys = (
        "schema", "source_kind", "source_index", "message_id", "message_sha256",
        "quote_sha256", "text_span", "authority", "occurrence", "match_count",
        "model_span", "model_span_used", "model_span_agrees",
    )
    return {key: binding.get(key) for key in keys}


__all__ = [
    "SCHEMA",
    "SourceResolutionError",
    "binding_for_requirement",
    "message_identity",
    "resolve_source",
]
