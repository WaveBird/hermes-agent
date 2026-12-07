"""Feishu Document Tool -- read document content via Feishu/Lark API.

Provides ``feishu_doc_read`` for reading document content as plain text. Accepts a
raw doc_token, a docx URL, or a wiki URL (resolved through the wiki v2 get_node API).
Registered through the plugin API (``register_tools(ctx)`` -> ``ctx.register_tool``).
"""

import json
import logging
import re

from .lark_client import (
    DEFAULT_PLATFORMS,
    _check_feishu,
    build_request,
    get_client,
    raw_body)
from tools.registry import tool_error, tool_result

TOOLSET = "feishu_doc"

logger = logging.getLogger(__name__)

_RAW_CONTENT_URI = "/open-apis/docx/v1/documents/:document_id/raw_content"
_WIKI_GET_NODE_URI = "/open-apis/wiki/v2/spaces/get_node"

# Matches feishu/lark document URLs and extracts doc_type + token.
_FEISHU_DOC_URL_RE = re.compile(
    r"(?:feishu\.cn|larkoffice\.com|larksuite\.com|lark\.suite\.com)"
    r"/(?P<doc_type>wiki|doc|docx|sheet|sheets|slides|mindnote|bitable|base|file)"
    r"/(?P<token>[A-Za-z0-9_-]{10,40})"
)

FEISHU_DOC_READ_SCHEMA = {
    "name": "feishu_doc_read",
    "description": (
        "Read the full content of a Feishu/Lark document as plain text. "
        "Accepts a doc_token, a docx URL, or a wiki URL (resolved automatically)."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "doc_token": {
                "type": "string",
                "description": "The document token or Feishu/Lark document URL.",
            },
        },
        "required": ["doc_token"],
    },
}


def _parse_feishu_url(url_or_token: str):
    """Parse a Feishu URL or raw token into (kind, token).

    Returns one of:
        ("doc_token", "<token>")   — ready to use as document_id
        ("wiki_node", "<token>")   — needs wiki API resolution first
        ("obj_token", "<token>")   — non-docx obj_token (sheet/slides/etc.)
        (None, None)               — unrecognized input
    """
    if not url_or_token:
        return None, None

    s = url_or_token.strip()

    # Plain token: no slash, no protocol — treat as doc_token directly
    if "/" not in s and not s.startswith("http"):
        return "doc_token", s

    # Full URL: extract type + token
    m = _FEISHU_DOC_URL_RE.search(s)
    if m:
        dt = m.group("doc_type")
        tk = m.group("token")
        if dt == "wiki":
            return "wiki_node", tk
        elif dt in ("docx", "doc"):
            return "doc_token", tk
        else:
            return "obj_token", tk

    return None, None


def _resolve_wiki_node(client, wiki_token: str):
    """Resolve a wiki node_token to (obj_token, obj_type) via wiki API.

    Returns (obj_token, obj_type) or (None, None) on failure.
    """
    try:
        from lark_oapi import AccessTokenType
        from lark_oapi.core.enum import HttpMethod
        from lark_oapi.core.model.base_request import BaseRequest
    except ImportError:
        return None, None

    request = (
        BaseRequest.builder()
        .http_method(HttpMethod.GET)
        .uri(_WIKI_GET_NODE_URI)
        .token_types({AccessTokenType.TENANT})
        .queries([("token", wiki_token)])
        .build()
    )
    response = client.request(request)
    code = getattr(response, "code", None)
    if code != 0:
        logger.warning(
            "Wiki node resolve failed: code=%s msg=%s token=%s",
            code, getattr(response, "msg", "unknown error"), wiki_token,
        )
        return None, None

    body = raw_body(response)
    if body is not None:
        node = body.get("data", {}).get("node", {})
        return node.get("obj_token"), node.get("obj_type")

    # Fallback: response.data
    data = getattr(response, "data", None)
    if data:
        if isinstance(data, dict):
            node = data.get("node", {})
            return node.get("obj_token"), node.get("obj_type")
        node = getattr(data, "node", None)
        if node:
            return getattr(node, "obj_token", None), getattr(node, "obj_type", None)

    return None, None


def _read_doc_content(client, doc_token: str) -> str:
    """Read raw content for a doc_token and return it as tool output."""
    try:
        request = build_request("GET", _RAW_CONTENT_URI, paths={"document_id": doc_token})
    except ImportError:
        return tool_error("lark_oapi not installed")

    response = client.request(request)
    code = getattr(response, "code", None)
    if code != 0:
        return tool_error(f"Failed to read document: code={code} msg={getattr(response, 'msg', 'unknown error')}")

    body = raw_body(response)
    if body is not None:
        try:
            return tool_result(success=True, content=body.get("data", {}).get("content", ""))
        except AttributeError:
            pass

    data = getattr(response, "data", None)
    if data:
        content = data.get("content", "") if isinstance(data, dict) else getattr(data, "content", str(data))
        return tool_result(success=True, content=content)
    return tool_error("No content returned from document API")


def _handle_feishu_doc_read(args: dict, **kwargs) -> str:
    raw_input = args.get("doc_token", "").strip()
    if not raw_input:
        return tool_error("doc_token is required")
    client = get_client()
    if client is None:
        return tool_error("Feishu client not available (Feishu platform is not connected)")

    # Parse input: could be a URL (wiki/docx) or a plain token
    kind, token = _parse_feishu_url(raw_input)
    if kind is None:
        return tool_error(
            f"Unrecognized input: {raw_input!r}. "
            "Expected a Feishu/Lark URL or a doc_token."
        )

    # If it's a wiki URL, resolve node_token -> obj_token first
    if kind == "wiki_node":
        obj_token, obj_type = _resolve_wiki_node(client, token or "")
        if not obj_token:
            return tool_error(
                f"Failed to resolve wiki node_token {token!r} to obj_token"
            )
        if obj_type and obj_type not in ("docx", "doc"):
            return tool_error(
                f"Wiki node resolves to type {obj_type!r}, "
                "not a text document (docx). Cannot read raw content."
            )
        doc_token = obj_token or ""
    elif kind == "obj_token":
        return tool_error(
            f"Token {token!r} is a {kind} type, not a docx document. "
            "Only wiki and docx URLs are supported."
        )
    else:
        # "doc_token" — use directly
        doc_token = token or ""

    return _read_doc_content(client, doc_token)


def register_tools(ctx) -> None:
    """Register ``feishu_doc_read`` in the ``feishu_doc`` toolset via the plugin API."""
    ctx.register_tool(
        name="feishu_doc_read", toolset=TOOLSET, schema=FEISHU_DOC_READ_SCHEMA,
        handler=_handle_feishu_doc_read, check_fn=_check_feishu, requires_env=[],
        is_async=False, description="Read Feishu document content",
        emoji="\U0001f4c4", default_platforms=DEFAULT_PLATFORMS,
    )
