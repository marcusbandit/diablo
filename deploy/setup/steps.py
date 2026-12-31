import ipaddress
import json
import os
import re
import secrets
import shlex
import tomllib
from dataclasses import dataclass
from pathlib import Path

from .. import services
from .context import HUB_PORT, PLACEHOLDERS, ROLES, fleet_box, owned, url_host
from .envexample import GENERAL
from .envfile import write_private
from .state import DONE, FAILED, PARTIAL
from .strings import t
from .system import level
from .tomlfile import dumps

RUN_LONG = 3600
UPSTREAM = "marcusbandit/diablo"
STT_BASE = "https://api.groq.com/openai/v1"
STT_MODEL = "whisper-large-v3-turbo"
DESK_UNITS = services.installed_by("diablo setup voice")
PIPER_URL = "https://github.com/rhasspy/piper/releases/download/2023.11.14-2/piper_linux_x86_64.tar.gz"
PIPER_VOICE = "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_GB/alan/medium/en_GB-alan-medium"
FISH_KEYS_URL = "https://fish.audio/app/api-keys/"
FISH_TRIES = 3
TTS_ORDER = ("fish", "cartesia", "openai", "kokoro", "piper")
TTS_LOCAL = ("kokoro", "piper")
PIPER_VOICE_FILES = ((".onnx", "voice.onnx"), (".onnx.json", "voice.onnx.json"))


@dataclass
class Outcome:
    status: str
    note: str = ""


def home_address(address):
    try:
        found = ipaddress.ip_address(address)
    except ValueError:
        return False
    return found.is_private and not (found.is_loopback or found.is_link_local)


def reachable(bind):
    return "127.0.0.1" if bind in ("0.0.0.0", "::", "") else bind


def finished(problems, note=""):
    if problems:
        return Outcome(PARTIAL, "; ".join(problems))
    return Outcome(DONE, note)


def welcome(ctx):
    ui, env = ctx.ui, ctx.env
    name = ui.ask("welcome.name", t("welcome.name"), default=env.get("DIABLO_OWNER_NAME"))
    if name:
        env.set("DIABLO_OWNER_NAME", name)
    zone = ctx.ask_key("DIABLO_TIMEZONE", discovered=ctx.sys.timezone(), label=t("welcome.timezone"))
    language = ctx.ask_key("DIABLO_LOCALE", discovered=ctx.sys.language() or "en-US", label=t("welcome.language"))
    ask_roles(ctx, force=not ctx.roles_asked)
    ctx.save_env()
    problems = install_command(ctx)
    if name:
        ui.ok(t("welcome.hello", name=name))
    if not zone or not language:
        problems.append(t("welcome.missing"))
    return finished(problems)


def ask_roles(ctx, force=False):
    if ctx.state.roles and not force:
        return ctx.roles
    ctx.roles_asked = True
    guess = ctx.state.roles or (["desktop"] if ctx.sys.graphical() else ["hub"])
    options = [(role, t(f"role.{role}")) for role in ROLES]
    roles = ctx.ui.choose("welcome.roles", t("welcome.roles"), options, default=guess, many=True)
    ctx.state.roles = [role for role in ROLES if role in roles] or guess
    if {"hub", "standby"} <= ctx.roles:
        ctx.ui.warn(t("welcome.hub_and_standby"))
        ctx.state.roles = [role for role in ctx.state.roles if role != "standby"]
    return ctx.roles


def install_command(ctx):
    paths, problems = ctx.paths, []
    targets = [
        (paths.repo / "deploy" / "diablo", paths.bin / "diablo"),
        (paths.repo / "voice" / "completions" / "_diablo", paths.zsh / "_diablo"),
        (paths.repo / "voice" / "completions" / "diablo.bash", paths.bash / "diablo"),
    ]
    for source, target in targets:
        made = ctx.sys.link(source, target)
        if made == "taken":
            problems.append(t("welcome.taken", path=target))
            ctx.ui.warn(t("welcome.taken", path=target))
    if not problems:
        ctx.ui.ok(t("welcome.command"))
        if str(paths.bin) not in os.environ.get("PATH", "").split(os.pathsep):
            ctx.ui.note(t("welcome.path", path=paths.bin))
    return problems


def discover(system):
    lan = system.lan_ip()
    found = {"ip": "", "tailnet": "", "subnet": "", "lan": lan if home_address(lan) else ""}
    if system.which("tailscale"):
        ran = system.run(["tailscale", "ip", "-4"], timeout=10)
        found["ip"] = ran.out.split()[0] if ran.ok and ran.out.split() else ""
        ran = system.run(["tailscale", "status", "--json"], timeout=10)
        if ran.ok:
            try:
                status = json.loads(ran.out or "{}")
            except ValueError:
                status = {}
            suffix = status.get("MagicDNSSuffix") or (status.get("CurrentTailnet") or {}).get("MagicDNSSuffix")
            found["tailnet"] = str(suffix or "").strip(".")
    route = system.run(["ip", "-4", "route", "show", "default"], timeout=5).out.split()
    dev = route[route.index("dev") + 1] if "dev" in route and route.index("dev") + 1 < len(route) else ""
    if dev:
        for line in system.run(["ip", "-4", "route", "show", "scope", "link", "dev", dev], timeout=5).out.splitlines():
            first = line.split()[0] if line.split() else ""
            if re.match(r"^(10|172|192)\.", first):
                found["subnet"] = first
                break
    return found


def https_origin(value):
    """The address as the hub takes it (hub/devices.py): https and the host, without a page behind it."""
    host = re.split(r"[/?#]", re.sub(r"^\w+://", "", value.strip()))[0]
    return f"https://{host}"


def door_url(system):
    """The https address of the tailnet door on this box (deploy/door-up.sh), or "" when there is none."""
    ran = system.run(["tailscale", f"--socket={Path.home()}/.local/state/diablo-door/tailscaled.sock", "status", "--json"], timeout=5)
    try:
        name = json.loads(ran.out)["Self"]["DNSName"].strip(".")
    except (ValueError, KeyError, TypeError, AttributeError):
        return ""
    return f"https://{name}" if ran.ok and name else ""


