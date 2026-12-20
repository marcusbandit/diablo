"""A made-up form in GTK 3, whose fields take focus and say where they are over accessibility.
GTK 4 does neither, so typing is measured here."""

import json
import sys

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402

out = sys.argv[1]
fields = {}


def note(*_):
    with open(out, "w") as handle:
        json.dump({"page": "", "tab": "", "clicked": [], "typed": fields["Nickname"].get_text(),
                   "others": [e.get_text() for n, e in fields.items() if n != "Nickname"]}, handle)


window = Gtk.Window(title="Demo form")
box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin=30)
for name in ("Full name", "Nickname", "Town", "Password"):
    box.pack_start(Gtk.Label(label=name, xalign=0), False, False, 0)
    entry = Gtk.Entry(width_chars=40, halign=Gtk.Align.START, visibility=name != "Password")
    entry.get_accessible().set_name(name)
    fields[name] = entry
    box.pack_start(entry, False, False, 0)
for entry in fields.values():
    entry.connect("changed", note)
window.add(box)
window.connect("destroy", Gtk.main_quit)
window.show_all()
note()
Gtk.main()
