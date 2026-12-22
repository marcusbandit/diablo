"""The old watcher (mail/mail_code_monitor.py) keeps bookings and train tickets, tells no login code, and leaves
mail unread. All on invented mail, with Telegram and himalaya faked."""

import importlib
import subprocess
import sys
from pathlib import Path

import pytest

MAIL = Path(__file__).resolve().parents[1] / "mail"

BOOKING = ("Example Booking\n   Confirmation: 1234500000\n   PIN: 4821 (Confidential)\n\nThanks! Your apartment in "
           "Sometown is confirmed.\nCheck-in: Fri 12 Mar\n")
TRAIN = ("Your Example Rail order number is R1234567.\nYour e-tickets are attached.\n"
         "<#part type=application/pdf filename=\"ticket.pdf\"><#/part>\n")


@pytest.fixture
def watcher(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(MAIL))
    sys.modules.pop("mail_code_monitor", None)
    module = importlib.import_module("mail_code_monitor")
    monkeypatch.setattr(module, "ATTACH_DIR", tmp_path / "attachments")
    sent, ran, bodies = [], [], {}

    def fake_run(args, timeout=30):
        ran.append(list(args))
        if args[1:3] == ["message", "read"]:
            return subprocess.CompletedProcess(args, 0, bodies[args[-1]], "")
        if args[1:3] == ["attachment", "download"]:
            out = Path(args[args.index("--downloads-dir") + 1])
            (out / "ticket.pdf").write_bytes(b"%PDF-1.4 invented")
        return subprocess.CompletedProcess(args, 0, "", "")

    def fake_api(method, data):
        sent.append((method, data))
        return {"result": {"message_id": len(sent)}}

    monkeypatch.setattr(module, "run", fake_run)
    monkeypatch.setattr(module, "telegram_api", fake_api)
    monkeypatch.setattr(module, "telegram_multipart", lambda method, fields, field, path: fake_api(method, fields))
    monkeypatch.setattr(module, "chat_id", lambda: "1")
    module.sent, module.ran, module.bodies = sent, ran, bodies
    yield module
    sys.modules.pop("mail_code_monitor", None)


def envelope(uid, sender, subject, flags=()):
    return {"id": str(uid), "from": {"name": "", "addr": sender}, "subject": subject, "flags": list(flags)}


def handle(watcher, env, body):
    watcher.bodies[env["id"]] = body
    state = {"sent": [], "bookings": {}, "travel": {}}
    return watcher.process_env(env, state, set()), state


def test_a_login_code_is_left_to_the_hub(watcher):
    result, _ = handle(watcher, envelope(7, "noreply@service.example", "Your verification code"),
                       "Your verification code is:\n\n482913\n")
    assert result == "done"
    assert watcher.sent == []


def test_every_read_keeps_the_mail_unread(watcher):
    handle(watcher, envelope(7, "noreply@service.example", "Your sign-in code"), "Code: 482913")
    reads = [args for args in watcher.ran if args[1:3] == ["message", "read"]]
    assert reads and all("--preview" in args for args in reads)


def test_a_booking_still_gets_its_pin(watcher, monkeypatch):
    monkeypatch.setattr(watcher, "BOOKING_SENDER_RE", watcher.re.compile(r"booking\.example\.com"))
    monkeypatch.setattr(watcher, "BOOKING_DOMAINS", ("booking.example.com",))
    handle(watcher, envelope(9, "noreply@booking.example.com", "Your booking is confirmed"), BOOKING)
    assert len(watcher.sent) == 1
    text = watcher.sent[0][1]["text"]
    assert "PIN" in text and "<code>4821</code>" in text


def test_downloading_a_ticket_puts_an_unread_mail_back_to_unread(watcher, monkeypatch):
    monkeypatch.setattr(watcher, "TRAVEL_SENDER_RE", watcher.re.compile(r"rail\.example"))
    handle(watcher, envelope(10, "tickets@rail.example", "Your e-ticket code"), TRAIN)
    assert any(args[1:3] == ["attachment", "download"] for args in watcher.ran)
    assert ["flag", "remove", "10", "seen"] in [args[1:] for args in watcher.ran]
    watcher.ran.clear()
    handle(watcher, envelope(11, "tickets@rail.example", "Your e-ticket code", flags=["Seen"]), TRAIN.replace("R1234567", "R7654321"))
    assert not [args for args in watcher.ran if args[1] == "flag"]
