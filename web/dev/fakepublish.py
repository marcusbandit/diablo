"""The host of the fake hub: a Cloudflare that is only made up here. Any long token connects, except one with "wrong" in it.
Nothing goes online; what would have is in `there`."""

import json
import re
import time

import httpx

ACCOUNT = "0123456789abcdef" * 2
there = {}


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
