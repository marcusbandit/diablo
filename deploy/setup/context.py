import re
from dataclasses import dataclass
from pathlib import Path

from . import envexample
from .envfile import EnvFile
from .state import State
from .strings import t
from .tomlfile import TomlError, TomlFile

ROLES = ("hub", "standby", "desktop")
FLEET_ROLES = ("hub", "standby", "desktop", "laptop", "build", "other")
PLACEHOLDERS = ("", "CHANGE_ME")
HUB_PORT = 8755
OWNED = {
    "DIABLO_OWNER_NAME", "DIABLO_TIMEZONE", "DIABLO_LOCALE", "DIABLO_FLEET", "DIABLO_HUB_URL",
    "DIABLO_STANDBY_URL", "DIABLO_HTTPS_URL", "DIABLO_HUB_BIND", "DIABLO_TAILNET", "DIABLO_HOME_SUBNET",
    "DIABLO_DESKTOP_HOST", "DIABLO_WOL_MAC", "DIABLO_CLEARTEXT_HOSTS", "DIABLO_REPO_DIR", "DIABLO_REPO",
    "DIABLO_OWN_REPO",
}
OWNED_PREFIXES = ("DIABLO_MAIL_", "DIABLO_CAMERA_", "DIABLO_VISION_")


def owned(key):
    return key in OWNED or key.startswith(OWNED_PREFIXES)


@dataclass
class Paths:
    home: Path
    repo: Path
    local_env: Path | None = None

    def __post_init__(self):
        self.home = Path(self.home)
        self.repo = Path(self.repo)
        self.local_env = Path(self.local_env) if self.local_env else self.config / "local.env"

    @property
    def config(self):
        return self.home / ".config" / "diablo"

    @property
    def voice_config(self):
        return self.config / "config.toml"

    @property
    def state(self):
        return self.config / "setup-state.json"

    @property
    def hub_dir(self):
        return self.home / "diablo-hub"

    @property
    def hub_config(self):
        return self.hub_dir / "config.toml"

    @property
    def units(self):
        return self.home / ".config" / "systemd" / "user"

    @property
    def bin(self):
        return self.home / ".local" / "bin"

    @property
    def zsh(self):
        return self.home / ".local" / "share" / "zsh" / "site-functions"

    @property
    def bash(self):
        return self.home / ".local" / "share" / "bash-completion" / "completions"

    @property
    def stt_token(self):
        return self.home / ".config" / "diablo-stt" / "token"

    @property
    def piper(self):
        return self.home / ".local" / "share" / "diablo" / "piper"

    @property
    def hue_bridge(self):
        return self.home / ".config" / "room" / "bridge.toml"

    @property
    def example(self):
        return self.repo / "deploy" / "local.env.example"


def parse_fleet(text):
    boxes = []
    for part in (text or "").split(";"):
        words = part.split()
        if not words:
            continue
        box = {"alias": words[0], "roles": [], "t3": False, "wake": ""}
        for word in words[1:]:
            if word in FLEET_ROLES and word not in box["roles"]:
                box["roles"].append(word)
            elif word == "t3":
                box["t3"] = True
            elif word.startswith("wake="):
                box["wake"] = word[5:]
        boxes.append(box)
    return boxes


def render_fleet(boxes):
    parts = []
    for box in boxes:
        words = [box["alias"], *[role for role in FLEET_ROLES if role in box["roles"]]]
        if box.get("t3"):
            words.append("t3")
        if box.get("wake"):
            words.append("wake=" + box["wake"])
        parts.append(" ".join(words))
    return "; ".join(parts)


def fleet_box(boxes, alias):
    for box in boxes:
        if box["alias"] == alias:
            return box
    box = {"alias": alias, "roles": [], "t3": False, "wake": ""}
    boxes.append(box)
    return box


def url_host(url):
    match = re.match(r"^[a-z]+://\[?([^\]/:]+)", url or "")
    return match.group(1) if match else ""


