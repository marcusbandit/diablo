import asyncio
import logging

from hub import brains, duty
from hub.parts.t3 import t3link


def test_a_hub_without_claude_code_keeps_no_session_warm(monkeypatch, caplog):
    called = []
    monkeypatch.setattr(brains, "backend", lambda: "claude")
    monkeypatch.setattr(brains, "executable", lambda name: None)
    monkeypatch.setattr(duty, "serving", lambda: True)
    monkeypatch.setattr(t3link, "mcp_servers", lambda: called.append("t3"))
    monkeypatch.setattr(brains, "new_session", lambda *a, **k: called.append("session"))
    with caplog.at_level(logging.WARNING):
        asyncio.run(brains.keep_warm())
    assert called == []
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING]


def test_the_pairing_page_asks_only_for_fonts_that_ship():
    from pathlib import Path
    import re

    web = Path(__file__).resolve().parent.parent / "web" / "public"
    wanted = re.findall(r'url\("(fonts/[^"]+)"\)', (web / "pair.html").read_text())
    assert wanted
    assert [name for name in wanted if not (web / name).is_file()] == []
