"""The log of requests, without the token an address may carry: the first load of the web app may come with one
(`/app/?token=`, web/src/lib/auth.ts)."""

import logging
import re

TOKEN = re.compile(r"((?:[?&]|%3f|%26)token(?:=|%3d))[^&\s\"']+", re.I)


def without(value):
    return TOKEN.sub(r"\1...", value) if isinstance(value, str) else value


class Unsaid(logging.Filter):
    def filter(self, record):
        record.args = tuple(map(without, record.args)) if isinstance(record.args, tuple) else record.args
        record.msg = without(record.msg)
        return True


def keep():
    """Puts the filter on the log of requests, once."""
    log = logging.getLogger("uvicorn.access")
    if not any(isinstance(each, Unsaid) for each in log.filters):
        log.addFilter(Unsaid())
