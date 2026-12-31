"""What a part of the hub is: one folder in hub/parts that says what it needs and what it brings (docs/components.md).

A part's folder holds everything it is made of, and its __init__.py declares it as PART. Nothing
else in the hub names it: hub/parts finds the folder and the core takes what the part brings, so a
part is added by adding its folder and taken out by deleting it.

A reference such as ".routes:router" names something in the part's own files. It is read when it is
used, so a declaration imports nothing heavy.
"""

import importlib
from dataclasses import dataclass, field

from . import models


@dataclass(frozen=True)
class Need:
    kind: str
    name: str = ""
    label: str = ""
    options: tuple = ()


def env(key, label=""):
    return Need("env", key, label)


def setting(key, label=""):
    return Need("setting", key, label)


def program(name, path_env="", default="", label=""):
    return Need("program", name, label, (path_env, default))


def role(name, label=""):
    return Need("role", name, label)


def t3(label=""):
    return Need("t3", "", label)


def folder(path_env, default, label=""):
    return Need("folder", path_env, label, (default,))


def config(key, label=""):
    return Need("config", key, label)


def component(cid, label=""):
    return Need("component", cid, label)


def desk(capability, label=""):
    """Something his desktop can do, such as "overlay", as it reports it (hub/deskcan.py)."""
    return Need("desk", capability, label)


def any_of(*needs, label=""):
    return Need("any", "", label, tuple(needs))


def check(name, fn, label):
    return Need("check", name, label, (fn,))


WORDS = "words"

READ, ACT, SPEAK, MONEY, PUBLISH, SIGN_IN = "read", "act", "speak", "money", "publish", "sign_in"
DOES = (READ, ACT, SPEAK, MONEY, PUBLISH, SIGN_IN)


@dataclass(frozen=True, kw_only=True)
class Tool:
    """A tool the brain may call. `run` names its handler, "module:function" as seen from the part's folder,
    and that module's TOOLS holds what the model reads: name, description and inputSchema.

    label      what a step of it is called on his screen
    private    held back at the desk while he streams
    locked     may run on a turn from the desk while its screen is locked
    loaded     in the prompt from the start: its place among those the charter names, 0 for one that waits
               behind the tool search
    busy       what the hub is doing while it runs, when that reads better than the label
    refreshes  the panel that shows what it changes
    brain      session or api when only one of the two brains has it
    persona    whose tool it is when only one of them has it
    shell      it runs its `command` as a shell line: "here" on this machine, "host" on the one its `host` names
    approved   it sends what he said yes to in ask_user, word for word
    guests     held back from a spoken turn while guests are over, since it changes how he speaks: yes or no, a function
               of the arguments, or WORDS for a tool that keeps what its `text` and `tags` say
    desk       what his desktop must be able to do for it, such as ("windows", "input"): it is off once the
               desktop said it has not got one of them (hub/deskcan.py)
    does       what a call of it does, which decides whether he is asked first (hub/gate.py):
               READ     looks something up, or shows or tells him something in his own apps
               ACT      changes something of his: a setting, a list, a light, a file, a window
               SPEAK    says something to somebody else: a mail, a message, a call the hub speaks in
               MONEY    spends his money, or binds him to
               PUBLISH  puts something where others can see it
               SIGN_IN  signs in as him, or hands somebody an access to what is his
    to         whom or what it reaches: the name of an argument, or a function of the arguments. With it he may answer
               Always, which holds for this tool and exactly that one
    card       names a function of the arguments, "module:function", for a card that says it better than the arguments as
               they are: a dict with question, and header, fields, body and the words of its buttons, yes and no, as it needs them, and page {artifact, version}
               when what goes out can be opened whole (GET /v1/publish/pages/{artifact})
    brings     where the text it answers with was written, such as "a mail you received", when that is outside: what the turn
               does after it is held to his own words (hub/outside.py)
    fetches    a function of the arguments: his apps would open an address this call names, so in such a turn his words or his
               yes decide, also for a tool that may run while his desk is locked
    unasked    in such a turn, a call his words do not ask for is left undone with no card: for what it does by itself, such
               as keeping a fact
    asks       it asks him by itself and runs only what he said yes to there, so the gate lets it through
    looks      it only looks something up: it changes, shows and tells nobody anything, so it runs before he is known to be done
               with his line (hub/headstart.py)
    calm       what it changes is only where the focus is or what plays, nothing that stays and nothing sent: a turn that read
               text from outside does it without asking him (hub/outside.py)
    job        what a call of it is to the job he ordered (hub/jobs.py): "steps" for steps on his desktop, which are weighed
               as the job's ordinary steps, "opens" for opening a page, whose site the job may then use
    rooms      with asks: in a room with several assistants it does what takes no yes and turns down the rest by itself

    private, locked, does and brings may be a function of the arguments, for a tool that is one thing or the other by what it is asked."""

    name: str
    run: str
    label: str
    private: object
    locked: object
    loaded: int
    busy: str = ""
    refreshes: str = ""
    brain: str = ""
    persona: str = ""
    shell: str = ""
    approved: bool = False
    guests: object = False
    desk: tuple = ()
    does: object = ""
    to: object = ""
    card: str = ""
    asks: bool = False
    brings: object = ""
    fetches: object = None
    unasked: bool = False
    looks: bool = False
    calm: bool = False
    job: str = ""
    rooms: bool = False
    order: int = 100000
    package: str = "hub"

    def module(self):
        return importlib.import_module(self.run.partition(":")[0], self.package)

    def handler(self):
        return getattr(self.module(), self.run.partition(":")[2])

    def spec(self):
        listed = self.module().TOOLS
        return next(spec for spec in (listed() if callable(listed) else listed) if spec["name"] == self.name)

    def card_of(self, arguments):
        module, _, name = self.card.partition(":")
        return getattr(importlib.import_module(module, self.package), name)(arguments)

    def locked_for(self, arguments):
        return bool(self.locked(arguments) if callable(self.locked) else self.locked)

    def fetches_for(self, arguments):
        return bool(self.fetches and self.fetches(arguments))

    def offered_to(self, brain, persona=""):
        return self.brain in ("", brain) and (not self.persona or self.persona == persona)


