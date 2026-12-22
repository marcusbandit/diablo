"""signal-cli in this process: what the hub writes to its input is answered on its output, one JSON line each, as the real one does."""

import asyncio
import contextlib
import json

ME, HIM, STRANGER = "10000000-0000-4000-8000-000000000001", "10000000-0000-4000-8000-000000000002", "10000000-0000-4000-8000-000000000003"
NUMBER = "+4520000001"
CODE = "sgnl://linkdevice?uuid=example&pub_key=example"


class Process:
    """The two ends the hub holds of a program."""

    def __init__(self, bridge):
        self.stdout, self.stderr, self.stdin = asyncio.StreamReader(), asyncio.StreamReader(), self
        self.bridge = bridge
        self.returncode = None

    def write(self, data):
        for line in data.splitlines():
            asyncio.ensure_future(self.bridge.takes(json.loads(line)))

    async def drain(self):
        if self.returncode is not None:
            raise ConnectionResetError

    def stops(self):
        self.returncode = 1
        self.stdout.feed_eof()
        self.stderr.feed_eof()


class Bridge:
    def __init__(self, linked=False):
        self.linked = linked
        self.number = NUMBER
        self.calls = []
        self.sent = []
        self.args = ()
        self.data = None
        self.process = None
        self.scanned = None
        self.starts = 0
        self.stamp = 1700000000000

    @contextlib.asynccontextmanager
    async def running(self, path, *args, env=None, cwd=None, piped=False):
        assert piped and not env
        self.starts += 1
        self.args, self.data, self.process, self.scanned = args, cwd, Process(self), asyncio.Event()
        yield self.process

    async def takes(self, asked):
        method, given = asked["method"], asked["params"]
        self.calls.append((method, given))
        assert method in ("listAccounts", "startLink", "finishLink") or given["account"] == ME and self.linked
        if method == "finishLink":
            await self.scanned.wait()
            self.linked = True
        elif method == "send":
            self.stamp += 1
            self.sent.append(given)
        result = {"listAccounts": [{"number": self.number, "aci": ME}] if self.linked else [], "startLink": {"deviceLinkUri": CODE},
                  "finishLink": {"number": self.number, "aci": ME}, "send": {"timestamp": self.stamp, "results": [{"type": "SUCCESS"}]}}.get(method, {})
        self.says({"id": asked["id"], "result": result})

    def says(self, line):
        self.process.stdout.feed_data(json.dumps({"jsonrpc": "2.0", **line}).encode() + b"\n")

    def tells(self, envelope, exception=""):
        failed = {"exception": {"type": exception, "message": "no"}} if exception else {}
        self.says({"method": "receive", "params": {"account": self.number or ME, "envelope": envelope, **failed}})

    def complains(self, words):
        self.process.stderr.feed_data(words.encode() + b"\n")

    def scans(self):
        self.scanned.set()

    def keeps(self, name, data):
        """A file that came in, where the program puts it. Its path."""
        place = self.data / "attachments" / name
        place.parent.mkdir(exist_ok=True)
        place.write_bytes(data)
        return place

    async def until(self, true, seconds=5):
        async with asyncio.timeout(seconds):
            while not true():
                await asyncio.sleep(0.01)


def message(text="", sender=HIM, at=1700000000001, **more):
    return {"sourceUuid": sender, "sourceNumber": None, "sourceName": "Alex Example", "timestamp": at, "dataMessage": {"timestamp": at, "message": text, **more}}


def note(text="", to=ME, at=1700000000001, **more):
    """A line of his own from his phone, to himself or to somebody else."""
    sent = {"timestamp": at, "message": text, "destinationUuid": to, **more}
    return {"sourceUuid": ME, "sourceName": "Alex Example", "timestamp": at, "syncMessage": {"sentMessage": sent}}
