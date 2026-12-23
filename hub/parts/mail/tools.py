from ...part import ACT, READ, SPEAK, Tool

MAIL = "a mail you received"

TOOLS = (
    Tool(name="mail_recent", does=READ, looks=True, brings=MAIL, run=".mail:call", label="mail", private=True, locked=False, loaded=0, busy="checking mail",
         order=710),
    Tool(name="mail_search", does=READ, looks=True, brings=MAIL, run=".mail:call", label="mail", private=True, locked=False, loaded=0, busy="checking mail",
         order=720),
    Tool(name="mail_read", does=READ, brings=MAIL, run=".mail:call", label="mail", private=True, locked=False, loaded=0, busy="checking mail", order=730),
    Tool(name="mail_send", does=SPEAK, run=".mail:call", label="mail", private=True, locked=False, loaded=0, busy="checking mail", approved=True,
         asks=True, order=740),
    Tool(name="mail_acknowledge", does=ACT, run=".mail:call", label="mail", private=True, locked=False, loaded=0, busy="checking mail",
         order=760),
    Tool(name="mail_approvals", does=READ, brings=MAIL, run=".mail:call", label="mail", private=True, locked=False, loaded=0, busy="checking mail",
         order=770),
)
