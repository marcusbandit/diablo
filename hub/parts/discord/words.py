"""What he reads while he sets Discord up."""

CAN = (
    "Send and receive pictures, files and voice notes",
    "Buttons under Diablo's questions",
    "Mention Diablo in a server and he replies there",
)
COSTS = (
    "Free",
    "Others in a server can read Diablo's replies",
)
STEPS = (
    {
        "do": (
            "Press New Application, name it Diablo and press Create.",
            "Open Bot and press Reset Token.",
            "Copy the token.",
        ),
        "label": "Bot token",
    },
    {
        "do": (
            "Make your own server in Discord if you do not have one yet.",
            "Pick it on this page and press Authorize.",
        ),
    },
)
COMMANDS = {
    "stop": "Cancel what Diablo is doing",
    "new": "Start a fresh page",
    "status": "Show how things stand",
    "help": "Show the commands",
}
PROBLEMS = {
    "token": "Discord did not accept that token. Check it and try again.",
    "person": "That is a user token. Use a bot token instead.",
    "away": "Cannot reach Discord right now. Try again in a moment.",
    "revoked": "Discord no longer accepts this token. Set it up again.",
}