@dataclass(frozen=True, kw_only=True)
class Pack:
    """Rules and tools for one kind of work, handed to a turn that needs them (hub/packs.py).

    what       what it is for, in the index the charter always carries
    when       what Jev is told to look for in a line; a pack without it is never asked about
    text       names the rules, a text or a function of the parts that are on
    tools      patterns of the hub's own tools it names, for one tool search
    connected  tools of his claude.ai connectors it names beside them
    render     names a function (name, live) that writes the whole pack instead
    order      its place in the index"""

    name: str
    what: str
    when: str = ""
    text: str = ""
    tools: tuple = ()
    connected: tuple = ()
    render: str = ""
    order: int = 100000
    package: str = "hub"

    def load(self, ref):
        module, _, name = ref.partition(":")
        return getattr(importlib.import_module(module, self.package), name)

    def rules(self):
        return self.load(self.text) if self.text else ""


@dataclass(frozen=True)
class Passage:
    """What a part says in the charter, in the place `slot` names (hub/charter.py). text is the words,
    or a function of the parts that are on; one that answers nothing leaves no trace."""

    slot: str
    text: object
    order: int = 0


@dataclass(frozen=True, kw_only=True)
class Room:
    """A section of the app he starts with (hub/sections.py), shown while its part is on: what it is
    called and looks like, what the brain reads about it, the panels in it and its place in the list."""

    id: str
    name: str
    icon: str
    accent: str
    brief: str = ""
    panels: tuple = ()
    position: int = 0


@dataclass(frozen=True)
class Module:
    """A live panel of the app (hub/modules). `file` names the Python module behind it, `order` its place in the list
    and `today` that of its tile in the Today row, 0 for none."""

    id: str
    file: str
    order: int = 1000
    today: int = 0


@dataclass(frozen=True)
class Panel:
    """A module's panel in a room of the core or of another part, after the room's own."""

    room: str
    module: str
    order: int = 0


@dataclass(frozen=True)
class Screen:
    """A page of its own in the app's menu, there while the part has a place in the app. The app draws the ids it
    knows (web/src/views/parts). `hint` is said on hover, `words` find it in the palette too, and `place` is its spot
    in the menu, where the core has tasks at 20, memory at 40 and usage at 60. With `setup` it is there also while the part
    waits to be set up, since that is the page he does it on."""

    id: str
    title: str
    icon: str
    hint: str = ""
    words: str = ""
    place: int = 100
    setup: bool = False


@dataclass(frozen=True)
class Topic:
    """Something a line of his may be about that the part looks after (hub/intro.py): what Jev is told of it, and its place
    among the others. What is said while the work begins stands in the part's intro_lines.json, by persona, kind of line
    and topic."""

    name: str
    what: str
    order: int = 1000


@dataclass(frozen=True)
class Card:
    """A kind of card of the part's that stays off a stream (hub/streamer.py). With `private` an object of that kind in a
    reply does too, and the brain making one counts as private."""

    kind: str
    private: bool = False


@dataclass(frozen=True)
class Step:
    """What a step of the brain is called when its name fits `names`, a pattern such as "*mail*", whatever tool it is and
    whoever brought it: its label on his screen, and what the hub is doing meanwhile."""

    names: str
    label: str
    busy: str


@dataclass(frozen=True)
class Grant:
    """A kind of approval of the part's that he may answer Always (hub/standing.py), for one mail address. `words` say
    what the rule allows, filled with its name, target and detail, and `details` are the only details it takes, () for
    any one plain word."""

    kind: str
    words: str
    details: tuple = ()


