"""A service as a systemd unit, and the systemd of this login: put a unit in, start it, ask after it."""

NAME = "systemd"
DESK_SESSION = "graphical-session.target"
STARTS = {"login": "default.target", "desktop": DESK_SESSION, "boot": "multi-user.target"}


def _lines(service):
    """The [Service] lines in the order the units write them; a value of None leaves its line out."""
    limited = service.memory or None
    found = [
        ("Type", "oneshot" if service.once else "notify" if service.watchdog_s else "simple" if service.explicit else None),
        ("User", "@USER@" if service.system else None),
        ("WorkingDirectory", service.folder or None),
        *(("EnvironmentFile", path) for path in service.env_files),
        *(("Environment", values) for values in service.env),
        ("ExecStartPre", service.before or None),
        ("ExecStart", service.run),
        ("TimeoutStopSec", service.stop_s or None),
        ("Restart", None if service.once else service.restart),
        ("RestartSec", None if service.once else service.restart_s),
        ("WatchdogSec", service.watchdog_s or None),
        ("MemoryMax", limited),
        ("MemorySwapMax", limited and 0),
        ("CPUQuota", service.cpu or None),
        ("CPUWeight", service.cpu_weight or None),
        ("Nice", service.nice or None),
        ("IOSchedulingClass", "idle" if service.idle_disk else None),
        ("OOMPolicy", service.out_of_memory or None),
    ]
    found = [(key, value) for key, value in found if value is not None]
    place = {key: at for at, key in enumerate(service.order)}
    if not place:
        return found
    moved = sorted((line for line in found if line[0] in place), key=lambda line: place[line[0]])
    first = next(at for at, line in enumerate(found) if line[0] in place)
    rest = [line for line in found if line[0] not in place]
    return [*rest[:first], *moved, *rest[first:]]


def _section(title, lines, notes):
    out, seen = [f"[{title}]"], {}
    for key, value in lines:
        seen[key] = seen.get(key, 0) + 1
        note = notes.get(key if seen[key] == 1 else f"{key} {seen[key]}")
        out += [f"# {line}" for line in note.splitlines()] if note else []
        out.append(f"{key}={value}")
    return "\n".join(out) + "\n"


def _head(service):
    lines = [("Description", service.title)]
    if service.after:
        lines.append(("After", " ".join(service.after)))
    if service.start_with == "desktop":
        lines.append(("PartOf", DESK_SESSION))
    if service.wants:
        lines.append(("Wants", " ".join(service.wants)))
    if not service.gives_up:
        lines.append(("StartLimitIntervalSec", 0))
    return lines


def files(service):
    """{file name: text} of a service, with its placeholders still in it: the files in deploy/."""
    top = "".join(f"# {line}\n" for line in service.about.splitlines())
    parts = [_section("Unit", _head(service), {}), _section("Service", _lines(service), service.notes)]
    if not service.timer:
        parts.append(_section("Install", [("WantedBy", STARTS[service.start_with])], {}))
    found = {f"{service.name}.service": top + "\n".join(parts)}
    if service.timer:
        when = service.timer
        found[f"{service.name}.timer"] = "\n".join([
            _section("Unit", [("Description", when.title)], {}),
            _section("Timer", [("OnBootSec", when.after_boot), ("OnUnitInactiveSec", when.every), ("Persistent", "true")], {}),
            _section("Install", [("WantedBy", "timers.target")], {})])
    return found


def active(run, name):
    return run(["systemctl", "--user", "is-active", name], timeout=10).out.strip() in ("active", "activating")


def install(run, service, folder, fill, start=True):
    """Writes the unit files of a service and starts it, its timer when it has one. `run` runs a command and `fill` puts
    the paths of this box in."""
    folder.mkdir(parents=True, exist_ok=True)
    for name, text in files(service).items():
        (folder / name).write_text(fill(text))
    commands = [["systemctl", "--user", "daemon-reload"]]
    unit = f"{service.name}.{'timer' if service.timer else 'service'}"
    if start:
        commands += [["systemctl", "--user", "enable", "-q", unit], ["systemctl", "--user", "restart", unit]]
    return all(run(argv, timeout=60).ok for argv in commands)
