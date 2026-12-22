"""What is said about putting something online, to him and to his brain."""

PROBLEMS = {
    "device": "Only you can do that from a paired device.",
    "off": "Connect a host on the Online page first.",
    "leave": "You still have pages online. Take them down first, or they stay there.",
    "standby": "The main hub is down, and only that one puts pages online or takes them down.",
    "token": "That token does not work. Copy it again, whole.",
    "rights": "That token may not change Workers. Create it with the button on this page.",
    "accounts": "That token covers more than one account. Create one for a single account.",
    "no_home": "Your Cloudflare account has no workers.dev address yet. Open Workers and Pages there once, then try again.",
    "away": "{host} did not answer. Try again in a moment.",
    "refused": "{host} refused it: {detail}",
    "no_artifact": "There is no such artifact.",
    "deleted": "It is deleted. Restore it first.",
    "kind": "Only web pages, documents, drawings and charts can go online.",
    "secret": "It holds a key or password of the hub, so it cannot go online.",
    "hub_address": "It holds an address of the hub, so it cannot go online.",
    "chart": "This chart cannot be drawn.",
    "changed": "It changed in the meantime. Look at it again.",
    "not_online": "It is not online.",
    "moved": "It was put online with another account. Connect that one to change it or take it down.",
    "unsure": "{host} did not say whether it worked. Look at the page, or try again.",
    "still_online": "It is still online: {detail}",
}
LABELS = {
    "mail": "Email address",
    "phone": "Phone number",
    "street": "Street address",
    "place": "Exact location",
    "number": "ID, card or account number",
    "network": "Address in a home network",
    "path": "Name of a user folder",
    "name": "Your name",
    "photo": "Photo that may hold where and when it was taken",
    "other": "Personal",
}
MISSING = {
    "ask": "Asking Diablo",
    "web": "Loading things from the web",
    "senses": "Using the camera, microphone or location",
}
CARD = {
    "header": "Online",
    "new": "Put this online for anyone with the address?",
    "update": "Replace the page that is online with this one?",
    "title": "Title",
    "address": "Address",
    "version": "Version",
    "instead": "{new}, instead of {old}",
    "personal": "Looks personal",
    "missing": "Will not work there",
    "unread": "Diablo could not read it through for personal details",
    "nothing": "No personal details found",
    "text": "What people can read",
    "more": "and {n} more characters",
    "others": "and {n} more",
}


def said(code, host="", detail=""):
    return PROBLEMS.get(code, PROBLEMS["refused"]).format(host=host or "The host", detail=detail or "no reason given")
