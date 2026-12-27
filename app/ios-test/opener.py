"""Opens the links the iPhone test asks for: opener.py PORT SIMULATOR, then GET /?<encoded link>.

Maestro's own openLink ends the whole test when iOS takes more than ten seconds to answer, though the
link still reaches the app about then. Here that is only logged. It answers once simctl is done, so the
test looks for a page only after its link went out.
"""

import subprocess
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import unquote, urlparse

PORT, SIMULATOR = int(sys.argv[1]), sys.argv[2]


def open_link(link):
    try:
        done = subprocess.run(["xcrun", "simctl", "openurl", SIMULATOR, link], capture_output=True, text=True, timeout=120)
        print(link, "opened" if done.returncode == 0 else " ".join(done.stderr.split()), flush=True)
    except subprocess.TimeoutExpired:
        print(link, "no answer from simctl in two minutes", flush=True)


class Opener(BaseHTTPRequestHandler):
    def do_GET(self):
        open_link(unquote(urlparse(self.path).query))
        self.send_response(200)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *_):
        pass


HTTPServer(("127.0.0.1", PORT), Opener).serve_forever()
