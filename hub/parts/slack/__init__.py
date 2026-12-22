from ...part import Loop, Part, component

PART = Part(
    id="slack",
    title="Slack",
    order=13,
    needs=(component("chats"),),
    settings={"delivery.slack": "replies"},
    loops=(Loop("slack line", ".line:run"),),
    hooks={"chat app": ".app:shown"},
    keys=("delivery.slack",),
    doc="docs/chats.md",
)