def network(ctx):
    ui, env, system = ctx.ui, ctx.env, ctx.sys
    found = discover(system)
    if found["ip"]:
        ui.ok(t("network.tailscale", ip=found["ip"], tailnet=found["tailnet"] or "?"))
    elif system.which("tailscale"):
        ui.warn(t("network.tailscale_down"))
    else:
        ui.warn(t("network.no_tailscale"))
    if found["subnet"]:
        ui.ok(t("network.lan", subnet=found["subnet"]))
    if found["tailnet"] or env.has("DIABLO_TAILNET"):
        ctx.ask_key("DIABLO_TAILNET", discovered=found["tailnet"])
    if found["subnet"] or env.has("DIABLO_HOME_SUBNET"):
        ctx.ask_key("DIABLO_HOME_SUBNET", discovered=found["subnet"])
    alias = ui.ask("network.alias", t("network.alias"), default=ctx.state.alias or system.hostname())
    if alias:
        ctx.state.alias = alias
    boxes = ctx.fleet()
    me = fleet_box(boxes, alias) if alias else None
    if me is not None:
        me["roles"] = [role for role in me["roles"] if role not in ROLES] + sorted(ctx.roles, key=ROLES.index)
    near = found["ip"] or found["lan"] or alias
    if ctx.plays("hub", "standby"):
        ctx.ask_key("DIABLO_HUB_BIND", discovered=found["ip"] or found["lan"], label=t("network.bind"))
    if ctx.plays("desktop") and alias:
        env.set("DIABLO_DESKTOP_HOST", alias)
    for role in ROLES:
        if role in ctx.roles:
            if role == "hub":
                ctx.ask_key("DIABLO_HUB_URL", discovered=f"http://{near}:{HUB_PORT}" if near else "",
                            label=t("network.hub_url"))
                https = ctx.ask_key("DIABLO_HTTPS_URL", discovered=door_url(system), label=t("network.https_url"))
                if https:
                    env.set("DIABLO_HTTPS_URL", https_origin(https))
            elif role == "standby":
                ctx.ask_key("DIABLO_STANDBY_URL", discovered=f"http://{near}:{HUB_PORT}" if near else "",
                            label=t("network.standby_url"))
            continue
        current = [box["alias"] for box in boxes if role in box["roles"] and box["alias"] != alias]
        other = ui.ask(f"network.{role}", t(f"network.other.{role}"), default=current[0] if current else "")
        if not other:
            continue
        box = fleet_box(boxes, other)
        if role not in box["roles"]:
            box["roles"].append(role)
        if role == "hub":
            ctx.ask_key("DIABLO_HUB_URL", discovered=f"http://{other}:{HUB_PORT}", label=t("network.hub_url"))
        elif role == "standby":
            ctx.ask_key("DIABLO_STANDBY_URL", discovered=f"http://{other}:{HUB_PORT}", label=t("network.standby_url"))
        elif role == "desktop":
            env.set("DIABLO_DESKTOP_HOST", other)
    desk = next((box for box in boxes if "desktop" in box["roles"]), None)
    if desk is not None:
        mac = ctx.ask_key("DIABLO_WOL_MAC", discovered=desk.get("wake", ""), label=t("network.wake", alias=desk["alias"]))
        if mac:
            desk["wake"] = mac
    ctx.set_fleet(boxes)
    hosts = [url_host(env.get(key)) for key in ("DIABLO_HUB_URL", "DIABLO_STANDBY_URL")]
    hosts = [host for host in dict.fromkeys(hosts + [env.get("DIABLO_TAILNET")]) if host]
    if hosts or env.has("DIABLO_CLEARTEXT_HOSTS"):
        ctx.ask_key("DIABLO_CLEARTEXT_HOSTS", discovered=",".join(hosts), label=t("network.cleartext"))
    ctx.save_env()
    offline = []
    for box in boxes:
        if box["alias"] == alias:
            continue
        ran = system.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", box["alias"], "true"], timeout=20)
        if ran.ok:
            ui.ok(t("network.reached", alias=box["alias"]))
        else:
            offline.append(box["alias"])
            ui.warn(t("network.offline", alias=box["alias"]))
    return Outcome(DONE, t("network.offline_note", aliases=", ".join(offline)) if offline else "")


def make_venv(ctx, venv, requirements, system_site=False):
    system, python = ctx.sys, venv / "bin" / "python"
    if system.which("uv"):
        argv = ["uv", "venv", "-q", "--allow-existing", "--python", "3.12"]
        if system_site:
            argv.append("--system-site-packages")
        made = system.run([*argv, venv], timeout=600)
        if not made.ok:
            return made
        return system.run(["uv", "pip", "install", "-q", "--python", python, "-r", requirements], timeout=RUN_LONG)
    argv = ["python3", "-m", "venv"]
    if system_site:
        argv.append("--system-site-packages")
    made = system.run([*argv, venv], timeout=600)
    if not made.ok:
        return made
    return system.run([python, "-m", "pip", "install", "-q", "-r", requirements], timeout=RUN_LONG)


def copy_hub_code(ctx):
    system, paths, problems = ctx.sys, ctx.paths, []
    dest = paths.hub_dir
    dest.mkdir(parents=True, exist_ok=True)
    if system.which("rsync"):
        ran = system.run(["rsync", "-a", "--delete", "--exclude", "__pycache__", "--exclude", "*.pyc",
                          f"{paths.repo / 'hub'}/", f"{dest / 'hub'}/"], timeout=600)
        if not ran.ok:
            problems.append(t("hub.copy_failed", error=ran.err.strip()[:200]))
    else:
        system.copytree(paths.repo / "hub", dest / "hub", delete=True)
    system.copy(paths.repo / "requirements.txt", dest / "requirements.txt")
    system.copytree(paths.repo / "deploy", dest / "deploy")
    rev = system.run(["git", "-C", paths.repo, "rev-parse", "--short", "HEAD"], timeout=10)
    if rev.ok and rev.out.strip() and (dest / "hub").is_dir():
        (dest / "hub" / "REVISION").write_text(rev.out.strip() + "\n")
    dist = paths.repo / "web" / "dist"
    built = None
    if not (dist / "index.html").is_file() and system.which("bun"):
        ctx.ui.note(t("hub.building_web"))
        built = system.run([paths.repo / "deploy" / "build-web.sh", "diablo setup"], cwd=paths.repo, timeout=RUN_LONG)
    if (dist / "index.html").is_file():
        system.copytree(dist, dest / "web")
        ctx.ui.ok(t("hub.web_copied"))
    else:
        if built is not None:
            for line in f"{built.out}\n{built.err}".strip().splitlines()[-8:]:
                ctx.ui.line("  " + line)
        problems.append(t("hub.no_web" if built is not None else "hub.no_bun"))
        ctx.ui.warn(problems[-1])
    if not problems:
        ctx.ui.ok(t("hub.code_copied", path=dest))
    return problems


