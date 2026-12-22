"""Hears how his Japanese was said, for the hub on the tailnet (accent/service.py)."""

from deploy.services.service import ANY, SETTINGS, SHARE, Service
from voice.need import file, program

ID = "accent"
TITLE = "Pronunciation check"
NEEDS = (program("tailscale"), file("~/.local/share/diablo-accent/venv", "deploy/accent-install.sh run on this box"))
UNITS = (
    Service(
        name="diablo-accent", title="Diablo pronunciation: hears how his Japanese was said, for the hub on the tailnet", box=ANY,
        by="deploy/accent-install.sh", needs=("tailscale",),
        run=f"{SHARE}/diablo-accent/venv/bin/python -W ignore -m accent.service", folder=f"{SHARE}/diablo-accent",
        env_files=(f"-{SETTINGS}",), env=("OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1",),
        gives_up=False, memory="700M", cpu="150%", nice=10,
    ),
)
