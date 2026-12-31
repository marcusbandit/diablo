"""Who sent a mail and what Gmail found about that: the From line as it came and the header Gmail wrote on top itself, read over
IMAP with the account himalaya is set up with.

himalaya shows one header of a name and not which, and names already decoded, so it cannot be asked for these. The mail stays unread.
"""

import base64
import email.errors
import email.header
import email.parser
import email.policy
import email.utils
import imaplib
import logging
import os
import re
import ssl
import subprocess
import time
import tomllib
from pathlib import Path

log = logging.getLogger(__name__)
FIELD = "Authentication-Results"
TIMEOUT_S = 10
TRIES = 3
PATIENCE_S = 40
ADDRESS = re.compile(r"[^\s@<>\"(),:;\[\]\\]+@[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?")


def config():
    """How himalaya is set up."""
    given = os.environ.get("HIMALAYA_CONFIG")
    path = Path(given) if given else Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "himalaya" / "config.toml"
    return tomllib.loads(path.read_text())


def secret(auth):
    """The password himalaya signs in with, or None when it signs in another way."""
    if auth.get("type") != "password":
        return None
    if isinstance(auth.get("raw"), str):
        return auth["raw"]
    command = auth.get("cmd") or auth.get("command")
    if not command:
        return None
    try:
        done = subprocess.run(["sh", "-c", command] if isinstance(command, str) else command, capture_output=True, text=True, timeout=TIMEOUT_S, check=True)
    except (OSError, ValueError, subprocess.SubprocessError):
        raise OSError("the password of the mail account could not be read") from None
    return done.stdout.split("\n", 1)[0].strip()


def named(folder):
    """A folder's name as IMAP writes it."""
    coded = re.sub(r"[^\x20-\x7e]+", lambda run: "&" + base64.b64encode(run[0].encode("utf-16-be")).decode().rstrip("=").replace("/", ",") + "-",
                   (folder or "INBOX").replace("&", "&-"))
    return '"' + coded.replace("\\", "\\\\").replace('"', '\\"') + '"'


def sender(found):
    """(name, address) of a mail with one From line that names one address, else ("", "")."""
    lines = found.get_all("From") or []
    given = email.utils.getaddresses([" ".join(str(lines[0]).split())]) if len(lines) == 1 else []
    if len(given) != 1 or not ADDRESS.fullmatch(given[0][1]):
        return "", ""
    name = given[0][0]
    try:
        name = str(email.header.make_header(email.header.decode_header(name)))
    except (LookupError, ValueError, email.errors.MessageError):
        pass
    return " ".join(re.sub(r'[\x00-\x1f"\\<>]', " ", name).split()), given[0][1].lower()


def proof(head):
    """{"from", FIELD in lower case} of the raw lines of a mail: whose it says it is, and the first header Gmail wrote about that. A
    mail that does not say plainly whose it is has no proof either."""
    found = email.parser.BytesHeaderParser(policy=email.policy.compat32).parsebytes(head)
    name, address = sender(found)
    if not address:
        return {FIELD.lower(): ""}
    return {"from": f'"{name}" <{address}>' if name else address, FIELD.lower(): " ".join(str(found.get(FIELD) or "").split())}


def fetch(server, login, password, uid, folder):
    with imaplib.IMAP4_SSL(server["host"], int(server.get("port") or 993), ssl_context=ssl.create_default_context(), timeout=TIMEOUT_S) as box:
        box.login(login, password)
        box.select(named(folder), readonly=True)
        _, found = box.uid("FETCH", str(int(uid)), f"(BODY.PEEK[HEADER.FIELDS (FROM {FIELD})])")
    parts = [each[1] for each in found or [] if isinstance(each, tuple)]
    if not parts:
        raise OSError(f"the mail server has no mail {uid} in {folder or 'the inbox'}")
    return parts[0]


def results(account, uid, folder=""):
    """What proof says of this mail, with nothing from Gmail when the account is set up in a way this cannot use. Raises OSError when
    the server does not answer."""
    server = ((config().get("accounts") or {}).get(account) or {}).get("backend") or {}
    password = secret(server.get("auth") or {}) if server.get("type") == "imap" else None
    if not password:
        log.warning("mail: account %s has no password this can sign in with, so no sender in it counts as verified", account)
        return {FIELD.lower(): ""}
    until = time.monotonic() + PATIENCE_S
    for left in reversed(range(TRIES)):
        try:
            return proof(fetch(server, server["login"], password, uid, folder))
        except (OSError, imaplib.IMAP4.error) as error:
            if not left or time.monotonic() > until:
                raise OSError(f"could not read who sent mail {uid}: {error}") from error