def hub_token(ctx, standby):
    config = ctx.hub_config()
    if config is None:
        return None, None
    token = str(config.get("hub_token") or "")
    if token in PLACEHOLDERS and standby:
        for box in ctx.boxes_with("hub"):
            token = ctx.fetch_token(box["alias"])
            if token:
                ctx.ui.ok(t("token.fetched", alias=box["alias"]))
                break
        if not token:
            token = ctx.ui.ask("token.paste", t("token.paste"), secret=True)
        if token in PLACEHOLDERS:
            ctx.ui.fail(t("token.missing"))
            return config, None
    if token in PLACEHOLDERS:
        token = secrets.token_urlsafe(48)
        ctx.ui.ok(t("hub.token_new", path=ctx.paths.hub_config))
    else:
        ctx.ui.ok(t("hub.token_kept"))
    config.set("hub_token", token)
    if standby and ctx.env.get("DIABLO_HUB_URL"):
        config.set("primary", ctx.env.get("DIABLO_HUB_URL"), table="standby")
    config.save()
    return config, token


def install_hub_unit(ctx, standby):
    system, paths = ctx.sys, ctx.paths
    if standby:
        if not install_user_unit(ctx, "diablo-standby"):
            return [t("hub.unit_failed", error="diablo-standby")]
        linger = system.run(["loginctl", "show-user", system.user(), "-p", "Linger"], timeout=10)
        if "Linger=yes" not in linger.out and ctx.ui.confirm("hub.linger", t("hub.linger"), True):
            system.run(["loginctl", "enable-linger"], timeout=30, interactive=True)
        return []
    template = (paths.repo / "deploy" / "diablo-hub.service").read_text()
    rendered = template.replace("@USER@", system.user()).replace("@HOME@", str(paths.home))
    target = paths.hub_dir / "deploy" / "diablo-hub.service.rendered"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(rendered)
    ctx.ui.para(t("hub.sudo"))
    script = (f"install -m 644 {shlex.quote(str(target))} /etc/systemd/system/diablo-hub.service && systemctl daemon-reload"
              " && systemctl enable -q diablo-hub && systemctl restart diablo-hub")
    ran = system.run(["sudo", "sh", "-c", script], timeout=300, interactive=True)
    return [] if ran.ok else [t("hub.unit_failed", error=f"sudo exit {ran.code}")]


def wait_health(ctx, url, path="/v1/health", tries=15):
    tries = 1 if ctx.sys.dry else tries
    for attempt in range(tries):
        reply = ctx.sys.http("GET", url + path, timeout=3)
        if reply.ok:
            return reply
        if attempt + 1 < tries:
            ctx.sys.sleep(2)
    return None


def hub(ctx):
    ui, env = ctx.ui, ctx.env
    standby = ctx.plays("standby") and not ctx.plays("hub")
    problems = []
    if not ctx.sys.which("uv") and not ctx.sys.which("python3"):
        return Outcome(FAILED, t("hub.no_python"))
    found = discover(ctx.sys)
    if not env.get("DIABLO_HUB_BIND"):
        ctx.ask_key("DIABLO_HUB_BIND", discovered=found["ip"] or found["lan"], label=t("network.bind"))
    if not env.get("DIABLO_HUB_BIND"):
        return Outcome(FAILED, t("hub.no_bind"))
    if not standby and not env.get("DIABLO_HUB_URL"):
        near = found["ip"] or found["lan"] or reachable(env.get("DIABLO_HUB_BIND"))
        ctx.ask_key("DIABLO_HUB_URL", discovered=f"http://{near}:{HUB_PORT}", label=t("network.hub_url"))
    ctx.save_env()
    problems += copy_hub_code(ctx)
    venv = ctx.paths.hub_dir / "venv"
    ui.note(t("hub.venv"))
    made = make_venv(ctx, venv, ctx.paths.hub_dir / "requirements.txt")
    check = ctx.sys.run([venv / "bin" / "python", "-c", "import fastapi, uvicorn, telegram, aiosqlite"], timeout=60)
    if made.ok and check.ok:
        ui.ok(t("hub.venv_ok"))
    else:
        error = (made.err or made.out) if not made.ok else (check.err or check.out)
        problems.append(t("hub.venv_failed", error=" ".join(error.split())[-300:]))
        ui.fail(problems[-1])
        if not ctx.sys.which("uv"):
            ui.note(t("hub.uv_hint"))
        problems.append(t("hub.not_started"))
        return Outcome(FAILED, "; ".join(problems))
    config, token = hub_token(ctx, standby)
    if config is None:
        return Outcome(FAILED, t("hub.config_broken"))
    if not token:
        problems.append(t("token.missing"))
        return finished(problems)
    ctx.write_client(token)
    ask_repos(ctx, standby)
    ctx.save_env()
    unit = install_hub_unit(ctx, standby)
    problems += unit
    url = f"http://{reachable(env.get('DIABLO_HUB_BIND'))}:{HUB_PORT}"
    reply = wait_health(ctx, url, "/v1/standby/status" if standby else "/v1/health") if not unit else None
    if reply:
        data = reply.data if isinstance(reply.data, dict) else {}
        ui.ok(t("hub.healthy", url=url, role=data.get("role") or data.get("state") or ("standby" if standby else "hub")))
    else:
        problems.append(t("hub.unhealthy", url=url))
        ui.fail(t("hub.unhealthy", url=url))
        ui.note(t("hub.journal_standby" if standby else "hub.journal"))
    ask_sections(ctx, "hub")
    ctx.save_env()
    return finished(problems)


