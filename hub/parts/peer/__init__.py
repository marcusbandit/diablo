from ... import localenv
from ...part import Part, check, component
from .tools import TOOLS


def address():
    from ... import mailbox

    return bool(mailbox.addresses("mail.autoreply"))


def name():
    from ... import settings

    return bool(localenv.get("DIABLO_PEER_NAME").strip() or settings.get("mail.names"))


PART = Part(
    id="peer",
    title="Mail with a peer agent",
    order=90,
    needs=(
        check("peer address", address, "DIABLO_MAIL_AGENT or the mail.autoreply setting"),
        check("peer name", name, "DIABLO_PEER_NAME or the mail.names setting"),
        component("mail"),
    ),
    modules=("jorbis",),
    tools=TOOLS,
    doc="docs/mail.md",
)
