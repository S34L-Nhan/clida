"""Merge requests on GitLab, through glab: the state of one a chat names (its chip in the header),
and the review page's inbox: what waits for the user's review, and their own open ones.

glab holds the token (see connectors.py); nothing here stores one.
"""

import concurrent.futures
import re
import threading
import time
from urllib.parse import quote

from .connectors import ConnectorError, _glab_api, _glab_hosts
from .settings import tr

MR_URL = re.compile(r"https?://(?P<host>[\w.-]+)(?::\d+)?/(?P<project>[\w.~/-]+?)/-/merge_requests/(?P<iid>\d+)")
STATE_TTL = 60  # seconds a merge request's state is kept
INBOX_TTL = 90
WORKERS = 12  # glab calls at a time; each takes a second or so

_cache = {}  # key -> (monotonic time, value)
_lock = threading.Lock()
_inbox_lock = threading.Lock()  # one inbox load at a time: a second waits and takes the first's result


def _cached(key, ttl: float, fetch, fresh: bool = False):
    now = time.monotonic()
    with _lock:
        hit = _cache.get(key)
    if hit and not fresh and now - hit[0] < ttl:
        return hit[1]
    value = fetch()
    with _lock:
        _cache[key] = (time.monotonic(), value)
    return value


def parse(url: str):
    """(host, project path, iid) of a merge request's web address; None for another address."""
    m = MR_URL.fullmatch(str(url or ""))
    return (m["host"], m["project"], int(m["iid"])) if m else None


def _api(host: str, path: str):
    return _glab_api(host, path)


def _project_path(project) -> str:
    return quote(str(project), safe="")


def _summary(mr: dict, approvals=None, project=None) -> dict:
    pipeline = mr.get("head_pipeline") or mr.get("pipeline") or {}
    approved_by = [((a or {}).get("user") or {}).get("username") for a in (approvals or {}).get("approved_by") or []]
    return {
        "url": mr.get("web_url"), "iid": mr.get("iid"), "title": mr.get("title"), "state": mr.get("state"),
        "draft": bool(mr.get("draft") or mr.get("work_in_progress")),
        "author": (mr.get("author") or {}).get("username"), "source": mr.get("source_branch"),
        "target": mr.get("target_branch"), "merge_status": mr.get("detailed_merge_status"),
        "conflicts": bool(mr.get("has_conflicts")), "behind": mr.get("diverged_commits_count"),
        "pipeline": pipeline.get("status") if isinstance(pipeline, dict) else None,
        "approved": (approvals or {}).get("approved") if approvals is not None else None,
        "approved_by": [name for name in approved_by if name],
        "threads_resolved": mr.get("blocking_discussions_resolved"),
        "updated": mr.get("updated_at"), "project": project or (mr.get("references") or {}).get("full", "").split("!")[0],
        "project_id": mr.get("project_id"),
    }


def state(url: str, fresh: bool = False) -> dict:
    """Where a merge request stands: open, approved, merged, pipeline, conflicts, commits behind its target."""
    found = parse(url)
    if found is None:
        raise ConnectorError(tr("Keine Merge-Request-Adresse", "Not a merge request address"))
    host, project, iid = found

    def fetch():
        base = f"projects/{_project_path(project)}/merge_requests/{iid}"
        mr = _api(host, f"{base}?include_diverged_commits_count=true")
        try:
            approvals = _api(host, f"{base}/approvals")
        except ConnectorError:
            approvals = None  # a GitLab without approvals (Free tier): the rest still says a lot
        return _summary(mr or {}, approvals, project)

    return _cached(("state", host, project, iid), STATE_TTL, fetch, fresh)


def _last_activity(host: str, base: str, me: str):
    """When the user last commented on or approved the merge request (GitLab's system note
    "approved this merge request" counts too); None if never."""
    notes = _api(host, f"{base}/notes?sort=desc&order_by=created_at&per_page=100") or []
    mine = [note.get("created_at") for note in notes if (note.get("author") or {}).get("username") == me]
    return max(mine) if mine else None


