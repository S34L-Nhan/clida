"""What the UI can ask for: sessions, titles, live status and terminals."""

import datetime
import itertools
import json
import os
import re
import secrets
import shutil
import signal
import subprocess
import sys
import threading
import time
import traceback
import uuid
from pathlib import Path

from . import CLAUDE_HOME, STATE_DIR, browser, commits, connectors, gitrepo, journal, locate, memory, mrs, precompact, registry, sorting, storage, transcripts, wtadmin
from .gitrepo import GitError
from .keybindings import Keybindings, KeysError
from .library import Library
from .memory import Memory
from .notes import BODY_MAX, PREVIEW_MAX, Notes
from .search import Search
from .settings import Settings, blocked_by, effective, feature_table, tr
from .terminals import UPLOADS, Terminals, child_env
from .voice import install as voice_install
from .voice import launch as voice_launch
from .voice.cleanup import Cleaner
from .voice.core import VoiceCore
from .voice import engine as voice_engine_module
from .voice.engine import Engine
from .worktrees import WorktreeError, Worktrees

UPLOAD_LIMIT = 50 * 1024 * 1024
ANCHOR = re.compile(r"[0-9a-f-]{36}#\d{1,4}")  # a message in the history: entry uuid # its place in it
_WORKTREE_MADE = re.compile(r"\bworktree\s+(?:add|move)\b")  # a shell command that makes or moves a worktree
REWIND_TIMEOUT = 120
PROMPT_MAX = 100_000  # characters a prompt from the window may have
TYPED_MAX = 8_000  # characters typed in rather than pasted (see send_prompt): a few seconds of typing; as in app.js
WINDOW_TTL = 90  # seconds a window counts as open after its last request; a hidden one polls once a minute
COMMIT_MESSAGE_MAX = 10_000  # characters of a commit message from the changes view
COMMITTABLE = ("staged", "unstaged", "partly", "untracked")  # git states a picked file can be committed from
# Seconds a compaction may take: its PreCompact hook runs as it begins, the transcript records its end.
COMPACTION_MAX = 900
STATE_GC_FIRST, STATE_GC_EVERY = 120, 24 * 3600  # seconds until working states nobody uses go, and between

TITLES_FILE = STATE_DIR / "titles.json"
JOURNAL_DIR = STATE_DIR / "journal"  # the start page's summaries of a day, one file per day
SUMMARY_TIMEOUT = 300  # seconds the CLI may take to sum up a day
SUMMARY_MODEL = "sonnet"
# What a claude -p of CLIDA's own gets, for no tools at all: --tools "" takes only the built-in ones,
# and the MCP servers of the user's settings would still come; an allowed one could then be called
# from what the material sent says (prompts, answers, titles).
NO_TOOLS = ("--tools", "", "--strict-mcp-config", "--disallowedTools", "mcp__*")
SUBMIT_SETTLE = 3.0  # seconds after a prompt went into a CLI in which it does not count as ready
SORT_MODEL = "sonnet"  # what decides the folder of a chat no rule places (sorting.py)
SORT_TIMEOUT = 180  # seconds the CLI may take to sort one batch of chats
SORT_EVERY = 20  # seconds between looks for new chats to sort, while automatic sorting is on
CLI_SETTINGS = CLAUDE_HOME / "settings.json"
RETENTION_SAFE = 365  # days of the CLI's cleanupPeriodDays from which on CLIDA does not warn


class HttpError(Exception):
    def __init__(self, status: int, message: str, code: str = None, **extra):
        super().__init__(message)
        self.status = status
        self.message = message
        self.code = code  # for the window to tell this case from others with the same status
        self.extra = extra  # more for the window, in the answer's JSON


def feature_refused(name: str) -> HttpError:
    """The answer to a request a switched-off feature makes (settings.FEATURES). 403, not 409: the
    window offers "resume anyway" on a 409 of a resume; with the feature named, it says which."""
    return HttpError(403, tr("In den Einstellungen ausgeschaltet (Funktionen): ", "Switched off in the settings (features): ")
                     + name, code="feature_off", feature=name)


class Titles:
    """Titles set in the UI. They win over the CLI's own titles, which a running CLI may re-append."""

    def __init__(self):
        self._lock = threading.Lock()
        self._titles = storage.load(TITLES_FILE) or {}

    def get(self, session_id: str):
        with self._lock:
            return self._titles.get(session_id)

    def ids(self) -> set:
        with self._lock:
            return set(self._titles)

    def set(self, session_id: str, title):
        """Store a title; None removes it."""
        with self._lock:
            if title is None:
                self._titles.pop(session_id, None)
            else:
                self._titles[session_id] = title
            storage.save(TITLES_FILE, self._titles)


def _home_label(path):
    if not path:
        return None
    home = str(Path.home())
    if path == home:
        return "~"
    return "~" + path[len(home):] if path.startswith(home + "/") else path


def _clean_name(value, limit: int, empty: str) -> str:
    name = " ".join(str(value or "").split())[:limit]
    if not name:
        raise HttpError(400, empty)
    return name


def _folder_name(value) -> str:
    return _clean_name(value, 80, tr("Ordnername darf nicht leer sein", "The folder name must not be empty"))


def _upload_name(name) -> str:
    """A safe, unique-ish file name: no directories, no spaces (the CLI splits pasted paths there)."""
    base = os.path.basename(str(name or "").replace("\\", "/"))
    base = re.sub(r"[^\w.-]+", "-", base).strip(".-") or "datei"
    stem, ext = os.path.splitext(base)
    return f"{time.strftime('%Y%m%d-%H%M%S')}-{stem[:60]}{ext[:12].lower()}"


def _git_state(cwd):
    """Branch and number of changed files of the repository cwd is in; None outside one."""
    lines = (gitrepo.git(cwd, "status", "--porcelain=v1", "--branch", timeout=3) or "").splitlines()
    if not lines or not lines[0].startswith("## "):
        return None
    head = lines[0][3:]
    for prefix in ("No commits yet on ", "Initial commit on "):
        head = head[len(prefix):] if head.startswith(prefix) else head
    branch = head.split("...")[0].split(" ")[0]
    return {"branch": None if branch == "HEAD" else branch, "dirty": len(lines) - 1}


def _first_line(text: str, limit: int = 80) -> str:
    line = text.strip().splitlines()[0] if text and text.strip() else ""
    return line if len(line) <= limit else line[:limit - 1] + "…"


