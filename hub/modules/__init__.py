"""Feature modules. Each one gives the apps a live panel, and holds the code behind its part's tools.

A module is a Python module in this package with:

- ID: the name sections list in their panels
- TITLE: shown above its panel
- TOOLS: what the model reads of its tools (name, description, inputSchema), for the ones its part declares
- call(name, arguments) -> str: runs one of its tools
- panel(section) -> list of objects: what the app shows, built from the block kinds in docs/api.md
- CACHES: the Cache objects that Try again empties, so the next panel reads its source again
- act(action, args) -> str: a tap in the app, like a lamp switch; raises ActFailed when it did nothing

Its part declares it, `modules=(Module("kettle", ".panel", order=300),)` (hub/part.py), and a module of a part
that is off shows no panel. The two of the core, Today and Usage, stand here.
"""

import logging
import time
from functools import lru_cache

from .common import ActFailed, unavailable

__all__ = ["ActFailed"]

log = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def _found():
    """(the declaration, the Python module) of every panel, in the order the app lists them."""
    from .. import components

    listed = [(module, part.load(module.file)) for part in components.COMPONENTS for module in part.modules]
    return tuple(sorted(listed, key=lambda pair: pair[0].order))


def listed():
    return [module for _, module in _found()]


def tiles():
    """The modules with a tile in the Today row, in its order."""
    return [module for declared, module in sorted(_found(), key=lambda pair: pair[0].today) if declared.today]


def find(module_id):
    return next((module for module in listed() if module.ID == module_id), None)


class ModuleError(LookupError):
    pass


def module_on(module):
    from .. import components

    return components.module_on(module.ID)


def active():
    return [module for module in listed() if module_on(module)]


def retry(module):
    """Forgets what the module cached, so the next panel reads its source again."""
    for holder in getattr(module, "CACHES", ()):
        holder.clear()
    return "Reading it again."


def panel(module_id, section):
    module = find(module_id)
    if module is None or not module_on(module):
        return []
    try:
        blocks = module.panel(section)
    except Exception as error:
        log.exception("panel %s failed", module_id)
        return [dict(unavailable(f"{module.TITLE} could not load just now. Asking again usually works."), module=module_id)]
    return [dict(block, module=module_id) for block in blocks]


def section_panel(section):
    blocks = []
    for module_id in section.get("panels") or []:
        blocks.extend(panel(module_id, section))
    return {"section": section["id"], "objects": blocks, "generated": time.time()}


def act(module_id, action, args):
    module = find(module_id)
    if module is not None and action == "retry":
        return retry(module)
    if module is None or not hasattr(module, "act") or not module_on(module):
        raise ModuleError(module_id)
    return module.act(str(action or ""), args or {})

