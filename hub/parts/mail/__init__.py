from ...part import Loop, Part, check, program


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
    packs=("mail",),
    loops=(Loop("mailbox"), Loop("mail news")),
    switch="DIABLO_MAIL",
    doc="docs/mail.md",
)