class Desk:
    def __init__(self, claude: str):
        self.settings = Settings()
        self.index = transcripts.Index(keeping=lambda: effective(self.settings.snapshot(), "keepChats"))
        self.titles = Titles()
        self.library = Library()
        self.notes = Notes()
        self.memory = Memory()
        self.terminals = Terminals(claude)
        self.changes_cache = transcripts.ChangesCache()
        self.repo_changes = gitrepo.RepoChanges()
        self.worktrees = Worktrees()
        self.search = Search()
        self.keybindings = Keybindings()
        # Voice input (clida/voice): the core, its whisper.cpp worker, and the host bridge it starts.
        self.voice_engine = Engine(self.settings.snapshot)
        self.voice_cleaner = Cleaner(claude, NO_TOOLS)
        self.voice = VoiceCore(self.settings.snapshot, self.voice_engine, self.voice_cleaner,
                               store=self._store_voice_setting,
                               engine_for=lambda model: Engine(lambda: {"voiceModel": model}, idle=None,
                                                               log=voice_engine_module.CALIBRATION_LOG),
                               download=voice_install.fetch_model)
        self.voice_bridge = voice_launch.Launcher(self.settings.snapshot, self.voice.bridge_connected)
        self._status_seq = itertools.count(1)
        self._rewinding = set()  # chats whose files the CLI is putting back now
        self._rewinding_lock = threading.Lock()
        self._committing = threading.Lock()  # one commit or push at a time: a second would race over the index
        self._summing_up = threading.Lock()  # one summary of a day at a time (see journal_summary)
        self._summing_day = None  # the day being summed up
        self._sorting = threading.Lock()  # one sorting of chats into folders at a time (see _sort)
        self._settings_change = threading.Lock()  # one change of the settings at a time (see update_settings)
        # New on every start: an open window that sees it change reloads, with the new code.
        self.boot = secrets.token_hex(6)
        self._windows = {}  # window id -> time of its last request (monotonic)
        self._windows_lock = threading.Lock()
        threading.Thread(target=self._collect_states, name="memory-gc", daemon=True).start()
        threading.Thread(target=self._sort_new_chats, name="sort-chats", daemon=True).start()

    def _collect_states(self):
        """Now and then, working states no chat uses any more go (Memory.collect)."""
        time.sleep(STATE_GC_FIRST)
        while True:
            try:
                running = [t for t in self.terminals.all() if t.alive]
                in_use = {memory.launch_key(t.argv) for t in running} | {self.memory.key_for(t.session_id) for t in running}
                self.memory.collect(in_use - {None})
            except Exception:  # a thread of its own: it tries again next time
                traceback.print_exc()
            time.sleep(STATE_GC_EVERY)

    def _info(self, session_id: str):
        """The chat's index entry, with a fresh scan if it is not known yet; None without a transcript."""
        info = self.index.get(session_id)
        if info is None:
            self.index.scan()
            info = self.index.get(session_id)
        return info

    def _require_session(self, session_id: str) -> dict:
        info = self._info(session_id)
        if info is None:
            raise HttpError(404, tr("Chat nicht gefunden", "Chat not found"))
        return info

    def _title(self, session_id: str, info) -> str:
        override = self.titles.get(session_id)
        if override:
            return override
        if info:
            for key in ("custom_title", "ai_title", "summary"):
                if info.get(key):
                    return info[key]
            if info.get("first_prompt"):
                return _first_line(info["first_prompt"])
        return tr("Neuer Chat", "New chat")

    def status(self) -> dict:
        self.terminals.reap()
        running = registry.running()
        ours = {}
        terminals = []
        for term in self.terminals.all():
            entry = running.get(term.pid) if term.alive else None
            if entry and entry.get("sessionId"):
                if entry["sessionId"] != term.session_id:
                    # /clear or /resume in the CLI: the new session works in the old one's worktree.
                    self.worktrees.follow(term.session_id, entry["sessionId"])
                    # After /clear it also has the working state of the CLI's start: its system
                    # prompt names that file; the chats left behind keep a copy. Not a chat that
                    # /resume went to, which keeps its own.
                    launched = memory.launch_key(term.argv)
                    if launched and self._began_here(term, entry["sessionId"], launched):
                        self.memory.went_on(launched, entry["sessionId"])
                term.session_id = entry["sessionId"]
            ours[term.pid] = term
            terminals.append({
                "id": term.id, "session_id": term.session_id, "cwd": term.cwd,
                # Where the CLI works now, by its own report: EnterWorktree moves it, the terminal stays.
                "cli_cwd": entry.get("cwd") if entry and isinstance(entry.get("cwd"), str) else None,
                "status": term.status(entry), "exit_code": term.exit_code, "started": term.started,
                "reported": entry is not None,  # the CLI's own report, not CLIDA's guess from its output
            })
        live_ids = {t["session_id"] for t in terminals if t["status"] != "exited"}
        external = []
        for pid, entry in running.items():
            sid = entry.get("sessionId")
            if pid in ours or not sid or sid in live_ids:
                continue
            external.append({"session_id": sid, "pid": pid, "status": registry.cli_status(entry),
                             "kind": entry.get("kind"), "cwd": entry.get("cwd")})
        # Numbered as taken: an answer that overtakes a later one on the way must not undo it.
        # settings: a window that saw another revision loads the settings anew (another window changed them).
        return {"terminals": terminals, "external": external, "boot": self.boot, "windows": self.windows_open(),
                "settings": self.settings.revision, "seq": next(self._status_seq)}

    # -- windows: `clida restart` opens one only when none is open --------------------------

    def window_seen(self, window_id: str):
        with self._windows_lock:
            self._windows[window_id] = time.monotonic()

    def window_closed(self, window_id: str) -> dict:
        with self._windows_lock:
            self._windows.pop(window_id, None)
        return {"ok": True}

    def windows_open(self) -> int:
        now = time.monotonic()
        with self._windows_lock:
            for window_id in [w for w, seen in self._windows.items() if now - seen > WINDOW_TTL]:
                del self._windows[window_id]
            return len(self._windows)

    def sessions(self) -> dict:
        infos = self.index.scan()
        library = self.library.snapshot()
        notes = self.notes.session_previews()
        usage = self.index.usage()
        worktrees = self.worktrees.all()
        owners = {member: key for key, e in worktrees.items() for member in [key, *e.get("sessions", ())]}

        def worktree_of(sid):
            # Its own, or the one of the chat it went on from (/clear, /resume) or was forked from.
            entry = worktrees.get(owners.get(sid))
            return {"branch": entry["branch"], "repo": os.path.basename(entry["repo"])} if entry else None

        everything = self.index.everything()
        prefixes = transcripts.jira_prefixes(everything)
        by_id = {}
        for one in everything:
            by_id.setdefault(one["id"], []).append(one)
        out = []
        for info in infos:
            title = self._title(info["id"], info)
            out.append({
                "id": info["id"], "title": title, "cwd": info["cwd"],
                "cwd_label": _home_label(info["cwd"]) or info["project"], "mtime": info["mtime"],
                "first_prompt": info["first_prompt"], "last_prompt": info["last_prompt"],
                "folder": library["folder_of"].get(info["id"]), "archived": info["id"] in library["archived"],
                "note": notes.get(info["id"]), "usage": usage["chats"].get(info["id"]),
                "worktree": worktree_of(info["id"]),
                # Only in CLIDA's archive: the CLI has deleted it (cleanupPeriodDays).
                "kept": transcripts.is_kept(info["path"]),
                "refs": transcripts.refs_of(by_id.get(info["id"], [info]), title, prefixes),
            })
        known = {s["id"] for s in out}
        for term in self.terminals.all():
            if term.alive and term.session_id not in known:
                known.add(term.session_id)
                out.append({
                    "id": term.session_id, "title": self._title(term.session_id, None), "cwd": term.cwd,
                    "cwd_label": _home_label(term.cwd), "mtime": term.started,
                    "first_prompt": None, "last_prompt": None,
                    "folder": library["folder_of"].get(term.session_id),
                    "archived": term.session_id in library["archived"],
                    "note": notes.get(term.session_id), "usage": None,
                    "worktree": worktree_of(term.session_id),
                })
        for sid, entry in worktrees.items():
            if sid not in known:
                # Stopped before its first message, so without a transcript: listed for its worktree,
                # which would otherwise be out of reach.
                out.append({
                    "id": sid, "title": self._title(sid, None), "cwd": entry["path"],
                    "cwd_label": _home_label(entry["path"]), "mtime": entry["created"],
                    "first_prompt": None, "last_prompt": None, "folder": library["folder_of"].get(sid),
                    "archived": sid in library["archived"], "note": notes.get(sid), "usage": None,
                    "worktree": worktree_of(sid),
                })
        out += self._ghosts(known | set(worktrees), library, notes, prefixes)
        for chat in out:
            # Put into its folder by sorting (sorting.py), not by the user: the sidebar says why.
            decided = library["decided"].get(chat["id"])
            if (decided and chat.get("folder") and decided.get("folder") == chat["folder"]
                    and chat["id"] not in library["manual"]):
                chat["sorted"] = {"by": decided.get("by"), "reason": decided.get("reason")}
        out.sort(key=lambda s: s["mtime"], reverse=True)
        return {"sessions": out, "folders": library["folders"], "home": str(Path.home()),
                "cost_today": usage["today"], **self.status()}

    def _ghosts(self, known: set, library: dict, notes: dict, prefixes: dict) -> list:
        """Chats the user named, filed or wrote a note on whose transcript is gone (the CLI deleted it
        before CLIDA kept copies): listed with the prompts the CLI's prompt history still has."""
        wanted = (self.titles.ids() | set(library["folder_of"]) | set(notes)) - known
        if not wanted:
            return []
        history = transcripts.prompt_history()
        out = []
        for sid in wanted:
            found = history.get(sid)
            if not found or not found["prompts"]:
                continue
            title = self._title(sid, {"first_prompt": found["prompts"][0][1]})
            prompts = [text for _, text in found["prompts"]]
            out.append({
                "id": sid, "title": title, "cwd": found["project"], "cwd_label": _home_label(found["project"]),
                "mtime": found["prompts"][-1][0], "first_prompt": prompts[0][:300], "last_prompt": prompts[-1][:300],
                "folder": library["folder_of"].get(sid), "archived": sid in library["archived"], "note": notes.get(sid),
                "usage": None, "worktree": None, "ghost": True,
                "refs": transcripts.refs_of([], title, prefixes),
            })
        return out

    def _ghost_messages(self, session_id: str):
        found = transcripts.prompt_history().get(session_id)
        if not found:
            return None
        items = [{"k": "note", "text": tr("Die CLI hat diesen Chat nach 30 Tagen gelöscht, bevor CLIDA Kopien aufhob. "
                                          "Erhalten sind nur deine Prompts (aus ~/.claude/history.jsonl, Eingefügtes als "
                                          "Platzhalter); Claudes Antworten sind verloren, fortsetzen geht nicht.",
                                          "The CLI deleted this chat after 30 days, before CLIDA kept copies. Only your "
                                          "prompts are left (from ~/.claude/history.jsonl, pastes as placeholders); "
                                          "Claude's answers are lost, and it cannot be resumed.")}]
        for when, text in found["prompts"]:
            stamp = datetime.datetime.fromtimestamp(when, datetime.timezone.utc).isoformat().replace("+00:00", "Z") if when else None
            items.append({"k": "user", "text": text, "ts": stamp})
        return {"items": items[-transcripts.MAX_ITEMS:], "truncated": len(items) > transcripts.MAX_ITEMS, "ghost": True}

    def messages(self, session_id: str) -> dict:
        info = self._info(session_id)
        if info is None:
            if any(t.session_id == session_id for t in self.terminals.all()) or self.worktrees.get(session_id):
                return {"items": [], "truncated": False}
            ghost = self._ghost_messages(session_id)
            if ghost is not None:
                return ghost
            raise HttpError(404, tr("Chat nicht gefunden", "Chat not found"))
        rendered = transcripts.render(info["path"])
        rendered["kept"] = transcripts.is_kept(info["path"])
        return rendered

    def search_messages(self, query) -> dict:
        """The chats whose messages hold every word of query, each with its best match."""
        # Only the transcript each chat's history shows: a hit elsewhere could not be opened.
        shown = {info["path"] for info in self.index.scan()}
        hits = self.search.find(str(query or "")[:200], shown)
        return {"hits": hits or {}, "indexing": hits is None}

    def changes(self, session_id: str, brief: bool = False) -> dict:
        """What the chat changed, like a merge request: each file as before the chat against now.

        The files come from the chat's Edit and Write calls, and from its git repository: what
        commits during the chat touched, and uncommitted files written during it (shell commands
        leave no other trace). For a file in both, the CLI's own backup gives the state before.
        brief leaves the diffs and steps out: the header and the switch only need the counts.
        """
        info = self._info(session_id)
        cwd = self._chat_cwd(session_id, info)
        if info is None and cwd is None:
            raise HttpError(404, tr("Chat nicht gefunden", "Chat not found"))
        paths = self.index.paths(session_id) if info else []
        # Claude's working state is no work of the chat: it shows above the view (see memory.py).
        files = [f for f in (self.changes_cache.get(session_id, paths) if info else []) if not self.memory.owns(f["path"])]
        repo = {"files": [], "commits": [], "repos": []}
        window = self._chat_window(session_id, info)
        if window:
            # Worktrees the chat worked in through the shell (git worktree add, then sed or a script
            # there): no edit tool names their files, so they count by their folder in its commands.
            shell = self._shell_worktrees(cwd, self.changes_cache.commands(paths))
            # Deduplicated first: a chat edits many files in few folders, and the limit is on folders.
            dirs = list(dict.fromkeys(d for d in ([cwd] if cwd else []) + shell + [os.path.dirname(f["path"]) for f in files]
                                      if os.path.isdir(d)))[:20]
            repo = self.repo_changes.get(dirs, *window, brief=brief)
            # Matched by real path: git reports /mnt/d/work/x for a file Claude edited as ~/work/x.
            tool = {os.path.realpath(f["path"]): f for f in files}
            for found in repo["files"]:
                mine = tool.get(os.path.realpath(found["path"]))
                if mine is None:
                    files.append(found)
                elif (not mine["backup"] or not mine["known"]
                      or (mine["status"] in ("added", "gone") and found["status"] != "added")):
                    # No CLI backup of it (or the backup is gone: the CLI cleans its file history up),
                    # or the CLI's backups say "created" but git had the file when the chat started:
                    # git knows how it was, so its diff, with the chat's steps.
                    mine.update({k: found[k] for k in ("status", "note", "known", "net", "added", "removed")})
            files.sort(key=lambda f: f["path"])
        # Where each file stands in git: committed, not yet, ignored, or outside any repository.
        states = ({} if brief else
                  self.repo_changes.states([f["path"] for f in files], window[0] if window else None))
        out = []
        for changed in files:
            out.append({**changed, "label": self._change_label(changed["path"], cwd), **states.get(changed["path"], {}),
                        **({"net": None, "steps": []} if brief else {})})
        # The branch of the chat's folder, or else of the first repository it worked in.
        where = cwd if cwd and os.path.isdir(cwd) else None
        git = (_git_state(where) if where else None) or (_git_state(repo["repos"][0]) if repo["repos"] else None)
        worktree = self.worktrees.status(self.worktrees.key_for(session_id))
        if worktree and cwd:
            # Given its worktree later, the chat works there only once its CLI went in (EnterWorktree).
            worktree["entered"] = (os.path.realpath(cwd) + "/").startswith(os.path.realpath(worktree["path"]) + "/")
        # Where a push of each repository's branch would go, for the view's push button; not for
        # one git does not answer on, which would only wait out its timeouts again.
        tops = dict.fromkeys(found["repo"]["top"] for found in states.values()
                             if found.get("repo") and found["state"] != "unknown")
        push = {top: commits.push_state(top) for top in tops}
        return {"files": out, "git": git, "commits": repo["commits"], "worktree": worktree, "push": push}

    @staticmethod
    def _shell_worktrees(cwd, commands) -> list:
        """The worktrees of cwd's repository that the chat made or moved with its shell commands
        (git worktree add/move), named by their path or by the part under the main checkout
        (.claude/worktrees/x). Not one it only looked into (git -C … status): that may be another
        chat's, whose changes would count as this one's."""
        text = "\n".join(command for command in commands if _WORKTREE_MADE.search(command))
        if not cwd or not text:
            return []
        listing = gitrepo.git(cwd, "worktree", "list", "--porcelain", timeout=3) or ""
        trees = [line[len("worktree "):] for line in listing.splitlines() if line.startswith("worktree ")]
        found = []
        for path in trees[1:]:  # the first is the main checkout
            inside = os.path.relpath(path, trees[0])
            names = [path] + ([inside] if "/" in inside and not inside.startswith("..") else [])
            # Whole names only: .claude/worktrees/w1 is not w12.
            if any(re.search(re.escape(name) + r"(?![\w.-])", text) for name in names):
                found.append(path)
        return found

    def _chat_cwd(self, session_id: str, info):
        """The chat's folder: from its transcript (where the CLI moved it last), its terminal, or (said
        nothing yet) its worktree."""
        if info:
            return info["cwd"]
        term = next((t.cwd for t in self.terminals.all() if t.session_id == session_id), None)
        return term or (self.worktrees.get(session_id) or {}).get("path")

    @staticmethod
    def _change_label(path: str, cwd) -> str:
        """The path relative to the chat's folder, also when one of them is reached through a symlink."""
        if cwd:
            for root, target in ((cwd, path), (os.path.realpath(cwd), os.path.realpath(path))):
                if target.startswith(root.rstrip("/") + "/"):
                    return os.path.relpath(target, root)
        return _home_label(path)

    def _chat_window(self, session_id: str, info):
        """(start, end) of the chat in seconds: its first prompt, and its last write; end None while it runs."""
        term = next((t for t in self.terminals.all() if t.session_id == session_id), None)
        starts = [term.started] if term else []
        try:
            if info and info.get("created"):
                starts.append(datetime.datetime.fromisoformat(info["created"].replace("Z", "+00:00")).timestamp())
        except ValueError:
            pass
        if not starts:
            return None
        end = None if term and term.alive else max(info["mtime"] if info else 0, min(starts))
        return min(starts), end

    def rename(self, session_id: str, title) -> dict:
        title = _clean_name(title, 200, tr("Titel darf nicht leer sein", "The title must not be empty"))
        self.titles.set(session_id, title)
        info = self.index.get(session_id)
        if info:
            transcripts.append_custom_title(info["path"], session_id, title)
        return {"id": session_id, "title": title}

    def cwds(self) -> list:
        home = str(Path.home())
        seen, out = set(), []
        # Not another chat's worktree: a new chat there would work on that chat's branch.
        worktrees = tuple(e["path"].rstrip("/") + "/" for e in self.worktrees.all().values())
        for info in sorted(self.index.scan(), key=lambda i: i["mtime"], reverse=True):
            cwd = info["cwd"]
            if cwd and cwd not in seen and not (cwd + "/").startswith(worktrees) and os.path.isdir(cwd):
                seen.add(cwd)
                out.append(cwd)
        if home not in seen:
            out.append(home)
        return out[:40]

    def branches(self, cwd: str) -> dict:
        """What a worktree for a new chat in cwd can start from or take (see Worktrees.branches)."""
        cwd = os.path.abspath(os.path.expanduser(cwd or "~"))
        found = self.worktrees.branches(cwd) if os.path.isdir(cwd) else None
        return found or {"default": None, "local": [], "remote": [], "checked_out": []}

    def fetch_branches(self, body: dict) -> dict:
        """git fetch, then the branches (see Worktrees.fetch): one made on the remote just now."""
        cwd = os.path.abspath(os.path.expanduser(str(body.get("cwd") or "~")))
        if not os.path.isdir(cwd):
            raise HttpError(400, tr("Verzeichnis existiert nicht: ", "Directory does not exist: ") + cwd)
        try:
            return self.worktrees.fetch(cwd)
        except WorktreeError as e:
            raise HttpError(502, tr("git fetch schlug fehl: ", "git fetch failed: ") + str(e))

    def start_terminal(self, body: dict) -> dict:
        resume = body.get("resume")
        if resume:
            if not transcripts.SESSION_ID.fullmatch(str(resume)):
                raise HttpError(400, tr("Ungültige Session-ID", "Invalid session id"))
            if resume in self._rewinding:  # 423, not 409: the window offers "resume anyway" on a 409
                raise HttpError(423, tr("Die Dateien werden gerade zurückgesetzt; bitte gleich noch einmal.",
                                        "The files are being restored; please try again in a moment."))
            info = self._info(resume)
            worktree = self.worktrees.get(resume)
            if info is None and worktree and os.path.isdir(worktree["path"]):
                # Stopped before its first message, so nothing to resume: a new CLI under its id, in
                # its worktree, unless one of ours runs it already (two windows, a double click).
                for row in self.status()["terminals"]:
                    if row["session_id"] == resume and row["status"] != "exited":
                        return {"id": row["id"], "session_id": resume, "cwd": row["cwd"]}
                term = self.terminals.start(worktree["path"], session_id=resume, extra=self._cli_extra)
                return {"id": term.id, "session_id": term.session_id, "cwd": term.cwd}
            if info is None and transcripts.prompt_history().get(resume):
                raise HttpError(410, tr("Von diesem Chat sind nur noch die Prompts erhalten; fortsetzen geht nicht.",
                                        "Only the prompts of this chat are left; it cannot be resumed."))
            info = info or self._require_session(resume)
            if transcripts.is_kept(info["path"]):
                # The CLI deleted it; the archive's copy goes back where claude --resume looks.
                transcripts.restore(info["path"])
                self.index.scan()
                info = self._require_session(resume)
            cwd = info["cwd"]
            if not cwd or not os.path.isdir(cwd):
                raise HttpError(400, tr("Arbeitsverzeichnis existiert nicht mehr: ",
                                        "Working directory no longer exists: ") + str(cwd))
            status = self.status()  # also updates which session each of our terminals runs now
            for row in status["terminals"]:
                # One of our terminals may run it under another id, after /resume or /clear in the CLI.
                if row["session_id"] == resume and row["status"] != "exited":
                    return {"id": row["id"], "session_id": resume, "cwd": row["cwd"]}
            if not body.get("force") and any(ext["session_id"] == resume for ext in status["external"]):
                raise HttpError(409, tr("Dieser Chat läuft bereits in einem anderen Terminal.",
                                        "This chat is already running in another terminal."))
            term = self.terminals.start(cwd, resume=resume, extra=self._cli_extra)
        else:
            cwd = os.path.abspath(os.path.expanduser(str(body.get("cwd") or "~")))
            if not os.path.isdir(cwd):
                raise HttpError(400, tr("Verzeichnis existiert nicht: ", "Directory does not exist: ") + cwd)
            title = " ".join(str(body.get("title") or "").split())[:200]
            folder = body.get("folder")
            session_id = str(uuid.uuid4())
            if body.get("worktree"):
                # Checked here: the route stays open for all other chats (see web.FEATURE_ROUTES).
                off = blocked_by(self.settings.snapshot(), "worktrees")
                if off:
                    raise feature_refused(off)
                base, branch = (" ".join(str(body.get(key) or "").split()) or None for key in ("base", "branch"))
                try:
                    # Never a folder a chat worked in: resuming that chat would work in the new one's.
                    used = [info["cwd"] for info in self.index.scan()] + [t.cwd for t in self.terminals.all()]
                    cwd = self.worktrees.create(session_id, cwd, title, used, base=base, branch=branch)
                except WorktreeError as e:
                    raise HttpError(400, tr("Worktree ließ sich nicht anlegen: ", "Could not create the worktree: ") + str(e))
            try:
                term = self.terminals.start(cwd, name=title or None, session_id=session_id, extra=self._cli_extra)
            except Exception:
                if body.get("worktree"):
                    try:
                        self.worktrees.remove(session_id)  # nothing happened in it yet
                    except WorktreeError:
                        pass
                raise
            if title:
                self.titles.set(term.session_id, title)
            if isinstance(folder, str) and folder:
                self.library.move(term.session_id, folder)  # a folder deleted meanwhile is skipped
            # Said back, so a window newer than this server notices a worktree it asked for in vain.
            return {"id": term.id, "session_id": term.session_id, "cwd": term.cwd, "worktree": bool(body.get("worktree"))}
        return {"id": term.id, "session_id": term.session_id, "cwd": term.cwd}

    # -- the chat's own worktree ------------------------------------------------------------

    def add_worktree(self, session_id: str, body: dict) -> dict:
        """Give a chat that runs in its repository a worktree of its own after all (once the ticket
        and its branch are there), made as at the start, and ask its CLI to go in with its
        EnterWorktree tool. The CLI moves the transcript along, and resuming finds it there."""
        if self.worktrees.key_for(session_id) is not None:
            raise HttpError(409, tr("Dieser Chat hat schon einen Worktree.", "This chat has a worktree already."))
        row = next((t for t in self.status()["terminals"] if t["session_id"] == session_id and t["status"] != "exited"),
                   None)
        if row is None:
            raise HttpError(409, tr("Der Chat läuft nicht in CLIDA; bitte erst fortsetzen.",
                                    "The chat does not run in CLIDA; please resume it first."))
        # Asked before anything is made: the request goes only into a CLI that is idle (see send_prompt).
        if not self._cli_idle(self.terminals.get(row["id"])):
            raise HttpError(409, tr("Die CLI ist gerade nicht bereit (sie arbeitet oder wartet auf eine Antwort); "
                                    "bitte gleich noch einmal.",
                                    "The CLI is not ready right now (it is working or waiting for an answer); "
                                    "please try again in a moment."))
        info = self._info(session_id)
        cwd = self._chat_cwd(session_id, info)
        if not cwd or not os.path.isdir(cwd):
            raise HttpError(400, tr("Arbeitsverzeichnis existiert nicht mehr: ",
                                    "Working directory no longer exists: ") + str(cwd))
        base, branch = (" ".join(str(body.get(key) or "").split()) or None for key in ("base", "branch"))
        # The folder is named after the chat, unless it has no name of its own yet.
        title = self._title(session_id, info)
        title = "" if title == tr("Neuer Chat", "New chat") else title
        try:
            used = [i["cwd"] for i in self.index.scan()] + [t.cwd for t in self.terminals.all()]
            self.worktrees.create(session_id, cwd, title, used, base=base, branch=branch)
        except WorktreeError as e:
            raise HttpError(400, tr("Worktree ließ sich nicht anlegen: ", "Could not create the worktree: ") + str(e))
        entry = self.worktrees.get(session_id)
        request = tr(f"Wechsle bitte mit dem Tool EnterWorktree (path: {entry['path']}) in den Worktree, den CLIDA "
                     f"für diesen Chat angelegt hat (Branch {entry['branch']}), und arbeite ab jetzt dort weiter.",
                     f"Please switch with the EnterWorktree tool (path: {entry['path']}) into the worktree CLIDA "
                     f"made for this chat (branch {entry['branch']}), and work there from now on.")
        try:
            self.send_prompt(row["id"], request)
        except HttpError as e:
            try:
                self.worktrees.remove(session_id)  # nothing happened in it yet
            except WorktreeError:
                pass
            if e.status != 409:
                raise
            raise HttpError(409, tr("Die CLI war nicht mehr bereit; der Worktree ist wieder entfernt. Bitte gleich noch einmal.",
                                    "The CLI was no longer ready; the worktree is removed again. Please try again in a moment."))
        return {"path": entry["path"], "branch": entry["branch"]}

    def _worktree_key(self, session_id: str) -> str:
        """The worktree record a chat works in (see Worktrees.key_for)."""
        return self.worktrees.key_for(session_id) or session_id

    def _running_in(self, folder: str) -> bool:
        """Whether a CLI works in folder or below it (ours or another terminal's), whatever its
        session id: after /clear or /resume a chat's CLI goes on under another. Ours by where the
        CLI says it works: a chat moved into a worktree (EnterWorktree) leaves its terminal's folder."""
        root = os.path.realpath(folder) + "/"
        status = self.status()
        cwds = ([t["cli_cwd"] or t["cwd"] for t in status["terminals"] if t["status"] != "exited"]
                + [e.get("cwd") for e in status["external"]])
        for cwd in filter(None, cwds):
            real = os.path.realpath(cwd) + "/"
            if real.startswith(root):
                return True
        return False

    def _require_worktree(self, session_id: str) -> str:
        key = self._worktree_key(session_id)
        if self.worktrees.get(key) is None:
            raise HttpError(404, tr("Dieser Chat hat keinen eigenen Worktree.", "This chat has no worktree of its own."))
        return key

    def merge_worktree(self, session_id: str) -> dict:
        key = self._require_worktree(session_id)
        try:
            return self.worktrees.merge(key)
        except WorktreeError as e:
            raise HttpError(409, str(e))

    def remove_worktree(self, session_id: str) -> dict:
        """Delete the chat's worktree and branch; only while no CLI works in it, under whatever
        session id (after /clear the terminal's is another)."""
        key = self._require_worktree(session_id)
        self.status()  # first notes in the record the id a CLI went on under
        entry = self.worktrees.get(key)
        if entry:
            # By each id of the record too: a chat moved in later (EnterWorktree) keeps its terminal
            # in the repository, so after /clear its folder does not tell that it works here.
            ids = (key, *entry.get("sessions", ()))
            if any(self._running(sid) for sid in ids) or self._running_in(entry["path"]):
                raise HttpError(409, tr("In diesem Worktree läuft noch eine Session. Bitte zuerst beenden.",
                                        "A session still runs in this worktree. Please stop it first."))
        try:
            self.worktrees.remove(key)
        except WorktreeError as e:
            raise HttpError(409, str(e))
        if self._info(key) is None:
            # A chat that said nothing was listed for its worktree only: with it, its name and place go.
            self.titles.set(key, None)
            self.library.forget(key)
            self.notes.forget(key)
            self.memory.forget(key, listed=lambda sid: self._info(sid) is not None)
        return {"ok": True}

    # -- committing and pushing from the changes view ------------------------------------------

    def _repo_states(self, session_id: str, paths: list) -> dict:
        """Where each of paths stands in git (see RepoChanges.states), if the chat's changes list it:
        nothing else is committed from here."""
        listed = {f["path"] for f in self.changes(session_id, brief=True)["files"]}
        gone = next((p for p in paths if p not in listed), None)
        if gone:
            raise HttpError(409, tr("Diese Datei steht nicht mehr in den Änderungen des Chats: ",
                                    "This file is no longer among the chat's changes: ") + gone)
        return self.repo_changes.states(paths, None)

    def commit(self, session_id: str, body: dict) -> dict:
        """Commit the picked files with the message, in each repository they are in, and push
        there too if asked: {"repos": [{"repo", "top", "commit", "pushed", "error", "push_error"}]}.
        Into a remote's default branch only for the repositories in allow_default, as confirmed."""
        message = str(body.get("message") or "").strip()
        if not message:
            raise HttpError(400, tr("Bitte eine Commit-Nachricht eingeben.", "Please enter a commit message."))
        if len(message) > COMMIT_MESSAGE_MAX:
            raise HttpError(400, tr("Die Commit-Nachricht ist zu lang.", "The commit message is too long."))
        paths = body.get("paths")
        if not isinstance(paths, list) or not all(isinstance(p, str) for p in paths):
            raise HttpError(400, tr("Ungültige Dateiliste", "Invalid file list"))
        paths = list(dict.fromkeys(paths))
        if not paths:
            raise HttpError(400, tr("Bitte Dateien zum Committen ankreuzen.", "Please tick the files to commit."))
        by_top = {}
        for path, found in self._repo_states(session_id, paths).items():
            if not found.get("repo"):
                raise HttpError(409, tr("Diese Datei liegt in keinem Git-Repository: ",
                                        "This file is not in a git repository: ") + path)
            if found["state"] == "committed":
                continue  # committed meanwhile (by Claude, say): what was asked for is done
            if found["state"] not in COMMITTABLE:
                raise HttpError(409, tr(f"Git committet diese Datei nicht ({found['state']}): ",
                                        f"git does not commit this file ({found['state']}): ") + path)
            by_top.setdefault(found["repo"]["top"], []).append(found["rel"])
        if not by_top:
            raise HttpError(409, tr("Die angekreuzten Dateien sind schon committet.", "The ticked files are committed already."))
        if not self._committing.acquire(blocking=False):
            raise HttpError(409, tr("Es läuft schon ein Commit oder Push.", "A commit or push is running already."))
        try:
            results = []
            for top, rels in by_top.items():
                done = {"repo": os.path.basename(top), "top": top, "files": len(rels)}
                results.append(done)
                try:
                    done["commit"] = commits.commit(top, rels, message)
                except GitError as e:
                    done["error"] = str(e)
                    continue
                if body.get("push") is True:
                    allowed = body.get("allow_default")
                    try:
                        done["pushed"] = commits.push(top, isinstance(allowed, list) and top in allowed)["target"]
                    except GitError as e:
                        done["push_error"] = str(e)
        finally:
            self._committing.release()
        return {"repos": results}

    def push(self, session_id: str, body: dict) -> dict:
        """Push the branch of one of the repositories the chat changed files in: {"target"}; into the
        remote's default branch only with allow_default, as confirmed."""
        top = body.get("repo")
        files = self.changes(session_id, brief=True)["files"]
        states = self.repo_changes.states([f["path"] for f in files], None)
        if not isinstance(top, str) or top not in {found["repo"]["top"] for found in states.values() if found.get("repo")}:
            raise HttpError(409, tr("Der Chat hat in diesem Repository nichts geändert.",
                                    "The chat changed nothing in this repository."))
        if not self._committing.acquire(blocking=False):
            raise HttpError(409, tr("Es läuft schon ein Commit oder Push.", "A commit or push is running already."))
        try:
            return commits.push(top, body.get("allow_default") is True)
        except GitError as e:
            raise HttpError(409, str(e))
        finally:
            self._committing.release()

    # -- back to a message: its files, or the conversation up to it -----------------------------

    def _running(self, session_id: str) -> bool:
        status = self.status()
        return (any(t["session_id"] == session_id and t["status"] != "exited" for t in status["terminals"])
                or any(e["session_id"] == session_id for e in status["external"]))

    @staticmethod
    def _message(body: dict, roles=("user", "assistant")):
        anchor, role = str(body.get("anchor") or ""), body.get("role")
        if not ANCHOR.fullmatch(anchor) or role not in roles:
            raise HttpError(400, tr("Ungültige Nachricht", "Invalid message"))
        return anchor.split("#")[0], role

    def _chat_folder(self, session_id: str):
        info = self._require_session(session_id)
        if not info["cwd"] or not os.path.isdir(info["cwd"]):
            raise HttpError(400, tr("Arbeitsverzeichnis existiert nicht mehr: ",
                                    "Working directory no longer exists: ") + str(info["cwd"]))
        return info

    def fork(self, session_id: str, body: dict) -> dict:
        """A new chat with the conversation up to a message, started in a terminal.

        At an answer the copy ends with that answer; at a prompt it ends just before it, so the
        prompt can be written anew (the window types it in again, unsent).
        """
        message, role = self._message(body)
        info = self._chat_folder(session_id)
        new_id = str(uuid.uuid4())
        try:
            # Its conversation and its recorded system prompt (sent on resume) name the fork's own
            # copy of the state, not the file the chat it came from goes on with.
            olds = {self.memory.key_for(session_id), self.memory.named(session_id)}
            path = transcripts.fork(info["path"], message, role == "user", new_id,
                                    change=lambda line: self.memory.moved(line, olds, new_id))
        except transcripts.NoParent:
            raise HttpError(404, tr("Was vor dieser Nachricht kam, steht nicht in ihrer Datei (der Chat wurde in einem "
                                    "anderen Ordner fortgesetzt); bitte von einer Antwort aus abzweigen.",
                                    "What came before this message is not in its file (the chat was resumed in another "
                                    "folder); please fork from an answer instead."))
        except LookupError:
            raise HttpError(404, tr("Nachricht nicht im Verlauf gefunden", "Message not found in the history"))
        except ValueError:
            raise HttpError(400, tr("Vor der ersten Nachricht gibt es nichts zu übernehmen: einfach einen neuen Chat starten.",
                                    "There is nothing before the first message: just start a new chat."))
        except OSError as e:
            raise HttpError(500, tr("Abzweigen fehlgeschlagen: ", "Forking failed: ") + str(e))
        prefix, title = tr("Abzweig: ", "Fork: "), self._title(session_id, info)
        title = (title if title.startswith(prefix) else prefix + title)[:200]  # a fork of a fork: once
        self.titles.set(new_id, title)
        transcripts.append_custom_title(path, new_id, title)
        folder = self.library.snapshot()["folder_of"].get(session_id)
        if folder:
            self.library.move(new_id, folder)
        self.worktrees.follow(session_id, new_id)  # it works in the same folder, so in its worktree
        try:
            # Where the work stood at that message, not now: what came after it is not the fork's.
            version = transcripts.state_at(info["path"], message, role == "user", str(memory.DIR),
                                           str(self.memory.path_for(session_id)))
        except (LookupError, ValueError, OSError):
            version = None
        try:
            self.memory.fork(session_id, new_id, version)
        except OSError:
            pass  # the fork starts without one
        self.index.scan()
        term = self.terminals.start(info["cwd"], resume=new_id, extra=self._cli_extra)
        return {"id": term.id, "session_id": new_id, "cwd": term.cwd}

    def rewind_files(self, session_id: str, body: dict) -> dict:
        """Put the files Claude changed with its edit tools back as they were before a prompt.

        The CLI's own checkpoints do it (what /rewind restores from): claude --resume <chat>
        --rewind-files <prompt> changes the files and exits. Only while the chat is not running:
        the running CLI would not know its files went back.
        """
        message, _ = self._message(body, roles=("user",))
        info = self._chat_folder(session_id)
        with self._rewinding_lock:
            if session_id in self._rewinding:
                raise HttpError(423, tr("Die Dateien werden gerade schon zurückgesetzt.",
                                        "The files are being restored already."))
            # By folder too: after /clear the CLI works on there under another id.
            if self._running(session_id) or self._running_in(info["cwd"]):
                raise HttpError(409, tr("Diese Sitzung läuft noch. Bitte zuerst beenden.",
                                        "This session is still running. Please stop it first."))
            self._rewinding.add(session_id)
        try:
            return self._rewind(session_id, info, message)
        finally:
            with self._rewinding_lock:
                self._rewinding.discard(session_id)

    def _rewind(self, session_id: str, info, message: str) -> dict:
        # Checkpoints are on in the interactive CLI; a run like this one needs to ask for them.
        env = {**child_env(), "CLAUDE_CODE_ENABLE_SDK_FILE_CHECKPOINTING": "1"}
        try:
            proc = subprocess.Popen([self.terminals.claude, "--resume", session_id, "--rewind-files", message],
                                    cwd=info["cwd"], env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE, start_new_session=True)
        except OSError as e:
            raise HttpError(500, tr("Die CLI ließ sich nicht starten: ", "The CLI did not run: ") + str(e))
        try:
            stdout, stderr = proc.communicate(timeout=REWIND_TIMEOUT)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, signal.SIGKILL)  # with whatever it started
            except ProcessLookupError:
                pass
            proc.communicate()
            raise HttpError(504, tr(f"Die CLI hat nach {REWIND_TIMEOUT} s nicht geantwortet; abgebrochen.",
                                    f"The CLI did not answer within {REWIND_TIMEOUT} s; stopped."))
        said = transcripts.strip_ansi((stderr or stdout).decode("utf-8", "replace")).strip()
        if proc.returncode != 0:
            last = said.splitlines()[-1] if said else f"exit {proc.returncode}"
            if "unknown option" in said:  # --rewind-files is the CLI's own, not documented: it may go
                last += tr(" (diese CLI kennt das nicht: bitte die claude-CLI aktualisieren)",
                           " (this CLI does not know it: please update the claude CLI)")
            raise HttpError(409, tr("Die CLI hat die Dateien nicht zurückgesetzt: ", "The CLI did not restore the files: ")
                            + last)
        return {"ok": True}

    def create_folder(self, name) -> dict:
        return self.library.create_folder(_folder_name(name))

    def rename_folder(self, folder_id: str, name) -> dict:
        name = _folder_name(name)
        if not self.library.rename_folder(folder_id, name):
            raise HttpError(404, tr("Ordner nicht gefunden", "Folder not found"))
        return {"id": folder_id, "name": name}

    def delete_folder(self, folder_id: str) -> dict:
        if not self.library.delete_folder(folder_id):
            raise HttpError(404, tr("Ordner nicht gefunden", "Folder not found"))
        return {"ok": True}

    def move_session(self, session_id: str, folder_id) -> dict:
        if folder_id is not None and not isinstance(folder_id, str):
            raise HttpError(400, tr("Ungültiger Ordner", "Invalid folder"))
        if not self.library.move(session_id, folder_id, by_hand=True):
            raise HttpError(404, tr("Ordner nicht gefunden", "Folder not found"))
        return {"ok": True}

    def archive_session(self, session_id: str, archived) -> dict:
        self.library.set_archived(session_id, bool(archived))
        return {"ok": True}

    def delete_session(self, session_id: str, keep_worktree: bool = False) -> dict:
        """Delete a chat for good. Its worktree passes on to a chat that went on from it or was
        forked from it; a worktree the chat holds alone goes first (the chat is the only way to it),
        or keep_worktree leaves folder and branch on disk, where only git lists them."""
        info = self._info(session_id)
        own = self.worktrees.get(session_id)
        if info is None and self.worktrees.key_for(session_id) is None:
            if session_id not in transcripts.prompt_history():
                raise HttpError(404, tr("Chat nicht gefunden", "Chat not found"))
            # Only its prompts were left: what CLIDA knows of it goes (the CLI's prompt history stays).
            self.library.forget(session_id)
            self.titles.set(session_id, None)
            self.notes.forget(session_id)
            journal.mark_deleted(session_id)
            return {"ok": True}
        if self._running(session_id):
            raise HttpError(409, tr("Diese Sitzung läuft noch. Bitte zuerst beenden.",
                                    "This session is still running. Please stop it first."))
        if own and not own.get("sessions") and os.path.isdir(own["path"]) and not keep_worktree:
            raise HttpError(409, tr("Dieser Chat hat noch seinen Worktree; ohne den Chat wäre er in CLIDA nicht mehr "
                                    "erreichbar.", "This chat still has its worktree; without the chat, CLIDA could no "
                                    "longer reach it."), code="worktree")
        if info is not None:
            try:
                transcripts.delete_session_files(session_id, self.index.paths(session_id))
            except (OSError, ValueError) as e:
                raise HttpError(500, tr("Löschen fehlgeschlagen: ", "Deleting failed: ") + str(e))
        if self.worktrees.let_go(session_id, listed=lambda sid: self.index.get(sid) is not None) == "own":
            self.worktrees.forget(session_id)  # folder and branch stay: asked for, or gone already
        self.library.forget(session_id)
        self.titles.set(session_id, None)
        shutil.rmtree(UPLOADS / session_id, ignore_errors=True)
        self.notes.forget(session_id)
        journal.mark_deleted(session_id)  # the start page would list it from the CLI's prompt history
        self.memory.forget(session_id, listed=lambda sid: self._info(sid) is not None)
        for term in self.terminals.all():
            if term.session_id == session_id and not term.alive:
                self.terminals.stop(term.id)
        self.index.scan()
        return {"ok": True}

    def save_upload(self, terminal_id: str, name, length: int, stream) -> dict:
        """Store a file dropped into a running session; the browser never reveals the original path."""
        term = self.terminals.get(terminal_id)
        if term is None or not term.alive:
            raise HttpError(404, tr("Diese Session läuft nicht.", "This session is not running."))
        if length < 0:
            raise HttpError(411, tr("Dateigröße fehlt", "File size missing"))
        if length > UPLOAD_LIMIT:
            raise HttpError(413, tr("Datei ist größer als 50 MB", "File is larger than 50 MB"))
        folder = term.uploads
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        first = target = folder / _upload_name(name)
        n = 2
        while target.exists():  # same name within the same second
            target = first.with_name(f"{first.stem}-{n}{first.suffix}")
            n += 1
        part = target.with_name(target.name + ".part")
        try:
            with open(part, "wb") as f:
                left = length
                while left:
                    chunk = stream.read(min(65536, left))
                    if not chunk:
                        raise HttpError(400, tr("Upload abgebrochen", "Upload aborted"))
                    f.write(chunk)
                    left -= len(chunk)
            os.replace(part, target)
        finally:
            part.unlink(missing_ok=True)
        return {"path": str(target)}

    def open_url(self, url) -> dict:
        if not browser.allowed(url):
            raise HttpError(400, tr("Nur http-, https- und mailto-Links lassen sich öffnen.",
                                    "Only http, https and mailto links can be opened."))
        if not browser.open_url(url):
            raise HttpError(500, tr("Der Standardbrowser ließ sich nicht starten.", "The default browser did not start."))
        return {"ok": True}

    def locate_folder(self, body: dict) -> dict:
        """The path of a folder dropped into a tab; the browser gives only its name and contents."""
        name, entries = body.get("name"), body.get("entries")
        if not isinstance(name, str) or name in ("", ".", "..") or "/" in name or "\0" in name or len(name) > 255:
            raise HttpError(400, tr("Ungültiger Ordnername", "Invalid folder name"))
        if not isinstance(entries, list) or len(entries) > 1000 or not all(isinstance(e, str) for e in entries):
            raise HttpError(400, tr("Ungültige Ordnerliste", "Invalid folder listing"))
        path = locate.find(name, entries)
        if path is None:
            windows = ("Explorer" if locate.on_wsl() else "Finder" if sys.platform == "darwin" else None)
            where = tr(f"den offenen {windows}-Fenstern sowie in ", f"the open {windows} windows and in ") if windows else ""
            raise HttpError(404, tr(f"Ordner „{name}“ nicht gefunden. CLIDA sucht in {where}Desktop, Downloads und "
                                    "Dokumente – den Pfad sonst bitte selbst einfügen.",
                                    f"Folder “{name}” not found. CLIDA looks in {where}Desktop, Downloads and Documents; "
                                    "otherwise paste its path yourself."))
        return {"path": path}

    # -- working state (Claude's own, kept through compactions; see memory.py) ----------------

    def _began_here(self, term, new_id: str, launched: str) -> bool:
        """Whether the CLI began new_id (/clear), rather than /resume to another chat. A chat to resume
        has its transcript, and in it the system prompt the CLI recorded for it, which names its own
        working state (precompact.named_state); a conversation begun in this CLI records the CLI's own
        (launched), or has no transcript yet. Without a recorded one, by when it began."""
        paths = transcripts.transcript_paths(new_id)
        if not paths:
            return True
        named = self.memory.named(new_id)
        if named is not None:
            return named == launched
        return all(precompact.begun_since(path, term.started) for path in paths)

    def _cli_extra(self, session_id: str) -> tuple:
        """The arguments and settings a CLI that starts now gets beyond CLIDA's own: the working state
        with its hooks unless it is switched off (then the compaction hook only for instructions of
        the user's own), and the auto-compact window if one is set. The chat's recorded system
        prompt is set right first: the CLI sends that one (Memory.align)."""
        values = self.settings.snapshot()
        state = effective(values, "workingState")
        self.memory.align(session_id)
        args, settings = self.memory.cli_args(session_id, time.time(), state=state,
                                              named=None if state else self.memory.named(session_id),
                                              instructions=bool(values["compactInstructions"]))
        if values["autoCompact"] != "auto":
            settings["autoCompactWindow"] = int(values["autoCompact"])  # the CLI's own setting of that name
        return args, settings

    def compact_summary(self, session_id: str, entry_id: str) -> dict:
        text = transcripts.compact_summary(self.index.paths(session_id) or transcripts.transcript_paths(session_id), entry_id)
        if text is None:
            raise HttpError(404, tr("Zusammenfassung nicht gefunden", "Summary not found"))
        return {"text": text}

    def memory_of(self, session_id: str) -> dict:
        return {**self.memory.read(session_id), "enabled": effective(self.settings.snapshot(), "workingState"),
                "handover": self._handover(session_id)}

    def _handover(self, session_id: str):
        """How the working state went into the chat's last compaction: the PreCompact hook's own line
        (hook.log), or "missing" for a compaction while one of our CLIs ran the chat with the hook and
        no line came (hooks turned off, the interpreter gone, a timeout); None if nothing to tell."""
        runs = self.memory.handovers(session_id)
        last = runs[-1] if runs else None
        info = self.index.get(session_id)
        compacted = info.get("compacted_at") if info else None
        hooked = [t for t in self.terminals.all() if t.session_id == session_id and str(memory.HOOK) in " ".join(t.argv)]
        if compacted and any(t.started < compacted for t in hooked) and not any(
                compacted - COMPACTION_MAX <= (run.get("at") or 0) <= compacted + 5 for run in runs):
            return {"status": "missing", "at": compacted}
        if last is None:
            return None
        return {"status": "failed" if last.get("error") else "ok", "at": last.get("at"), "chars": last.get("chars"),
                "cut": bool(last.get("cut")), "error": last.get("error")}

    # -- notes (private: never written to a terminal or a transcript) ------------------------

    def notes_of(self, session_id: str) -> dict:
        return self.notes.get(session_id)

    @staticmethod
    def _note_body(body) -> str:
        body = str(body or "").strip()
        if len(body) > BODY_MAX:
            raise HttpError(400, tr(f"Notiz ist länger als {BODY_MAX} Zeichen",
                                    f"The note is longer than {BODY_MAX} characters"))
        return body

    def set_session_note(self, session_id: str, body) -> dict:
        return {"session": self.notes.set_session(session_id, self._note_body(body))}

    def add_note(self, session_id: str, body: dict) -> dict:
        text = self._note_body(body.get("body"))
        anchor = str(body.get("anchor") or "")
        role = body.get("role")
        if not text:
            raise HttpError(400, tr("Notiz ist leer", "The note is empty"))
        if not ANCHOR.fullmatch(anchor) or role not in ("user", "assistant"):
            raise HttpError(400, tr("Ungültige Nachricht", "Invalid message"))
        preview = " ".join(str(body.get("preview") or "").split())[:PREVIEW_MAX]
        return self.notes.add(session_id, anchor, role, preview, text)

    def edit_note(self, session_id: str, note_id: str, body) -> dict:
        text = self._note_body(body)
        if not text:
            raise HttpError(400, tr("Notiz ist leer", "The note is empty"))
        note = self.notes.edit(session_id, note_id, text)
        if note is None:
            raise HttpError(404, tr("Notiz nicht gefunden", "Note not found"))
        return note

    def delete_note(self, session_id: str, note_id: str) -> dict:
        if not self.notes.remove(session_id, note_id):
            raise HttpError(404, tr("Notiz nicht gefunden", "Note not found"))
        return {"ok": True}

    def push_theme(self, mode) -> dict:
        """Tell every running CLI that the terminal went light or dark.

        The CLI asks for the terminal's background (OSC 11) when it starts. A theme switch in the
        window later reaches it as the color scheme report of DEC mode 2031, CSI ? 997 ; 1 n (dark)
        or ; 2 n (light), which it reads even without having asked; with its theme on "auto" it
        redraws at once.
        """
        if mode not in ("dark", "light"):
            raise HttpError(400, tr("Ungültiger Modus", "Invalid mode"))
        report = b"\x1b[?997;1n" if mode == "dark" else b"\x1b[?997;2n"
        terms = [term for term in self.terminals.all() if term.alive]
        for term in terms:
            term.write(report)
        return {"sent": len(terms)}

    def send_prompt(self, terminal_id: str, text, submit: bool = True) -> dict:
        """Type a prompt into a session and send it, e.g. the review comments of the changes view;
        without submit it is only typed in, for the user to change and send.

        As one bracketed paste, so its line breaks stay in the message instead of sending it early.
        Control characters go: an ESC in it could end the paste and type keys into the CLI.
        """
        term = self.terminals.get(terminal_id)
        if term is None or not term.alive:
            raise HttpError(404, tr("Diese Session läuft nicht.", "This session is not running."))
        # Control characters out, C1 too (U+0080-U+009F: U+009B is CSI to a terminal), and lone
        # surrogates, which no encoding takes.
        text = re.sub(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\ud800-\udfff]", "", str(text or "")).strip()
        if not text:
            raise HttpError(400, tr("Nichts zu senden", "Nothing to send"))
        if len(text) > (PROMPT_MAX if submit else TYPED_MAX):
            raise HttpError(413, tr("Text ist zu lang", "The text is too long"))
        with term.input_lock:  # no key from the window in between (see Terminal.input_lock)
            # Asked under the lock: two sends at once must not both find the CLI ready.
            if not self._cli_idle(term):
                raise HttpError(409, tr("Die CLI ist gerade nicht bereit (sie arbeitet oder wartet auf eine Antwort). "
                                        "Die Kommentare bleiben erhalten.",
                                        "The CLI is not ready right now (it is working or waiting for an answer). "
                                        "The comments are kept."))
            if submit:
                self._check_no_draft(term)
            else:
                term.draft += len(text)  # in the input now, for the user to change and send
                # Typed, not pasted: the CLI shows a paste of a few lines as "[Pasted text #1]", which
                # cannot be changed. A line break is Esc+Enter (a new line, not send), and the text goes
                # in small pieces, as a burst would be taken for a paste again.
                keys = ["\x1b\r" if ch == "\n" else "    " if ch == "\t" else ch for ch in text]
                for at in range(0, len(keys), 48):  # whole characters, and Esc+Enter as one
                    term.write("".join(keys[at:at + 48]).encode("utf-8", "replace"))
                    time.sleep(0.01)
                return {"ok": True}
            term.write(b"\x1b[200~" + text.encode("utf-8", "replace") + b"\x1b[201~")
            time.sleep(0.2)  # the CLI takes the paste in first; an Enter in the same read could be part of it
            term.write(b"\r")
            term.submitted = time.monotonic()
        return {"ok": True}

    @staticmethod
    def _check_no_draft(term):
        """Text sent into the CLI would be added to a draft in its input, or to one put aside (the CLI
        puts that back after the next prompt), and go with it: not while there may be one (see
        Terminal.typed)."""
        if term.draft or term.stashed:
            raise HttpError(409, tr("In der Eingabe der CLI steht noch Text, der nicht gesendet ist (oder ein mit "
                                    "Strg+S beiseitegelegter Entwurf); er ginge mit. Bitte sende oder lösche ihn "
                                    "zuerst.",
                                    "The CLI's input still holds text that was not sent (or a draft put aside "
                                    "with Ctrl+S); it would go along. Please send or delete it first."),
                            code="draft")

    def type_into(self, term, data: bytes):
        """Keys from a window's terminal (see Terminal.typed)."""
        entry = registry.entry_of(term.pid)
        term.typed(data, waiting=entry is not None and registry.cli_status(entry) == "waiting")

    @staticmethod
    def _cli_idle(term) -> bool:
        """Whether the CLI says it is idle, checked now: only then may text go into it, as typed into a
        permission prompt, the Enter (or the text's own letters) would answer it. Without its own
        report, "idle" is just quiet output, as a prompt is."""
        if term and getattr(term, "submitted", 0) > time.monotonic() - SUBMIT_SETTLE:
            return False  # a prompt went in just now: the CLI's report may not say "busy" yet
        entry = registry.running().get(term.pid) if term else None
        return entry is not None and registry.cli_status(entry) == "idle"

    def stop_terminal(self, terminal_id: str) -> dict:
        if not self.terminals.stop(terminal_id):
            raise HttpError(404, tr("Terminal nicht gefunden", "Terminal not found"))
        return {"ok": True}

    # -- keyboard shortcuts: CLIDA's own and the CLI's ------------------------------------------

    def get_keybindings(self) -> dict:
        return self.keybindings.snapshot()

    def update_keybindings(self, body: dict) -> dict:
        try:
            return self.keybindings.update(body)
        except KeysError as e:
            raise HttpError(409, str(e))
        except OSError as e:
            raise HttpError(500, tr("Speichern fehlgeschlagen: ", "Saving failed: ") + str(e))

    # -- connectors: the accesses Claude reaches other services with ----------------------------

    def connectors(self, kind: str) -> dict:
        try:
            if kind == "mcp":
                return connectors.mcp(self.terminals.claude)
            return getattr(connectors, kind)()
        except connectors.ConnectorError as e:
            raise HttpError(502, str(e))

    def connector_action(self, kind: str, action: str, body: dict) -> dict:
        # Switched off, the connectors tab only revokes: an access must always be taken back.
        off = blocked_by(self.settings.snapshot(), "connectors")
        if action != "revoke" and off:
            raise feature_refused(off)
        handler = getattr(connectors, f"{kind}_{action}", None)
        if handler is None:
            raise HttpError(404, tr("Nicht gefunden", "Not found"))
        try:
            return handler(self.terminals.claude, body) if kind == "mcp" else handler(body)
        except connectors.ConnectorError as e:
            raise HttpError(409, str(e))

    # -- where a chat stands: git, merge requests ---------------------------------------------

    def where(self, session_id: str) -> dict:
        """Where the chat's folder stands in git (see wtadmin.where): the CLI's own report of where
        it works while it runs (EnterWorktree moves it), else the transcript's."""
        info = self._info(session_id)
        cli = next((t["cli_cwd"] for t in self.status()["terminals"]
                    if t["session_id"] == session_id and t["status"] != "exited" and t.get("cli_cwd")), None)
        cwd = cli or self._chat_cwd(session_id, info)
        if not cwd or not os.path.isdir(cwd):
            return {"cwd": cwd, "repo": None}
        return wtadmin.where(cwd)

    def mr_state(self, url, fresh: bool = False) -> dict:
        try:
            return mrs.state(str(url or ""), fresh=fresh)
        except connectors.ConnectorError as e:
            raise HttpError(502, str(e))

    def _repo_folders(self) -> dict:
        """(host, project path) -> the main checkout of a repository the chats worked in."""
        tops = {}
        for cwd in dict.fromkeys(info["cwd"] for info in self.index.scan() if info["cwd"]):
            if not os.path.isdir(cwd):
                continue
            top = wtadmin.main_checkout(cwd)
            if top and top not in tops.values():
                for remote in (gitrepo.git(top, "remote", timeout=3) or "").split():
                    found = mrs.remote_project(gitrepo.git(top, "remote", "get-url", remote, timeout=3) or "")
                    if found:
                        tops.setdefault(found, top)
        return tops

    def _mr_chats(self) -> dict:
        """merge request address -> the chats that name it, newest first."""
        chats = {}
        for session in self.sessions()["sessions"]:
            for url in (session.get("refs") or {}).get("mrs", []):
                chats.setdefault(url, []).append({"id": session["id"], "title": session["title"], "mtime": session["mtime"]})
        return {url: sorted(found, key=lambda c: -c["mtime"])[:5] for url, found in chats.items()}

    def mr_inbox(self, fresh: bool = False, last: bool = False) -> dict:
        """The merge requests page: every open merge request of the projects the user's checkouts
        belong to (and of those they review or write in), each with the chats that name it and the
        local checkout of its project. last: the list as last loaded, at once ({"rows": None} before
        the first load)."""
        folders = self._repo_folders()
        if last:
            data = mrs.last_board(tuple(folders))
            if data is None:
                return {"rows": None}
        else:
            try:
                data = mrs.board(tuple(folders), fresh=fresh)
            except connectors.ConnectorError as e:
                raise HttpError(502, str(e))
        chats = self._mr_chats()
        rows = [{**row, "chats": chats.get(row["url"], []), "cwd": folders.get((row["host"], row["project"]))}
                for row in data["rows"]]
        return {**data, "rows": rows, "review": mrs.review_command()}

    def mr_action(self, body: dict) -> dict:
        """Approve, take the approval back, or request changes on GitLab; the row afterwards."""
        url, action, sha = body.get("url"), body.get("action"), body.get("sha")
        if not isinstance(url, str) or action not in mrs.ACTIONS or (sha is not None and not isinstance(sha, str)):
            raise HttpError(400, tr("Ungültige Aktion", "Invalid action"))
        try:
            row = mrs.act(url, action, sha=sha)
        except connectors.ConnectorError as e:
            raise HttpError(409, str(e))
        folders = self._repo_folders()
        return {**row, "chats": self._mr_chats().get(row.get("url"), []),
                "cwd": folders.get((row.get("host"), row.get("project")))}

    # -- all worktrees of a repository ------------------------------------------------------------

    def repos(self) -> list:
        """The repositories the chats worked in (main checkouts), most recent first."""
        tops = []
        for info in sorted(self.index.scan(), key=lambda i: i["mtime"], reverse=True):
            if info["cwd"] and os.path.isdir(info["cwd"]):
                top = wtadmin.main_checkout(info["cwd"])
                if top and top not in tops:
                    tops.append(top)
        return [{"top": top, "label": _home_label(top)} for top in tops[:20]]

    def _known_repo(self, top) -> str:
        top = str(top or "")
        if top not in {r["top"] for r in self.repos()}:
            raise HttpError(400, tr("Unbekanntes Repository", "Unknown repository"))
        return top

    def worktree_list(self, top) -> dict:
        top = self._known_repo(top)
        try:
            listing = wtadmin.listing(top)
        except GitError as e:
            raise HttpError(409, str(e))
        users = {}
        for info in self.index.scan():
            if info["cwd"]:
                users.setdefault(os.path.realpath(info["cwd"]), []).append(info)
        status = self.status()
        busy = [os.path.realpath(t["cli_cwd"] or t["cwd"]) + "/" for t in status["terminals"] if t["status"] != "exited"]
        busy += [os.path.realpath(e["cwd"]) + "/" for e in status["external"] if e.get("cwd")]
        records = {os.path.realpath(e["path"]): key for key, e in self.worktrees.all().items()}
        for row in listing["worktrees"]:
            real = os.path.realpath(row["path"])
            chats = sorted(users.get(real, []), key=lambda i: -i["mtime"])
            row["chats"] = [{"id": i["id"], "title": self._title(i["id"], i)} for i in chats[:3]]
            row["running"] = any(b.startswith(real + "/") for b in busy)
            row["clida"] = real in records
        return listing

    def worktree_remove(self, body: dict) -> dict:
        """Remove the given linked worktrees, each on its own: one that fails does not stop the rest."""
        top = self._known_repo(body.get("top"))
        paths = body.get("paths")
        if not isinstance(paths, list) or not all(isinstance(p, str) for p in paths) or len(paths) > 500:
            raise HttpError(400, tr("Ungültige Liste", "Invalid list"))
        force = body.get("force") is True
        records = {os.path.realpath(e["path"]): key for key, e in self.worktrees.all().items()}
        results = []
        for path in dict.fromkeys(paths):
            if self._running_in(path):
                results.append({"path": path, "error": tr("Darin läuft eine Session.", "A session runs in it.")})
                continue
            try:
                done = wtadmin.remove(top, path, force=force)
            except GitError as e:
                results.append({"path": path, "error": str(e)})
                continue
            key = records.get(os.path.realpath(path))
            if key:
                self.worktrees.forget(key)  # CLIDA's record of it: its chat no longer has one
            results.append(done)
        return {"results": results}

    def worktree_pull(self, body: dict) -> dict:
        top = self._known_repo(body.get("top"))
        try:
            return wtadmin.pull(top)
        except GitError as e:
            raise HttpError(409, str(e))

    def worktree_size(self, body: dict) -> dict:
        top = self._known_repo(body.get("top"))
        path = str(body.get("path") or "")
        if os.path.realpath(path) not in {os.path.realpath(r["path"]) for r in wtadmin._worktrees(top)}:
            raise HttpError(400, tr("Kein Worktree dieses Repositorys", "Not a worktree of this repository"))
        return {"bytes": wtadmin.size(path)}

    # -- how long the CLI keeps transcripts --------------------------------------------------------

    def retention(self) -> dict:
        """The CLI's cleanupPeriodDays (None: its default of 30) and whether CLIDA warns about it."""
        try:
            data = json.loads(CLI_SETTINGS.read_text())
        except FileNotFoundError:
            data = {}
        except (OSError, ValueError):
            return {"days": None, "readable": False, "warn": False}
        days = data.get("cleanupPeriodDays") if isinstance(data, dict) else None
        days = days if isinstance(days, int) and not isinstance(days, bool) else None
        return {"days": days, "readable": True, "warn": (days or 30) < RETENTION_SAFE}

    def set_retention(self, body: dict) -> dict:
        """Set cleanupPeriodDays in the CLI's own settings, keeping everything else there."""
        days = body.get("days")
        if not isinstance(days, int) or isinstance(days, bool) or not 1 <= days <= 36500:
            raise HttpError(400, tr("Ungültige Anzahl Tage", "Invalid number of days"))
        try:
            text = CLI_SETTINGS.read_text()
            data = json.loads(text) if text.strip() else {}
        except FileNotFoundError:
            data = {}
        except (OSError, ValueError):
            raise HttpError(409, tr(f"{CLI_SETTINGS} ist nicht lesbar; bitte von Hand ändern.",
                                    f"{CLI_SETTINGS} cannot be read; please change it by hand."))
        if not isinstance(data, dict):
            raise HttpError(409, tr(f"{CLI_SETTINGS} hat eine unerwartete Form.", f"{CLI_SETTINGS} has an unexpected shape."))
        data["cleanupPeriodDays"] = days
        tmp = CLI_SETTINGS.with_name(CLI_SETTINGS.name + ".clida-tmp")
        CLI_SETTINGS.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
        os.replace(tmp, CLI_SETTINGS)
        return self.retention()

    # -- start page: what was done on which day (journal.py) ---------------------------------

    def _activity(self):
        """Prompts and cost of every chat (journal.gather), and every transcript's index entry by chat."""
        self.index.scan()
        by_id = {}
        for info in self.index.everything():
            by_id.setdefault(info["id"], []).append(info)
        library = self.library.snapshot()
        known = self.titles.ids() | set(library["folder_of"]) | set(self.notes.session_previews())
        return journal.gather(transcripts.prompt_history(), by_id, known, journal.deleted_ids()), by_id

    def _journal_chat(self, sid: str, entry: dict, infos: list):
        """Title and folder of a chat on the start page: the sidebar's, or from the prompt history."""
        info = self.index.get(sid) or (max(infos, key=lambda i: i["mtime"]) if infos else None)
        title = self._title(sid, info or ({"first_prompt": entry["prompts"][0][1]} if entry["prompts"] else None))
        cwd = (info or {}).get("cwd") or entry["project"]
        return title, _home_label(cwd) or (info or {}).get("project")

    def journal_month(self, month) -> dict:
        try:
            month = journal.parse_month(month)
        except ValueError:
            raise HttpError(400, tr("Ungültiger Monat", "Invalid month"))
        activity, by_id = self._activity()
        prefixes = transcripts.jira_prefixes(self.index.everything())
        chats = {}

        def chat(sid):
            if sid not in chats:
                chats[sid] = self._journal_chat(sid, activity[sid], by_id.get(sid, []))
            return chats[sid]

        return journal.month(activity, month, lambda sid, entry: chat(sid)[1],
                             lambda sid: transcripts.refs_of(by_id.get(sid, []), chat(sid)[0], prefixes))

    def _journal_day(self, day: str) -> list:
        activity, by_id = self._activity()
        prefixes = transcripts.jira_prefixes(self.index.everything())
        notes = self.notes.session_previews()
        out = []
        for sid, prompts, cost in journal.day_chats(activity, day):
            infos = by_id.get(sid, [])
            title, label = self._journal_chat(sid, activity[sid], infos)
            out.append({
                "id": sid, "title": title, "cwd_label": label,
                "prompts": [[round(when, 3), text[:journal.PROMPT_TEXT_MAX]] for when, text in prompts],
                "cost": round(cost, 4), "refs": transcripts.refs_of(infos, title, prefixes),
                "note": notes.get(sid), "paths": [info["path"] for info in infos],
            })
        return out

    @staticmethod
    def _summary_file(day: str) -> Path:
        return JOURNAL_DIR / f"{day}.json"

    def journal_day(self, day) -> dict:
        try:
            day = journal.parse_day(day)
        except ValueError:
            raise HttpError(400, tr("Ungültiges Datum", "Invalid date"))
        chats = self._journal_day(day)
        for chat in chats:
            del chat["paths"]
        summary = storage.load(self._summary_file(day))
        return {"day": day, "chats": chats, "summary": summary, "summing_up": self._summing_day == day}

    def journal_summary(self, body: dict) -> dict:
        """Sum up a day for the daily standup: its chats go to the CLI (claude -p, no tools, no
        transcript kept), the answer is kept in ~/.clida/journal/<day>.json."""
        try:
            day = journal.parse_day(body.get("day"))
        except ValueError:
            raise HttpError(400, tr("Ungültiges Datum", "Invalid date"))
        if not self._summing_up.acquire(blocking=False):
            raise HttpError(409, tr("Es wird schon ein Tag zusammengefasst.", "A day is being summed up already."))
        self._summing_day = day
        try:
            chats = self._journal_day(day)
            if not chats:
                raise HttpError(409, tr("An diesem Tag gab es keine Chats.", "There were no chats on that day."))
            for chat in chats:
                chat["answer"] = transcripts.last_answer(chat["paths"], day) if chat["paths"] else None
            lang = tr("de", "en")
            argv = [self.terminals.claude, "-p", "--output-format", "json", "--no-session-persistence",
                    "--model", SUMMARY_MODEL, "--system-prompt", journal.summary_system_prompt(lang), *NO_TOOLS]
            JOURNAL_DIR.mkdir(parents=True, exist_ok=True)
            try:
                # UTF-8 whatever the locale, and a lone surrogate (half an emoji in a prompt) replaced.
                done = subprocess.run(argv, input=journal.summary_input(day, chats, lang), capture_output=True,
                                      encoding="utf-8", errors="replace", timeout=SUMMARY_TIMEOUT,
                                      cwd=str(JOURNAL_DIR), env=child_env())
            except subprocess.TimeoutExpired:
                raise HttpError(504, tr("Claude hat nicht rechtzeitig geantwortet.", "Claude did not answer in time."))
            except OSError as e:
                raise HttpError(502, tr("Die Claude CLI ließ sich nicht starten: ", "The Claude CLI could not be started: ") + str(e))
            try:
                result = journal.parse_result(done.stdout)
            except ValueError as e:
                # The CLI's own error (no credit, not logged in) is its result; else what it printed.
                said = str(e) if done.stdout.lstrip().startswith("{") else ""
                detail = said or ((done.stderr or "").strip().splitlines() or [f"exit {done.returncode}"])[-1]
                raise HttpError(502, tr("Die Zusammenfassung schlug fehl: ", "The summary failed: ") + detail[:500])
            summary = {**result, "made": time.time(), "model": SUMMARY_MODEL,
                       "prompts": sum(len(chat["prompts"]) for chat in chats), "chats": len(chats)}
            storage.save(self._summary_file(day), summary)
            return {"summary": summary}
        finally:
            self._summing_day = None
            self._summing_up.release()

    # -- settings ---------------------------------------------------------------------------

    def get_settings(self) -> dict:
        """The settings with their revision (taken together), the features table, the texts unset
        settings stand for, and notes the window shows once. PUT answers the same."""
        values, revision = self.settings.revisioned()
        # The text a setting left unset stands for, for the window to show and edit.
        defaults = {"compactInstructions": precompact.TEXTS[tr("de", "en")]["keep"]}
        notices = []
        # GitLab is off by default now: who is signed in with glab and never chose hears it once.
        if not effective(values, "gitlab") and not self.settings.chosen("gitlab") and mrs.signed_in_hosts():
            notices.append("gitlabOff")
        return {"settings": values, "defaults": defaults, "features": feature_table(), "revision": revision,
                "notices": notices}

    def _store_voice_setting(self, changes: dict):
        """A setting the voice bridge chose (the microphone in its menu), stored as if from the window."""
        try:
            self.update_settings(changes)
        except HttpError as e:
            print(f"clida: voice bridge's choice not stored: {e.message}", file=sys.stderr, flush=True)

    def update_settings(self, body: dict) -> dict:
        with self._settings_change:  # before and after of one change, not of two at once
            before = effective(self.settings.snapshot(), "autoSort")
            try:
                settings = self.settings.update(body)
            except ValueError as e:
                raise HttpError(400, tr("Ungültige Einstellung: ", "Invalid setting: ") + str(e))
            except OSError as e:
                raise HttpError(500, tr("Einstellungen ließen sich nicht speichern: ", "Could not save the settings: ") + str(e))
            self.voice.settings_changed()
            self.voice_bridge.start_soon()  # switched on: its bridge comes
            if effective(settings, "autoSort") != before:
                # Switched on, it takes the chats begun from now on; those before are the button's. Also
                # when the sorting itself comes back: the chats begun while it was off are not for it.
                try:
                    self.library.set_sort_since(time.time() if effective(settings, "autoSort") else None)
                except OSError:
                    # The settings are stored and in force; the library keeps the time until it can save.
                    traceback.print_exc()
        return self.get_settings()

    # -- sorting chats into folders (sorting.py) --------------------------------------------

    def _sort_new_chats(self):
        """While automatic sorting is on, a chat begun since gets its folder after its first answer.
        It needs the sorting itself too (the feature sortChats)."""
        while True:
            time.sleep(SORT_EVERY)
            try:
                if effective(self.settings.snapshot(), "autoSort"):
                    self._sort(auto=True)
            except Exception:  # a thread of its own: it tries again next time
                traceback.print_exc()

    def sort_chats(self) -> dict:
        """The sidebar's button: every chat in no folder that a rule or Claude places goes there."""
        result = self._sort(auto=False)
        if result is None:
            raise HttpError(409, tr("Es wird gerade schon einsortiert.", "Chats are being sorted already."))
        return result

    def _sort(self, auto: bool):
        """Sort the chats in no folder: by the rules, then by Claude for the rest. Automatic: only
        chats begun since it was switched on, with an answer, each once; a failure is kept, and only
        the button tries again. The button asks Claude again about a chat it placed nowhere only
        when the chat or the folders changed since. None while another sorting runs."""
        if not self._sorting.acquire(blocking=False):
            return None
        try:
            library = self.library.snapshot()
            result = {"moved": [], "left": 0, "cost": 0.0, "error": None}
            folders = library["folders"]
            if auto and library["since"] is None:
                self.library.set_sort_since(time.time())  # on in settings.json without the window
                return result
            if not folders:
                return result
            candidates, members = self._sort_data(library, auto)
            if not candidates:
                return result
            sig, now = sorting.signature(folders), time.time()

            def decide(chat, folder, by, reason=None):
                record = {"folder": folder, "by": by, "reason": reason, "at": now, "sig": sig, "mtime": chat["mtime"]}
                if self.library.decide(chat["id"], record):
                    result["moved"].append({"id": chat["id"], "title": chat["title"], "folder": folder, "by": by,
                                            "reason": reason})
                else:
                    result["left"] += 1

            ask = []
            for chat in candidates:
                found = sorting.by_rule(chat, folders, members)
                if found:
                    decide(chat, found[0], "rule", found[1])
                    continue
                before = library["decided"].get(chat["id"])
                if (not auto and before and before.get("by") == "claude" and before.get("folder") is None
                        and before.get("sig") == sig and before.get("mtime") == chat["mtime"]):
                    result["left"] += 1  # Claude placed it nowhere, and nothing changed since
                    continue
                ask.append(chat)
            for start in range(0, len(ask), sorting.CHATS_PER_CALL):
                batch = ask[start:start + sorting.CHATS_PER_CALL]
                try:
                    answer, cost = self._ask_claude(batch, folders, members)
                except (OSError, subprocess.TimeoutExpired, ValueError) as e:
                    result["error"] = str(e)[:500]
                    for chat in ask[start:]:
                        if auto:  # not again on its own: the button can
                            decide(chat, None, "failed", result["error"])
                        else:
                            result["left"] += 1
                    print(f"clida: sorting chats into folders failed: {result['error']}", file=sys.stderr, flush=True)
                    break
                result["cost"] += cost or 0
                for chat in batch:
                    decide(chat, answer.get(chat["id"]), "claude")
            result["cost"] = round(result["cost"], 4)
            return result
        finally:
            self._sorting.release()

    def _sort_data(self, library: dict, auto: bool) -> tuple:
        """(chats to sort, folder id -> the chats in it), each chat with what sorting.py looks at."""
        folder_of, since = library["folder_of"], library["since"]
        infos = self.index.scan()
        everything = self.index.everything()
        by_id = {}
        for one in everything:
            by_id.setdefault(one["id"], []).append(one)

        def wanted(sid, info):
            if sid in folder_of or sid in library["archived"] or sid in library["manual"] or journal.in_temp(info.get("cwd")):
                return False
            if not auto:
                return True
            created = transcripts._epoch_of(info.get("created"))
            answered = any(one["tokens"]["output_tokens"] for one in by_id.get(sid, [info]))
            return created is not None and created >= since and answered and sid not in library["decided"]

        if not any(wanted(info["id"], info) for info in infos) and auto:
            return [], {}  # the usual case while on: no new chat, so nothing more to read
        prefixes = transcripts.jira_prefixes(everything)
        home, seen = Path.home(), {}

        def chat_of(sid, info, title, refs):
            edited = {}
            for one in by_id.get(sid, ()):
                for folder, n in (one.get("edited") or {}).items():
                    edited[folder] = edited.get(folder, 0) + n
            return {"id": sid, "title": title, "first_prompt": info.get("first_prompt"),
                    "last_prompt": info.get("last_prompt"), "mtime": info.get("mtime"),
                    "repos": sorting.repos_of(edited, info.get("cwd"), home, seen),
                    "tickets": [ticket for ticket, _ in refs["tickets"]], "mrs": refs["mrs"]}

        candidates, members = [], {}
        for info in infos:
            sid = info["id"]
            if sid not in folder_of and not wanted(sid, info):
                continue
            title = self._title(sid, info)
            chat = chat_of(sid, info, title, transcripts.refs_of(by_id.get(sid, [info]), title, prefixes))
            if sid in folder_of:
                members.setdefault(folder_of[sid], []).append(chat)
            else:
                candidates.append(chat)
        # Chats only the prompt history still has: examples of their folders, and sortable by the button.
        for ghost in self._ghosts({info["id"] for info in infos}, library, self.notes.session_previews(), prefixes):
            sid = ghost["id"]
            chat = {"id": sid, "title": ghost["title"], "first_prompt": ghost["first_prompt"],
                    "last_prompt": ghost["last_prompt"], "mtime": ghost["mtime"], "repos": [],
                    "tickets": [ticket for ticket, _ in ghost["refs"]["tickets"]], "mrs": ghost["refs"]["mrs"]}
            if sid in folder_of:
                members.setdefault(folder_of[sid], []).append(chat)
            elif not auto and sid not in library["archived"] and sid not in library["manual"]:
                candidates.append(chat)
        return candidates, members

    def _ask_claude(self, chats: list, folders: list, members: dict) -> tuple:
        """Claude's folder for each chat (claude -p, no tools, no transcript kept), and the cost."""
        argv = [self.terminals.claude, "-p", "--output-format", "json", "--no-session-persistence",
                "--model", SORT_MODEL, "--system-prompt", sorting.SYSTEM_PROMPT, *NO_TOOLS]
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        # UTF-8 whatever the locale, and a lone surrogate (half an emoji in a title) replaced.
        done = subprocess.run(argv, input=sorting.claude_input(chats, folders, members), capture_output=True,
                              encoding="utf-8", errors="replace", timeout=SORT_TIMEOUT, cwd=str(STATE_DIR),
                              env=child_env())
        try:
            result = journal.parse_result(done.stdout)
        except ValueError as e:
            # The CLI's own error (no credit, not logged in) is its result; else what it printed.
            said = str(e) if done.stdout.lstrip().startswith("{") else ""
            raise ValueError(said or ((done.stderr or "").strip().splitlines() or [f"exit {done.returncode}"])[-1])
        return sorting.parse_answer(result["text"], chats, folders), result["cost"]
