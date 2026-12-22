"""What he reads while he sets Slack up."""

CAN = (
    "Send and receive pictures, files and voice notes",
    "Buttons under Diablo's questions",
    "Mention Diablo in a channel and he replies there",
)
COSTS = (
    "Free on every Slack plan",
    "Others in a channel can read Diablo's replies",
)
STEPS = (
    {
        "do": (
            "Pick your workspace and press Next.",
            "Press Create.",
        ),
    },
    {
        "do": (
            "Open Diablo, then Basic Information.",
            "Under App-Level Tokens, press Generate Token and Scopes.",
            "Name it hub, press Add Scope and pick connections:write.",
            "Press Generate and copy the token.",
        ),
        "label": "App-level token",
    },
    {
        "do": (
            "Open Install App and press Install to Workspace.",
            "Press Allow.",
            "Copy the Bot User OAuth Token.",
        ),
        "label": "Bot token",
    },
)
PROBLEMS = {
    "app_token": "Slack did not accept that app-level token. Check it and try again.",
    "app_scope": "That app-level token is missing connections:write. Generate a new one with that scope.",
    "bot_token": "Slack did not accept that bot token. Check it and try again.",
    "apart": "Those tokens are from different Slack apps. Copy both from the same app.",
    "socket": "Socket mode is off for that app. Turn it on in Slack and try again.",
    "away": "Cannot reach Slack right now. Try again in a moment.",
    "revoked": "Slack no longer accepts these tokens. Set it up again.",
}
