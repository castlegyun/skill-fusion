"""Narrow local-only Claude diagnostic projection; never persist the raw reply."""
from __future__ import annotations

import json
import re
from typing import Any

# These are protocol labels, not arbitrary values supplied by the model.
STOPS = frozenset({"end_turn", "stop_sequence", "max_tokens", "tool_use", "pause_turn",
                   "refusal", "model_context_window_exceeded", "stop"})
TOOLS = {label.casefold(): label for label in (
    "Bash", "Read", "Write", "Edit", "Glob", "Grep", "WebFetch", "WebSearch", "Agent"
)}
_VISIBLE = re.compile(r"[^\s]+|\s+")


def _preview(value: Any, fixture: str | None) -> str | None:
    if not isinstance(value, str) or not value or not fixture:
        return None
    # Only exact tokens already present in the approved synthetic d2 source can
    # pass through. No arbitrary paths, unknown strings, secret patterns, private
    # instructions, reasoning, or raw stderr are forwarded to disk.
    allowed = {w for w in fixture.split()
               if len(w) <= 28 and re.fullmatch(r"[ㄱ-ㅎ가-힣A-Za-z0-9][ㄱ-ㅎ가-힣A-Za-z0-9,.%:()'\u2019\-]*", w)}
    out = []
    for piece in _VISIBLE.findall(value[:300]):
        if piece.isspace():
            out.append("\n" if "\n" in piece or "\r" in piece else " ")
        elif piece in allowed:
            out.append(piece)
        elif not out or out[-1] != "▇":
            out.append("▇")
    return "".join(out)


def claude_summary(stdout: bytes, *, tool_trace: bool, fixture: str | None = None) -> dict:
    """Allowlist known metadata. The preview is deliberately masked by default."""
    data = {}
    if len(stdout) <= 2_000_000:
        try:
            candidate = json.loads(stdout)
            if isinstance(candidate, dict) and candidate.get("type") == "result":
                data = candidate
        except (ValueError, UnicodeError, RecursionError):
            pass
    turns = data.get("num_turns")
    if type(turns) is not int or not 0 <= turns < 1000:
        turns = None
    stop = data.get("stop_reason")
    stop = stop if isinstance(stop, str) and stop in STOPS else None
    metadata = data.get("permission_denials")
    dispositions = None
    if isinstance(metadata, list):
        dispositions = []
        for event in metadata[:32]:
            name = event.get("tool_name") if isinstance(event, dict) else None
            if not isinstance(name, str):
                label = "unknown"
            else:
                key = name[:80].casefold()
                label = "MCP" if key.startswith("mcp__") else TOOLS.get(key, "unknown")
            dispositions.append(label)
    preview = _preview(data.get("result"), fixture)
    return {
        "num_turns": turns,
        "stop_reason": stop,
        "permission_denials": dispositions,
        "permission_denials_total": len(metadata) if isinstance(metadata, list) else None,
        "structured_tool_trace": tool_trace,
        "result_preview": preview,
        "result_preview_status": "fixture_token_allowlist" if preview is not None else "withheld",
    }
