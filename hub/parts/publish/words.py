"""What is said about putting something online, to him and to his brain."""

PROBLEMS = {
    "device": "You can only do this from a paired device.",
    "off": "Connect your account on the Online page.",
    "leave": "You still have pages online. Take them down or they will stay online.",
    "standby": "The main hub is down. Try again when it is back.",
    "token": "That token does not work. Copy the full token.",
    "rights": "That token cannot change Workers. Create one with the button on this page.",
    "accounts": "That token covers more than one account. Create one for a single account.",
    "no_home": "Your Cloudflare account needs a workers.dev address. Open Workers and Pages in Cloudflare, then try again.",
    "away": "{host} did not answer. Try again in a moment.",
    "refused": "{host} refused it: {detail}",
    "no_artifact": "Artifact not found.",
    "deleted": "Deleted. Restore it first.",
    "kind": "Only web pages, documents, drawings and charts can go online.",
    "secret": "This has a hub key or password, so it cannot go online.",
    "hub_address": "This has a hub address, so it cannot go online.",
    "chart": "Could not draw this chart.",
    "changed": "This changed. Check it and try again.",
    "not_online": "It is not online.",
    "moved": "This is on another account. Connect that account to update or take it down.",
    "unsure": "{host} did not say if it worked. Check the page or try again.",
}
LABELS = {
    "mail": "Email address",
    "phone": "Phone number",
    "street": "Street address",
    "place": "Exact location",
    "number": "ID, card or account number",
    "network": "Home network address",
    "path": "User folder name",
    "name": "Your name",
    "photo": "Photo that may include location and time",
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
    "update": "Replace the online page with this one?",
    "new_yes": "Yes, put it online",
    "new_no": "No, keep it offline",
    "update_yes": "Yes, replace the online page",
    "update_no": "No, keep the old page online",
    "down": "Take {title} offline?",
    "down_yes": "Yes, take it offline",
    "down_no": "No, leave it online",
    "title": "Title",
    "address": "Address",
    "version": "Version",
    "instead": "{new}, replacing {old}",
    "personal": "Looks personal",
    "missing": "Won't work online",
    "unread": "Diablo could not check this for personal details",
    "nothing": "No personal details found",
    "links": "Links to",
    "text": "What people can read",
    "more": "and {n} more characters",
    "others": "and {n} more",
}


def said(code, host="", detail=""):
    return PROBLEMS.get(code, PROBLEMS["refused"]).format(host=host or "The host", detail=detail or "no reason given")