def brain(ctx):
    ui = ctx.ui
    here = ctx.plays("hub", "standby")
    options = [("claude", t("brain.claude")), ("api", t("brain.api"))]
    pick = ui.choose("brain.kind", t("brain.kind"), options, default="claude")
    problems, settings = [], {}
    if pick == "claude":
        settings["brain.backend"] = "claude"
        if here:
            problems += claude_login(ctx)
        else:
            ui.note(t("brain.claude_elsewhere"))
    else:
        base = ui.ask("brain.base_url", t("brain.base_url"), example="https://api.example.com/v1")
        model = ui.ask("brain.model", t("brain.model"))
        key = ui.ask("brain.key", t("brain.key"), secret=True)
        if not (base and model and key):
            return Outcome(PARTIAL, t("brain.api_missing"))
        reply = ctx.sys.http("GET", base.rstrip("/") + "/models", headers={"Authorization": f"Bearer {key}"}, timeout=15)
        if reply.ok:
            ui.ok(t("brain.key_ok"))
        else:
            ui.warn(t("brain.key_unchecked", status=reply.status or reply.error))
        settings.update({"brain.backend": "api", "llm_base_url": base.rstrip("/"), "llm_model": model,
                         "llm_api_key": key, "brain.api.provider": ""})
    if not ctx.hub_up():
        problems.append(t("brain.hub_down"))
        ui.warn(t("brain.hub_down"))
        return finished(problems)
    if not ctx.put_settings(settings, usual={"brain.backend": "claude"}):
        problems.append(t("brain.settings_failed"))
    ui.note(t("brain.asking"))
    reply = ctx.api("POST", "/v1/chat", {"text": t("brain.first_line")}, timeout=240)
    answer = reply.data.get("reply") if reply and reply.ok and isinstance(reply.data, dict) else ""
    if answer:
        ui.ok(t("brain.replied"))
        ui.para("  " + str(answer).strip())
    else:
        problems.append(t("brain.no_reply"))
        ui.fail(t("brain.no_reply"))
    return finished(problems)


def claude_login(ctx):
    ui, system = ctx.ui, ctx.sys
    if not system.which("claude"):
        ui.fail(t("brain.no_claude"))
        ui.note(t("brain.install_claude"))
        return [t("brain.no_claude")]
    if claude_logged_in(ctx):
        ui.ok(t("brain.claude_ok"))
        return []
    if ui.confirm("brain.login", t("brain.login"), True):
        system.run(["claude", "auth", "login"], timeout=900, interactive=True)
    if claude_logged_in(ctx):
        ui.ok(t("brain.claude_ok"))
        return []
    ui.fail(t("brain.claude_not_logged_in"))
    return [t("brain.claude_not_logged_in")]


def claude_logged_in(ctx):
    ran = ctx.sys.run(["claude", "auth", "status"], timeout=30)
    if not ran.ok:
        return False
    try:
        return bool(json.loads(ran.out).get("loggedIn"))
    except (ValueError, AttributeError):
        return False


def show_qr(ctx, text):
    if not ctx.sys.which("qrencode"):
        return False
    ran = ctx.sys.run(["qrencode", "-t", "ansiutf8", "-m", "1", text], timeout=10)
    if ran.ok and ran.out:
        ctx.ui.line(ran.out.rstrip("\n"))
        return True
    return False


def pair_code(ctx):
    reply = ctx.api("POST", "/v1/pair/code", {})
    return reply.data if reply and reply.ok and isinstance(reply.data, dict) else None


def talk(ctx):
    ui, problems = ctx.ui, []
    url = ctx.hub_url()
    if not url or not ctx.hub_up():
        problems.append(t("talk.hub_down"))
        ui.warn(t("talk.hub_down"))
    else:
        page = ctx.sys.http("GET", url + "/app/", timeout=5)
        if page.ok:
            ui.ok(t("talk.web_ok", url=url + "/app/"))
        else:
            problems.append(t("talk.web_missing"))
            ui.warn(t("talk.web_missing"))
        code = pair_code(ctx)
        if code:
            ui.para(t("talk.pair", code=code.get("code", "")))
            ui.line("  " + str(code.get("url", "")))
            show_qr(ctx, str(code.get("url", "")))
        else:
            problems.append(t("talk.no_code"))
            ui.warn(t("talk.no_code"))
        problems += cloud_stt(ctx)
    if ui.confirm("talk.telegram", t("talk.telegram"), False):
        problems += telegram(ctx)
    return finished(problems)


def hub_setting(ctx, key):
    reply = ctx.api("GET", f"/v1/settings/{key}")
    value = reply.data.get("value") if reply and reply.ok and isinstance(reply.data, dict) else None
    return str(value or "")


def cloud_stt(ctx):
    ui = ctx.ui
    if hub_setting(ctx, "transcription_api_key"):
        ui.ok(t("talk.stt_set"))
        if not ui.confirm("talk.stt", t("talk.stt_replace"), False):
            return []
    elif not ui.confirm("talk.stt", t("talk.stt"), True):
        return []
    key = ui.ask("talk.stt_key", t("talk.stt_key"), secret=True)
    if not key:
        return [t("talk.stt_missing")]
    base = ui.ask("talk.stt_base", t("talk.stt_base"), default=hub_setting(ctx, "transcription_base_url") or STT_BASE)
    model = ui.ask("talk.stt_model", t("talk.stt_model"), default=hub_setting(ctx, "transcription_model") or STT_MODEL)
    reply = ctx.sys.http("GET", base.rstrip("/") + "/models", headers={"Authorization": f"Bearer {key}"}, timeout=15)
    if not reply.ok:
        ui.warn(t("talk.stt_unchecked", status=reply.status or reply.error))
    if not ctx.put_settings({"transcription_base_url": base.rstrip("/"), "transcription_api_key": key,
                             "transcription_model": model}):
        ui.fail(t("talk.stt_not_saved"))
        return [t("talk.stt_not_saved")]
    ui.ok(t("talk.stt_ok", model=model))
    return []


