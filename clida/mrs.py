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


def _api(host: str, path: str, *args):
    return _glab_api(host, path, *args)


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


# Everything the merge requests page shows of one merge request, in one GraphQL query per project:
# every reviewer's state (approved, changes requested, reviewed) comes only from GraphQL.
_FIELDS = """iid title webUrl draft sourceBranch targetBranch createdAt updatedAt diffHeadSha
  project { fullPath }
  author { username name }
  approvedBy { nodes { username } }
  reviewers { nodes { username mergeRequestInteraction { reviewState } } }
  headPipeline { status }
  conflicts detailedMergeStatus divergedFromTargetBranch
  resolvableDiscussionsCount resolvedDiscussionsCount
  userPermissions { canApprove }"""
_PROJECT_QUERY = ("query($path: ID!, $after: String) { project(fullPath: $path) { mergeRequests(state: opened, "
                  "first: 100, after: $after, sort: UPDATED_DESC) { pageInfo { hasNextPage endCursor } nodes { %s } } } }"
                  % _FIELDS)
_MINE_QUERY = ("{ currentUser { username reviewRequestedMergeRequests(state: opened, first: 100) { nodes { %s } } "
               "authoredMergeRequests(state: opened, first: 100) { nodes { %s } } } }" % (_FIELDS, _FIELDS))
_ONE_QUERY = "query($path: ID!, $iid: String!) { currentUser { username } project(fullPath: $path) { mergeRequest(iid: $iid) { %s } } }" % _FIELDS
PAGES_MAX = 5  # 500 open merge requests per project
REVIEWED = ("REVIEWED", "REQUESTED_CHANGES", "APPROVED")  # a reviewer's states that are a review given


def _graphql(host: str, query: str, **variables) -> dict:
    args = ["-f", f"query={query}"]
    for name, value in variables.items():
        if value is not None:
            args += ["-f", f"{name}={value}"]
    answer = _api(host, "graphql", *args) or {}
    if answer.get("errors"):
        raise ConnectorError("; ".join(str(e.get("message")) for e in answer["errors"][:3]))
    return answer.get("data") or {}


def _row(host: str, me: str, node: dict) -> dict:
    """A merge request as the page shows it, with where the user stands in it."""
    reviewers = [{"user": r.get("username"), "state": ((r.get("mergeRequestInteraction") or {}).get("reviewState"))}
                 for r in (node.get("reviewers") or {}).get("nodes") or []]
    approved_by = [a.get("username") for a in (node.get("approvedBy") or {}).get("nodes") or []]
    threads = node.get("resolvableDiscussionsCount") or 0
    mine = next((r for r in reviewers if r["user"] == me), None)
    author = node.get("author") or {}
    return {
        "url": node.get("webUrl"), "iid": int(node.get("iid") or 0), "title": node.get("title"), "host": host,
        "project": (node.get("project") or {}).get("fullPath"), "author": author.get("username"),
        "author_name": author.get("name"), "draft": bool(node.get("draft")), "created": node.get("createdAt"),
        "updated": node.get("updatedAt"), "head_sha": node.get("diffHeadSha"), "source": node.get("sourceBranch"),
        "target": node.get("targetBranch"), "approved_by": approved_by, "reviewers": reviewers,
        "pipeline": ((node.get("headPipeline") or {}).get("status") or "").lower() or None,
        "conflicts": bool(node.get("conflicts")), "merge_status": (node.get("detailedMergeStatus") or "").lower(),
        "behind": bool(node.get("divergedFromTargetBranch")),
        "threads": threads, "threads_open": threads - (node.get("resolvedDiscussionsCount") or 0),
        "can_approve": bool((node.get("userPermissions") or {}).get("canApprove")),
        "mine": author.get("username") == me, "asked": mine is not None, "my_state": mine["state"] if mine else None,
        "approved_by_me": me in approved_by,
        # Reviewed by anyone: an approval, a reviewer's review, or a review thread.
        "reviewed_any": bool(approved_by) or any(r["state"] in REVIEWED for r in reviewers) or threads > 0,
        "new_pushes": None,
    }


def _project_rows(host: str, me: str, project: str) -> list:
    rows, after = [], None
    for _ in range(PAGES_MAX):
        found = ((_graphql(host, _PROJECT_QUERY, path=project, after=after).get("project") or {}).get("mergeRequests") or {})
        rows += [_row(host, me, node) for node in found.get("nodes") or []]
        page = found.get("pageInfo") or {}
        if not page.get("hasNextPage"):
            break
        after = page.get("endCursor")
    return rows


def _new_pushes(row: dict, me: str):
    """For a merge request the user reviewed: how many pushes came after their last comment or approval."""
    base = f"projects/{_project_path(row['project'])}/merge_requests/{row['iid']}"
    since = _last_activity(row["host"], base, me)
    return _pushes_since(row["host"], base, since) if since else None