class Context:
    def __init__(self, ui, system, paths):
        self.ui = ui
        self.sys = system
        self.paths = paths
        self.sections = envexample.load(paths.example)
        self.entries = envexample.entries(self.sections)
        self.env = EnvFile(paths.local_env)
        self.state = State(paths.state)
        self.offered = set()
        self.roles_asked = False
        self._described = None

    @property
    def roles(self):
        return set(self.state.roles)

    def plays(self, *roles):
        return bool(self.roles & set(roles))

    def fleet(self):
        return parse_fleet(self.env.get("DIABLO_FLEET"))

    def set_fleet(self, boxes):
        boxes = [box for box in boxes if box["alias"]]
        if boxes:
            self.env.set("DIABLO_FLEET", render_fleet(boxes))

    def boxes_with(self, role):
        return [box for box in self.fleet() if role in box["roles"] and box["alias"] != self.state.alias]

    def label(self, key):
        entry = self.entries.get(key)
        fallback = t(f"key.{key}") if t(f"key.{key}") != f"key.{key}" else key
        return entry.label if entry else fallback

    def ask_key(self, key, discovered="", label=None, secret=None, describe=False):
        entry = self.entries.get(key)
        if secret is None:
            secret = envexample.is_secret(key)
        if describe and entry and entry.comment and entry.comment != self._described:
            self.ui.para(entry.comment)
            self._described = entry.comment
        current = self.env.get(key)
        default = current or discovered or ""
        example = entry.example if entry and not secret else ""
        prompt = label or (key if describe else self.label(key))
        value = self.ui.ask(f"env.{key}", prompt, default=default, example=example, secret=secret)
        if value and value != current:
            self.env.set(key, value)
        return value

    def save_env(self):
        changed = self.env.save()
        if changed:
            self.ui.ok(t("saved_env", count=len(changed), keys=", ".join(changed), path=self.paths.local_env))
        return changed

    def hub_config(self):
        try:
            return TomlFile(self.paths.hub_config)
        except TomlError as problem:
            self.ui.fail(str(problem))
            return None

    def voice_config(self):
        try:
            return TomlFile(self.paths.voice_config)
        except TomlError as problem:
            self.ui.fail(str(problem))
            return None

    def voice_settings(self):
        found = self.voice_config()
        return found.data if found else {}

    def hub_url(self):
        url = self.env.get("DIABLO_HUB_URL")
        if not url and self.plays("hub") and self.env.get("DIABLO_HUB_BIND"):
            bind = self.env.get("DIABLO_HUB_BIND")
            url = f"http://{'127.0.0.1' if bind in ('0.0.0.0', '::') else bind}:{HUB_PORT}"
        return url.rstrip("/")

    def local_token(self):
        for path in (self.paths.hub_config, self.paths.voice_config):
            try:
                value = str(TomlFile(path).get("hub_token") or "")
            except TomlError:
                continue
            if value not in PLACEHOLDERS:
                return value
        return ""

    def fetch_token(self, alias):
        if not alias:
            return ""
        code = ("import os,tomllib;p=os.path.expanduser('~/diablo-hub/config.toml');"
                "print(tomllib.load(open(p,'rb')).get('hub_token',''))")
        ran = self.sys.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", alias, "python3", "-c",
                            f'"{code}"'], timeout=20)
        token = ran.out.strip() if ran.ok else ""
        return "" if token in PLACEHOLDERS or "\n" in token else token

    def token(self, ask=True):
        token = self.local_token()
        if token:
            return token
        for box in self.boxes_with("hub"):
            token = self.fetch_token(box["alias"])
            if token:
                self.ui.ok(t("token.fetched", alias=box["alias"]))
                self.write_client(token)
                return token
        if not ask:
            return ""
        token = self.ui.ask("token.paste", t("token.paste"), secret=True)
        if token:
            self.write_client(token)
        return token

    def write_client(self, token):
        config = self.voice_config()
        if config is None:
            return False
        if self.hub_url():
            config.set("hub_url", self.hub_url())
        if token:
            config.set("hub_token", token)
        if config.save():
            self.ui.ok(t("saved_client", path=self.paths.voice_config))
        return True

    def api(self, method, path, body=None, timeout=10, token=True):
        base = self.hub_url()
        if not base:
            return None
        headers = {}
        if token:
            secret = self.token(ask=False)
            if not secret:
                return None
            headers["X-Diablo-Token"] = secret
        return self.sys.http(method, base + path, headers=headers, body=body, timeout=timeout)

    def hub_up(self):
        reply = self.api("GET", "/v1/health", token=False, timeout=5)
        return bool(reply and reply.ok)

    def put_settings(self, values, usual=None):
        """Writes these settings on the hub. One that holds the value already is left alone, and so is one that was never set
        and gets its usual value."""
        failed = []
        for key, value in values.items():
            there = self.api("GET", f"/v1/settings/{key}")
            if there and there.ok and isinstance(there.data, dict) and str(value) == (there.data.get("value") if there.data.get("value") is not None else (usual or {}).get(key)):
                continue
            reply = self.api("PUT", f"/v1/settings/{key}", {"value": str(value)})
            if not reply or not reply.ok:
                failed.append(key)
        if failed:
            self.ui.warn(t("settings.failed", keys=", ".join(failed)))
        else:
            self.ui.ok(t("settings.saved", keys=", ".join(values)))
        return not failed
