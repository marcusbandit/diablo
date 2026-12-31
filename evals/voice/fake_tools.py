"""The diablo MCP server for an eval run: the hub's real tool list, canned answers.

The brain sees exactly the tools hub/mcp_server.py offers, with their real names, descriptions and
schemas, so the prompt is the real one. Every call is logged and answered from the scenario's
fixture or a harmless default; now is the hub's own clock, which only reads the time zone table.
Nothing reaches the lamps, the mail, the phone or the database.
A scenario with a locked screen gets the hub's own lock refusal for any tool it would refuse.

    python -m evals.voice.fake_tools   (started by the claude CLI through --mcp-config)

Env: DIABLO_EVAL_FIXTURE (json: tool name to an answer, or a list of answers in call order),
DIABLO_EVAL_CALLS (jsonl log of the calls), DIABLO_EVAL_SCREEN (locked or unlocked).
"""

import json
import os
import sys

from hub import agent, clock, lockguard, mcp_server

DEFAULTS = {
    "recall_facts": "No saved facts matched.",
    "save_fact": "Saved.",
    "hue_light": "Done. The lamps changed as asked.",
    "add_reminder": "Reminder saved.",
    "list_reminders": "No reminders.",
    "cancel_reminder": "Cancelled.",
    "update_reminder": "Changed.",
    "plan_said": "Kept: it is uncertain, and nothing counts on it. His calendar is unchanged.",
    "mail_recent": "No new mail in either inbox.",
    "mail_search": "No mails found in gmail and rosado.",
    "mail_read": "not found: there is no mail with that id any more; search for it again",
    "mail_send": "not sent: he has not said yes to this mail. Ask him with ask_user first.",
    "phone_status": "Phone at home, battery 64 percent, not charging.",
    "fleet_where": "Every machine is up but the laptop, which is offline.",
    "t3_where": "No T3 environment answers in this eval.",
    "list_tasks": "No tasks.",
    "thread_history": "Nothing more in this thread.",
    "ask_user": "Asked. The options show as buttons in his apps.",
    "guests": "Noted.",
    "grocery_add": "Added to the list.",
    "grocery_list": "The list is empty.",
    "show_on_screen": "Shown beside the orb.",
    "notify": "Sent to his app.",
}


class Fake:
    def __init__(self, fixture=None, log_path=None, screen="unlocked"):
        self.fixture = dict(fixture or {})
        self.log_path = log_path
        self.screen = screen
        self.counts = {}

    def answer(self, name, arguments):
        if self.screen == "locked" and not lockguard.allowed(name, arguments):
            return lockguard.reason(name)
        planned = self.fixture.get(name)
        if isinstance(planned, list):
            index = self.counts.get(name, 0)
            self.counts[name] = index + 1
            planned = planned[min(index, len(planned) - 1)] if planned else None
        if planned is not None:
            return str(planned)
        if name == "emit_object":
            return agent.put_up(arguments or {})
        if name == "now":
            return clock.now((arguments or {}).get("place"))
        return DEFAULTS.get(name, "Done.")

    def call(self, name, arguments):
        text = self.answer(name, arguments)
        if self.log_path:
            with open(self.log_path, "a") as handle:
                handle.write(json.dumps({"name": name, "arguments": arguments, "answer": text}) + "\n")
        return text


def main():
    fixture_path = os.environ.get("DIABLO_EVAL_FIXTURE")
    fixture = json.loads(open(fixture_path).read()) if fixture_path else {}
    fake = Fake(fixture, os.environ.get("DIABLO_EVAL_CALLS"), os.environ.get("DIABLO_EVAL_SCREEN") or "unlocked")
    mcp_server.call = fake.call
    mcp_server.serve(sys.stdin, sys.stdout)


if __name__ == "__main__":
    main()
