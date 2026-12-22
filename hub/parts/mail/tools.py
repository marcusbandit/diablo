from ...part import Tool

TOOLS = (
    Tool(name="mail_recent", run=".mail:call", label="mail", private=True, locked=False, loaded=0, busy="checking mail",
         order=710),
    Tool(name="mail_search", run=".mail:call", label="mail", private=True, locked=False, loaded=0, busy="checking mail",
         order=720),
    Tool(name="mail_read", run=".mail:call", label="mail", private=True, locked=False, loaded=0, busy="checking mail", order=730),
    Tool(name="mail_send", run=".mail:call", label="mail", private=True, locked=False, loaded=0, busy="checking mail", approved=True, order=740),
    Tool(name="mail_acknowledge", run=".mail:call", label="mail", private=True, locked=False, loaded=0, busy="checking mail",
         order=760),
    Tool(name="mail_approvals", run=".mail:call", label="mail", private=True, locked=False, loaded=0, busy="checking mail",
         order=770),
)
