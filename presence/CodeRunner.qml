import Quickshell
import Quickshell.Io

// Opens a terminal with a block's code (terminal.py). Loaded on the first click on Execute.
Process {
    id: job

    signal finished(int code)

    function start(code: string, folder: string) {
        job.command = ["python3", "-I", Quickshell.shellPath("terminal.py"), "run", code, folder];
        job.running = true;
    }

    onExited: (code, status) => job.finished(code)
}
