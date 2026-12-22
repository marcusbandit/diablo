"""Slack as the page of the chat apps shows it, and how it is set up: an app of his own in his own workspace, which opens the
line to Slack from here, so nothing of this hub is open to the outside."""

import json
from urllib.parse import quote

from ... import chatapps, settings
from .words import CAN, COSTS, STEPS

SCOPES = ("app_mentions:read", "chat:write", "commands", "files:read", "files:write", "im:history", "im:write", "users:read")
MANIFEST = {
    "display_information": {"name": "Diablo"},
    "features": {
        "app_home": {"home_tab_enabled": False, "messages_tab_enabled": True, "messages_tab_read_only_enabled": False},
        "bot_user": {"display_name": "Diablo", "always_online": True},
        "slash_commands": [{"command": "/diablo", "description": "stop, new, status or help", "usage_hint": "stop", "should_escape": False}],
    },
    "oauth_config": {"scopes": {"bot": list(SCOPES)}},
    "settings": {
        "event_subscriptions": {"bot_events": ["app_mention", "message.im"]},
        "interactivity": {"is_enabled": True},
        "org_deploy_enabled": False,
        "socket_mode_enabled": True,
        "token_rotation_enabled": False,
    },
}
NEW_APP = f"https://api.slack.com/apps?new_app=1&manifest_json={quote(json.dumps(MANIFEST, separators=(',', ':')))}"


def steps():
    made, token, install = STEPS
    return (
        chatapps.Step(do=made["do"], link=NEW_APP),
        chatapps.Step(do=token["do"], link="https://api.slack.com/apps", fields=(chatapps.Field("app_token", token["label"], "xapp-"),)),
        chatapps.Step(do=install["do"], link="https://api.slack.com/apps", fields=(chatapps.Field("bot_token", install["label"], "xoxb-"),)),
    )


async def check(values):
    from . import wire

    await wire.look_app(values["app_token"])


async def connect(values):
    from . import wire

    await wire.look(values["app_token"], values["bot_token"])
    for key in ("app_token", "bot_token"):
        settings.set_setting(f"slack.{key}", values[key])


async def leave():
    for key in ("slack.app_token", "slack.bot_token"):
        settings.set_setting(key, "")


def chat(place):
    from . import line

    return line.own(place)


def mode():
    return settings.get("delivery.slack")


APP = chatapps.App(id="slack", name="Slack", can=CAN, costs=COSTS, steps=steps, check=check, connect=connect, leave=leave, chat=chat, mode=mode)


def shown():
    return APP
