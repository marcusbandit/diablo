import QtQuick
import Quickshell
import Quickshell.Io

// The commands he started from the cards. They live here, not in the cards, so a card that is
// redrawn, enlarged or replaced never loses its output or leaves a command running out of sight.
QtObject {
    id: commands

    property var runs: ({})       // "card id/block" to CommandRun
    property var unopened: ({})   // the same keys, to why a terminal did not open
    signal opened(string card)
    readonly property int keptS: 120
    readonly property int most: 8

    readonly property Component runner: Component {
        CommandRun {}
    }

    readonly property Component opener: Component {
        Process {
            property string key

            onExited: (code, status) => {
                commands.unopened = Object.assign({}, commands.unopened, { [key]: code });
                if (code === 0)
                    commands.opened(key.split("/")[0]);
                destroy();
            }
        }
    }

    function start(card: var, key: string, block: var, columns: int) {
        const old = commands.runs[key];
        if (block.run !== true || old?.phase === "running")
            return;
        const next = Object.assign({}, commands.runs);
        const ended = Object.keys(next).filter(k => next[k].phase !== "running").sort((a, b) => next[a].endedAt - next[b].endedAt);
        const gone = ended.filter((k, i) => k === key || i < ended.length - commands.most);
        const dropped = gone.map(k => next[k]);
        gone.forEach(k => delete next[k]);
        next[key] = commands.runner.createObject(commands, { card: card });
        next[key].begin(block, columns);
        commands.runs = next;
        dropped.forEach(run => run.destroy(1000));
    }

    function open(key: string, block: var) {
        if (block.run !== true)
            return;
        commands.unopened = Object.assign({}, commands.unopened, { [key]: 0 });
        const job = commands.opener.createObject(commands, { key: key });
        job.command = ["python3", "-I", Quickshell.shellPath("terminal.py"), "open", block.code, block.language, block.cwd ?? ""];
        job.running = true;
    }

    function ofCard(id: string): var {
        return Object.values(commands.runs).filter(run => run.card?.id === id);
    }

    function running(id: string): bool {
        return commands.ofCard(id).some(run => run.phase === "running");
    }

    // A card stays while its command runs, and a while after, so the output can be read.
    function holds(id: string, now: real): bool {
        return commands.ofCard(id).some(run => run.phase === "running" || (run.kept && now < run.endedAt + commands.keptS));
    }

    function cards(): var {
        const found = {};
        Object.values(commands.runs).forEach(run => found[run.card.id] = run.card);
        return Object.values(found);
    }

    function release(id: string) {
        commands.ofCard(id).forEach(run => run.kept = false);
    }

    // A card taken down, by the hub or its close button: its commands stop and are forgotten,
    // so nothing holds it up any more. Only runs started before `upTo` go, when it is given.
    function forget(id: string, upTo: real) {
        const next = Object.assign({}, commands.runs);
        const gone = Object.keys(next).filter(k => next[k].card?.id === id && (!(upTo > 0) || (next[k].card?.at ?? 0) <= upTo));
        if (gone.length === 0)
            return;
        const dropped = gone.map(k => next[k]);
        gone.forEach(k => delete next[k]);
        commands.runs = next;
        dropped.forEach(run => {
            run.stop();
            run.destroy(1000);
        });
    }
}
