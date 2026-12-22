"""The services of Diablo's own, the ones setup installs together in their order. Those of a folder that can go, such as
camera/, are in its desk.py."""

from .service import ANY, DESKTOP, HUB, SETTINGS, STANDBY, Service

VOICE = "@REPO@/.venv-voice/bin/python"
UVICORN = "uvicorn hub.server:app --host ${DIABLO_HUB_BIND} --port 8755 --timeout-graceful-shutdown 5"
GIVE_BACK = "MALLOC_ARENA_MAX=2 MALLOC_MMAP_THRESHOLD_=1048576 MALLOC_TRIM_THRESHOLD_=8388608"
SETUP_VOICE = "diablo setup voice"

SERVICES = (
    Service(
        name="diablo-ears", title="Diablo ears: say his name, he listens, he answers", box=DESKTOP,
        by="deploy/ears-install.sh", needs=(".venv-voice", "pw-play", "pactl"),
        run=f"{VOICE} -m voice.ears run", folder="@REPO@", start_with="desktop",
        after=("graphical-session.target", "pipewire.service", "gvoice.service"), wants=("pipewire.service",),
        env=("ORT_LOGGING_LEVEL=3", GIVE_BACK), memory="2000M", out_of_memory="continue",
        notes={
            "Environment 2": "Dozens of threads on glibc's own settings each keep freed memory to themselves; with these it goes back.",
            "MemoryMax": "The old 1500M killed a line half said (#740). What the ears need, measured: docs/ears.md, Memory.",
            "OOMPolicy": "The mouth worker and a live session give way first (voice/state.py, give_way); one of them killed is no reason to stop\n"
                         "the ears in the middle of his line.",
        },
    ),
    Service(
        name="diablo-kokoro", title="Diablo's local voice: Kokoro-82M for the ears when Cartesia cannot speak", box=DESKTOP,
        by="deploy/ears-install.sh", needs=(".venv-voice",),
        run=f"{VOICE} -m voice.kokoro_server 8769", folder="@REPO@", after=("default.target",),
        env=(GIVE_BACK,), restart_s=1, gives_up=False, memory="3G",
        notes={"MemoryMax": "Measured at about 2.1 GB resident with every voice loaded. Its own cap, apart from the ears:\n"
                            "an OOM here costs a line in Piper's voice, never the ears."},
    ),
    Service(
        name="diablo-livewords", title="Diablo writes down what he says while he says it, for the chat", box=DESKTOP,
        by="deploy/livewords-install.sh", needs=(".venv-voice",),
        run=f"{VOICE} -m voice.livewords_server", folder="@REPO@", after=("default.target",),
        env=(GIVE_BACK,), restart_s=1, gives_up=False, memory="3G", cpu="200%", cpu_weight=1000,
        notes={
            "MemoryMax": "With the second Japanese reader the three models hold 2 GB over practice answers; a long line in coach mode comes on\n"
                         "top of that.\n"
                         "Its own cap, apart from the ears: an OOM here costs the live words of one line, never the ears.",
            "CPUQuota": "Two cores at most, and a build on the same box does not make the words late.",
        },
    ),
    Service(
        name="diablo-stt", title="Diablo local speech to text: Whisper on the GPU for the hub on the tailnet", box=DESKTOP,
        by="deploy/stt-install.sh", needs=(".venv-stt", "nvidia-smi", "tailscale"),
        run="/bin/sh -c 'ip=\"$${DIABLO_STT_BIND:-$(tailscale ip -4 | head -n1)}\"; [ -n \"$$ip\" ] || exit 1; "
            "exec @REPO@/.venv-stt/bin/python -m voice.stt_server --host \"$$ip\" --port \"$${DIABLO_STT_PORT:-8757}\"'",
        folder="@REPO@", start_with="desktop", after=("graphical-session.target",),
        env=(GIVE_BACK,), env_files=(f"-{SETTINGS}", "-%h/.config/diablo-stt/env"), order=("Environment", "EnvironmentFile"),
        restart_s=1, gives_up=False, memory="4G", cpu="400%",
    ),
    Service(
        name="diablo-pool", title="Diablo pool, the coordinator and the worker demons", box=DESKTOP,
        by=SETUP_VOICE, needs=(".venv-voice",), run=f"{VOICE} -m pool", folder="@REPO@", restart_s=5,
    ),
    Service(
        name="diablo-fast", title="Diablo fast tongue", box=DESKTOP, by=SETUP_VOICE, needs=(".venv-voice",),
        run=f"{VOICE} -m pool.panel", folder="@REPO@", after=("pipewire.service",), restart_s=5,
    ),
    Service(
        name="diablo-stagehand", title="Diablo stagehand, keeps the stage standing", box=DESKTOP, by=SETUP_VOICE, needs=("tmux",),
        run="@REPO@/deploy/stagehand.sh", after=("graphical-session.target",), restart_s=5,
    ),
    Service(
        name="diablo-llm", title="Diablo local brain: llama-server on 127.0.0.1 for offline agent work (docs/local-brain.md)", box=ANY,
        by="deploy/install-units.sh", needs=("~/.config/diablo/llm.env",),
        run="/bin/sh -c 'exec \"$LLM_SERVER\" --host 127.0.0.1 --port \"$${LLM_PORT:-8090}\" --model \"$LLM_MODEL\" "
            "--alias diablo-local --sleep-idle-seconds \"$${LLM_IDLE:-600}\" $LLM_ARGS'",
        env_files=("%h/.config/diablo/llm.env",), restart="on-failure", restart_s=5, memory="17G", cpu="1200%",
        notes={
            "EnvironmentFile": "LLM_SERVER, LLM_MODEL and LLM_ARGS live on the box, never in the repo.",
            "ExecStart": "The model leaves memory after LLM_IDLE seconds without a request and comes\n"
                         "back on the next one, so the unit can stay on without holding the RAM.",
        },
    ),
    Service(
        name="diablo-hub", title="Diablo hub", box=HUB, by="diablo setup hub", needs=("~/diablo-hub/venv", "DIABLO_HUB_BIND"),
        run=f"@HOME@/diablo-hub/venv/bin/{UVICORN}", folder="@HOME@/diablo-hub", system=True, start_with="boot",
        after=("network-online.target", "time-sync.target", "tailscaled.service"), wants=("network-online.target", "time-sync.target"),
        env_files=("@HOME@/.config/diablo/local.env",), env=("DIABLO_HUB_CONFIG=@HOME@/diablo-hub/config.toml",), stop_s=20,
        notes={"User": "A template: deploy/hub-install.sh fills in @USER@ and @HOME@ for the box it installs on.\n"
                       "DIABLO_HUB_BIND (this box's Tailscale IP) and the other per-box values come from local.env,\n"
                       "written by scripts/setup-local.sh. Without it the unit refuses to start rather than guess."},
    ),
    Service(
        name="diablo-standby", title="Diablo standby hub (serves the phone when the main hub is down)", box=STANDBY,
        by="deploy/ship-standby.sh", needs=("~/diablo-hub/venv", "DIABLO_HUB_BIND"),
        run=f"%h/diablo-hub/venv/bin/{UVICORN}", folder="%h/diablo-hub",
        after=("network-online.target",), wants=("network-online.target",),
        env_files=(SETTINGS,), env=("DIABLO_HUB_CONFIG=%h/diablo-hub/config.toml", GIVE_BACK), stop_s=20,
    ),
    Service(
        name="diablo-door", title="Diablo's tailnet door, http://diablo in front of the hub", box=HUB,
        by="deploy/door-up.sh", needs=("tailscale",),
        run="/usr/sbin/tailscaled --tun=userspace-networking --statedir=%h/.local/state/diablo-door "
            "--socket=%h/.local/state/diablo-door/tailscaled.sock --port=0",
        restart="on-failure", restart_s=5,
        about="Diablo's tailnet door: a second Tailscale node named `diablo`, run in userspace by the\n"
              "hub's user, whose Tailscale Serve puts the hub at http://diablo and\n"
              "https://diablo.<tailnet>.ts.net. Serve tells the hub who is calling, so the web app\n"
              "pairs an owner's browser with no code. Set up once with deploy/door-up.sh.",
    ),
)
