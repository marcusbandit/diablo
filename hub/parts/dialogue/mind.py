"""What he says next on a line. It is a session of its own that knows its brief and what was said there, and nothing else: no tool, no
memory, no fact about the owner, so nothing private can slip out and nothing a stranger says can make it do anything.

    Claude     one warm process of the claude CLI for the whole talk, on the owner's subscription, without thinking, since a pause is worse than
               a plain answer
    Provider   the provider of the api brain (hub/llm.py), when that is the brain he picked

Both give their answer in pieces as it is written. cut() ends one at once, such as when they go on speaking after all.
"""

import asyncio
import contextlib
import json
import logging
import tempfile
import uuid

import httpx

from ... import brains, claudeauth, llm, models, settings, think, usage

log = logging.getLogger("diablo.dialogue")

WAIT_S = 20
READ_LIMIT = 4 * 1024 * 1024
WORDS_MOST = 160


class Lost(Exception):
    """No answer comes."""


def model():
    return models.current(settings.get("dialogue.model"))


def effort():
    return str(settings.get("dialogue.effort") or models.EFFORT)


def made(system):
    return Claude(system) if brains.backend() == "claude" else Provider(system)


class Claude:
    def __init__(self, system, command=None):
        self.system, self.command = system, command
        self.process = self.folder = None
        self.asking = False
        self.spent = {}

    def argv(self):
        return self.command or [
            think.claude_bin(), "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose", "--include-partial-messages",
            "--model", model(), "--effort", effort(), "--tools", "", "--strict-mcp-config", "--setting-sources", "", "--no-session-persistence",
            "--system-prompt", self.system]

    async def open(self):
        """Starts the process, which takes a second or two, so it is done before the line is open."""
        if self.process is not None and self.process.returncode is None:
            return
        env = claudeauth.env()
        for name in ("CLAUDECODE", "ANTHROPIC_API_KEY"):
            env.pop(name, None)
        env["MAX_THINKING_TOKENS"] = "0"
        self.folder = self.folder or tempfile.TemporaryDirectory(prefix="diablo-dialogue-")
        self.process = await asyncio.create_subprocess_exec(*self.argv(), stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
                                                            cwd=self.folder.name, env=env, limit=READ_LIMIT, start_new_session=True)
        self.asking = False

    async def answer(self, said):
        """The answer to what they said, in pieces. Raises Lost."""
        await self.open()
        await self.settled()
        self.asking = True
        await self.write({"type": "user", "uuid": str(uuid.uuid4()), "message": {"role": "user", "content": said}})
        while True:
            event = await self.read()
            if event.get("type") == "stream_event":
                piece = ((event.get("event") or {}).get("delta") or {}).get("text")
                if piece:
                    yield piece
            elif event.get("type") == "result":
                self.over(event)
                if event.get("is_error") and claudeauth.is_auth_error(str(event.get("result") or "")):
                    raise Lost("signed out")
                return

    def over(self, event):
        self.asking = False
        self.spent = usage.record_claude(self.spent, event)

    async def cut(self):
        """Stops the answer that is being written. What was written stays in its memory, so the next thing it hears says what they heard."""
        if self.asking:
            with contextlib.suppress(Lost):
                await self.write({"type": "control_request", "request_id": uuid.uuid4().hex[:12], "request": {"subtype": "interrupt"}})

    async def settled(self):
        """Reads away what is left of an answer that was cut."""
        while self.asking:
            event = await self.read()
            if event.get("type") == "result":
                self.over(event)

    async def write(self, event):
        try:
            self.process.stdin.write((json.dumps(event) + "\n").encode())
            await self.process.stdin.drain()
        except (AttributeError, OSError):
            raise Lost("the process is gone") from None

    async def read(self):
        try:
            line = await asyncio.wait_for(self.process.stdout.readline(), WAIT_S)
        except (asyncio.TimeoutError, ValueError):
            await self.stop()
            raise Lost("no answer in time") from None
        if not line:
            raise Lost("the process ended")
        try:
            found = json.loads(line)
        except ValueError:
            return {}
        return found if isinstance(found, dict) else {}

    async def stop(self):
        process, self.process = self.process, None
        self.asking = False
        if process is not None and process.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                process.kill()
            await process.wait()

    async def close(self):
        await self.stop()
        folder, self.folder = self.folder, None
        if folder is not None:
            folder.cleanup()


class Provider:
    def __init__(self, system, transport=None):
        self.said = [{"role": "system", "content": system}]
        self.client = httpx.AsyncClient(timeout=httpx.Timeout(WAIT_S, connect=5), transport=transport)
        self.cutting = False

    async def open(self):
        return

    async def answer(self, said):
        base, key, name = llm.chosen()
        self.cutting = False
        self.said.append({"role": "user", "content": said})
        body = {"model": name, "messages": self.said, "stream": True, "max_tokens": WORDS_MOST * 3, "stream_options": {"include_usage": True}}
        whole, seen = "", None
        try:
            async with self.client.stream("POST", f"{base}/chat/completions", headers=llm.headers(key), json=body) as answer:
                if answer.status_code != 200:
                    raise Lost(f"the provider answered {answer.status_code}")
                async for line in answer.aiter_lines():
                    if self.cutting:
                        break
                    if not line.startswith("data: ") or line == "data: [DONE]":
                        continue
                    found = json.loads(line[6:])
                    seen = found.get("usage") or seen
                    piece = ((found.get("choices") or [{}])[0].get("delta") or {}).get("content")
                    if piece:
                        whole += piece
                        yield piece
        except (httpx.HTTPError, ValueError) as error:
            raise Lost(type(error).__name__) from None
        finally:
            self.said.append({"role": "assistant", "content": whole or "..."})
            usage.record_chat(base, name, {"usage": seen}, ok=bool(whole))

    async def cut(self):
        self.cutting = True

    async def close(self):
        await self.client.aclose()


def ready():
    """Whether there is a brain to talk with."""
    if brains.backend() == "claude":
        try:
            return bool(think.claude_bin()) and not claudeauth.needed()
        except RuntimeError:
            return False
    try:
        return bool(llm.chosen()[2])
    except llm.LLMError:
        return False
