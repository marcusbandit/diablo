from ...part import Loop, Part, component

PART = Part(
    id="discord",
    title="Discord",
    order=14,
    needs=(component("chats"),),
    settings={"discord.bot_token": "", "delivery.discord": "replies"},
    loops=(Loop("discord line", ".line:run"),),
    hooks={"chat app": ".app:shown"},
    keys=("discord", "delivery.discord"),
    doc="docs/chats.md",
)
