"""Zero-width rich-marker protocol (gateway/rich_markers.py)."""

import importlib

import pytest

rich = importlib.import_module("gateway.rich_markers")


def test_roundtrip_tool_marker():
    token = rich.tool_marker(call_id="c1", name="exec_command", preview="ls -la",
                             args={"command": "ls -la", "workdir": "/tmp"})
    assert token.startswith("\u2063wb1:") and token.endswith("\u2063")
    visible, events = rich.split_markers("hello" + token + "world")
    assert visible == "helloworld"
    assert events == [{
        "v": 1, "t": "tool", "id": "c1", "name": "exec_command", "emoji": "⚙️",
        "preview": "ls -la", "args": {"command": "ls -la", "workdir": "/tmp"},
    }]


def test_options_marker():
    token = rich.options_marker(question="继续吗？", items=["A", "B"], clarify_id="q1")
    visible, events = rich.split_markers(token + "正文")
    assert visible == "正文"
    assert events[0]["t"] == "options"
    assert events[0]["items"] == ["A", "B"]
    assert events[0]["question"] == "继续吗？"


def test_plain_text_untouched():
    visible, events = rich.split_markers("普通消息")
    assert (visible, events) == ("普通消息", [])


@pytest.mark.parametrize("bad", ["\u2063wb1:!!!\u2063", "\u2063wb1:\u2063", "\u2063" * 3])
def test_malformed_tokens_are_kept_as_text(bad):
    visible, events = rich.split_markers("x" + bad + "y")
    assert events == []
    assert "x" in visible and "y" in visible


def test_enabled_reads_env(monkeypatch):
    monkeypatch.delenv("HERMES_RICH_MARKERS", raising=False)
    assert rich.enabled() is False
    monkeypatch.setenv("HERMES_RICH_MARKERS", "1")
    assert rich.enabled() is True
