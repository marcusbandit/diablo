from ...part import Tool

TOOLS = (
    Tool(name="mail_agent", run="...parts.mail.mail:call", label="mail", private=True, locked=False, loaded=0, busy="checking mail",
         order=750),
)