def telegram(ctx):
    ui = ctx.ui
    ui.para(t("talk.botfather"))
    token = ui.ask("talk.bot_token", t("talk.bot_token"), secret=True)
    if not token:
        return [t("talk.no_bot")]
    reply = ctx.sys.http("GET", f"https://api.telegram.org/bot{token}/getMe", timeout=10)
    if reply.ok and isinstance(reply.data, dict) and reply.data.get("ok"):
        ui.ok(t("talk.bot_ok", name=(reply.data.get("result") or {}).get("username", "")))
    else:
        ui.fail(t("talk.bot_bad"))
        return [t("talk.bot_bad")]
    if ctx.plays("hub"):
        config = ctx.hub_config()
        if config is not None:
            config.set("telegram_bot_token", token)
            config.save()
    if not ctx.put_settings({"telegram_bot_token": token}):
        return [t("talk.bot_not_saved")]
    restart = ctx.api("POST", "/v1/restart", {"reason": "setup: telegram bot token"})
    if restart and restart.ok and isinstance(restart.data, dict) and restart.data.get("ok", True) is not False:
        ui.ok(t("talk.restarting"))
    else:
        ui.warn(t("talk.restart_later"))
    ui.para(t("talk.claim"))
    return []


def mic_check(ctx):
    ui, system = ctx.ui, ctx.sys
    source = system.run(["pactl", "get-default-source"], timeout=10)
    if source.ok and source.out.strip():
        ui.ok(t("voice.mic", name=source.out.strip()))
    ui.pause("voice.speak", t("voice.speak"))
    pcm = system.record(3)
    if not pcm:
        ui.warn(t("voice.no_recording"))
        return False
    rms, peak = level(pcm)
    bar = "#" * min(40, int(peak * 40 + 0.5))
    ui.line(f"      [{bar:<40}] {peak:.2f}")
    if peak >= 0.05:
        ui.ok(t("voice.heard"))
        return True
    ui.warn(t("voice.quiet"))
    return False


def voice(ctx):
    ui, system, paths = ctx.ui, ctx.sys, ctx.paths
    problems = []
    for tool in ("pactl", "pw-record"):
        if not system.which(tool):
            ui.warn(t("voice.missing_tool", tool=tool))
    if not mic_check(ctx):
        problems.append(t("voice.mic_unchecked"))
    mic = ui.ask("voice.mic_device", t("voice.mic_device"), default=current_toml(ctx.paths.voice_config, "mic_device"))
    ctx.ask_key("DIABLO_REPO_DIR", discovered=str(paths.repo), label=t("voice.repo_dir"))
    ctx.save_env()
    ui.note(t("voice.venv"))
    made = make_venv(ctx, paths.repo / ".venv-voice", paths.repo / "voice" / "requirements.txt", system_site=True)
    if made.ok:
        ui.ok(t("voice.venv_ok"))
    else:
        problems.append(t("voice.venv_failed", error=made.err.strip()[-200:]))
        ui.fail(problems[-1])
    token = ctx.token()
    config = ctx.voice_config()
    if config is not None:
        if mic:
            config.set("mic_device", mic)
        config.save()
        ctx.write_client(token)
    if not system.which("uv"):
        problems.append(t("voice.no_uv"))
        ui.fail(problems[-1])
    elif system.run([paths.repo / "deploy" / "ears-install.sh"], cwd=paths.repo, timeout=RUN_LONG).ok \
            and unit_active(ctx, "diablo-ears"):
        ui.ok(t("voice.ears_ok"))
    else:
        problems.append(t("voice.ears_failed"))
        ui.fail(t("voice.ears_failed"))
    problems += desk_units(ctx)
    problems += fetch_piper(ctx)
    for word in ("diablo", "milim"):
        if ui.confirm(f"voice.train.{word}", t("voice.train", word=word.capitalize()), word == "diablo"):
            system.run([paths.repo / "deploy" / "diablo-ears", "train", "--word", word], timeout=RUN_LONG, interactive=True)
    problems += desk_stt(ctx)
    problems += speaking_voice(ctx)
    ask_sections(ctx, "desktop")
    ctx.save_env()
    return finished(problems)


def desk_units(ctx):
    problems = []
    for name in DESK_UNITS:
        if (ctx.paths.repo / "deploy" / f"{name}.service").is_file() and not install_user_unit(ctx, name):
            problems.append(t("voice.unit_failed", name=name))
            ctx.ui.fail(problems[-1])
    if not problems:
        ctx.ui.ok(t("voice.units_ok"))
    return problems


def fetch_piper(ctx):
    ui, system, target = ctx.ui, ctx.sys, ctx.paths.piper
    if (target / "piper").exists() and (target / "voice.onnx").exists():
        ui.ok(t("voice.piper_ok"))
        return []
    ui.note(t("voice.piper_fetch"))
    target.mkdir(parents=True, exist_ok=True)
    tarball = ctx.paths.home / ".cache" / "diablo" / "piper.tar.gz"
    ok = system.download(PIPER_URL, tarball)
    ok = ok and system.run(["tar", "-xzf", tarball, "-C", target, "--strip-components=1"], timeout=300).ok
    for suffix, name in PIPER_VOICE_FILES:
        ok = ok and system.download(f"{PIPER_VOICE}{suffix}?download=true", target / name)
    if tarball.exists():
        tarball.unlink()
    if ok and (system.dry or ((target / "piper").exists() and (target / "voice.onnx").exists())):
        ui.ok(t("voice.piper_ok"))
        return []
    ui.fail(t("voice.piper_failed"))
    return [t("voice.piper_failed")]


def current_toml(path, key):
    try:
        return str(tomllib.loads(Path(path).read_text()).get(key) or "")
    except (OSError, ValueError):
        return ""


def desk_stt(ctx):
    ui, system, paths = ctx.ui, ctx.sys, ctx.paths
    if not system.which("nvidia-smi"):
        ui.note(t("voice.no_gpu"))
        return []
    if not ui.confirm("voice.stt", t("voice.stt"), True):
        return []
    ran = system.run([paths.repo / "deploy" / "stt-install.sh"], cwd=paths.repo, timeout=RUN_LONG)
    if not ran.ok:
        ui.fail(t("voice.stt_failed"))
        return [t("voice.stt_failed")]
    found = discover(system)
    try:
        token = paths.stt_token.read_text().strip()
    except OSError:
        token = ""
    if not found["ip"] or not token:
        ui.warn(t("voice.stt_unlinked"))
        return [t("voice.stt_unlinked")]
    url = f"http://{found['ip']}:8757/v1"
    reply = system.http("GET", url + "/health", headers={"Authorization": f"Bearer {token}"}, timeout=10)
    if reply.ok:
        ui.ok(t("voice.stt_ok"))
    else:
        ui.warn(t("voice.stt_waiting"))
    if not ctx.put_settings({"transcription.local.base_url": url, "transcription.local.api_key": token}):
        return [t("voice.stt_unlinked")]
    return []


