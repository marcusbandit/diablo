import QtQuick
import Quickshell
import Quickshell.Io

// One command a card runs (terminal.py run): its output as it arrives, and how it ended.
Process {
    id: run

    property var card: null
    property string phase: "running"   // then "done", "failed", "stopped" or "terminal"
    property int why: 0
    property real endedAt: 0
    property bool kept: true
    property int first: 0
    readonly property ListModel rows: ListModel {}

    function begin(block: var, columns: int) {
        run.command = ["python3", "-I", Quickshell.shellPath("terminal.py"), "run", block.code, block.language, block.cwd ?? "", String(columns)];
        run.running = true;
    }

    function stop() {
        if (run.running)
            run.signal(15);
    }

    function finish(phase: string) {
        run.endedAt = Date.now() / 1000;
        run.phase = phase;
    }

    function take(line: string) {
        const got = JSON.parse(line);
        if (got.end !== undefined) {
            run.why = got.why ?? 0;
            run.finish(got.end);
            return;
        }
        if (got.first > run.first) {
            run.rows.remove(0, Math.min(run.rows.count, got.first - run.first));
            run.first = got.first;
        }
        const at = got.from - run.first;
        got.rows.forEach((html, i) => {
            if (at + i < run.rows.count)
                run.rows.setProperty(at + i, "html", html);
            else
                run.rows.append({ html: html });
        });
        const end = at + got.rows.length;
        if (run.rows.count > end)
            run.rows.remove(end, run.rows.count - end);
    }

    stdout: SplitParser {
        onRead: line => run.take(line)
    }

    onExited: if (run.phase === "running")
        run.finish("failed")
}
