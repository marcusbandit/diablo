import importlib
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

MAIL = Path(__file__).resolve().parents[1] / "mail"


@pytest.fixture
def monitor(tmp_path, monkeypatch):
    db = tmp_path / "diablo.db"
    with sqlite3.connect(db) as conn:
        conn.execute("CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT)")
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)
    monkeypatch.syspath_prepend(str(MAIL))
    sys.modules.pop("mail_code_monitor", None)
    module = importlib.import_module("mail_code_monitor")
    monkeypatch.setattr(module, "DIABLO_HUB_DB", db)
    yield module
    sys.modules.pop("mail_code_monitor", None)


def put(module, **values):
    with sqlite3.connect(module.DIABLO_HUB_DB) as conn:
        conn.executemany("INSERT INTO settings VALUES (?, ?)", values.items())


def test_the_chat_comes_from_the_hub_settings(monitor):
    assert monitor.chat_id() == ""
    put(monitor, telegram_chat_id="222")
    assert monitor.chat_id() == "222"
    put(monitor, telegram_owner="111", telegram_bot_token="token-not-real")
    assert monitor.chat_id() == "111"
    assert monitor.diablo_token() == "token-not-real"


def test_the_environment_wins(monitor, monkeypatch):
    put(monitor, telegram_owner="111")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "333")
    assert monitor.chat_id() == "333"


def test_no_hub_database_means_no_chat(monitor, tmp_path, monkeypatch):
    monkeypatch.setattr(monitor, "DIABLO_HUB_DB", tmp_path / "missing.db")
    assert monitor.chat_id() == ""


def test_without_a_chat_no_mail_is_read_until_there_is_one(monitor, tmp_path, monkeypatch, capsys):
    ran = []
    monkeypatch.setattr(monitor, "LOCK", tmp_path / "lock")
    monkeypatch.setattr(monitor, "STATE", tmp_path / "state.json")
    monkeypatch.setattr(monitor, "run", lambda args, timeout=30: ran.append(args) or subprocess.CompletedProcess(args, 1, "", ""))
    monitor.run_once()
    assert not ran and "no Telegram chat" in capsys.readouterr().err
    put(monitor, telegram_owner="111")
    monitor.run_once()
    assert len(ran) == 1


def test_a_chat_once_found_survives_a_busy_database(monitor, tmp_path, monkeypatch):
    put(monitor, telegram_owner="111")
    assert monitor.chat_id() == "111"
    monkeypatch.setattr(monitor, "DIABLO_HUB_DB", tmp_path / "missing.db")
    assert monitor.chat_id() == "111"
