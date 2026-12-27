"""Opens the links the iPhone test asks for: opener.py PORT SIMULATOR, then GET /?<encoded link>.

Maestro's own openLink ends the whole test when iOS takes more than ten seconds to answer, though the
link still reaches the app a little later. Here that is only logged, and the test waits for the page.
"""

import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import unquote, urlparse

PORT, SIMULATOR = int(sys.argv[1]), sys.argv[2]


def open_link(link):
    done = subprocess.run(["xcrun", "simctl", "openurl", SIMULATOR, link], capture_output=True, text=True)
    print(link, "opened" if done.returncode == 0 else " ".join(done.stderr.split()), flush=True)


class Opener(BaseHTTPRequestHandler):
    def do_GET(self):
        threading.Thread(target=open_link, args=(unquote(urlparse(self.path).query),)).start()
        self.send_response(200)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *_):
        pass


HTTPServer(("127.0.0.1", PORT), Opener).serve_forever()
