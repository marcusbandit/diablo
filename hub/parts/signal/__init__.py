from ...part import Loop, Part, component

PART = Part(
    id="signal",
    title="Signal",
    order=16,
    needs=(component("chats"),),
    settings={"delivery.signal": "replies"},
    loops=(Loop("signal line", ".line:run"),),
    hooks={"chat app": ".app:shown"},
    keys=("delivery.signal",),
    doc="docs/chats.md",
)
