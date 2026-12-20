import QtQuick
import Quickshell
import Quickshell.Io

// What the orb's program draws on the screen, told to whoever takes a screenshot for an assistant (voice/clean.py),
// over $XDG_RUNTIME_DIR/diablo-presence.sock. One JSON line in, one out: {"ask": "boxes"} gives every rectangle drawn
// in now, in Hyprland's global coordinates, and {"pass": ms} lets the pointer through every card for that long, since a
// click of an assistant's is on its way to what is beneath.
Scope {
    id: boxes

    property var where: () => []
    property bool active: true
    property bool passing: false
    // A test instance has a socket of its own, or none.
    readonly property string named: Quickshell.env("DIABLO_PRESENCE_SOCKET") || ""

    function answer(line: string): string {
        let got = null;
        try {
            got = JSON.parse(line);
        } catch (e) {
            return "{}";
        }
        if (got?.pass > 0) {
            boxes.passing = true;
            passed.interval = Math.min(10000, got.pass);
            passed.restart();
            return '{"ok": true}';
        }
        return JSON.stringify({ boxes: got?.ask === "boxes" ? boxes.where() : [] });
    }

    Timer {
        id: passed

        onTriggered: boxes.passing = false
    }

    SocketServer {
        active: boxes.active || boxes.named !== ""
        path: boxes.named || `${Quickshell.env("XDG_RUNTIME_DIR")}/diablo-presence.sock`
        handler: Socket {
            id: link

            parser: SplitParser {
                onRead: line => {
                    link.write(boxes.answer(line) + "\n");
                    link.flush();
                    Qt.callLater(() => link.connected = false);
                }
            }
        }
    }
}
