from ...part import SPEAK, Tool


def address(arguments):
    """The agent's own address, so his Always holds for that one whatever it is called."""
    from ... import owner
    from ..mail import mailbox

    return mailbox.agent_address(arguments.get("to") or owner.peer())


def shown(arguments):
    """The mail as it goes out, for his card."""
    from ..mail import mailbox

    return {"question": f"Send this to {address(arguments)}?", "yes": "Yes, send the mail", "no": "No, don't send it", "body": str(arguments.get("text") or "").strip(),
            "fields": [{"label": "To", "value": address(arguments)}, {"label": "Subject", "value": mailbox.tagged(arguments.get("subject"))}]}


TOOLS = (
    Tool(name="mail_agent", does=SPEAK, to=address, card=".tools:shown", run="...parts.mail.mail:call", label="mail", private=True, locked=False, loaded=0,
         busy="checking mail", order=750),
)
