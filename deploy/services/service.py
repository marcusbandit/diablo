"""One program that runs by itself on a box, as every way of running it reads it (docs/install.md).

Paths may hold @REPO@, the checkout the desk runs from, @HOME@ and @USER@; %h is the home folder too, the
way systemd writes it. A service with `watchdog_s` tells systemd that it is alive and is started again once it
stops doing so. `notes` keep the reason beside a line of the unit, by the name of that line, with a number behind
it for the second of the same name."""

from dataclasses import dataclass, field

DESKTOP, HUB, STANDBY, ANY = "desktop", "hub", "standby", "any"
SETTINGS = "%h/.config/diablo/local.env"
SHARE = "%h/.local/share"


@dataclass(frozen=True, kw_only=True)
class Timer:
    title: str
    after_boot: str
    every: str


@dataclass(frozen=True, kw_only=True)
class Service:
    name: str
    title: str
    run: str
    box: str
    by: str
    needs: tuple = ()
    folder: str = ""
    start_with: str = "login"
    system: bool = False
    once: bool = False
    timer: Timer | None = None
    after: tuple = ()
    wants: tuple = ()
    env: tuple = ()
    env_files: tuple = ()
    before: str = ""
    restart: str = "always"
    restart_s: int = 3
    gives_up: bool = True
    stop_s: int = 0
    watchdog_s: int = 0
    memory: str = ""
    cpu: str = ""
    cpu_weight: int = 0
    nice: int = 0
    idle_disk: bool = False
    out_of_memory: str = ""
    explicit: bool = False
    about: str = ""
    notes: dict = field(default_factory=dict)
    order: tuple = ()