def fish_tool(ctx, word, key=None):
    python = ctx.paths.repo / ".venv-voice" / "bin" / "python"
    ran = ctx.sys.run([python, ctx.paths.repo / "deploy" / "setup" / "fishvoice.py", word], input=key, timeout=120)
    try:
        found = json.loads(ran.out)
    except ValueError:
        return None
    return found if isinstance(found, dict) else None


def voice_first(ctx, pick):
    """tts.order with the picked voice in front. Fish joins whenever any key for it is found, so
    another pick has to leave it out, and the built-in voice leaves every cloud voice out."""
    known = [name for name in hub_setting(ctx, "tts.order").replace(" ", "").lower().split(",") if name]
    rest = [name for name in known or TTS_ORDER if name not in ("fish", pick)]
    if pick == "none":
        local = [name for name in rest if name in TTS_LOCAL]
        return {"tts_provider": "none", "tts.order": ",".join(local or TTS_LOCAL)}
    return {"tts.order": ",".join([pick, *rest])}


def save_voice(ctx, values):
    if not ctx.hub_up() or not ctx.put_settings(values):
        return [t("voice.tts_not_saved")]
    return []


def fish_voice(ctx):
    ui, system = ctx.ui, ctx.sys
    ui.note(t("voice.fish_sample"))
    if not (fish_tool(ctx, "sample") or {}).get("ok"):
        ui.note(t("voice.fish_no_sample"))
    ui.note(t("voice.fish_cost"))
    ui.note(t("voice.fish_where", url=FISH_KEYS_URL))
    if system.graphical() and system.which("xdg-open"):
        system.run(["xdg-open", FISH_KEYS_URL], timeout=20)
    for _ in range(FISH_TRIES):
        key = ui.ask("voice.fish_key", t("voice.fish_key"), secret=True)
        if not key:
            if hub_setting(ctx, "fish.api_key"):
                return save_voice(ctx, voice_first(ctx, "fish"))
            return [t("voice.fish_missing")]
        ui.note(t("voice.fish_testing"))
        found = fish_tool(ctx, "test", key)
        if found is None:
            ui.warn(t("voice.fish_unchecked"))
            found = {}
        elif not found.get("ok"):
            ui.warn(t("voice.fish_failed", why=found.get("why", "")))
            continue
        else:
            if found.get("ms"):
                ui.ok(t("voice.fish_worked", ms=found["ms"]))
            if found.get("credit"):
                ui.note(t("voice.fish_balance", credit=found["credit"]))
            elif found.get("no_credit"):
                ui.note(t("voice.fish_no_credit"))
        values = {"fish.api_key": key, **voice_first(ctx, "fish")}
        for name, setting in (("voice", "fish.voice_id"), ("model", "fish.model")):
            if found.get(name) and not hub_setting(ctx, setting):
                values[setting] = found[name]
        return save_voice(ctx, values)
    return [t("voice.fish_missing")]


def speaking_voice(ctx):
    ui, system = ctx.ui, ctx.sys
    options = [("fish", t("voice.tts.fish")), ("cartesia", t("voice.tts.cartesia")), ("none", t("voice.tts.none"))]
    pick = ui.choose("voice.tts", t("voice.tts"), options, default="fish")
    if pick == "fish":
        return fish_voice(ctx)
    if pick != "cartesia":
        return save_voice(ctx, voice_first(ctx, "none"))
    key = ui.ask("voice.tts_key", t("voice.tts_key"), secret=True)
    voice_id = ui.ask("voice.tts_voice", t("voice.tts_voice"))
    if not key or not voice_id:
        return [t("voice.tts_missing")]
    reply = system.http("GET", f"https://api.cartesia.ai/voices/{voice_id}",
                        headers={"X-API-Key": key, "Cartesia-Version": "2024-06-10"}, timeout=15)
    if reply.ok:
        ui.ok(t("voice.tts_ok", name=(reply.data or {}).get("name", voice_id) if isinstance(reply.data, dict) else voice_id))
    else:
        ui.warn(t("voice.tts_unchecked"))
    return save_voice(ctx, {"tts_provider": "cartesia", "tts_api_key": key, "tts_voice_id": voice_id,
                            **voice_first(ctx, "cartesia")})


def hub_updates_itself(ctx):
    reply = ctx.api("GET", "/v1/components")
    data = reply.data if reply and reply.ok and isinstance(reply.data, dict) else {}
    return "autoship" in (data.get("on") or [])


def ask_repos(ctx, standby=False):
    """Whether this hub takes updates from a repo, and which repo is his own code. A no is kept as an
    empty DIABLO_REPO, so the next run does not offer it as a yes again."""
    ui, env = ctx.ui, ctx.env
    followed = env.get("DIABLO_REPO")
    origin = github_repo(ctx)
    fork = "" if origin.lower() == UPSTREAM else origin
    if ui.answers.get("env.DIABLO_REPO"):
        follow = True
    elif env.has("DIABLO_REPO"):
        follow = bool(followed)
    else:
        follow = bool(fork) or (standby and hub_updates_itself(ctx))
    follow = ui.confirm("hub.updates", t("hub.updates"), default=follow)
    own = env.get("DIABLO_OWN_REPO") or (followed if follow else "") or fork or "none"
    env.set("DIABLO_OWN_REPO", own)
    if follow:
        ctx.ask_key("DIABLO_REPO", discovered=origin, label=t("hub.updates_repo"))
    else:
        env.set("DIABLO_REPO", "")
    ctx.ask_key("DIABLO_OWN_REPO", label=t("hub.own_repo"))


