"""Why a service's real number cannot be read, and the steps that fix it, for GET /v1/usage.

A problem is {"code", "message", "steps", "link"}; a client draws it as it comes. The codes are
stable: no_key, key_refused, no_permission and unreachable. Nothing of a key is ever in one.
"""

NO_KEY = "no_key"
REFUSED = "key_refused"
NO_PERMISSION = "no_permission"
UNREACHABLE = "unreachable"

PAGES = {
    "fish": ("Open Fish Audio API Keys", "https://fish.audio/app/api-keys/"),
    "cartesia": ("Open Cartesia Keys", "https://play.cartesia.ai/keys"),
    "cartesia.admin": ("Open Cartesia admin keys", "https://play.cartesia.ai/keys/admin"),
    "openrouter": ("Open OpenRouter API keys", "https://openrouter.ai/settings/keys"),
    "openrouter.admin": ("Open OpenRouter Management API Keys", "https://openrouter.ai/settings/management-keys"),
    "fireworks": ("Open Fireworks API keys", "https://app.fireworks.ai/settings/users/api-keys"),
    "groq": ("Open Groq API Keys", "https://console.groq.com/keys"),
}

UNREACHABLE_MESSAGE = "Couldn't reach {name} right now. Try again in a moment."
CHECK = "Come back and tap Check again."

WORDS = {
    ("fish", NO_KEY): (
        "No Fish Audio key is set yet. Add one to see your balance.",
        ("Open Fish Audio's API Keys page and sign in.", "Create an API key with tts:write and billing:read ticked.", "Add it in Diablo's settings as fish.api_key.", CHECK), "fish"),
    ("fish", REFUSED): (
        "Fish Audio refused your API key. Check it or create a new one.",
        ("Open Fish Audio's API Keys page and check that your key still exists.", "Create a new API key if it is missing.", "Put it in Diablo's settings as fish.api_key.", CHECK), "fish"),
    ("fish", NO_PERMISSION): (
        "Can't read your Fish Audio balance. Your API key is missing the billing permission.",
        ("Open Fish Audio's API Keys page and sign in.", "Edit the API key Diablo uses.", "Tick billing:read (only a team owner or admin can do this).", "Save your changes.", CHECK), "fish"),
    ("cartesia", NO_KEY): (
        "No Cartesia key is set yet. Add one to use Cartesia.",
        ("Open Cartesia's Keys page and sign in.", "Create a new key.", "Add it in Diablo's settings as tts_api_key.", CHECK), "cartesia"),
    ("cartesia", NO_PERMISSION): (
        "Can't read your Cartesia usage. Cartesia only shares usage with an admin key.",
        ("Open Cartesia's admin keys page and sign in.", "Create an admin key.", "Add it in Diablo's settings as usage.cartesia.admin_key.", CHECK), "cartesia.admin"),
    ("cartesia", REFUSED): (
        "Cartesia refused your admin key. Create a new one to see your usage.",
        ("Open Cartesia's admin keys page and sign in.", "Create a new admin key.", "Put it in Diablo's settings as usage.cartesia.admin_key.", CHECK), "cartesia.admin"),
    ("openrouter", NO_KEY): (
        "No OpenRouter key is set yet. Add one to use OpenRouter.",
        ("Open OpenRouter's API keys page and sign in.", "Create a new API key.", "Add it in Diablo's settings as provider.openrouter.api_key.", CHECK), "openrouter"),
    ("openrouter", REFUSED): (
        "OpenRouter refused your API key. Check it or create a new one.",
        ("Open OpenRouter's API keys page and sign in.", "Check that your key still exists, or create a new one.", "Put it in Diablo's settings as provider.openrouter.api_key.", CHECK), "openrouter"),
    ("openrouter.admin", REFUSED): (
        "OpenRouter refused your management key.",
        ("Open OpenRouter's Management API Keys page and sign in.", "Select Create New Key to make a management key.", "Put it in Diablo's settings as usage.openrouter.management_key.", CHECK), "openrouter.admin"),
    ("openrouter", NO_PERMISSION): (
        "Can't read your OpenRouter credit. OpenRouter needs a management key for this.",
        ("Open OpenRouter's Management API Keys page and sign in.", "Select Create New Key to make a management key.", "Add it in Diablo's settings as usage.openrouter.management_key.", CHECK), "openrouter.admin"),
    ("fireworks", NO_KEY): (
        "No Fireworks key is set yet. Add one to see your usage.",
        ("Open the Fireworks API keys page and sign in.", "Create a new API key.", "Add it in Diablo's settings as llm_api_key.", CHECK), "fireworks"),
    ("fireworks", REFUSED): (
        "Fireworks refused your API key. Check it or create a new one.",
        ("Open the Fireworks API keys page and sign in.", "Check that your key still exists, or create a new one.", "Put it in Diablo's settings as llm_api_key.", CHECK), "fireworks"),
    ("fireworks", NO_PERMISSION): (
        "Can't read your Fireworks usage. This API key isn't allowed to view billing.",
        ("Sign in to Fireworks with an account that can view billing.", "Open the Fireworks API keys page and create a new API key.", "Put it in Diablo's settings as llm_api_key.", CHECK), "fireworks"),
    ("groq", NO_KEY): (
        "No Groq key is set yet. Add one to use Groq.",
        ("Open Groq's API Keys page and sign in.", "Create a new API key.", "Add it in Diablo's settings as transcription_api_key.", CHECK), "groq"),
}


def problem(service, code, name=""):
    if code == UNREACHABLE:
        return {"code": code, "message": UNREACHABLE_MESSAGE.format(name=name), "steps": [], "link": None}
    message, steps, page = WORDS[service, code]
    label, url = PAGES[page]
    return {"code": code, "message": message, "steps": list(steps), "link": {"label": label, "url": url}}
