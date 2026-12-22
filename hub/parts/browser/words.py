"""What is said about his browser when something goes wrong, to him and to his brain."""

PROBLEMS = {
    "box_away": "The browser runs on {box}, and that computer does not answer. It is probably off.",
    "unknown_box": "That computer is not one of yours. Pick one from the list.",
    "device": "Only you can do that from a paired device.",
    "busy": "It is already being set up.",
    "off": "The browser is switched off.",
    "key": "The browser on {box} no longer knows this hub. Set it up again.",
    "no_systemd": "{box} does not run systemd for your user, which the browser needs.",
    "no_sandbox": "{box} needs bubblewrap. Install it and try again.",
    "no_python": "{box} needs Python 3. Install it and try again.",
    "no_program": "{box} needs Chrome or Chromium. Install one and try again.",
    "no_address": "{box} is not on your tailnet. Install Tailscale and try again.",
    "no_port": "Port 8763 on {box} is taken by something else.",
    "home": "The home folder on {box} has a space or an unusual character in its path, so the browser cannot run there.",
    "packages": "{box} could not download what the browser needs. Check its connection and try again.",
    "failed": "Setting it up on {box} failed.",
    "no_start": "Chrome did not start on {box}.",
    "address": "That is not an address of a web page.",
    "private": "That address is on a private network, and the browser only opens public pages.",
    "nowhere": "There is no site by that name.",
    "away": "The site did not answer.",
    "unsafe": "The site's certificate is not valid, so it was not opened.",
    "file": "That address is a file to download, not a page.",
    "slow": "The page took too long.",
    "full": "The browser has as many pages open as it can. Try again in a moment.",
    "crashed": "The page stopped working. Open it again.",
    "stopped": "The browser stopped. Open the page again.",
    "nothing_open": "No page is open. Open one first.",
}


def said(code, box="", detail=""):
    return PROBLEMS.get(code, PROBLEMS["failed"]).format(box=box or "this computer")