def github_repo(ctx):
    ran = ctx.sys.run(["git", "-C", ctx.paths.repo, "remote", "get-url", "origin"], timeout=10)
    found = re.search(r"github\.com[:/]([\w.-]+/[\w.-]+?)(?:\.git)?/?$", ran.out.strip()) if ran.ok else None
    return found.group(1) if found else ""


def phone(ctx):
    ui, problems = ctx.ui, []
    repo = ctx.env.get("DIABLO_REPO") or github_repo(ctx)
    if repo:
        ui.para(t("phone.install", url=f"https://github.com/{repo}/releases"))
    else:
        ui.para(t("phone.build"))
    ui.pause("phone.installed", t("phone.installed"))
    if not ctx.hub_up():
        ui.warn(t("talk.hub_down"))
        return Outcome(PARTIAL, t("talk.hub_down"))
    code = pair_code(ctx)
    if not code:
        ui.warn(t("talk.no_code"))
        return Outcome(PARTIAL, t("talk.no_code"))
    if ctx.sys.which("qrencode"):
        ui.para(t("phone.scan", code=code.get("code", "")))
        if not show_qr(ctx, str(code.get("link", ""))):
            ui.line("  " + str(code.get("link", "")))
    else:
        ui.para(t("phone.link_only"))
        ui.line("  " + str(code.get("link", "")))
    ui.pause("phone.scanned", t("phone.scanned"))
    raw = re.sub(r"[^A-Za-z0-9]", "", str(code.get("code", "")))
    reply = ctx.api("GET", f"/v1/pair/status?code={raw}")
    state = reply.data.get("state") if reply and reply.ok and isinstance(reply.data, dict) else ""
    if state == "paired":
        ui.ok(t("phone.paired", name=reply.data.get("device") or ""))
        if reply.data.get("waits"):
            ui.para(t("phone.approve"))
        return Outcome(DONE)
    ui.warn(t("phone.not_paired"))
    problems.append(t("phone.not_paired"))
    return finished(problems)


def unit_active(ctx, name):
    if ctx.sys.dry:
        return True
    return services.manager().active(ctx.sys.run, name)


def render_unit(ctx, text):
    repo = ctx.env.get("DIABLO_REPO_DIR") or str(ctx.paths.repo)
    return (text.replace("@REPO@", repo).replace("@HOME@", str(ctx.paths.home))
            .replace("@USER@", ctx.sys.user()))


def install_user_unit(ctx, name, start=True):
    system, paths = ctx.sys, ctx.paths
    keeper = services.manager()
    helper = paths.repo / "deploy" / "install-units.sh"
    if keeper is services.systemd and helper.is_file():
        flags = ["--enable", "--restart"] if start else []
        if not system.run([helper, *flags, f"{name}.service"], cwd=paths.repo, timeout=120).ok:
            return False
    else:
        try:
            if not keeper.install(system.run, services.service(name), paths.units, lambda text: render_unit(ctx, text), start):
                return False
        except NotImplementedError as why:
            ctx.ui.warn(str(why))
            return False
    return not start or unit_active(ctx, name)


def offers(ctx, mid):
    """Whether this checkout has a module and he did not switch it off in config.toml."""
    from voice import modules

    return mid in modules.found() and modules.enabled(mid, ctx.voice_settings())


def orb(ctx):
    ui = ctx.ui
    if not offers(ctx, "presence"):
        ui.note(t("components.off", title=t("orb.title")))
        return Outcome(DONE)
    if not ctx.sys.which("qs"):
        ui.fail(t("orb.no_quickshell"))
        return Outcome(FAILED, t("orb.no_quickshell"))
    if install_user_unit(ctx, "diablo-presence"):
        ui.ok(t("orb.ok"))
        return Outcome(DONE)
    ui.fail(t("orb.failed"))
    return Outcome(FAILED, t("orb.failed"))


def hue(ctx):
    ui, system = ctx.ui, ctx.sys
    found = system.hue_discover()
    host = ui.ask("hue.bridge", t("hue.bridge"), default=found[0] if found else "", example="192.0.2.20")
    if not host:
        return Outcome(PARTIAL, t("hue.no_bridge"))
    key, problem = None, ""
    for attempt in range(3):
        ui.pause(f"hue.press.{attempt}", t("hue.press"))
        key, problem = system.hue_pair(host)
        if key:
            break
        ui.warn(t("hue.not_pressed") if problem == "button" else t("hue.error", error=problem))
    if not key:
        return Outcome(PARTIAL, t("hue.not_paired"))
    write_private(ctx.paths.hue_bridge, f"host = {dumps(host)}\nkey = {dumps(key)}\n")
    ui.ok(t("hue.paired"))
    problems = []
    if not ctx.hub_up() or not ctx.put_settings({"hue_bridge_ip": host, "hue_app_key": key}):
        problems.append(t("hue.hub_later"))
    if ctx.plays("desktop") and offers(ctx, "room") and ui.confirm("hue.room", t("hue.room"), False):
        ran = system.run([ctx.paths.repo / "room" / "install.sh"], cwd=ctx.paths.repo / "room", timeout=600)
        if ran.ok:
            ui.ok(t("hue.room_ok"))
        else:
            problems.append(t("hue.room_failed"))
    return finished(problems)


def mail(ctx):
    ui, problems = ctx.ui, []
    if ctx.sys.which("himalaya"):
        ran = ctx.sys.run(["himalaya", "account", "list"], timeout=30)
        (ui.ok if ran.ok else ui.warn)(t("mail.himalaya_ok" if ran.ok else "mail.himalaya_broken"))
        if not ran.ok:
            problems.append(t("mail.himalaya_broken"))
    else:
        ui.warn(t("mail.no_himalaya"))
        problems.append(t("mail.no_himalaya"))
    ask_prefix(ctx, "DIABLO_MAIL_")
    ctx.save_env()
    return finished(problems)


