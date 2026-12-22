from ...part import SPEAK, Tool


def address(arguments):
    """The agent's own address, so his Always holds for that one whatever it is called."""
    from ... import owner
    from ..mail import mailbox

    return mailbox.agent_address(arguments.get("to") or owner.peer())


TOOLS = (
    Tool(name="mail_agent", does=SPEAK, to=address, run="...parts.mail.mail:call", label="mail", private=True, locked=False, loaded=0,
         busy="checking mail", order=750),
)
