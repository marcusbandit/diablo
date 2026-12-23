"""Every line `diablo setup` shows, in one place. Keys are ids the code uses; values are the text,
with {name} slots filled in at run time."""

TEXT = {
    "intro.title": "Diablo, at your service",
    "intro.body": (
        "Diablo is a voice assistant with the manners of a demon butler. Say his name at your desk "
        "and he listens, answers out loud, remembers what matters, and runs tasks across your "
        "machines. You can also reach him from a browser, your phone, or Telegram.\n"
        "This wizard sets everything up one step at a time. Each step shows what it gives you before "
        "asking for anything, and you can skip any step for now and return to it with "
        "`diablo setup <step>`."
    ),
    "step.title": "{number} of {total}: {title}",
    "step.go": "Set this up now?",
    "step.again": "Already set up. Run this step again?",
    "step.later": "Skipped for now. Run `diablo setup {name}` whenever you are ready.",
    "step.done": "Done: {title}.",
    "step.partial": "Partly done: {title}. Still open: {note}. Run `diablo setup {name}` to finish.",
    "step.failed": "Not done: {title}. The problem: {note}. Run `diablo setup {name}` to try again.",
    "step.elsewhere": "{title} only runs on a {roles} machine, not this one.",
    "summary.title": "Where things stand",
    "summary.later": "Still to do: {names}. Run `diablo setup {first}` to pick up the first one.",
    "summary.all_done": "Everything is set up.",
    "components.title": "What the hub runs",
    "components.desk_title": "What this desk runs",
    "components.on": "{title}",
    "components.off": "{title}: switched off",
    "components.needs": "{title}: needs {needs}",
    "components.still_runs": "{unit} still runs. Stop it with `systemctl --user disable --now {unit}`.",
    "components.unreachable": "The hub did not answer, so its parts cannot be listed. Check that it runs with `diablo setup hub`.",
    "stopped": "Setup paused. Everything finished so far is saved.",
    "saved_env": "Saved {keys} to {path}.",
    "saved_client": "Saved hub address and token to {path}.",
    "settings.saved": "Saved {keys} on the hub.",
    "settings.failed": "Could not save {keys} on the hub. Run this step again once the hub is running.",
    "example.missing": "Could not read {path}; asking built-in questions only.",
    "dry.home": "Dry run: no commands will run and nothing will be sent. Files will be written to {path}.",
    "token.paste": "Hub token from ~/diablo-hub/config.toml on the hub",
    "token.fetched": "Fetched the hub token from {alias}.",
    "token.missing": "no hub token; a standby needs the same token as its hub",
    "cli.description": "Set up Diablo on this machine, all at once or one step at a time.",
    "cli.steps": "steps to run; use status to check progress, steps to list them, or components to see what the hub runs",
    "cli.answers": "JSON file of prefilled answers by question id",
    "cli.yes": "accept all defaults without prompting",
    "cli.dry_run": "preview changes without running commands or sending requests",
    "cli.home": "use this directory instead of your home directory",
    "cli.unknown": "Unknown step: {names}. Available steps: {steps}, plus status, steps and components.",

    "role.hub": "Hub: always on, stores his memory, and serves the web and phone apps",
    "role.standby": "Standby: mirrors the hub and takes over if it goes down",
    "role.desktop": "Desktop: the machine you sit at, where he listens and speaks",

    "welcome.title": "Getting started",
    "welcome.payoff": (
        "First, a brief introduction and what role this machine will play. Diablo uses your name, "
        "time zone, and language in every reply:\n"
        "  You: What is on today?\n"
        "  Diablo: Two things, sir. Dentist at ten, and a parcel due after lunch."
    ),
    "welcome.name": "How should he address you",
    "welcome.timezone": "Your time zone",
    "welcome.language": "Your language",
    "welcome.roles": "What role does this machine play? Pick one or more, separated by commas:",
    "welcome.hub_and_standby": "A machine cannot be both the hub and its standby, so keeping it as the hub.",
    "welcome.command": "Installed the `diablo` command and shell completions.",
    "welcome.path": (
        "The `diablo` command was installed in {path}, which this terminal does not search yet; open "
        "a new terminal to use `diablo`, or run `deploy/diablo` from this folder until then."
    ),
    "welcome.taken": "{path} already exists and is not a symlink, left untouched",
    "welcome.hello": "At your service, {name}.",
    "welcome.missing": "time zone or language not set",

    "network.title": "Your machines",
    "network.payoff": (
        "This step sets the address the hub listens on and names your other machines, if you have "
        "any. It works on a home network alone. Tailscale is optional and lets your phone reach the "
        "hub away from home."
    ),
    "network.tailscale": "Tailscale is connected: {ip} on {tailnet}.",
    "network.tailscale_down": "Tailscale is installed but not connected. Run `sudo tailscale up` to use it, or go on with the home network.",
    "network.no_tailscale": "Tailscale was not found. The hub will listen on this machine's home network; add Tailscale later to reach him away from home.",
    "network.lan": "Home network: {subnet}.",
    "network.alias": "SSH name other machines use to reach this one",
    "network.bind": "Address for the hub to listen on",
    "network.hub_url": "Hub URL",
    "network.https_url": "HTTPS URL of this hub, if it has one",
    "network.standby_url": "Standby hub URL",
    "network.other.hub": "SSH name of the hub, if it is another machine",
    "network.other.standby": "SSH name of the standby hub, if you have one",
    "network.other.desktop": "SSH name of your desktop, if it is another machine",
    "network.wake": "Wired MAC address of {alias} for Wake-on-LAN",
    "network.cleartext": "Hosts the phone app may reach over plain HTTP",
    "network.reached": "Reached {alias} over SSH.",
    "network.offline": "Could not reach {alias} over SSH. That is fine if it is powered off.",
    "network.offline_note": "not reachable yet: {aliases}",

    "hub.title": "The hub",
    "hub.payoff": (
        "The hub runs continuously on this machine to store Diablo's memory, keep your history, and "
        "serve the web and phone apps. This step copies it to ~/diablo-hub, installs its packages, "
        "creates a token, and starts the service."
    ),
    "hub.no_python": "neither uv nor python3 is installed",
    "hub.no_bind": "no listen address set",
    "hub.copy_failed": "failed to copy hub files: {error}",
    "hub.code_copied": "Copied hub files to {path}.",
    "hub.building_web": "Building the web app. This takes a minute.",
    "hub.web_copied": "Web app installed.",
    "hub.no_bun": (
        "web app not built because bun is not installed; make sure unzip is installed, run "
        "`curl -fsSL https://bun.sh/install | bash`, open a new terminal, then run `diablo setup hub` again"
    ),
    "hub.no_web": "web app build failed; the output above says why",
    "hub.venv": "Installing Python packages for the hub.",
    "hub.venv_ok": "Hub packages installed.",
    "hub.venv_failed": "failed to install hub packages: {error}",
    "hub.uv_hint": (
        "Installing uv usually fixes this: run `curl -LsSf https://astral.sh/uv/install.sh | sh`, "
        "open a new terminal, then run `diablo setup hub` again."
    ),
    "hub.not_started": "hub service was not started because its Python packages are missing",
    "hub.config_broken": "hub config.toml could not be parsed",
    "hub.token_new": "Created a new hub token and saved it to {path}.",
    "hub.token_kept": "Kept the existing hub token.",
    "hub.sudo": "The hub runs as a system service so it starts on boot. sudo will ask for your password now.",
    "hub.unit_failed": "service failed to install: {error}",
    "hub.linger": "Keep the standby service running after you log out?",
    "hub.healthy": "Hub is running at {url} as {role}.",
    "hub.updates": "Let the hub update itself and run any code merged to a GitHub repo's main branch without asking?",
    "hub.updates_repo": "GitHub repo to take updates from, as owner/name",
    "hub.own_repo": "Your GitHub repo where he may improve his code, as owner/name, or type none if you only use him",
    "hub.unhealthy": "hub did not respond at {url}",
    "hub.journal": "Check logs with `sudo journalctl -u diablo-hub -n 50`.",
    "hub.journal_standby": "Check logs with: journalctl --user -u diablo-standby -n 50",

    "brain.title": "The brain",
    "brain.payoff": (
        "Connect the model that powers Diablo's replies and tools, using Claude Code or an "
        "OpenAI-compatible API key. Once connected, you can talk to him like this:\n"
        "  You: Remind me to call the plumber tomorrow at nine.\n"
        "  Diablo: Noted, sir. I will remind you tomorrow at nine."
    ),
    "brain.kind": "Which backend should Diablo use?",
    "brain.claude": "Claude Code, signed in on the hub (recommended)",
    "brain.api": "OpenAI-compatible API key",
    "brain.claude_elsewhere": "Claude Code runs on the hub. Run `diablo setup brain` on the hub to sign in.",
    "brain.base_url": "API base URL",
    "brain.model": "Model name",
    "brain.key": "API key",
    "brain.api_missing": "base URL, model, or API key missing",
    "brain.key_ok": "API key verified.",
    "brain.key_unchecked": "Could not verify the API key ({status}). Saved it anyway.",
    "brain.hub_down": "hub did not respond yet, so the first reply is still unchecked",
    "brain.settings_failed": "hub did not accept the brain settings",
    "brain.asking": "Sending a test message. The first reply can take a minute.",
    "brain.first_line": "Introduce yourself in one sentence.",
    "brain.replied": "Diablo replied:",
    "brain.no_reply": "no reply received yet",
    "brain.no_claude": "Claude Code is not installed here",
    "brain.install_claude": "Install Claude Code, then run `diablo setup brain` again: https://claude.com/claude-code",
    "brain.claude_ok": "Claude Code is signed in.",
    "brain.login": "Sign in to Claude Code now?",
    "brain.claude_not_logged_in": "Claude Code is not signed in",

    "talk.title": "Web and Telegram",
    "talk.payoff": (
        "Pair a browser to use the web app, and optionally connect a Telegram bot. The web app "
        "keeps your full history, shows active tasks live, and works from any device that can "
        "reach the hub."
    ),
    "talk.hub_down": "hub is not responding yet",
    "talk.web_ok": "Web app is available at {url}.",
    "talk.web_missing": "hub is running, but the web app is not installed yet",
    "talk.pair": "Open this link in your browser to pair it. The code {code} expires in a few minutes:",
    "talk.no_code": "could not get a pairing code",
    "talk.stt": "Turn voice notes from Telegram and the phone into text with a cloud speech to text key?",
    "talk.stt_set": "The hub already has a cloud speech to text key.",
    "talk.stt_replace": "Replace it?",
    "talk.stt_key": "Speech to text API key",
    "talk.stt_base": "Speech to text API base URL",
    "talk.stt_model": "Speech to text model",
    "talk.stt_ok": "Voice notes will be transcribed with {model}.",
    "talk.stt_unchecked": "Could not verify the speech to text key ({status}). Saved it anyway.",
    "talk.stt_missing": "no speech to text key for voice notes",
    "talk.stt_not_saved": "hub did not accept the speech to text settings",
    "talk.telegram": "Set up a Telegram bot as well?",
    "talk.botfather": (
        "In Telegram, open a chat with @BotFather and send /newbot. Choose a display name, then a "
        "username ending in bot, and paste the token BotFather sends you."
    ),
    "talk.bot_token": "Bot token",
    "talk.no_bot": "no bot token provided",
    "talk.bot_ok": "Verified Telegram bot @{name}.",
    "talk.bot_bad": "Telegram rejected that bot token",
    "talk.bot_not_saved": "hub did not accept the bot token",
    "talk.restarting": "Restarting the hub to bring the bot online.",
    "talk.restart_later": "The bot will start the next time the hub restarts.",
    "talk.claim": "Send your new bot any message in Telegram. If Diablo asks, tap It's me.",

    "voice.title": "Voice at your desk",
    "voice.payoff": (
        "Say his name at your desk to wake him, hear spoken replies, and keep talking briefly "
        "without repeating the wake word. This step tests your microphone, installs the voice "
        "service, trains wake words, and picks a speaking voice. Expect a few gigabytes of "
        "packages."
    ),
    "voice.missing_tool": "{tool} is not installed; the microphone check requires PipeWire.",
    "voice.mic": "Default microphone: {name}.",
    "voice.speak": "Press Enter, then speak for three seconds.",
    "voice.no_recording": "Could not record audio from the microphone.",
    "voice.heard": "Microphone level looks good.",
    "voice.quiet": "Recording was very quiet. Check your microphone and input volume.",
    "voice.mic_unchecked": "microphone not verified",
    "voice.mic_device": "Part of the microphone name, or press Enter for default",
    "voice.repo_dir": "Path to this Diablo repository",
    "voice.venv": "Installing voice packages. This takes a few minutes the first time.",
    "voice.venv_ok": "Voice packages installed.",
    "voice.venv_failed": "failed to install voice packages: {error}",
    "voice.ears_ok": "Voice listener is running.",
    "voice.ears_failed": "voice listener failed to start",
    "voice.no_uv": "uv is not installed, so the voice listener cannot be installed",
    "voice.units_ok": "The worker pool, fast panel and stagehand are running.",
    "voice.unit_failed": "{name} failed to start",
    "voice.piper_fetch": "Downloading the built-in offline voice.",
    "voice.piper_ok": "The built-in offline voice is installed.",
    "voice.piper_failed": "the built-in offline voice did not download",
    "voice.train": "Train the {word} wake word now?",
    "voice.no_gpu": "No NVIDIA GPU found, so speech to text stays on the hub.",
    "voice.stt": "Run local speech to text on this GPU?",
    "voice.stt_failed": "local speech to text failed to install",
    "voice.stt_unlinked": "local speech to text is not linked to the hub yet",
    "voice.stt_ok": "Local speech to text is running.",
    "voice.stt_waiting": "Local speech to text is starting. The hub will use it once it responds.",
    "voice.tts": "Which speaking voice should Diablo use?",
    "voice.tts.fish": "Fish Audio: the most expressive, requires an API key",
    "voice.tts.cartesia": "Cartesia: fast and natural, requires an API key",
    "voice.tts.none": "Built-in voice: free and offline",
    "voice.fish_sample": "Playing a short voice sample.",
    "voice.fish_no_sample": "Could not play the sample.",
    "voice.fish_cost": (
        "It costs about 15 dollars per million characters of English, roughly a third of Cartesia. "
        "It needs the internet, and without it he uses the voice on this computer."
    ),
    "voice.fish_where": "Sign in at {url}, click Create API key, and copy it.",
    "voice.fish_key": "Fish Audio API key, or press Enter to skip",
    "voice.fish_testing": "Testing your key with a short spoken line.",
    "voice.fish_worked": "Your key works. First sound arrived in {ms} milliseconds.",
    "voice.fish_balance": "You have {credit} dollars in credit left.",
    "voice.fish_no_credit": (
        "Your account has no credit yet, so he uses the free tier for now. "
        "Add credit under API Billing to lift its limits."
    ),
    "voice.fish_failed": "That key did not work ({why}).",
    "voice.fish_unchecked": "Could not test that key. Saved it anyway.",
    "voice.fish_missing": "Fish Audio key not set",
    "voice.tts_key": "Cartesia API key",
    "voice.tts_voice": "Cartesia voice ID",
    "voice.tts_missing": "Cartesia API key or voice ID missing",
    "voice.tts_ok": "Verified voice {name}.",
    "voice.tts_unchecked": "Could not verify that voice. Saved it anyway.",
    "voice.tts_not_saved": "hub did not accept the voice settings",

    "phone.title": "Phone app",
    "phone.payoff": (
        "Use the phone app to talk to Diablo, review completed tasks, answer questions, and receive "
        "reminders on the go. Pairing only takes a quick QR scan."
    ),
    "phone.install": "Install the latest release from {url}.",
    "phone.build": "Build and install the app from app/ (see docs/app-map.md).",
    "phone.installed": "Press Enter once the app is installed on your phone.",
    "phone.scan": "Open the app, tap Pair, and scan this QR code, or enter {code}.",
    "phone.link_only": "Open the app, tap Pair, and paste this link:",
    "phone.scanned": "Press Enter once the app confirms it is paired.",
    "phone.paired": "Paired with {name}.",
    "phone.approve": "Open Diablo in the browser you paired first, then tap It's mine.",
    "phone.not_paired": "phone is not paired yet",

    "orb.title": "Screen orb",
    "orb.payoff": (
        "Show a small orb beside your cursor when Diablo is listening, thinking, or speaking, with "
        "replies displayed as cards. Requires Quickshell."
    ),
    "orb.no_quickshell": "Quickshell is not installed",
    "orb.ok": "Screen orb is running.",
    "orb.failed": "screen orb failed to start",

    "hue.title": "Hue lights",
    "hue.payoff": (
        "Connect a Philips Hue bridge so Diablo can switch and dim your lights on request. On a "
        "desktop, your room lighting can also adapt automatically to what you are doing."
    ),
    "hue.bridge": "Philips Hue bridge address",
    "hue.no_bridge": "no Philips Hue bridge address provided",
    "hue.press": "Press the link button on top of the bridge, then press Enter.",
    "hue.not_pressed": "The bridge did not detect the button press yet.",
    "hue.error": "Bridge error: {error}",
    "hue.not_paired": "bridge pairing did not finish",
    "hue.paired": "Philips Hue bridge paired.",
    "hue.hub_later": "bridge settings not saved to the hub yet",
    "hue.room": "Let the lights follow what is on this desktop?",
    "hue.room_ok": "Room lighting service installed.",
    "hue.room_failed": "room lighting service failed to install",

    "mail.title": "Mail handling",
    "mail.payoff": (
        "Let Diablo scan incoming mail, separate what matters from noise, and surface important "
        "messages. Uses himalaya configured with your accounts."
    ),
    "mail.no_himalaya": "himalaya is not installed",
    "mail.himalaya_ok": "himalaya accounts detected.",
    "mail.himalaya_broken": "himalaya is installed, but listing accounts failed",

    "reminders.title": "Reminder service",
    "reminders.payoff": (
        "Set reminders by voice, chat, or the phone app. They survive restarts and fire exactly "
        "once."
    ),
    "reminders.host": "SSH name of the machine running reminders",
    "reminders.no_host": "no reminders host selected",
    "reminders.ok": "Reminders installed on {host}.",
    "reminders.failed": "failed to install reminders on {host}",

    "camera.title": "Room camera",
    "camera.payoff": (
        "Use a webcam so Diablo can see who is in the room, read simple gestures, and check your "
        "desk. Video stays strictly on your tailnet."
    ),
    "camera.found": "Found {count} camera(s).",
    "camera.more": "Customize rotation, resolution, and frame rate?",
    "camera.ok": "Camera service is running.",
    "camera.failed": "camera service failed to start",
    "camera.vision": "Also run pose and object detection on this machine?",
    "camera.vision_ok": "Vision service is running.",
    "camera.vision_failed": "vision service failed to start",
    "camera.guard": "Lock the desktop when somebody comes into the room while you are out?",
    "camera.guard_ok": "Room guard is running.",
    "camera.guard_failed": "room guard failed to start",
    "camera.url_ask": "Configure the camera URL on the hub?",

    "t3.title": "T3 Code",
    "t3.payoff": (
        "T3 Code is a separate app for running coding agents. Connect it so Diablo can launch coding "
        "threads on your machines, track their progress, and notify you when one needs input. This "
        "step is optional, so skip it if you do not use T3 Code."
    ),
    "t3.no_fleet": "no machines configured yet; run `diablo setup network` first",
    "t3.here": "T3 Code is installed on this machine.",
    "t3.runs": "Does {alias} run T3 Code?",
    "t3.saved": "Saved T3 Code machines: {aliases}.",

    "standby.title": "Standby hub",
    "standby.payoff": (
        "Add a second always-on machine to take over if the main hub goes down. Your phone keeps "
        "working during an outage, and changes sync back once the hub returns."
    ),
    "standby.here": "This machine is already assigned the standby role and is set up in the hub step.",
    "standby.run_hub": "run `diablo setup hub` on this machine",
    "standby.none": "no standby machine configured",
    "standby.ok": "Standby hub responded ({state}).",
    "standby.next": "Run `diablo setup` on the standby machine and choose the standby role.",
    "standby.not_yet": "standby hub is not responding yet",

    "values.title": "Other settings",
    "values.payoff": (
        "Review any remaining optional settings, grouped by topic. Each group shows how many are "
        "still unset, and pressing Enter keeps any existing value."
    ),
    "values.general": "General",
    "values.open": "{name}: {count} settings, {unset} unset. Review them?",
    "values.note": "{count} settings reviewed",
}


class Slots(dict):
    def __missing__(self, key):
        return "{" + key + "}"


def t(key, **slots):
    text = TEXT.get(key)
    if text is None:
        return key
    return text.format_map(Slots(slots)) if slots else text
