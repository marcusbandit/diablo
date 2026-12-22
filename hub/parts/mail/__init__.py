from ...part import Loop, Part, Row, Uses, check, program
from .settings import SETTINGS
from .tools import TOOLS


def accounts():
    from ... import mailbox

    return bool(mailbox.accounts())


PART = Part(
    id="mail",
    title="Mail",
    order=80,
    needs=(
        program("himalaya", "DIABLO_HIMALAYA", "/usr/local/bin/himalaya"),
        check("mail accounts", accounts, "DIABLO_MAIL_ACCOUNTS or the mail.accounts setting"),
    ),
    modules=("mail",),
    tools=TOOLS,
    packs=("mail",),
    loops=(Loop("mailbox", "...mailbox:run"), Loop("mail news", "...mailnews:run")),
    uses=(
        Uses("mail.people", "Mail from people", "mail.model.priority", "mail.effort.priority"),
        Uses("mail.machines", "Automated mail", "mail.model.default", "mail.effort.default"),
        Uses("mail.replies", "Mail replies", "mail.model.reply", "mail.effort.reply"),
    ),
    switch="DIABLO_MAIL",
    settings=SETTINGS,
    doc="docs/mail.md",
    page=(
        Row("mail.announce", "speaks", "Tells you about important mail"),
        Row("mail.announce_spoken", "speaks", "Reads important mail aloud"),
    ),
    keys=("mail",),
)
