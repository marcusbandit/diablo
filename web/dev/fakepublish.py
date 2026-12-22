"""The host of the fake hub: a Cloudflare that is only made up here. Any long token connects, except one with "wrong" in it.
Nothing goes online; what would have is in `there`."""

import json
import re
import time

import httpx

ACCOUNT = "0123456789abcdef" * 2
there = {}
waiting = {}


def ready():
    from hub.parts.publish import cloudflare, scan

    def good(result):
        return httpx.Response(200, json={"success": True, "result": result, "errors": []})

    def answer(request):
        path = request.url.path
        time.sleep(0.3)
        if "wrong" in request.headers["authorization"]:
            return httpx.Response(401, json={"success": False, "errors": [{"code": 10000, "message": "Authentication error"}]})
        if path.endswith("/accounts"):
            return good([{"id": ACCOUNT}])
        if path.endswith("/workers/subdomain"):
            return good({"subdomain": "sample"})
        if path.endswith("/assets-upload-session"):
            [about] = json.loads(request.content)["manifest"].values()
            return good({"jwt": "made-up", "buckets": [[about["hash"]]]})
        if path.endswith("/assets/upload"):
            return good({"jwt": "made-up"})
        name = path.split("/scripts/")[-1].split("/")[0]
        if request.method == "DELETE":
            there.pop(name, None)
        elif request.method == "PUT":
            there[name] = time.time()
        return good({} if "/scripts/" in path else [])

    cloudflare.client = lambda: httpx.Client(transport=httpx.MockTransport(answer))
    scan.ask = lambda text: re.findall(r"\b(?:Alex Example|Sam Sample)\b", text)[:1]


def answer(text, conv="main"):
    """What the canned brain does when he asks for the tea timer to go online, through the real tool. None for anything else."""
    from hub import toolcall
    from hub.parts.artifacts import artifacts

    def run():
        return toolcall.run("publish_put", {"artifact": waiting["online"]}, toolcall.Call(brain="api", conv=conv, turn=""))

    if text.startswith("[answer to question"):
        if "online" not in waiting:
            return None
        said = run()
        waiting.pop("online")
        return said, []
    if "online" not in text.lower():
        return None
    waiting["online"] = next(made["id"] for made in artifacts.listing() if made["title"] == "Tea timer")
    said = run()
    return "I put what goes out on a card for you." if said.startswith("Not run yet") else said, []
