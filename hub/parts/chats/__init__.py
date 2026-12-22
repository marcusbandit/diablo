from ...part import Field, Part, Screen, Trigger, component

PART = Part(
    id="chats",
    title="Chat apps",
    order=12,
    needs=(component("connections"),),
    screens=(Screen("chats", "Chat apps", icon="chats", words="telegram slack discord whatsapp signal message bot", place=44),),
    tables=".store:TABLES",
    routes=".routes:router",
    hooks={
        "copy out": ".talk:copy",
        "card out": ".talk:card_out",
        "question": ".talk:on_question",
        "tool guards": ".program:hook_entry",
        "kept from his shell": ".program:folders",
    },
    triggers=(Trigger("chats.message", "Someone mentions Diablo in a chat app", "Somebody else than he wrote to Diablo by name in a channel he is in "
                      "too. The text is their message. Nobody has answered it.", fields=(Field("from", "From"), Field("app", "App")), who="from", order=60),),
    doc="docs/chats.md",
)
