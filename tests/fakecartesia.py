"""The voice service of hub/parts/dialogue/voice.py, on this machine: it knows contexts, forgets them, and gives a tone for every sentence."""

import asyncio
import base64
import contextlib
import json

TONE = (4000).to_bytes(2, "little", signed=True) + (-4000).to_bytes(2, "little", signed=True)
CHAR_S = 0.01


class FakeCartesia:
    def __init__(self, forgets_s=0.2, refuses=False, drops_after=0):
        self.forgets_s, self.refuses, self.drops_after = forgets_s, refuses, drops_after
        self.got, self.keys, self.contexts = [], [], {}
        self.server = None

    async def __aenter__(self):
        from websockets.asyncio.server import serve

        self.server = await serve(self.serve, "127.0.0.1", 0)
        self.url = f"ws://127.0.0.1:{self.server.sockets[0].getsockname()[1]}"
        return self

    async def __aexit__(self, *_):
        self.server.close()
        await self.server.wait_closed()

    async def serve(self, socket):
        from websockets.exceptions import ConnectionClosed

        self.keys.append(socket.request.headers.get("X-API-Key"))
        with contextlib.suppress(ConnectionClosed):
            async for raw in socket:
                message = json.loads(raw)
                self.got.append(message)
                if self.drops_after and len(self.got) >= self.drops_after:
                    self.drops_after = 0
                    await socket.close()
                    return
                await self.take(socket, message)

    async def take(self, socket, message):
        context = message["context_id"]
        say = lambda **event: socket.send(json.dumps({"context_id": context, **event}))
        if message.get("cancel"):
            self.end(context)
            return
        if self.refuses:
            return await say(type="error", title="refused", done=True)
        if context in self.contexts and self.contexts[context] is None:
            return await say(type="error", title="context expired", done=True)
        self.end(context, over=False)
        if message["transcript"]:
            data = base64.b64encode(TONE * int(len(message["transcript"]) * CHAR_S * 4000)).decode()
            await say(type="chunk", data=data, done=False)
        if message["continue"]:
            self.contexts[context] = asyncio.create_task(self.forget(context, say))
        else:
            self.contexts[context] = None
            await say(type="done", done=True)

    def end(self, context, over=True):
        timer = self.contexts.get(context)
        if timer:
            timer.cancel()
        if over:
            self.contexts[context] = None

    async def forget(self, context, say):
        await asyncio.sleep(self.forgets_s)
        self.contexts[context] = None
        with contextlib.suppress(Exception):
            await say(type="done", done=True)