def board(projects=(), fresh: bool = False) -> dict:
    """Every open merge request of the given projects ((host, path) pairs, the user's local checkouts)
    and of the projects the user is asked to review in or wrote one in, on every GitLab glab knows:
    {"rows": [...], "me": {host: username}, "errors": [...], "hosts": n}."""
    with _inbox_lock:
        return _cached(("board", tuple(sorted(projects))), INBOX_TTL, lambda: _load_board(projects), fresh)


def _load_board(projects) -> dict:
    rows, errors, me_of = {}, [], {}
    jobs = []
    for host in _glab_hosts():
        try:
            data = (_graphql(host, _MINE_QUERY).get("currentUser") or {})
        except ConnectorError as e:
            if "401" not in str(e):  # a host glab knows but is not signed in to: nothing to show there
                errors.append(f"{host}: {e}")
            continue
        me = data.get("username")
        if not me:
            continue
        me_of[host] = me
        wanted = {path for h, path in projects if h == host}
        for key in ("reviewRequestedMergeRequests", "authoredMergeRequests"):
            for node in (data.get(key) or {}).get("nodes") or []:
                row = _row(host, me, node)
                rows[row["url"]] = row
                wanted.add(row["project"])
        jobs += [(host, me, path) for path in wanted if path]
    with concurrent.futures.ThreadPoolExecutor(WORKERS) as pool:
        futures = {pool.submit(_project_rows, *job): job for job in jobs}
        for future in concurrent.futures.as_completed(futures):
            try:
                for row in future.result():
                    rows[row["url"]] = row
            except ConnectorError as e:
                errors.append(f"{futures[future][2]}: {e}")
        # Pushes since the user's own review: only for the ones they reviewed (two REST calls each).
        checked = [row for row in rows.values()
                   if row["asked"] and (row["approved_by_me"] or row["my_state"] in REVIEWED)]
        for row, pushes in zip(checked, pool.map(lambda r: _safe(_new_pushes, r, me_of[r["host"]]), checked)):
            row["new_pushes"] = pushes
    order = sorted(rows.values(), key=lambda row: row.get("updated") or "", reverse=True)
    return {"rows": order, "me": me_of, "errors": errors, "loaded": time.time(), "hosts": len(me_of)}


def _safe(fn, *args):
    try:
        return fn(*args)
    except ConnectorError:
        return None


# Withdrawing a change request (mergeRequestDestroyRequestedChanges) is in GitLab's schema but switched off
# on 19.7; an approval later replaces the request.
ACTIONS = ("approve", "unapprove", "request_changes")


def act(url: str, action: str, sha=None) -> dict:
    """Approve a merge request or take the approval back, or request changes, as the user glab is
    signed in as; the merge request's row afterwards. sha: approve only this
    version (GitLab refuses if someone pushed since the page showed it)."""
    found = parse(url)
    if found is None or action not in ACTIONS:
        raise ConnectorError(tr("Unbekannte Aktion", "Unknown action"))
    host, project, iid = found
    base = f"projects/{_project_path(project)}/merge_requests/{iid}"
    if action == "approve":
        _api_post(host, f"{base}/approve", *(["-f", f"sha={sha}"] if sha else []))
    elif action == "unapprove":
        _api_post(host, f"{base}/unapprove")
    else:
        name = "mergeRequestRequestChanges"
        done = _graphql(host, "mutation($path: ID!, $iid: String!) { %s(input: {projectPath: $path, iid: $iid}) { errors } }" % name,
                        path=project, iid=str(iid))
        problems = (done.get(name) or {}).get("errors") or []
        if problems:
            raise ConnectorError("; ".join(map(str, problems)))
    with _lock:
        for key in [k for k in _cache if k == ("state", host, project, iid) or (isinstance(k, tuple) and k[:1] == ("board",))]:
            del _cache[key]
    data = _graphql(host, _ONE_QUERY, path=project, iid=str(iid))
    me = (data.get("currentUser") or {}).get("username")
    node = (data.get("project") or {}).get("mergeRequest")
    return _row(host, me, node) if node else {}


def _api_post(host: str, path: str, *args):
    return _glab_api(host, path, "-X", "POST", *args)


def remote_project(url: str):
    """(host, project path) of a git remote address, https or ssh; None for another."""
    url = str(url or "").strip()
    m = (re.fullmatch(r"https?://(?:[^@/]+@)?([\w.-]+)(?::\d+)?/(.+?)(?:\.git)?/?", url)
         or re.fullmatch(r"(?:ssh://)?(?:[\w.-]+@)?([\w.-]+)(?::\d+)?[:/](.+?)(?:\.git)?/?", url))
    return (m.group(1), m.group(2)) if m else None
