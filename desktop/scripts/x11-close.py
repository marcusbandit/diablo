"""Asks every window of the app to close, the way a window manager's close button does."""
from Xlib import X, display
from Xlib.protocol import event

screen = display.Display()
protocols = screen.intern_atom("WM_PROTOCOLS")
delete = screen.intern_atom("WM_DELETE_WINDOW")


def walk(window):
    yield window
    for child in window.query_tree().children:
        yield from walk(child)


for window in walk(screen.screen().root):
    if window.get_attributes().map_state != X.IsViewable or delete not in (window.get_wm_protocols() or []):
        continue
    window.send_event(event.ClientMessage(window=window, client_type=protocols, data=(32, [delete, X.CurrentTime, 0, 0, 0])))
screen.sync()
