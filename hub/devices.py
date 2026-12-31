import hashlib
import logging
import os
import re
import secrets
import socket
import time
import urllib.parse

from . import db, lockguard, owner, parts, settings
from .config import get_config
from .doors import CLIENT_SOURCES, KINDS, PHONE, SPOKEN_ON, WITH_LOCK, clean_host

logger = logging.getLogger(__name__)

ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
CODE_LENGTH = 8
SECRET_BYTES = 32
CODE_TTL_S = 600
MAX_FAILURES = 20
GLOBAL_FAILURES = 200
TOUCH_EVERY_S = 60
PLACEHOLDERS = {"", "CHANGE_ME", "..."}
WAITS = ", waits for your approval"

_failures = {}
_touched = {}
_secrets = {}


def _hash(value):
    return hashlib.sha256(value.encode()).hexdigest()


def normalize(code):
    return "".join(ch for ch in str(code or "").upper() if ch.isalnum())


def pretty(code):
    return code[:4] + "-" + code[4:]


def public_url():
    url = (os.environ.get("DIABLO_HUB_URL") or str(get_config().get("hub_url") or "")
           or f"http://{os.environ.get('DIABLO_HUB_BIND') or '127.0.0.1'}:8755")
    return url.rstrip("/")


def own_url():
    """Where this very process answers, for what runs on this box. On a standby public_url() is the main hub."""
    bind = os.environ.get("DIABLO_HUB_BIND") or "127.0.0.1"
    return f"http://{'127.0.0.1' if bind == '0.0.0.0' else bind}:8755"


def hubs():
    from . import duty

    out = []
    for url in (duty.primary_url() or public_url(), os.environ.get("DIABLO_STANDBY_URL", "")):
        url = str(url or "").strip().rstrip("/")
        if url and url not in out:
            out.append(url)
    return out


def https_url():
    """The https address of this hub, DIABLO_HTTPS_URL, or "" when it has none."""
    url = os.environ.get("DIABLO_HTTPS_URL", "").strip().rstrip("/")
    return url if re.fullmatch(r"https://[^\s/?#@]+", url) else ""


def hub_name():
    return socket.gethostname()


def master_ok(token):
    master = str(get_config().get("hub_token") or "")
    return master not in PLACEHOLDERS and bool(token) and secrets.compare_digest(token.encode(), master.encode())


def device_for(token):
    if not token:
        return None
    device = db.device_by_token(_hash(token))
    if device:
        now = time.time()
        if now - _touched.get(device["id"], 0) > TOUCH_EVERY_S:
            _touched[device["id"]] = now
            db.touch_device(device["id"])
    return device


def authorized(token):
    """The caller behind a token: {"master": True} for hub_token, the device row for a paired device, else None."""
    token = token or ""
    if master_ok(token):
        return {"master": True}
    device = device_for(token)
    if device:
        return {"master": False, "device": device}
    return None


def his(caller):
    """Whether a caller is him on a device that counts as his. The hub's token, which his brain can reach, is not, and a
    device paired with it only once he approved it (hub/deviceask.py)."""
    device = (caller or {}).get("device")
    return bool(device) and device.get("waits") is None


def steers(caller):
    """Whether a caller may say what answers him: the brain and the address behind it, the sign-in of Claude, the keys and
    the sandbox. That is him on a device that counts as his, and the setup of a hub that never had one."""
    return his(caller) or bool((caller or {}).get("master")) and not db.ever_his()


def may_set(caller, key):
    """Whether a caller may write this setting. The keys and addresses of the voices, and what minds the desk, also take a
    device that is his, or the hub's own token, which the setup of its boxes writes them with."""
    if settings.steers(key):
        return steers(caller)
    return not (settings.keyed(key) or settings.minds(key)) or his(caller) or bool((caller or {}).get("master"))


def desk_host():
    return clean_host(lockguard.host())


def voice_kind(host=""):
    """The spoken kind for the box whose ears heard it; the desk box, or no box named, is his desk."""
    host = clean_host(host)
    return KINDS["voice"] if not host or host == desk_host() else SPOKEN_ON.format(host=host)


