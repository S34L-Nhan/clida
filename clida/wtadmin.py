"""All worktrees of a repository, not only the ones CLIDA made: where each stands (branch, merged
into the remote's default branch, uncommitted work, age), and removing the ones that are done.
Also where a chat's folder stands in git (the bar under a chat's header), and bringing the main
checkout up to date.
"""

import concurrent.futures
import os
import re
import threading
import time

from .gitrepo import GitError, git, run
from .settings import tr
from .worktrees import _undeletable

WORKERS = 8
WHERE_TTL = 3  # seconds a folder's git state is kept: every tab asks after each turn
_where_cache = {}
_where_lock = threading.Lock()


_mains = {}  # folder -> (monotonic time, its main checkout)
MAIN_TTL = 300


def main_checkout(cwd: str):
    """The repository's main worktree for a folder in it or in one of its linked worktrees."""
    now = time.monotonic()
    hit = _mains.get(cwd)
    if hit and now - hit[0] < MAIN_TTL:
        return hit[1]
    common = (git(cwd, "rev-parse", "--path-format=absolute", "--git-common-dir", timeout=3) or "").rstrip("\n")
    found = os.path.dirname(common) if common and os.path.basename(common) == ".git" else None
    _mains[cwd] = (now, found)
    return found


def default_ref(top: str):
    """The remote's default branch (origin/HEAD), as refs/remotes/origin/<name>; None without one."""
    ref = (git(top, "symbolic-ref", "-q", "refs/remotes/origin/HEAD", ok=(0, 1)) or "").strip()
    return ref or None


def where(cwd: str) -> dict:
    """Where cwd stands in git: repository, branch (or the commit of a detached HEAD), its
    upstream and how far ahead and behind, uncommitted files, and whether it is a linked worktree."""
    now = time.monotonic()
    with _where_lock:
        hit = _where_cache.get(cwd)
    if hit and now - hit[0] < WHERE_TTL:
        return hit[1]
    out = {"cwd": cwd, "repo": None}
    status = git(cwd, "status", "--porcelain=v2", "--branch", timeout=5) if cwd and os.path.isdir(cwd) else None
    if status is not None:
        top = (git(cwd, "rev-parse", "--show-toplevel", timeout=3) or "").rstrip("\n")
        main = main_checkout(cwd)
        out.update(repo=os.path.basename(main or top), top=top, main=main, linked=bool(main and top and main != top),
                   branch=None, sha=None, upstream=None, ahead=0, behind=0, dirty=0)
        for line in status.splitlines():
            if line.startswith("# branch.oid "):
                out["sha"] = line.split()[2][:9] if line.split()[2] != "(initial)" else None
            elif line.startswith("# branch.head "):
                head = line[len("# branch.head "):]
                out["branch"] = None if head == "(detached)" else head
            elif line.startswith("# branch.upstream "):
                out["upstream"] = line[len("# branch.upstream "):]
            elif line.startswith("# branch.ab "):
                ahead, behind = line.split()[2:4]
                out["ahead"], out["behind"] = int(ahead.lstrip("+")), int(behind.lstrip("-"))
            elif line and not line.startswith("#"):
                out["dirty"] += 1
    with _where_lock:
        _where_cache[cwd] = (time.monotonic(), out)
    return out


def _worktrees(top: str) -> list:
    """git worktree list, as dicts: path, branch (None if detached), head, locked, prunable."""
    rows, row = [], None
    for line in (git(top, "worktree", "list", "--porcelain", timeout=10) or "").splitlines():
        if line.startswith("worktree "):
            row = {"path": line[len("worktree "):], "branch": None, "head": None, "locked": False, "prunable": False}
            rows.append(row)
        elif row is None:
            continue
        elif line.startswith("HEAD "):
            row["head"] = line[5:]
        elif line.startswith("branch refs/heads/"):
            row["branch"] = line[len("branch refs/heads/"):]
        elif line.startswith("locked"):
            row["locked"] = True
        elif line.startswith("prunable"):
            row["prunable"] = True
    return rows


def _merged(top: str, sha, target) -> bool:
    """Whether sha is in target already: removing its worktree (and branch) loses no commit."""
    if not sha or not target:
        return False
    return git(top, "merge-base", "--is-ancestor", sha, target, timeout=10) is not None  # exit 1: not in it


def _pushed(top: str, sha) -> bool:
    """Whether a remote branch has sha: a detached HEAD there (a review checkout) loses nothing."""
    if not sha:
        return False
    return bool((git(top, "for-each-ref", "--count=1", "--contains", sha, "--format=%(refname)", "refs/remotes/",
                     timeout=20) or "").strip())