def _pushes_since(host: str, base: str, since) -> int:
    """How many versions (pushes) of the merge request came after since."""
    versions = _api(host, f"{base}/versions?per_page=100") or []
    return sum(1 for version in versions if since and (version.get("created_at") or "") > since)


def _open_threads(host: str, base: str) -> int:
    discussions = _api(host, f"{base}/discussions?per_page=100") or []
    count = 0
    for discussion in discussions:
        notes = discussion.get("notes") or []
        if notes and notes[0].get("resolvable") and not notes[0].get("resolved"):
            count += 1
    return count


def _review_row(host: str, me: str, mr: dict) -> dict:
    base = f"projects/{mr['project_id']}/merge_requests/{mr['iid']}"
    detail = _api(host, f"{base}?include_diverged_commits_count=true") or mr
    try:
        approvals = _api(host, f"{base}/approvals")
    except ConnectorError:
        approvals = None
    row = _summary(detail, approvals)
    row["host"] = host
    row["reviewed"] = _last_activity(host, base, me)
    row["new_pushes"] = _pushes_since(host, base, row["reviewed"]) if row["reviewed"] else None
    row["approved_by_me"] = me in row["approved_by"]
    return row


def _own_row(host: str, mr: dict) -> dict:
    base = f"projects/{mr['project_id']}/merge_requests/{mr['iid']}"
    detail = _api(host, f"{base}?include_diverged_commits_count=true") or mr
    try:
        approvals = _api(host, f"{base}/approvals")
    except ConnectorError:
        approvals = None
    row = _summary(detail, approvals)
    row["host"] = host
    row["open_threads"] = _open_threads(host, base)
    return row


def inbox(fresh: bool = False) -> dict:
    """{"review": [...], "mine": [...], "errors": [...]} over every GitLab glab knows: open merge
    requests the user is asked to review, and their own open ones, each with where it stands."""
    with _inbox_lock:
        return _cached("inbox", INBOX_TTL, _load_inbox, fresh)


def _load_inbox() -> dict:
    review, mine, errors = [], [], []
    jobs = []
    signed_in = 0
    for host in _glab_hosts():
        try:
            me = (_api(host, "user") or {}).get("username")
            if not me:
                continue
            signed_in += 1
            asked = _api(host, f"merge_requests?scope=all&state=opened&reviewer_username={quote(me)}&per_page=50") or []
            own = _api(host, f"merge_requests?scope=all&state=opened&author_username={quote(me)}&per_page=50") or []
        except ConnectorError as e:
            if "401" not in str(e):  # a host glab knows but is not signed in to: nothing to show there
                errors.append(f"{host}: {e}")
            continue
        jobs += [("review", host, me, mr) for mr in asked] + [("mine", host, me, mr) for mr in own]
    with concurrent.futures.ThreadPoolExecutor(WORKERS) as pool:
        futures = {pool.submit(_review_row if kind == "review" else _own_row, *((host, me, mr) if kind == "review" else (host, mr))): (kind, mr)
                   for kind, host, me, mr in jobs}
        for future in concurrent.futures.as_completed(futures):
            kind, mr = futures[future]
            try:
                row = future.result()
            except ConnectorError as e:
                errors.append(f"!{mr.get('iid')}: {e}")
                row = _summary(mr)
            (review if kind == "review" else mine).append(row)
    order = lambda row: row.get("updated") or ""
    return {"review": sorted(review, key=order, reverse=True), "mine": sorted(mine, key=order, reverse=True),
            "errors": errors, "loaded": time.time(), "hosts": signed_in}


def remote_project(url: str):
    """(host, project path) of a git remote address, https or ssh; None for another."""
    url = str(url or "").strip()
    m = (re.fullmatch(r"https?://(?:[^@/]+@)?([\w.-]+)(?::\d+)?/(.+?)(?:\.git)?/?", url)
         or re.fullmatch(r"(?:ssh://)?(?:[\w.-]+@)?([\w.-]+)(?::\d+)?[:/](.+?)(?:\.git)?/?", url))
    return (m.group(1), m.group(2)) if m else None
