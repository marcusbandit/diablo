from ...part import Loop, Part, component

PART = Part(
    id="whatsapp",
    title="WhatsApp",
    order=15,
    needs=(component("chats"),),
    settings={"delivery.whatsapp": "replies"},
    loops=(Loop("whatsapp line", ".line:run"),),
    hooks={"chat app": ".app:shown"},
    keys=("delivery.whatsapp",),
    doc="docs/chats.md",
)