def origin_for(caller, source, host="", client="", locked=False):
    """Which client and which device a message came from, for the per-turn bracket.
    A spoken turn names the box whose ears heard it when that is not the desk box. A client named
    on top of its source counts only where it matches it: the launcher on desktop, the assistant
    on phone. locked is what a phone or watch says of its own screen, and counts from no other source."""
    source = str(source or "").strip() or "fleet"
    shut = WITH_LOCK if locked and source == PHONE else ""
    client = str(client or "").strip().lower()
    if CLIENT_SOURCES.get(client) == source:
        source = client
    kind = voice_kind(host) if source == "voice" else KINDS.get(source, f"{source} app") + shut
    device = (caller or {}).get("device") or {}
    name = str(device.get("name") or "").strip()
    return f"{kind} on {name}" if name else kind


def mint(base=None, by=None, his=False, watch=False):
    """A new pairing code; by is the device that asked, so revoking it also revokes what it paired. his: he made it
    himself, on a device of his or in Telegram, so what it pairs is his at once. watch: with a long secret beside it, which
    pairs like the code and which the hub proves itself with (hub/proof.py)."""
    code = "".join(secrets.choice(ALPHABET) for _ in range(CODE_LENGTH))
    expires = time.time() + CODE_TTL_S
    db.add_pair_code(_hash(code), expires, by, his)
    more = {}
    if watch:
        more["secret"] = secrets.token_urlsafe(SECRET_BYTES)
        _secrets[_hash(more["secret"])] = expires, _hash(code)
        db.add_pair_code(_hash(more["secret"]), expires, by, his)
    base = (base or public_url()).rstrip("/")
    return {
        "code": pretty(code),
        "expires_at": expires,
        "ttl": CODE_TTL_S,
        "url": f"{base}/app/pair.html?code={code}",
        "link": "diablo://pair?" + urllib.parse.urlencode({"host": base, "code": code}),
        **more,
    }


def secret_keys():
    """The hashes of the secrets made for a watch that are still good. A restart forgets them, and the watch asks again."""
    now = time.time()
    for key, (expires, _) in _secrets.copy().items():
        if expires <= now:
            _secrets.pop(key, None)
    return list(_secrets)


def status(code):
    row = db.pair_code(_hash(normalize(code)))
    if not row:
        return {"state": "unknown"}
    if row["used"]:
        return {"state": "paired", "device": row["device_name"], **({"waits": True} if row["waits"] else {})}
    if row["expires"] <= time.time():
        return {"state": "expired"}
    return {"state": "waiting", "expires_at": row["expires"]}


def _recent(client):
    cutoff = time.time() - CODE_TTL_S
    for key in list(_failures):
        _failures[key] = [t for t in _failures[key] if t > cutoff]
        if not _failures[key]:
            del _failures[key]
    return _failures.get(client, [])


def locked(client=""):
    return len(_recent(client)) >= MAX_FAILURES


def reached():
    """Whether he can be asked somewhere other than on a device: he claimed his Telegram, and it is on."""
    return any(settings.get(key) for key in parts.guarded(on_only=True))


def redeem(code, name, client="", caller=None):
    """Trades a live code for a new device token. Returns (token, device_id, name) or None. One that shows the token of
    a device of his (caller) is his too, such as his phone that pairs again."""
    if locked(client):
        return None
    code = str(code or "").strip()
    long = _hash(code) in _secrets
    code = code if long else normalize(code)
    name = " ".join(str(name or "").split())[:60] or "device"
    token = secrets.token_urlsafe(32)
    device_id = db.redeem_pair_code(_hash(code), name, _hash(token), his(caller), not reached()) if long or len(code) == CODE_LENGTH else None
    if device_id is None:
        _failures.setdefault(client, []).append(time.time())
        if sum(len(v) for v in _failures.values()) >= GLOBAL_FAILURES:
            logger.warning("too many wrong pairing codes, burning every open code")
            db.burn_pair_codes()
            _failures.clear()
        return None
    for secret, (_, short) in _secrets.copy().items():
        if _hash(code) in (secret, short):
            _secrets.pop(secret, None)
            db.end_pair_code(short if _hash(code) == secret else secret)
    logger.info("paired device %s (%s)", device_id, name)
    return token, device_id, name


