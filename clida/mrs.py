"""Merge requests on GitLab, through glab: the state of one a chat names (its chip in the header),
and the review page's inbox: what waits for the user's review, and their own open ones.

glab holds the token (see connectors.py); nothing here stores one.
"""

import concurrent.futures
import re
import threading
import time
from urllib.parse import quote

from . import CLAUDE_HOME
from .connectors import ConnectorError, _glab_api, _glab_hosts, _glab_token
from .settings import tr

MR_URL = re.compile(r"https?://(?P<host>[\w.-]+)(?::\d+)?/(?P<project>[\w.~/-]+?)/-/merge_requests/(?P<iid>\d+)")
STATE_TTL = 60  # seconds a merge request's state is kept
INBOX_TTL = 90
HOSTS_TTL = 300  # seconds the list of GitLabs glab is signed in to is kept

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


def signed_in_hosts() -> tuple:
    """The GitLabs glab holds a token for. Nothing goes to another host: an address in a chat may
    come from anywhere (an answer that quotes a web page), and a host without a token only says 401."""
    found = _cached("hosts", HOSTS_TTL, lambda: tuple(host for host in _glab_hosts() if _glab_token(host)))
    if not found:
        with _lock:
            _cache.pop("hosts", None)  # none yet: a sign-in on the connectors page counts at once
    return found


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
    if host not in signed_in_hosts():
        return {"url": url, "iid": iid, "foreign": True}  # the chip stays a plain link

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


# Everything the merge requests page shows of one merge request, in one GraphQL query per project:
# every reviewer's state (approved, changes requested, reviewed) comes only from GraphQL.
_FIELDS = """iid title webUrl draft sourceBranch targetBranch createdAt updatedAt diffHeadSha
  project { fullPath }
  author { username name }
  approvedBy { nodes { username } }
  reviewers { nodes { username mergeRequestInteraction { reviewState } } }
  headPipeline { status }
  resolvableDiscussionsCount resolvedDiscussionsCount userNotesCount
  userPermissions { canApprove }"""
# Whether each can be merged: GitLab works that out per merge request (about 0.6 s of 1.6 s for 56),
# so it comes in a query of its own, at the same time.
_MERGE_FIELDS = "iid conflicts detailedMergeStatus divergedFromTargetBranch"
# What the user's own and review-requested ones need before their project's list comes: which they
# are, and what the pushes since the user's review depend on.
_LIGHT_FIELDS = """iid title webUrl draft sourceBranch targetBranch createdAt updatedAt diffHeadSha userNotesCount
  project { fullPath } author { username name } approvedBy { nodes { username } }
  reviewers { nodes { username mergeRequestInteraction { reviewState } } }"""
_LIST_QUERY = ("query($path: ID!, $after: String) { currentUser { username } project(fullPath: $path) { mergeRequests(state: opened, "
               "first: 100, after: $after, sort: UPDATED_DESC) { pageInfo { hasNextPage endCursor } nodes { %s } } } }")
_PROJECT_QUERY = _LIST_QUERY % _FIELDS
_MERGE_QUERY = _LIST_QUERY % _MERGE_FIELDS
_MINE_QUERY = ("{ currentUser { username reviewRequestedMergeRequests(state: opened, first: 100) { nodes { %s } } "
               "authoredMergeRequests(state: opened, first: 100) { nodes { %s } } } }" % (_LIGHT_FIELDS, _LIGHT_FIELDS))
_ONE_QUERY = ("query($path: ID!, $iid: String!) { currentUser { username } project(fullPath: $path) { mergeRequest(iid: $iid) { %s %s } } }"
              % (_FIELDS, _MERGE_FIELDS))
PAGES_MAX = 5  # 500 open merge requests per project
PUSH_WORKERS = 20  # REST calls at a time for the pushes since the user's review: each is short
_pushes = {}  # (url, head sha, comments, state) -> pushes since the user's review; holds until one of them changes
_pushes_lock = threading.Lock()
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
        "new_pushes": None, "notes": node.get("userNotesCount"),
    }


def _pages(host: str, query: str, project: str):
    """(the user's name, every node) of a project's open merge requests, page by page."""
    nodes, after, me = [], None, None
    for _ in range(PAGES_MAX):
        data = _graphql(host, query, path=project, after=after)
        me = (data.get("currentUser") or {}).get("username")
        found = ((data.get("project") or {}).get("mergeRequests") or {})
        nodes += found.get("nodes") or []
        page = found.get("pageInfo") or {}
        if not page.get("hasNextPage"):
            break
        after = page.get("endCursor")
    return me, nodes


def _project_rows(host: str, project: str) -> list:
    with concurrent.futures.ThreadPoolExecutor(2) as pair:
        listed = pair.submit(_pages, host, _PROJECT_QUERY, project)
        merging = pair.submit(_pages, host, _MERGE_QUERY, project)
        me, nodes = listed.result()
        try:
            merge = {node.get("iid"): node for node in merging.result()[1]}
        except ConnectorError:
            merge = {}  # the list still shows, without conflicts and merge status
    return [_row(host, me, {**node, **merge.get(node.get("iid"), {})}) for node in nodes]