@dataclass(frozen=True)
class Loop:
    """Work the part does in the background: run names a coroutine function, started with the hub
    while the part is on. It takes no arguments; what it needs of the hub it imports from the core,
    such as hub.deliver to reach him. `where` is the hub it runs on: main, standby or both.
    `always` starts it with the part switched off too, for one the hub itself rests on. `unfinished` names a function
    that says whether something he paid for or was promised is still under way: until it is done the loop also runs with the
    part off, and then it ends."""

    name: str
    run: str
    where: str = "main"
    always: bool = False
    unfinished: str = ""


@dataclass(frozen=True)
class Uses:
    """Work of the part that runs on a model he can pick on the settings page (hub/brainlist.py): the two
    settings that hold the model and the level, and what they are until he picks. `beside` is another
    part it is shown with, when the work comes from there."""

    id: str
    label: str
    key: str
    effort_key: str
    model: str = models.OPUS
    effort: str = models.EFFORT
    beside: str = ""


@dataclass(frozen=True)
class Field:
    """Something an event has that he can narrow it down by, such as who a mail is from: its name, what he reads, and
    the (value, label) pairs it may be, () for any words."""

    name: str
    label: str
    options: tuple = ()


@dataclass(frozen=True)
class Trigger:
    """A kind of event the part tells of (hub/happened.py), so he can have work started by it: "mail", "calendar.soon".
    `title` is what he reads, such as "A new mail", and `what` is what the brain reads: when it happens and what its
    text holds. The part calls happened.tell for each one, and leaves out what Diablo did himself. `own` says that only
    he and his machines write what it says, and `who` names the field with who wrote it otherwise."""

    kind: str
    title: str
    what: str
    fields: tuple = ()
    own: bool = False
    who: str = ""
    order: int = 1000


OFF = ("0", "off", "false", "no")

SWITCH, CHOICE, NUMBER, TEXT, TIMES = "switch", "choice", "number", "text", "times"


@dataclass(frozen=True)
class Row:
    """A setting he can change on the settings page (hub/settingsinfo.py), in one of its groups."""

    key: str
    group: str
    label: str
    type: str = SWITCH
    # (value, label) pairs of a choice.
    options: tuple = ()
    low: float = None
    high: float = None
    step: float = None
    unit: str = ""
    # A function of the part that says whether a choice can be picked now, such as one that needs a key.
    usable: str = ""


@dataclass(frozen=True)
class Reply:
    """A line of his the part can answer at once, with no brain turn (hub/hisline.py). `run` is an async function
    that takes the Line and gives the reply, or None when the line is not for it. A lower order tries first."""

    run: str
    order: int = 100


@dataclass(frozen=True)
class Part:
    id: str
    title: str
    needs: tuple = ()
    modules: tuple = ()
    tools: tuple = ()
    packs: tuple = ()
    loops: tuple = ()
    doc: str = ""
    switch: str = ""
    core: bool = False
    rooms: tuple = ()
    panels: tuple = ()
    screens: tuple = ()
    used: object = None
    order: int = 1000
    settings: dict = field(default_factory=dict)
    hooks: dict = field(default_factory=dict)
    offers: dict = field(default_factory=dict)
    tables: str = ""
    upgrade: str = ""
    routes: str = ""
    open_routes: str = ""
    writable: tuple = ()
    always_open: tuple = ()
    setup: tuple = ()
    his: tuple = ()
    kept: tuple = ()
    charter: str = ""
    uses: tuple = ()
    quick: str = ""
    replies: tuple = ()
    grants: tuple = ()
    steps: tuple = ()
    cards: tuple = ()
    topics: tuple = ()
    triggers: tuple = ()
    # Its rows on the settings page, and how the keys of its settings start.
    page: tuple = ()
    keys: tuple = ()
    # Its settings that say who he is, such as his chat: only he writes it (settings.held).
    guarded: tuple = ()

    @property
    def references(self):
        return tuple(ref for ref in (self.tables, self.upgrade, self.routes, self.open_routes, self.charter, self.quick, *(row.usable for row in self.page), *(loop.run for loop in self.loops), *(reply.run for reply in self.replies), *(module.file for module in self.modules), *(ref for name in self.hooks for ref in self.answers(name)), *self.offers.values(),
                                 *(ref for pack in self.packs if isinstance(pack, Pack) for ref in (pack.text, pack.render))) if ref)

    def answers(self, name):
        """The references of its functions for a named moment, one or a tuple of them."""
        listed = self.hooks.get(name, ())
        return (listed,) if isinstance(listed, str) else tuple(listed)

    @property
    def pack_names(self):
        """Its own packs, and those of another part it joins by naming them."""
        return tuple(pack if isinstance(pack, str) else pack.name for pack in self.packs)

    @property
    def module_ids(self):
        return tuple(module.id for module in self.modules)

    @property
    def room_ids(self):
        return tuple(room.id for room in self.rooms)

    @property
    def folder(self):
        return f"hub.parts.{self.id}"

    def load(self, ref):
        """What a reference in the declaration names: ".file:name" in the part's folder, or ".file" for the whole file."""
        module, _, name = ref.partition(":")
        loaded = importlib.import_module(module, self.folder)
        return getattr(loaded, name) if name else loaded
