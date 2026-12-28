"""Zero-width structured markers for rich messaging clients.

A gateway progress line is human text (``⚙️ exec_command ...``). Rich clients (the Feishu
workbench) want structure: tool id, name, args, status. Emitting a side-band token inside the
same message keeps one delivery path while letting those clients render cards.

The token is wrapped in U+2063 (INVISIBLE SEPARATOR) so ordinary clients — the Feishu mobile
app, the web client — render nothing; only a client that knows the format parses it out.

Wire format: ``\\u2063wb1:<base64url(json)>\\u2063``

Payload: ``{"v":1,"t":"tool","id":...,"name":...,"emoji":...,"preview":...,"args":{...}}``
"""

from __future__ import annotations

import base64
import json
import os
from typing import Any, Optional

MARK = "\u2063"
_PREFIX = f"{MARK}wb1:"
_SUFFIX = MARK


def enabled() -> bool:
    """Opt-in per deployment: markers are invisible but still part of the message text."""
    return os.environ.get("HERMES_RICH_MARKERS", "").strip().lower() in {"1", "true", "yes", "on"}


def encode(payload: dict[str, Any]) -> str:
    """Encode a payload as a zero-width marker token."""
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), default=str).encode("utf-8")
    return _PREFIX + base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=") + _SUFFIX


def decode(token: str) -> Optional[dict[str, Any]]:
    """Decode one token (with or without the surrounding marks); None when malformed."""
    body = token.strip().strip(MARK)
    if not body.startswith("wb1:"):
        return None
    body = body[4:]
    try:
        raw = base64.urlsafe_b64decode(body + "=" * (-len(body) % 4))
        value = json.loads(raw.decode("utf-8"))
    except Exception:
        return None
    return value if isinstance(value, dict) else None


def split_markers(text: str) -> tuple[str, list[dict[str, Any]]]:
    """Return ``(visible_text, payloads)`` for a message body."""
    if MARK not in text:
        return text, []
    found: list[dict[str, Any]] = []
    out: list[str] = []
    for part in text.split(MARK):
        if part.startswith("wb1:"):
            payload = decode(part)
            if payload is not None:
                found.append(payload)
                continue
        out.append(part)
    return "".join(out).strip(), found


def tool_marker(*, call_id: str, name: str, emoji: str = "⚙️", preview: str = "",
                args: Optional[dict[str, Any]] = None) -> str:
    """Marker for a ``tool.started`` progress line."""
    return encode({
        "v": 1, "t": "tool", "id": str(call_id or ""), "name": str(name or "tool"),
        "emoji": emoji or "⚙️", "preview": str(preview or "")[:4000],
        "args": args if isinstance(args, dict) else {},
    })


def options_marker(*, question: str, items: list[str], clarify_id: str = "") -> str:
    """Marker for a clarify/choice prompt rendered as buttons by rich clients."""
    return encode({"v": 1, "t": "options", "question": str(question or ""),
                   "items": [str(i) for i in items], "id": str(clarify_id or "")})
