"""Whether a T3 thread's pull requests are really still open, asked on GitHub itself.

T3 keeps its own copy of a pull request's state and can be wrong about it: when its server cannot get
a GitHub credential a link stays without any state, and T3 counts that as open. So only a merged or
closed from T3 is taken at its word. Anything else, open or no state, is read from GitHub with the
hub's own access (hub/releases.py token). When GitHub cannot say, Unknown is raised and the caller
waits: a guess would either settle unfinished work or nag about finished work.

problem() says what an open pull request needs from its thread. T3's own watch wakes a thread for
that, but it goes blind with the credential, so the hub asks GitHub too.
"""

import logging
import re

import httpx

from ... import releases
from . import t3link

logger = logging.getLogger(__name__)

API = "https://api.github.com"
TIMEOUT_S = 15
PAGES = 10
OVER = ("merged", "closed")
RED = {"failure", "timed_out", "cancelled", "action_required", "startup_failure"}
CONFLICTS, FAILED, GREEN, PENDING = "conflicts", "red", "green", "pending"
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
        "head": str((body.get("head") or {}).get("sha") or ""),
        "merged_at": str(body.get("merged_at") or "") if state == "merged" else "",
    }


def unfinished(env, thread):
    """(the pull requests GitHub says are still open, every one it was asked about). Raises Unknown when
    any of them could not be read."""
    asked = [read(link) for link in unfinished_links(env, thread)]
    return sorted((p for p in asked if p["state"] not in OVER), key=lambda p: p["number"]), asked


def _get(path, params):
    response = httpx.get(f"{API}{path}", params=params, headers=releases._headers(), timeout=TIMEOUT_S, follow_redirects=True)
    response.raise_for_status()
    return response.json()


def _listed(path, key, **params):
    """Every row of a counted list, over as many pages as it takes."""
    rows = []
    for page in range(1, PAGES + 1):
        body = _get(path, dict(params, per_page=100, page=page))
        rows += body[key]
        if not body[key] or len(rows) >= int(body.get("total_count") or 0):
            return rows
    raise Unknown(f"too many rows at {path}")


def fetch_checks(repo, sha):
    """(check runs, commit statuses) of one commit. A token that may not read check runs gets the
    workflow runs instead, which carry the same status and conclusion, and one that may not read commit
    statuses goes by the runs alone."""
    try:
        runs = _listed(f"/repos/{repo}/commits/{sha}/check-runs", "check_runs")
    except httpx.HTTPStatusError as error:
        if error.response.status_code != 403:
            raise
        runs = _listed(f"/repos/{repo}/actions/runs", "workflow_runs", head_sha=sha)
    try:
        return runs, _listed(f"/repos/{repo}/commits/{sha}/status", "statuses")
    except httpx.HTTPStatusError as error:
        if error.response.status_code != 403:
            raise
        logger.info("the hub's token may not read commit statuses in %s, going by its check runs", repo)
        return runs, []


def _counted(runs):
    """The newest run of each check, since every trigger on a commit leaves one of its own. A cancelled one
    counts only when the check has no other."""
    newest = {}
    for run in runs:
        key = run.get("name"), (run.get("app") or {}).get("id")
        rank = (run["conclusion"] != "cancelled", str(run.get("started_at") or run.get("run_started_at") or ""), run.get("id") or 0)
        if key not in newest or rank >= newest[key][0]:
            newest[key] = rank, run
    return [run for _, run in newest.values()]


def problem(pr):
    """What an open pull request from read() waits for its thread to do: CONFLICTS with its base, FAILED
    checks once all of them have finished, GREEN and still not merged, or PENDING while checks run. A
    head with no checks at all counts as green. Raises Unknown when GitHub cannot say."""
    if pr["conflicts"]:
        return CONFLICTS
    if not pr["head"]:
        raise Unknown(f"no head commit for {pr['url']}")
    try:
        runs, statuses = fetch_checks(pr["repo"], pr["head"])
        if any(run["status"] != "completed" for run in runs) or any(one["state"] == "pending" for one in statuses):
            return PENDING
        red = any(run["conclusion"] in RED for run in _counted(runs)) or any(one["state"] in ("failure", "error") for one in statuses)
    except (httpx.HTTPError, ValueError, KeyError, AttributeError, TypeError) as error:
        raise Unknown(f"GitHub did not list the checks of {pr['url']}: {type(error).__name__} {error}"[:200]) from error
    return FAILED if red else GREEN


def landed(env, thread):
    """When the thread's last pull request merged, as GitHub writes it, once every one it has is merged or
    closed. Empty while one is open and when none of them merged. Raises Unknown when that could not be read."""
    asked = [read(link) for link in listed_links(env, thread)]
    if any(p["state"] not in OVER for p in asked):
        return ""
    return max((p["merged_at"] for p in asked), default="")