def _new_pushes(row: dict, me: str):
    """For a merge request the user reviewed: how many pushes came after their last comment or approval.
    Two REST calls (GraphQL has no push times here: mergeRequestDiffs is switched off on 19.7), so the
    answer is kept until a push, a comment or the user's state changes it."""
    key = (row["url"], row["head_sha"], row["notes"], row["my_state"], row["approved_by_me"])
    with _pushes_lock:
        if key in _pushes:
            return _pushes[key]
    base = f"projects/{_project_path(row['project'])}/merge_requests/{row['iid']}"
    with concurrent.futures.ThreadPoolExecutor(2) as pair:  # both at once: each is a glab process of its own
        notes = pair.submit(_last_activity, row["host"], base, me)
        versions = pair.submit(_api, row["host"], f"{base}/versions?per_page=100")
        since, found = notes.result(), versions.result() or []
    pushes = sum(1 for version in found if (version.get("created_at") or "") > since) if since else None
    with _pushes_lock:
        _pushes[key] = pushes
    return pushes


def board(projects=(), fresh: bool = False) -> dict:
    """Every open merge request of the given projects ((host, path) pairs, the user's local checkouts)
    and of the projects the user is asked to review in or wrote one in, on every GitLab glab knows:
    {"rows": [...], "me": {host: username}, "errors": [...], "hosts": n}."""
    with _inbox_lock:
        return _cached(("board", tuple(sorted(projects))), INBOX_TTL, lambda: _load_board(projects), fresh)


def last_board(projects=()):
    """The board as last loaded, however old; None before the first load. The page shows it at once
    and brings it up to date meanwhile."""
    with _lock:
        hit = _cache.get(("board", tuple(sorted(projects))))
    return hit[1] if hit else None


def _load_board(projects) -> dict:
    """All at once: per host the user's own and review-requested merge requests, and the projects of
    their checkouts. The pushes since the user's reviews start as soon as the first are known; the
    projects only those name come once that is clear."""
    rows, errors, me_of, pushes = {}, [], {}, {}
    hosts = signed_in_hosts()
    with concurrent.futures.ThreadPoolExecutor(PUSH_WORKERS) as pool:
        mine = {pool.submit(_graphql, host, _MINE_QUERY): host for host in hosts}
        known = {pool.submit(_project_rows, host, path): (host, path) for host, path in projects if host in hosts}
        signed_out, light = set(), {}
        for future in concurrent.futures.as_completed(mine):
            host = mine[future]
            try:
                data = future.result().get("currentUser") or {}
            except ConnectorError as e:
                signed_out.add(host)
                if "401" not in str(e):  # a host glab knows but is not signed in to: nothing to show there
                    errors.append(f"{host}: {e}")
                continue
            if not data.get("username"):
                continue
            me_of[host] = data["username"]
            for key in ("reviewRequestedMergeRequests", "authoredMergeRequests"):
                for node in (data.get(key) or {}).get("nodes") or []:
                    row = _row(host, data["username"], node)
                    light.setdefault(row["url"], row)
                    if row["asked"] and (row["approved_by_me"] or row["my_state"] in REVIEWED) and row["url"] not in pushes:
                        pushes[row["url"]] = pool.submit(_safe, _new_pushes, row, data["username"])
        loaded = set()
        for future in concurrent.futures.as_completed(known):
            host, path = known[future]
            loaded.add((host, path))
            try:
                for row in future.result():
                    rows[row["url"]] = row
            except ConnectorError as e:
                if host not in signed_out:
                    errors.append(f"{path}: {e}")
        # Projects only the user's own merge requests named (another team's, say): their lists too.
        extra = {(row["host"], row["project"]) for row in light.values()} - loaded
        later = {pool.submit(_project_rows, host, path): (host, path) for host, path in extra if host in me_of}
        for future in concurrent.futures.as_completed(later):
            try:
                for row in future.result():
                    rows[row["url"]] = row
            except ConnectorError as e:
                errors.append(f"{later[future][1]}: {e}")
        for url, row in light.items():
            rows.setdefault(url, row)  # its project's list failed: shown as far as known
        for url, future in pushes.items():
            if url in rows:
                rows[url]["new_pushes"] = future.result()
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
    if host not in signed_in_hosts():
        raise ConnectorError(tr(f"glab ist bei {host} nicht angemeldet.", f"glab is not signed in to {host}."))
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


def review_command() -> str:
    """What "Start review" sends into a new chat ({url}: the merge request): the review skill this was
    made with if it is installed, else the CLI's built-in /code-review."""
    if (CLAUDE_HOME / "skills" / "sherlock-holmes").is_dir():
        return "/sherlock-holmes {url}"
    return "/code-review {url}"


def remote_project(url: str):
    """(host, project path) of a git remote address, https or ssh; None for another."""
    url = str(url or "").strip()
    m = (re.fullmatch(r"https?://(?:[^@/]+@)?([\w.-]+)(?::\d+)?/(.+?)(?:\.git)?/?", url)
         or re.fullmatch(r"(?:ssh://)?(?:[\w.-]+@)?([\w.-]+)(?::\d+)?[:/](.+?)(?:\.git)?/?", url))
    return (m.group(1), m.group(2)) if m else None
