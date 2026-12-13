"""Whether a T3 thread's pull requests are really still open, asked on GitHub itself.

T3 keeps its own copy of a pull request's state and can be wrong about it: when its server cannot get
a GitHub credential a link stays without any state, and T3 counts that as open. So only a merged or
closed from T3 is taken at its word. Anything else, open or no state, is read from GitHub with the
hub's own access (hub/releases.py token). When GitHub cannot say, Unknown is raised and the caller
waits: a guess would either settle unfinished work or nag about finished work.
"""

import logging
import re

import httpx

from . import releases, t3link

logger = logging.getLogger(__name__)

API = "https://api.github.com"
TIMEOUT_S = 15
PAGES = 10
OVER = ("merged", "closed")
URL = re.compile(r"^https://github\.com/([^/\s]+/[^/\s]+)/pull/(\d+)")
MERGES_ITSELF = "automerge"


class Unknown(Exception):
    """The real state of a pull request could not be read."""


def _state(link):
    return str(link.get("state") or "").lower()


def _key(link):
    found = URL.match(str(link.get("url") or ""))
    if found:
        return found.group(1).lower(), int(found.group(2))
    return str(link.get("repository") or "").lower(), link.get("number")


def unfinished_links(env, thread):
    """The thread's pull request links T3 does not call merged or closed. A thread read carries only a
    few of them beside the full count, so the rest are listed when the count says there are more."""
    count = int(thread.get("openPullRequestCount") or 0)
    shown = list(thread.get("pullRequests") or []) + [thread.get("linkedPullRequest")]
    links = {_key(p): p for p in shown if isinstance(p, dict) and _state(p) not in OVER}
    if count <= len(links):
        return list(links.values())
    links.update({_key(p): p for p in listed_links(env, thread) if _state(p) not in OVER})
    if len(links) < count:
        raise Unknown(f"T3 counts {count} open pull requests and lists {len(links)}")
    return list(links.values())


def listed_links(env, thread):
    """Every pull request link T3 lists for the thread, merged and closed ones too."""
    links, cursor = {}, None
    try:
        for _ in range(PAGES):
            page = t3link.call_tool(env, "list_thread_pull_requests",
                                    {"threadId": thread.get("threadId") or thread.get("id"), **({"cursor": cursor} if cursor else {})}, 20)
            page = page if isinstance(page, dict) else {}
            links.update({_key(p): p for p in page.get("pullRequests") or [] if isinstance(p, dict)})
            cursor = page.get("nextCursor")
            if not cursor:
                break
    except Exception as error:
        raise Unknown(f"T3 did not list its pull requests: {error}") from error
    return list(links.values())


def fetch(repo, number):
    """One pull request as GitHub's REST API answers it."""
    response = httpx.get(f"{API}/repos/{repo}/pulls/{number}", headers=releases._headers(), timeout=TIMEOUT_S, follow_redirects=True)
    response.raise_for_status()
    return response.json()


def read(link):
    """What GitHub says about one link: {number, repo, url, title, state, draft, conflicts, merging, updated,
    merged_at}."""
    repo, number = _key(link)
    host = str(link.get("host") or "github.com").lower()
    if host != "github.com" or not repo or not number:
        raise Unknown(f"no GitHub pull request in {link.get('url') or link}")
    try:
        body = fetch(repo, number)
        state = "merged" if body.get("merged") or body.get("merged_at") else str(body["state"]).lower()
    except (httpx.HTTPError, ValueError, KeyError, AttributeError, TypeError) as error:
        raise Unknown(f"GitHub did not answer for {repo}#{number}: {type(error).__name__} {error}"[:200]) from error
    labels = [str(label.get("name") or "").lower() for label in body.get("labels") or [] if isinstance(label, dict)]
    return {
        "number": int(number), "repo": repo, "url": str(body.get("html_url") or link.get("url") or ""),
        "title": str(body.get("title") or ""), "state": state, "draft": body.get("draft") is True,
        "conflicts": body.get("mergeable") is False, "merging": bool(body.get("auto_merge")) or MERGES_ITSELF in labels,
        "updated": str(body.get("updated_at") or ""), "watching": link.get("watching") is True,
        "merged_at": str(body.get("merged_at") or "") if state == "merged" else "",
    }


def unfinished(env, thread):
    """(the pull requests GitHub says are still open, every one it was asked about). Raises Unknown when
    any of them could not be read."""
    asked = [read(link) for link in unfinished_links(env, thread)]
    return sorted((p for p in asked if p["state"] not in OVER), key=lambda p: p["number"]), asked


def landed(env, thread):
    """When the thread's last pull request merged, as GitHub writes it, once every one it has is merged or
    closed. Empty while one is open and when none of them merged. Raises Unknown when that could not be read."""
    asked = [read(link) for link in listed_links(env, thread)]
    if any(p["state"] not in OVER for p in asked):
        return ""
    return max((p["merged_at"] for p in asked), default="")
