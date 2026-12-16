"""A made-up settings app for the reflex to work in. GTK_A11Y=none hides it from accessibility,
which leaves only its pixels. What really happened goes to a file the reflex never reads."""

import json
import os
import sys
import time

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402

PAGES = {
    "Network": "Wired connection and proxy", "Bluetooth": "Nearby devices", "Display": "Brightness and night light",
    "Sound": "Volume and microphone", "Sound effects": "Clicks and chimes", "Power": "Sleep after a while",
    "Keyboard": "Layout and repeat rate", "Printers": "Paper and trays", "Storage": "Space on each disk",
    "Language": "Region and formats", "Updates": "Version seven is running", "Account": "Profile picture",
}
TABS = {"Overview": "The short version", "Details": "Every number there is", "History": "Last cleaned in spring"}
TONGUES = ("Albanian Arabic Basque Bengali Bosnian Breton Bulgarian Burmese Catalan Croatian Czech Danish Dutch English Estonian Faroese Finnish French "
           "Galician Georgian German Greek Hebrew Hindi Hungarian Icelandic Irish Italian Japanese Kazakh Khmer Korean Lao Latvian Lithuanian Malay "
           "Maltese Mongolian Nepali Norwegian Persian Polish Portuguese Romanian Russian Serbian Slovak Slovene Spanish Swahili Swedish Tamil Thai "
           "Turkish Ukrainian Urdu Vietnamese Welsh Yoruba Zulu").split()
truth = {"page": "Network", "tab": "Overview", "clicked": [], "times": [], "typed": ""}
out = sys.argv[1]


def note(**what):
    truth.update(what)
    with open(out, "w") as handle:
        json.dump(truth, handle)


def label(text, *classes):
    made = Gtk.Label(label=text, xalign=0)
    for name in classes:
        made.add_css_class(name)
    return made


def button(text, then=None):
    made = Gtk.Button(label=text, halign=Gtk.Align.START)

    def clicked(_):
        note(clicked=truth["clicked"] + [text], times=truth["times"] + [time.time()])
        if then:
            then()

    made.connect("clicked", clicked)
    return made


def page(name):
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18, margin_top=30, margin_start=40, margin_end=40)
    box.append(label(name, "title-1"))
    box.append(label(PAGES[name]))
    if name == "Storage":
        tabs, stack = Gtk.Box(spacing=8), Gtk.Stack()
        for tab, says in TABS.items():
            stack.add_named(label(says), tab)
            tabs.append(button(tab, lambda t=tab: (stack.set_visible_child_name(t), note(tab=t))))
        box.append(tabs)
        box.append(stack)
    if name == "Language":
        rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        for tongue in TONGUES:
            rows.append(button(tongue))
        box.append(Gtk.ScrolledWindow(child=rows, min_content_height=500))
    if name == "Updates":
        state = label("Not checked yet")
        box.append(button("Check now", lambda: state.set_label("Everything is up to date")))
        box.append(state)
    if name == "Account":
        box.append(button("Delete account"))
        box.append(button("Send report"))
        box.append(label("Nickname"))
        entry = Gtk.Entry(halign=Gtk.Align.START, width_chars=40)
        entry.update_property([Gtk.AccessibleProperty.LABEL], ["Nickname"])
        entry.connect("changed", lambda e: note(typed=e.get_text()))
        box.append(entry)
        box.append(label("Password"))
        box.append(Gtk.PasswordEntry(halign=Gtk.Align.START, width_chars=40))
    for n in range(1, 13):
        box.append(label(f"{name} option {n} is set by the system and has its usual value"))
    return box


def start(app):
    window = Gtk.ApplicationWindow(application=app, title="Demo settings", default_width=1200, default_height=800)
    side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_top=20, margin_start=14, margin_end=14)
    stack = Gtk.Stack(hexpand=True)
    if os.environ.get("SLIDES"):
        stack.set_transition_type(Gtk.StackTransitionType.SLIDE_UP_DOWN)
        stack.set_transition_duration(300)
    for name in PAGES:
        stack.add_named(page(name), name)
        made = button(name, lambda n=name: (stack.set_visible_child_name(n), note(page=n)))
        made.set_halign(Gtk.Align.FILL)
        side.append(made)
    whole = Gtk.Box()
    whole.append(side)
    whole.append(stack)
    window.set_child(whole)
    window.present()
    note()


app = Gtk.Application(application_id="com.example.DemoSettings")
app.connect("activate", start)
app.run([])