def door_open(client, login):
    """True when a request came through Diablo's own tailnet name for one of his owners.

    Tailscale Serve on the `diablo` node adds Tailscale-User-Login to every request it
    proxies. Anyone on the tailnet could send that header straight to the hub port, so it
    only counts when the request arrives from a proxy address listed in door_proxies.
    """
    door = get_config().get("door") or {}
    proxies = {str(ip) for ip in door.get("proxies") or []}
    owners = {str(o).lower() for o in door.get("owners") or []}
    return bool(client) and client in proxies and bool(login) and login.lower() in owners


DOOR_PER_HOUR = 20
_admitted = []


def admit(name):
    """Mints a device token for a browser the tailnet door let in. Returns (token, device_id, name),
    or None past DOOR_PER_HOUR admissions, so a loop cannot fill the device list."""
    now = time.time()
    _admitted[:] = [t for t in _admitted if t > now - 3600]
    if len(_admitted) >= DOOR_PER_HOUR:
        logger.warning("tailnet door: %s admissions in the last hour, refusing more", len(_admitted))
        return None
    _admitted.append(now)
    name = " ".join(str(name or "").split())[:60] or "browser"
    token = secrets.token_urlsafe(32)
    device_id = db.create_device(name, _hash(token), not reached())
    logger.info("tailnet door admitted device %s (%s)", device_id, name)
    return token, device_id, name


def revoke(device_id):
    ids = db.revoke_device(device_id)
    for i in ids:
        _touched.pop(i, None)
    return ids


def weak_master():
    master = str(get_config().get("hub_token") or "")
    return len(master) < 32


def pair_text(minted):
    return (
        f"Pairing code {minted['code']}, good for {CODE_TTL_S // 60} minutes and one device.\n"
        "On the phone: open the Diablo app, go to the pairing step (or Edit, then Pair this phone) and type the code.\n"
        f"Or open this with Tailscale on: {minted['url']}"
    )


def devices_text():
    rows = db.list_devices()
    if not rows:
        return "No paired devices yet. /pair makes a code."
    lines = ["Paired devices:"]
    for row in rows:
        seen = time.strftime("%d %b %H:%M", time.localtime(row["last_seen"] or row["created"]))
        lines.append(f"{row['id']}. {row['name']}, last seen {seen}{WAITS if row['waits'] else ''}")
    if any(row["waits"] for row in rows):
        lines.append("/devices approve <number> makes a waiting one yours.")
    lines.append("/devices revoke <number> blocks one.")
    return "\n".join(lines)


def revoked_text(ids):
    head, rest = ids[0], ids[1:]
    text = f"Device {head} is blocked."
    if rest:
        text += " So are the devices it paired: " + ", ".join(str(i) for i in rest) + "."
    return text


TOOLS = owner.fill_all([
    {
        "name": "pair_device",
        "description": "Make a one-time pairing code for a new phone or browser to reach the hub, when {owner} asks to pair, connect or log in a device. Give him the text it returns as is; the code lasts ten minutes and works once.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "list_devices",
        "description": "The phones and browsers paired with the hub, with their numbers and when each was last seen.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "revoke_device",
        "description": "Lock one paired device out of the hub by its number from list_devices, when {owner} asks to unpair or revoke it or says it is lost.",
        "inputSchema": {
            "type": "object",
            "properties": {"id": {"type": "integer"}},
            "required": ["id"],
        },
    },
])


def pair_tool():
    return pair_text(mint())


def list_tool():
    return devices_text()


def revoke_tool(arguments):
    device_id = int(arguments.get("id") or 0)
    done = revoke(device_id)
    return revoked_text(done) if done else f"no device {device_id}"
