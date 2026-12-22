import asyncio
import logging

logger = logging.getLogger(__name__)

subscribers: set = set()
# The event streams that also want every reply word by word (hub/liveturns.py), each one in subscribers too.
readers: set = set()
_loop = None


def bind(loop):
    global _loop
    _loop = loop


def _deliver(event):
    for queue in list(subscribers):
        try:
            queue.put_nowait(event)
        except asyncio.QueueFull:
            pass


def publish_text(event):
    """Words of a reply as they are written, only for the streams that asked. Call it on the loop."""
    for queue in list(readers):
        try:
            queue.put_nowait(event)
        except asyncio.QueueFull:
            pass


def publish(event):
    if isinstance(event, dict) and event.get("kind") == "screen":
        from . import onscreen

        event = onscreen.observe(event)
    try:
        asyncio.get_running_loop()
        on_loop = True
    except RuntimeError:
        on_loop = False
    if on_loop or _loop is None:
        _deliver(event)
    else:
        _loop.call_soon_threadsafe(_deliver, event)


def message_added(message_id, source, meta, main_sources):
    section = (meta or {}).get("section") if isinstance(meta, dict) else None
    if section is None and source in main_sources:
        section = "diablo"
    if section:
        publish({"kind": "message", "section": section, "id": message_id})


PLAIN = {
    "focus_window": "your desktop", "stage_window": "your desktop",
    "hue_light": "lights", "lights": "lights", "room_camera": "camera", "notify": "your app", "phone_status": "your phone",
    "fleet_power": "the fleet", "fleet_where": "the fleet", "fleet_run": "the fleet", "fleet_fetch": "the fleet",
    "fleet_put": "the fleet", "wake_desktop": "the desktop", "list_devices": "devices", "pair_device": "devices",
    "revoke_device": "devices", "save_fact": "memory", "recall_facts": "memory", "forget_fact": "memory", "confirm_fact": "memory", "brain_log": "the vault",
    "brain_read": "the vault", "brain_search": "the vault", "add_reminder": "reminders",
    "list_reminders": "reminders", "cancel_reminder": "reminders", "update_reminder": "reminders", "workout_log": "the workout log",
    "workout_stats": "the workout log", "workout_exercises": "the workout log", "workout_plan": "the workout log", "emit_object": "a card", "watch_t3_thread": "T3", "update_task": "a task card",
    "grocery_add": "the shopping list", "grocery_list": "the shopping list", "grocery_mark": "the shopping list",
    "meal_log": "the meal log", "meal_status": "the meal log", "meal_remove": "the meal log", "meal_kind": "the meal log",
    "food_delivery_options": "Uber Eats", "pizza_size": "Uber Eats",
    "taste_add": "his taste profile", "taste_list": "his taste profile", "taste_update": "his taste profile",
    "taste_remove": "his taste profile",
    "study_plan": "his study plan", "study_course": "his study plan", "study_remove": "his study plan",
    "study_term": "his study plan", "study_degree": "his study plan", "study_variant": "his study plan",
    "calendar_add": "his calendar", "calendar_list": "his calendar", "calendar_remove": "his calendar",
    "calendar_show": "his calendar",
    "purchase_search": "the shop", "purchase_quote": "the shop", "purchase_confirm": "the shop", "purchase_status": "his orders",
    "health_status": "his health data", "health_query": "his health data",
    "phone_trip": "your phone", "phone_command": "your phone", "phone_hooks": "your phone",
    "phone_recipes": "your phone", "phone_recipe_save": "your phone", "phone_recipe_forget": "your phone",
    "WebSearch": "the web", "WebFetch": "the web", "Read": "files", "Write": "files", "Edit": "files",
    "Glob": "files", "Grep": "files", "Task": "a helper", "Agent": "a helper", "ToolSearch": "his tools",
    "run_shell": "the shell", "Bash": "the shell", "send_voice": "his voice", "now": "the clock",
    "save_skill": "his skills", "forget_skill": "his skills", "list_skills": "his skills",
}


SSH_ARGS = {"-o", "-i", "-p", "-l", "-F", "-J", "-L", "-R", "-D", "-E", "-b", "-c", "-m", "-S", "-W", "-w"}


def plain_step(label):
    """A tool step's label in a word or two the owner would use: lights, mail, T3, ssh deskbox."""
    name, _, detail = str(label or "").partition(": ")
    name, _, host = name.partition(" on ")
    name = name.strip()
    if name.startswith("t3_"):
        return f"T3 on {host}" if host else "T3"
    if "mail" in name or "jorbis" in name:
        return "mail"
    if name in ("Bash", "run_shell"):
        words = detail.split()
        if words and words[0] == "ssh":
            target, skip = "", False
            for word in words[1:]:
                if skip:
                    skip = False
                elif word.startswith("-"):
                    skip = word in SSH_ARGS
                else:
                    target = word
                    break
            return f"ssh {target.split('@')[-1]}".strip()
    return PLAIN.get(name) or name.replace("_", " ") or "a tool"