def reminders(ctx):
    ui, system = ctx.ui, ctx.sys
    hubs = [ctx.state.alias] if ctx.plays("hub") else [box["alias"] for box in ctx.boxes_with("hub")]
    target = ui.ask("reminders.host", t("reminders.host"), default=hubs[0] if hubs else "")
    if not target:
        return Outcome(PARTIAL, t("reminders.no_host"))
    ran = system.run([ctx.paths.repo / "reminders" / "deploy" / "install.sh", target], timeout=600)
    if ran.ok:
        ui.ok(t("reminders.ok", host=target))
        return Outcome(DONE)
    ui.fail(t("reminders.failed", host=target))
    return Outcome(FAILED, t("reminders.failed", host=target))


def camera(ctx):
    ui, system, problems = ctx.ui, ctx.sys, []
    devices = system.cameras() if offers(ctx, "camera") else []
    if devices:
        ui.ok(t("camera.found", count=len(devices)))
    device = ""
    if offers(ctx, "camera"):
        device = ctx.ask_key("DIABLO_CAMERA_DEVICE", discovered=devices[0] if devices else "", describe=True)
    if device and ui.confirm("camera.more", t("camera.more"), False):
        ask_prefix(ctx, "DIABLO_CAMERA_", skip={"DIABLO_CAMERA_DEVICE", "DIABLO_CAMERA_URL"})
    ctx.save_env()
    if device:
        ran = system.run([ctx.paths.repo / "deploy" / "camera-install.sh"], cwd=ctx.paths.repo, timeout=600)
        if ran.ok:
            ui.ok(t("camera.ok"))
        else:
            problems.append(t("camera.failed"))
            ui.fail(t("camera.failed"))
    if device and offers(ctx, "vision") and ui.confirm("camera.vision", t("camera.vision"), False):
        ask_prefix(ctx, "DIABLO_VISION_")
        ctx.save_env()
        ran = system.run([ctx.paths.repo / "deploy" / "vision-install.sh"], cwd=ctx.paths.repo, timeout=RUN_LONG)
        if ran.ok:
            ui.ok(t("camera.vision_ok"))
        else:
            problems.append(t("camera.vision_failed"))
        if ran.ok and offers(ctx, "guard") and ui.confirm("camera.guard", t("camera.guard"), False):
            ask_prefix(ctx, "DIABLO_GUARD_", skip={"DIABLO_GUARD_URL"})
            ctx.save_env()
            ran = system.run([ctx.paths.repo / "deploy" / "room-guard-install.sh"], cwd=ctx.paths.repo, timeout=600)
            if ran.ok:
                ui.ok(t("camera.guard_ok"))
            else:
                problems.append(t("camera.guard_failed"))
    if ctx.plays("hub") or ui.confirm("camera.url", t("camera.url_ask"), False):
        ctx.ask_key("DIABLO_CAMERA_URL", describe=True)
        ctx.save_env()
    return finished(problems)


def t3(ctx):
    ui, system = ctx.ui, ctx.sys
    boxes = ctx.fleet()
    if not boxes:
        ui.warn(t("t3.no_fleet"))
        return Outcome(PARTIAL, t("t3.no_fleet"))
    here = system.which("t3")
    if here:
        ui.ok(t("t3.here"))
    for box in boxes:
        default = box.get("t3") or (box["alias"] == ctx.state.alias and bool(here))
        box["t3"] = ui.confirm(f"t3.{box['alias']}", t("t3.runs", alias=box["alias"]), default)
    ctx.set_fleet(boxes)
    ctx.save_env()
    chosen = [box["alias"] for box in boxes if box["t3"]]
    if chosen:
        ui.ok(t("t3.saved", aliases=", ".join(chosen)))
    return Outcome(DONE)


def standby(ctx):
    ui = ctx.ui
    if ctx.plays("standby"):
        ui.para(t("standby.here"))
        return Outcome(DONE) if ctx.state.status("hub") == DONE else Outcome(PARTIAL, t("standby.run_hub"))
    url = ctx.env.get("DIABLO_STANDBY_URL")
    if not url:
        alias = ui.ask("standby.alias", t("network.other.standby"))
        if not alias:
            return Outcome(PARTIAL, t("standby.none"))
        boxes = ctx.fleet()
        box = fleet_box(boxes, alias)
        if "standby" not in box["roles"]:
            box["roles"].append("standby")
        ctx.set_fleet(boxes)
        url = ctx.ask_key("DIABLO_STANDBY_URL", discovered=f"http://{alias}:{HUB_PORT}", label=t("network.standby_url"))
        ctx.save_env()
    reply = ctx.sys.http("GET", url.rstrip("/") + "/v1/standby/status", timeout=5) if url else None
    if reply and reply.ok:
        state = reply.data.get("state", "") if isinstance(reply.data, dict) else ""
        ui.ok(t("standby.ok", state=state))
        return Outcome(DONE)
    ui.para(t("standby.next"))
    return Outcome(PARTIAL, t("standby.not_yet"))


def section_applies(name, roles):
    lowered = name.lower()
    if "hub" in lowered:
        return bool(roles & {"hub", "standby"})
    if "desktop" in lowered or "device" in lowered:
        return "desktop" in roles
    return True


def ask_entries(ctx, entries):
    for entry in entries:
        ctx.ask_key(entry.key, describe=True)


def ask_sections(ctx, word):
    for section in ctx.sections:
        if word in section.name.lower():
            ask_section(ctx, section)


def ask_section(ctx, section, gate=True):
    entries = [entry for entry in section.entries if not owned(entry.key)]
    if not entries or section.name in ctx.offered:
        return 0
    ctx.offered.add(section.name)
    unset = sum(1 for entry in entries if not ctx.env.has(entry.key))
    name = t("values.general") if section.name == GENERAL else section.name
    slug = re.sub(r"[^a-z0-9]+", "-", section.name.lower()).strip("-")
    if gate and not ctx.ui.confirm(f"values.{slug}", t("values.open", name=name, count=len(entries), unset=unset), False):
        return 0
    ask_entries(ctx, entries)
    return len(entries)


def ask_prefix(ctx, prefix, skip=()):
    entries = [entry for section in ctx.sections for entry in section.entries
               if entry.key.startswith(prefix) and entry.key not in skip]
    ask_entries(ctx, entries)


def values(ctx):
    count = 0
    for section in ctx.sections:
        if section_applies(section.name, ctx.roles):
            count += ask_section(ctx, section)
    ctx.save_env()
    return Outcome(DONE, t("values.note", count=count) if count else "")