def _last_move(gitdir: str, path: str):
    """When the worktree's HEAD last moved (checkout, commit, reset): the newest entry of its reflog,
    by the time written in it. Not the file's date: git gc rewrites every reflog. Without one, when
    the worktree was made."""
    try:
        with open(os.path.join(gitdir, "logs", "HEAD"), "rb") as f:
            f.seek(max(0, os.path.getsize(f.name) - 4096))
            last = f.read().rstrip(b"\n").rsplit(b"\n", 1)[-1]
        stamp = re.search(rb"> (\d{9,11}) [+-]\d{4}\t", last)
        if stamp:
            return int(stamp.group(1))
    except (OSError, TypeError):
        pass
    try:
        return os.path.getmtime(os.path.join(path, ".git"))
    except OSError:
        return None


def _details(top: str, row: dict, target) -> dict:
    path = row["path"]
    exists = os.path.isdir(path)
    status = git(path, "status", "--porcelain", timeout=30) if exists else None
    gitdir = (git(path, "rev-parse", "--absolute-git-dir", timeout=5) or "").strip() if exists else ""
    return {
        **row, "name": os.path.basename(path), "exists": exists,
        "dirty": None if status is None else len([line for line in status.splitlines() if line]),
        "merged": _merged(top, row["head"], target),
        "pushed": _pushed(top, row["head"]) if not row["branch"] else None,
        "changed": _last_move(gitdir, path),
    }


def listing(top: str) -> dict:
    """The repository's worktrees with where each stands; the first is the main checkout."""
    target = default_ref(top)
    rows = _worktrees(top)
    if not rows:
        raise GitError(tr("Git nennt keine Worktrees dieses Repositorys.", "git lists no worktrees of this repository."))
    with concurrent.futures.ThreadPoolExecutor(WORKERS) as pool:
        details = list(pool.map(lambda row: _details(top, row, target), rows))
    main = where(top)
    return {"top": top, "target": target[len("refs/remotes/"):] if target else None, "main": main,
            "worktrees": details[1:]}


def remove(top: str, path: str, force: bool = False) -> dict:
    """Delete a linked worktree of top; its branch too if its commits are all in the remote's
    default branch. Uncommitted work stops it unless force. Raises GitError with the reason."""
    rows = {os.path.realpath(row["path"]): row for row in _worktrees(top)}
    row = rows.get(os.path.realpath(path))
    if row is None or os.path.realpath(path) == os.path.realpath(top):
        raise GitError(tr("Das ist kein verknüpfter Worktree dieses Repositorys.", "This is not a linked worktree of this repository."))
    if row["locked"]:
        raise GitError(tr("Der Worktree ist gesperrt (git worktree lock).", "The worktree is locked (git worktree lock)."))
    if os.path.isdir(path):
        status = git(path, "status", "--porcelain", timeout=30)
        if status is None:
            raise GitError(tr("git status schlug fehl; nichts entfernt.", "git status failed; nothing removed."))
        if status.strip() and not force:
            raise GitError(tr("Nicht committete Änderungen; nichts entfernt.", "Uncommitted changes; nothing removed."))
        if (not row["branch"] and not force and not _merged(top, row["head"], default_ref(top))
                and not _pushed(top, row["head"])):
            raise GitError(tr("Losgelöster HEAD mit Commits, die kein Branch hat; nichts entfernt.",
                              "Detached HEAD with commits no branch has; nothing removed."))
        blocked = _undeletable(path)
        if blocked:
            raise GitError(tr(f"{os.path.relpath(blocked[0], path)} gehört einem anderen Benutzer (etwa root aus Docker); "
                              "bitte zuerst selbst löschen.",
                              f"{os.path.relpath(blocked[0], path)} belongs to another user (root from docker, say); "
                              "please delete it yourself first."))
    run(top, "worktree", "remove", "--force", path, timeout=120)
    branch_gone = False
    target = default_ref(top)
    if row["branch"] and _merged(top, f"refs/heads/{row['branch']}", target):
        try:
            run(top, "branch", "-D", row["branch"])  # all of it is in the default branch: nothing lost
            branch_gone = True
        except GitError:
            pass
    return {"path": path, "branch": row["branch"], "branch_deleted": branch_gone}


def pull(top: str) -> dict:
    """Bring the main checkout's branch up to its upstream, only by fast-forward."""
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    said = run(top, "pull", "--ff-only", timeout=180, env=env)
    with _where_lock:
        _where_cache.pop(top, None)
    return {"said": said.strip().splitlines()[-1] if said.strip() else ""}


def size(path: str) -> int:
    """Bytes a folder takes on disk."""
    total = 0
    for folder, _, files in os.walk(path):
        for name in files:
            try:
                total += os.lstat(os.path.join(folder, name)).st_blocks * 512
            except OSError:
                pass
    return total
