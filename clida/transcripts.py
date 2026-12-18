"""Index, render and fork Claude Code transcripts (~/.claude/projects/<project>/<session>.jsonl).

Transcripts are append-only JSONL files that can grow to tens of megabytes, so the
index remembers how far it has read each file and only parses what was appended.
"""

import datetime
import difflib
import glob
import json
import os
import re
import shutil
import threading
import time
import traceback

from pathlib import Path

from . import CLAUDE_HOME, STATE_DIR, precompact
from .lru import Lru
from .settings import tr

PROJECTS = CLAUDE_HOME / "projects"
# A hard link to every transcript, under its project's folder name: the CLI deletes transcripts
# that have not changed for cleanupPeriodDays (30 by default), and with them the chat.
ARCHIVE = STATE_DIR / "archive"
HISTORY_FILE = CLAUDE_HOME / "history.jsonl"  # every prompt typed, with its session id: kept by the CLI for good
INDEX_FILE = STATE_DIR / "index.json"
INDEX_VERSION = 8
SESSION_ID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")

# Metadata entries are written with "type" as their first key.
_META_PREFIXES = (
    b'{"type":"ai-title"',
    b'{"type":"custom-title"',
    b'{"type":"summary"',
    b'{"type":"last-prompt"',
    b'{"type":"relocated"',
)
# Large bookkeeping entries that never hold conversation content.
_SKIP_PREFIXES = (
    b'{"type":"api-request',
    b'{"type":"file-history',
    b'{"type":"queue-operation"',
    b'{"type":"cost-state"',
)
_HIDDEN_TAGS = ("<local-command-caveat>", "<system-reminder>", "<task-notification>", "<command-message>")
# The CLI wraps pasted text in these (<pasted_content id="…">…</pasted_content id="…">): it is still
# what the human sent, not a command's output.
_PASTED = re.compile(r"</?pasted_content\b[^>]*>")
# OSC sequences end with BEL or with ESC \ (hyperlinks); stopping at any ESC keeps the match short.
_ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)")

_COST_STATE = b'{"type":"cost-state"'
_ASSISTANT = b'"type":"assistant"'
_USER = b'"type":"user"'
_TOOL_RESULT = b'"tool_use_id"'

# What a chat refers to, found in the raw lines of its prompts and answers (tool results left out:
# a listing of merge requests names many a chat has nothing to do with).
_MR_URL = re.compile(rb"https?://[\w.-]+(?::\d+)?/[\w.~/-]+?/-/merge_requests/\d+")
_JIRA_URL = re.compile(rb"(https?://[\w.-]+)/(?:browse|jira/[\w/-]*?)/([A-Z][A-Z0-9]{1,9})-\d{1,7}\b")
_SENTRY_URL = re.compile(rb"https?://[\w.-]*sentry[\w.-]*/[\w./-]*?issues/\d+")
# Letters only before the dash, and nothing but digits after it: no part of a uuid (a0d38799-2484-…).
_KEY = re.compile(rb"(?<![A-Za-z0-9])([A-Za-z]{2,10})-(\d{1,7})(?![\w-])")
_NOT_SAID = (b'"isMeta":true', b'"isCompactSummary":true', b'"isSidechain":true')  # skill texts, summaries
REFS_MAX = 300  # different references kept per transcript
USAGE_KEYS = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens")
CONTEXT_KEYS = USAGE_KEYS[:3]  # what a request sends: the context at that point
_COMPACTED = b'"subtype":"compact_boundary"'
# The window the CLI compacts at on its own, left on auto, comes with its config from the server: it
# keeps it in ~/.claude.json, in a part that is not documented (see auto_windows). Without it, the
# model's window is estimated: one that ever had more than the smaller in context has the larger
# (a [1m] model, or a plan that gives it); otherwise the smaller one is assumed.
WINDOWS = (200_000, 1_000_000)
# Where the CLI may compact on its own, as a share of its window: not only near the end of it. It
# compacted this chat's predecessor at 80 % (317,572 of 400,000 tokens, after a pause; 2.1.352), and
# its config knows a threshold in percent (CLAUDE_AUTOCOMPACT_PCT_OVERRIDE). A chat's own last
# automatic compaction, if earlier, says more (see "auto_pre").
EARLY = 0.8
CLI_CONFIG = (CLAUDE_HOME / ".claude.json") if os.environ.get("CLAUDE_CONFIG_DIR") else Path.home() / ".claude.json"
_AUTO_WINDOWS = {"mtime": None, "windows": {}}  # what auto_windows() read last

TOOL_TEXT_LIMIT = 4000
SUMMARY_TEXT_LIMIT = 60_000  # characters of a compaction's summary the history shows
# After /compact the CLI echoes each PreCompact hook with all it printed (CLIDA's is precompact.py):
# the history shows that it ran, not the instructions and the working state again.
_HOOK_ECHO = re.compile(r"(PreCompact \[[^\]\n]*precompact\.py[^\]\n]*\] completed successfully: ).*?(?=\n[A-Z]\w* \[|\Z)", re.S)
_REMINDER = re.compile(r"<system-reminder>.*?</system-reminder>\s*", re.S)
MAX_ITEMS = 3000


def strip_ansi(text: str) -> str:
    return _ANSI.sub("", text)


def _str(value):
    """value if it is a string; transcripts are written by another program, so check every type."""
    return value if isinstance(value, str) else None


def _loads(line: bytes):
    try:
        entry = json.loads(line)
    except ValueError:
        return None
    return entry if isinstance(entry, dict) else None


def _clip(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    cut = len(text) - limit
    return text[:limit] + "\n… " + tr(f"({cut} Zeichen gekürzt)", f"({cut} characters cut)")


def _tag(text: str, name: str):
    m = re.search(rf"<{name}>(.*?)</{name}>", text, re.S)
    return m.group(1) if m else None


def _user_text(entry: dict):
    """The text a human typed in a user entry, or None for tool results, meta and commands."""
    if entry.get("isMeta") or entry.get("isSidechain") or entry.get("isCompactSummary"):
        return None
    content = (entry.get("message") or {}).get("content")
    if isinstance(content, list):
        blocks = [b for b in content if isinstance(b, dict)]
        if any(b.get("type") == "tool_result" for b in blocks):
            return None
        content = "\n".join(_str(b.get("text")) or "" for b in blocks if b.get("type") == "text")
    if not isinstance(content, str):
        return None
    text = _PASTED.sub("", content).strip()
    # A command's text starts with its tag; a paste may start with "<" too (HTML, XML) and is still typed.
    if not text or (text.startswith("<") and not _PASTED.search(content)) or text.startswith("[Request interrupted"):
        return None
    return text


class Index:
    def __init__(self):
        self._lock = threading.Lock()
        self._files = {}  # path -> info dict
        self._by_id = {}
        self._dirty = False
        self._load()

    def _load(self):
        try:
            data = json.loads(INDEX_FILE.read_text())
        except (OSError, ValueError):
            return  # only a cache: the next scan rebuilds it
        if isinstance(data, dict) and data.get("version") == INDEX_VERSION and isinstance(data.get("files"), dict):
            self._files = data["files"]

    def _save(self):
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        tmp = INDEX_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps({"version": INDEX_VERSION, "files": self._files}))
        os.replace(tmp, INDEX_FILE)

    def scan(self) -> list:
        """Refresh from disk and return all sessions that contain a conversation."""
        with self._lock:
            seen = set()
            for path, project in transcript_files():
                key = str(path)
                seen.add(key)
                try:
                    st = path.stat()
                except OSError:
                    continue
                if not is_kept(key):
                    try:
                        keep(path, st)
                    except OSError:
                        traceback.print_exc()  # the chat still shows; the archive tries again next scan
                try:
                    self._refresh(key, path.stem, project, st)
                except Exception:  # one odd file must not hide all other chats
                    traceback.print_exc()
            for key in set(self._files) - seen:
                del self._files[key]
                self._dirty = True
            if self._dirty:
                self._save()
                self._dirty = False
            by_id = {}
            for info in self._files.values():
                if info["first_prompt"] or info["custom_title"] or info["ai_title"]:
                    old = by_id.get(info["id"])
                    if old is None or old["mtime"] < info["mtime"]:
                        by_id[info["id"]] = info
            self._by_id = by_id
            return list(by_id.values())

    def get(self, session_id: str):
        with self._lock:
            return self._by_id.get(session_id)

    def everything(self) -> list:
        """Every transcript's info, also a chat's second transcript (resumed in another folder)."""
        with self._lock:
            return list(self._files.values())

    def usage(self) -> dict:
        """Usage per chat id, and the cost of today (local time) over all chats."""
        today = datetime.date.today().isoformat()
        with self._lock:
            by_id = {}
            for info in self._files.values():
                by_id.setdefault(info["id"], []).append(info)
            # A second transcript of a chat starts with the total carried over from the first, so
            # its first figure may count again here; capped at the chat's cost, it cannot grow past it.
            cost_today = sum(min(sum(info["cost_days"].get(today, 0) for info in infos), usage_of(infos)["cost"])
                             for infos in by_id.values())
            peaks = {}
            for info in self._files.values():
                for model, peak in info["peaks"].items():
                    peaks[model] = max(peaks.get(model, 0), peak)
        autos = auto_windows()
        chats = {}
        for sid, infos in by_id.items():
            chats[sid] = usage_of(infos)
            newest = max(infos, key=lambda info: info["mtime"])
            context = newest["context"]  # the newest transcript's
            if context:
                auto = auto_window(context["model"], autos)
                model_window = context_window(context["model"], peaks)
                # limit: the model's window as estimated, for a model the CLI's table does not know. The
                # CLI compacts at a fixed window only up to it (checked with claude-haiku-4-5: 500k is 200k).
                # early, auto_pre: from where it may compact on its own (see EARLY).
                last = newest.get("auto_pre") or {}
                chats[sid]["context"] = {**context, "window": auto or model_window, "estimated": auto is None,
                                         "limit": None if auto else model_window, "early": EARLY,
                                         "auto_pre": last.get("tokens") if last.get("model") == context["model"] else None}
        return {"chats": chats, "today": round(cost_today, 4)}

    def paths(self, session_id: str) -> list:
        """Every transcript of this session; resuming from another folder can leave a second one."""
        with self._lock:
            return [info["path"] for info in self._files.values() if info["id"] == session_id]

    def _refresh(self, key, session_id, project, st):
        info = self._files.get(key)
        if info and info["size"] == st.st_size and info["mtime"] == st.st_mtime:
            return
        if not info or st.st_size < info["offset"] or (st.st_size == info["size"]):
            info = {
                "id": session_id, "path": key, "project": project, "offset": 0, "cwd": None,
                "first_prompt": None, "created": None, "ai_title": None, "custom_title": None,
                "summary": None, "last_prompt": None, "refs": {}, "jira": {}, **_empty_usage(),
            }
        try:
            with open(key, "rb") as f:
                f.seek(info["offset"])
                data = f.read()
        except OSError:
            return  # cache untouched, so the next scan tries again
        info["size"], info["mtime"] = st.st_size, st.st_mtime
        end = data.rfind(b"\n") + 1  # only complete lines; the writer may be mid-line
        self._parse(info, data[:end])
        info["offset"] += end
        self._files[key] = info
        self._dirty = True

    @staticmethod
    def _parse(info, data: bytes):
        for line in data.split(b"\n"):
            if not line:
                continue
            if (not line.startswith(_SKIP_PREFIXES) and (_ASSISTANT in line or (_USER in line and _TOOL_RESULT not in line))
                    and not any(flag in line for flag in _NOT_SAID)):
                _find_refs(info, line)
            is_meta = line.startswith(_META_PREFIXES)
            is_usage = line.startswith(_COST_STATE) or (_ASSISTANT in line and not line.startswith(_SKIP_PREFIXES))
            is_compacted = _COMPACTED in line and not line.startswith(_SKIP_PREFIXES)
            need_head = info["first_prompt"] is None or info["cwd"] is None
            if not is_meta and not is_usage and not is_compacted and (not need_head or line.startswith(_SKIP_PREFIXES)):
                continue
            entry = _loads(line)
            if entry is None:
                continue
            kind = entry.get("type")
            if kind in ("assistant", "cost-state"):
                try:
                    _count_usage(info, entry)
                except (AttributeError, TypeError, ValueError):
                    pass  # written by another program: skip what does not have the expected shape
            if kind == "ai-title":
                info["ai_title"] = _str(entry.get("aiTitle")) or info["ai_title"]
            elif kind == "custom-title":
                info["custom_title"] = _str(entry.get("customTitle")) or None
            elif kind == "summary":
                info["summary"] = _str(entry.get("summary")) or info["summary"]
            elif kind == "last-prompt":
                info["last_prompt"] = (_str(entry.get("lastPrompt")) or "")[:300] or info["last_prompt"]
            elif kind == "system" and entry.get("subtype") == "compact_boundary":
                # Compacted: the context is the summary now, until the next answer says more.
                meta = entry.get("compactMetadata") or {}
                info["compacted_at"] = _epoch_of(entry.get("timestamp")) or info.get("compacted_at")
                post, pre = meta.get("postTokens"), meta.get("preTokens")
                if meta.get("trigger") == "auto" and isinstance(pre, int) and isinstance(info.get("context"), dict):
                    info["auto_pre"] = {"tokens": pre, "model": info["context"]["model"]}
                if isinstance(post, int) and isinstance(info.get("context"), dict):
                    info["context"] = {**info["context"], "tokens": post}
            elif kind == "relocated":
                # The CLI went into a worktree (EnterWorktree) or back, and moved the transcript to that
                # folder's project: the chat works there now, and resuming there goes on with it.
                info["cwd"] = _str(entry.get("relocatedCwd")) or info["cwd"]
            if info["cwd"] is None and _str(entry.get("cwd")):
                info["cwd"] = entry["cwd"]
            if info["first_prompt"] is None and kind == "user":
                text = _user_text(entry)
                if text:
                    info["first_prompt"] = text[:300]
                    info["created"] = _str(entry.get("timestamp"))


def _find_refs(info: dict, line: bytes):
    """Count the merge requests, Jira tickets and Sentry issues a prompt or answer names."""
    text = line.replace(b"\\n", b" ").replace(b"\\t", b" ")  # JSON escapes: \nWAWI-1 is a key at a line start
    refs = info["refs"]
    found = [b"mr:" + m.group(0) for m in _MR_URL.finditer(text)]
    found += [b"s:" + m.group(0) for m in _SENTRY_URL.finditer(text)]
    for m in _JIRA_URL.finditer(text):
        base, prefix = m.group(1).decode(), m.group(2).decode()
        prefixes = info["jira"].setdefault(base, [])
        if prefix not in prefixes and len(prefixes) < 50:
            prefixes.append(prefix)
    found += [b"k:" + m.group(1).upper() + b"-" + m.group(2) for m in _KEY.finditer(text)]
    for ref in found:
        key = ref.decode("utf-8", "replace")
        if key in refs:
            refs[key] += 1
        elif len(refs) < REFS_MAX:
            refs[key] = 1


def refs_of(infos: list, title: str, prefixes: dict) -> dict:
    """What a chat refers to, most named first: {"tickets": [[key, url]], "mrs": [url], "sentry": [url]}.
    A word like WAWI-12 counts as a ticket if its prefix is one of a Jira's (prefixes: prefix -> base
    URL, learned from Jira links in all chats); UTF-8 is none. Keys in the chat's title come first."""
    counts = {}
    for info in infos:
        for key, n in (info.get("refs") or {}).items():
            counts[key] = counts.get(key, 0) + n
    order = sorted(counts, key=lambda key: -counts[key])
    tickets = []
    for key in [f"k:{m.group(1).upper().decode()}-{m.group(2).decode()}" for m in _KEY.finditer((title or "").encode())] + order:
        if not key.startswith("k:"):
            continue
        ticket = key[2:]
        base = prefixes.get(ticket.split("-")[0])
        if base and ticket not in (t[0] for t in tickets):
            tickets.append([ticket, f"{base}/browse/{ticket}"])
    return {"tickets": tickets[:20], "mrs": [k[3:] for k in order if k.startswith("mr:")][:20],
            "sentry": [k[2:] for k in order if k.startswith("s:")][:20]}


def jira_prefixes(infos) -> dict:
    """prefix -> Jira base URL, from the Jira links in all chats."""
    out = {}
    for info in infos:
        for base, prefixes in (info.get("jira") or {}).items():
            for prefix in prefixes:
                out.setdefault(prefix, base)
    return out


# -- the archive: chats the CLI has deleted stay ------------------------------------------------

def is_kept(path) -> bool:
    """Whether path is a copy in CLIDA's archive, not the CLI's own transcript."""
    return Path(path).parent.parent == ARCHIVE


def transcript_files() -> list:
    """(path, project folder name) of every chat transcript: the CLI's own, and for a chat the CLI
    has deleted, its newest copy in the archive."""
    live, ids = [], set()
    for project in PROJECTS.iterdir() if PROJECTS.is_dir() else ():
        if not project.is_dir():
            continue
        for path in project.glob("*.jsonl"):
            if SESSION_ID.fullmatch(path.stem):
                live.append((path, project.name))
                ids.add(path.stem)
    kept = {}
    for project in ARCHIVE.iterdir() if ARCHIVE.is_dir() else ():
        if not project.is_dir():
            continue
        for path in project.glob("*.jsonl"):
            if not SESSION_ID.fullmatch(path.stem) or path.stem in ids:
                continue
            try:
                mtime = path.stat().st_mtime
            except OSError:
                continue
            if path.stem not in kept or kept[path.stem][2] < mtime:
                kept[path.stem] = (path, project.name, mtime)
    return live + [(path, project) for path, project, _ in kept.values()]


def keep(path: Path, st=None):
    """Keep a transcript in the archive: a hard link, which the CLI's appends reach at no cost and
    its cleanup cannot take. A copy where no link can be made (the archive on another drive)."""
    st = st or path.stat()
    target = ARCHIVE / path.parent.name / path.name
    try:
        known = target.stat()
    except FileNotFoundError:
        known = None
    if known and (known.st_dev, known.st_ino) == (st.st_dev, st.st_ino):
        return
    if known and known.st_nlink == 1 and known.st_size == st.st_size and known.st_mtime >= st.st_mtime:
        return  # a copy, up to date
    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".tmp")
    try:
        try:
            os.link(path, tmp)
        except OSError:
            shutil.copy2(path, tmp)
        os.replace(tmp, target)
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass
    # The CLI moved the transcript to another folder's project (EnterWorktree): the same file, so
    # its link under the old project goes, or the chat would show twice once the CLI deletes it.
    for other in ARCHIVE.glob("*/" + path.name):
        try:
            same = other != target and (other.stat().st_dev, other.stat().st_ino) == (st.st_dev, st.st_ino)
        except OSError:
            continue
        if same:
            other.unlink(missing_ok=True)


def restore(path: str) -> str:
    """Put an archived transcript back where the CLI looks for it (to resume the chat); its path there."""
    source = Path(path)
    target = PROJECTS / source.parent.name / source.name
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        try:
            os.link(source, target)
        except OSError:
            shutil.copy2(source, target)
    # Active now: with its old date the CLI's cleanup (cleanupPeriodDays) would delete it again at the
    # next start, and the resumed chat would go on in a new file with only the new lines.
    os.utime(target)
    return str(target)


_history_cache = {"key": None, "by_id": {}}
_history_lock = threading.Lock()


def prompt_history() -> dict:
    """session id -> {"project": folder, "prompts": [(time in s, text)]}: the CLI's list of every
    prompt typed (~/.claude/history.jsonl), which it never cleans up. Pasted text shows as the
    CLI's placeholder, "[Pasted text #1 +12 lines]"."""
    try:
        st = HISTORY_FILE.stat()
    except OSError:
        return {}
    with _history_lock:
        if _history_cache["key"] == (st.st_size, st.st_mtime):
            return _history_cache["by_id"]
        by_id = {}
        try:
            with open(HISTORY_FILE, "rb") as f:
                for line in f:
                    entry = _loads(line)
                    if entry is None or not _str(entry.get("sessionId")) or not _str(entry.get("display")):
                        continue
                    when = entry.get("timestamp")
                    row = by_id.setdefault(entry["sessionId"], {"project": _str(entry.get("project")), "prompts": []})
                    row["prompts"].append((when / 1000 if isinstance(when, (int, float)) else 0, entry["display"]))
        except OSError:
            return {}
        _history_cache.update(key=(st.st_size, st.st_mtime), by_id=by_id)
        return by_id


def _empty_usage() -> dict:
    # tokens: summed over the API messages of the chat; cost: the CLI's own figure (cost-state),
    # also split by local day. cost_last, last_msg and last_day carry over between incremental reads.
    # context: the tokens in context after the last answer, and its model; peaks: the most each model
    # ever had in context (see WINDOWS).
    # auto_pre: the tokens and model at the last compaction the CLI did on its own.
    return {"tokens": dict.fromkeys(USAGE_KEYS, 0), "cost": 0.0, "cost_days": {},
            "cost_last": 0.0, "last_msg": None, "last_day": None, "context": None, "peaks": {}, "auto_pre": None,
            "compacted_at": None}


def _local_day(timestamp) -> str:
    when = datetime.datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
    return when.astimezone().date().isoformat()


def _count_usage(info: dict, entry: dict):
    if entry["type"] == "assistant":
        if entry.get("isSidechain"):
            return
        if _str(entry.get("timestamp")):
            info["last_day"] = _local_day(entry["timestamp"])
        message = entry.get("message") or {}
        usage = message.get("usage")
        # The CLI writes one entry per content block of a message, each with the message's usage.
        if not isinstance(usage, dict) or message.get("id") == info["last_msg"]:
            return
        info["last_msg"] = message.get("id")
        for key in USAGE_KEYS:
            value = usage.get(key)
            if isinstance(value, int):
                info["tokens"][key] += value
        context = sum(v for v in (usage.get(key) for key in CONTEXT_KEYS) if isinstance(v, int))
        model = _str(message.get("model"))
        if context and model and model != "<synthetic>":  # <synthetic>: an error the CLI wrote itself
            info["context"] = {"tokens": context, "model": model}
            info["peaks"][model] = max(info["peaks"].get(model, 0), context)
        return
    # cost-state: the chat's running total, written now and then. A resumed chat carries it on
    # (checked with claude --resume: same total, same startTime), so only the growth counts.
    total = entry.get("totalCostUSD")
    if not isinstance(total, (int, float)):
        return
    delta = total - info["cost_last"] if total >= info["cost_last"] else total  # lower: a total that started over
    info["cost_last"] = total
    if delta:
        info["cost"] += delta
        day = info["last_day"] or "?"
        info["cost_days"][day] = info["cost_days"].get(day, 0) + delta


def auto_windows() -> dict:
    """model -> the window the CLI compacts at on its own when left on auto, as far as its cache of
    the server's config in ~/.claude.json tells; {} if it does not. Not documented: found by its
    shape, a "windows" table of Claude models to token counts, so that a new name still finds it
    and a new shape falls back to the estimate instead of a wrong figure."""
    try:
        mtime = CLI_CONFIG.stat().st_mtime
    except OSError:
        return {}
    if _AUTO_WINDOWS["mtime"] == mtime:
        return _AUTO_WINDOWS["windows"]
    try:
        data = json.loads(CLI_CONFIG.read_text())
    except (OSError, ValueError):
        return {}
    candidates = [data.get("autoCompactWindowsCache")] if isinstance(data, dict) else []
    for features in (data.get("cachedGrowthBookFeatures"), data.get("cachedFeatureFlags")) if isinstance(data, dict) else ():
        if isinstance(features, dict):
            candidates += [flag.get("windows") for flag in features.values() if isinstance(flag, dict)]
    windows = next((table for table in candidates if isinstance(table, dict) and table and all(
        isinstance(model, str) and model.startswith("claude-") and isinstance(size, int) and size >= 100_000
        for model, size in table.items())), {})
    _AUTO_WINDOWS.update(mtime=mtime, windows=windows)
    return windows


def auto_window(model: str, windows: dict):
    """The auto-compact window of model from auto_windows(), also for a dated name; None if unknown."""
    return windows.get(model) or windows.get(re.sub(r"-\d{8}$", "", model or ""))


def context_window(model: str, peaks: dict) -> int:
    """The context window of model, as far as the transcripts tell (see WINDOWS)."""
    peak = peaks.get(model, 0)
    return next((size for size in WINDOWS if peak <= size), WINDOWS[-1])


def transcript_paths(session_id: str) -> list:
    """The session's transcripts, straight from disk: also one the index has not seen yet."""
    if not SESSION_ID.fullmatch(session_id or ""):
        return []
    return [str(path) for path in PROJECTS.glob(f"*/{session_id}.jsonl")]


def _summary_text(content) -> str:
    """The text of a compaction's summary entry, without the reminders the CLI adds to it."""
    if isinstance(content, list):
        content = "\n".join(_str(b.get("text")) or "" for b in content if isinstance(b, dict) and b.get("type") == "text")
    return _clip(_REMINDER.sub("", content).strip(), SUMMARY_TEXT_LIMIT) if isinstance(content, str) else ""


def compact_summary(paths: list, entry_id: str):
    """The summary of one compaction (the entry's uuid) in the chat's transcripts, or None."""
    needle = b'"uuid":"' + entry_id.encode() + b'"'
    for path in paths:
        try:
            with open(path, "rb") as f:
                for line in f:
                    if needle not in line or b'"isCompactSummary":true' not in line:
                        continue
                    entry = _loads(line)
                    if entry and entry.get("uuid") == entry_id and entry.get("isCompactSummary"):
                        return _summary_text((entry.get("message") or {}).get("content"))
        except OSError:
            continue
    return None


def compacted_since(paths: list, since: float) -> bool:
    """Whether one of the chat's transcripts records a compaction at or after since (seconds)."""
    for path in paths:
        try:
            with open(path, "rb") as f:
                f.seek(max(0, os.path.getsize(path) - 4 * 1024 * 1024))  # the end: it was just now
                data = f.read()
        except OSError:
            continue
        for line in data.split(b"\n"):
            if _COMPACTED not in line:
                continue
            entry = _loads(line)
            try:
                when = datetime.datetime.fromisoformat(entry["timestamp"].replace("Z", "+00:00")).timestamp()
            except (TypeError, KeyError, ValueError, AttributeError):
                continue
            if entry.get("subtype") == "compact_boundary" and when >= since - 5:
                return True
    return False


def usage_of(infos: list) -> dict:
    """Tokens and cost of one chat, over all its transcripts."""
    tokens = dict.fromkeys(USAGE_KEYS, 0)
    for info in infos:
        for key in USAGE_KEYS:
            tokens[key] += info["tokens"][key]
    # Every transcript of a chat holds the running total so far, so the highest one is the chat's.
    return {"tokens": tokens, "cost": round(max(info["cost"] for info in infos), 4)}


def delete_session_files(session_id: str, paths: list):
    """Remove a chat for good: transcript, tool output, file backups and env snapshot."""
    if not SESSION_ID.fullmatch(session_id):
        raise ValueError(f"not a session id: {session_id}")
    projects = PROJECTS.resolve()
    targets = []
    for path in map(Path, paths):
        if path.name != session_id + ".jsonl" or path.resolve().parent.parent not in (projects, ARCHIVE.resolve()):
            raise ValueError(f"refusing to delete {path}")
        targets += [path, path.with_suffix("")]
    targets += [CLAUDE_HOME / "file-history" / session_id, CLAUDE_HOME / "session-env" / session_id]
    targets += list(ARCHIVE.glob(f"*/{session_id}.jsonl"))  # or the archive would bring it back
    for target in targets:
        if target.is_symlink() or target.is_file():
            target.unlink()
        elif target.is_dir():
            shutil.rmtree(target)


def append_custom_title(path: str, session_id: str, title: str):
    """Record a title the way `/rename` does, so `claude --resume` shows it too."""
    line = json.dumps({"type": "custom-title", "customTitle": title, "sessionId": session_id},
                      ensure_ascii=False, separators=(",", ":"))
    with open(path, "ab") as f:
        f.write(line.encode() + b"\n")


# Not copied into a fork: titles, names and summaries are the original's, and cost-state would
# count the original's cost a second time. The CLI writes these with "type" as their first key.
_SNAPSHOT_LINE = b'"prompt_snapshot"'  # the system prompt the CLI recorded (see precompact.named_state)
_NOT_FORKED = tuple(b'{"type":"%s"' % kind for kind in (
    b"custom-title", b"ai-title", b"agent-name", b"agent-color", b"agent-setting", b"tag", b"summary",
    b"last-prompt", b"cost-state"))


class NoParent(LookupError):
    """The prompt's predecessor is not in this transcript (it may be in another of the chat's)."""


def _line_of(path: str, uuid: str, until=None):
    """(end offset, entry) of the first line whose entry has this uuid, before until; or None."""
    needle = b'"uuid":"' + uuid.encode() + b'"'  # quotes inside JSON strings are escaped: only a real key matches
    at, found = 0, None
    with open(path, "rb") as f:
        for line in f:
            at += len(line)
            if until is not None and at > until:
                break
            if needle in line:
                entry = _loads(line)
                if entry is not None and entry.get("uuid") == uuid:
                    found = (at, entry)
                    if until is None:
                        break  # the first one; with until, the last one before it
    return found


def _cut(path: str, message: str, before: bool) -> tuple:
    """(offset, entry) where a fork at message ends (see fork): after the message, or with before
    after the entry it follows. LookupError, NoParent or ValueError as fork raises them."""
    found = _line_of(path, message)
    if found is None:
        raise LookupError(message)
    cut, entry = found
    if before:
        parent = _str(entry.get("parentUuid"))
        if not parent:
            raise ValueError("nothing before the first message")
        found = _line_of(path, parent, until=cut - 1)
        if found is None:
            raise NoParent(parent)
    return found


def _epoch_of(timestamp):
    try:
        return datetime.datetime.fromisoformat(timestamp.replace("Z", "+00:00")).timestamp()
    except (AttributeError, TypeError, ValueError):
        return None


_UUIDS = re.compile(rb'"uuid":"([0-9a-f-]{36})"')


def state_at(path: str, message: str, before: bool, folder: str, now: str):
    """What the chat's working state held where a fork at message ends (see fork): (bytes, or None
    if there was no file then; the time of that message), from the CLI's backups of the files its
    tools change (file-history; what /rewind restores). None if the transcript says nothing of it
    after that point: the file as it is now (now, its path) is that state.

    Before each prompt the CLI records the backup of every file its tools touched, as it is then
    (entries "file-history-snapshot" for that prompt). The first such record after the cut that
    has the state file (the one the system prompt named at the cut, or the one it uses now) holds it
    as it was at the cut; a record for a message before the cut (an update during that turn) does
    not count."""
    cut, entry = _cut(path, message, before)
    pattern = precompact.state_pattern(folder)
    seen, named, cwd = set(), None, None
    with open(path, "rb") as f:
        at = 0
        for line in f:
            at += len(line)
            if at <= cut:
                seen.update(m.decode() for m in _UUIDS.findall(line))
                key = precompact._snapshot_key(line, pattern)
                if key is not None:
                    named = key
                if cwd is None and b'"cwd":"' in line:
                    cwd = _str((_loads(line) or {}).get("cwd"))
                continue
            if not line.startswith(_SNAPSHOT):
                continue
            record = _loads(line) or {}
            if record.get("messageId") in seen:
                continue
            snapshot = record.get("snapshot") if isinstance(record.get("snapshot"), dict) else {}
            backups = snapshot.get("trackedFileBackups")
            targets = {os.path.normpath(now)} | ({os.path.join(folder, named + ".md")} if named else set())
            for key, backup in (backups.items() if isinstance(backups, dict) else ()):
                backup = backup if isinstance(backup, dict) else {}
                parent = _str(backup.get("realParentDir"))
                full = key if os.path.isabs(key) else os.path.join(parent, os.path.basename(key)) if parent \
                    else os.path.join(cwd or "", key)
                if os.path.normpath(full) not in targets:
                    continue
                when = _epoch_of(entry.get("timestamp"))
                name = _str(backup.get("backupFileName"))
                if not name:
                    return None, when  # the file was not there yet
                try:
                    return (FILE_HISTORY / Path(path).stem / name).read_bytes(), when
                except OSError:
                    return None  # the backup is gone: the file as it is now, as before
    return None


def patch_lines(path: str, needles, change) -> int:
    """Change lines of a transcript where they lie, without rewriting the file: each whole line that
    holds one of needles (bytes) becomes change(line), if that has the same length (else it stays).
    The CLI may be appending to the file meanwhile; bytes written over in place leave its appends
    alone, and a line it has not ended yet stays as it is. Returns how many."""
    edits = []
    with open(path, "rb") as f:
        at = 0
        for line in f:
            if line.endswith(b"\n") and any(needle in line for needle in needles):
                new = change(line)
                if new != line and len(new) == len(line):
                    edits.append((at, new))
            at += len(line)
    if edits:
        with open(path, "r+b") as f:
            for at, new in edits:
                f.seek(at)
                f.write(new)
    return len(edits)


def _link_or_copy(src, dst):
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


def fork(path: str, message: str, before: bool, new_id: str, change=None) -> str:
    """Copy a chat up to one of its messages into a new chat new_id, as `claude --fork-session`
    would, but cut there: up to and including the message, or, with before, up to the entry the
    message follows (to write that prompt anew). Returns the new transcript's path.
    change(line) changes each line as it is copied: the fork's working state is its own, and its
    conversation and the system prompt the CLI recorded (which it sends on resume, not the one it is
    started with) name that one (see memory.Memory.moved).

    The CLI resumes from the last entry and follows parentUuid back from it, so whatever else is
    in the copy (abandoned branches of an earlier /rewind) stays out of the conversation. The
    chat's file backups are copied too: the changes view and /rewind of the fork use them.
    Line by line, as the CLI wrote them: a transcript can be large.
    """
    if not SESSION_ID.fullmatch(new_id):
        raise ValueError(f"not a session id: {new_id}")
    cut, _ = _cut(path, message, before)
    old = b'"sessionId":"' + Path(path).stem.encode() + b'"'
    # Next to the original, in the CLI's projects also for a chat only the archive still has.
    target = (PROJECTS / Path(path).parent.name if is_kept(path) else Path(path).parent) / (new_id + ".jsonl")
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".tmp")  # not *.jsonl: the index must not see it half written
    backups = FILE_HISTORY / Path(path).stem
    try:
        with open(path, "rb") as src, open(tmp, "wb") as out:
            at = 0
            for line in src:
                at += len(line)
                if at > cut:
                    break
                if not line.startswith(_NOT_FORKED):
                    line = line.replace(old, b'"sessionId":"' + new_id.encode() + b'"')
                    if change:
                        line = change(line)
                    out.write(line)
        # The backups first: if they fail, no chat appears that is half there.
        if backups.is_dir():
            # Linked where the file system allows: the CLI writes a backup once and never changes it.
            shutil.copytree(backups, FILE_HISTORY / new_id, dirs_exist_ok=True, copy_function=_link_or_copy)
        os.replace(tmp, target)
    except BaseException:
        shutil.rmtree(FILE_HISTORY / new_id, ignore_errors=True)
        raise
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass
    return str(target)


def _tool_summary(name: str, inp: dict) -> str:
    for key in ("command", "file_path", "notebook_path", "path", "pattern", "url", "query", "description", "skill",
                "prompt"):
        value = inp.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip().splitlines()[0][:200]
    return ""


def _tool_input(name: str, inp: dict) -> str:
    if name == "Edit" and isinstance(inp.get("old_string"), str):
        old = "\n".join("- " + l for l in inp["old_string"].splitlines())
        new = "\n".join("+ " + l for l in (inp.get("new_string") or "").splitlines())
        return _clip(f"{inp.get('file_path', '')}\n{old}\n{new}", TOOL_TEXT_LIMIT)
    if name == "Bash" and isinstance(inp.get("command"), str):
        return _clip(inp["command"], TOOL_TEXT_LIMIT)
    return _clip(json.dumps(inp, ensure_ascii=False, indent=2), TOOL_TEXT_LIMIT)


def _result_text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, dict):
                if block.get("type") == "text":
                    parts.append(_str(block.get("text")) or "")
                elif block.get("type") == "image":
                    parts.append(tr("[Bild]", "[Image]"))
        return "\n".join(parts)
    return ""


def _user_string_items(text: str):
    stripped = text.strip()
    command = _tag(stripped, "command-name")
    if command is not None:
        args = (_tag(stripped, "command-args") or "").strip()
        return [{"k": "command", "text": f"{command} {args}".strip()}]
    stdout = _tag(stripped, "local-command-stdout")
    if stdout is not None:
        out = _HOOK_ECHO.sub(lambda m: m.group(1) + tr("CLIDAs Anweisungen und Arbeitsstand übergeben",
                                                         "CLIDA's instructions and working state handed over"),
                             _ANSI.sub("", stdout)).strip()
        return [{"k": "output", "text": _clip(out, TOOL_TEXT_LIMIT)}] if out else []
    bash = _tag(stripped, "bash-input")
    if bash is not None:
        return [{"k": "command", "text": "! " + bash.strip()}]
    if stripped.startswith("<bash-stdout>") or stripped.startswith("<bash-stderr>"):
        out = "\n".join(filter(None, ((_tag(stripped, "bash-stdout") or "").strip(),
                                      (_tag(stripped, "bash-stderr") or "").strip())))
        return [{"k": "output", "text": _clip(_ANSI.sub("", out), TOOL_TEXT_LIMIT)}] if out else []
    if stripped.startswith(_HIDDEN_TAGS) or not stripped:
        return []
    if stripped.startswith("[Request interrupted"):
        return [{"k": "note", "text": tr("Unterbrochen", "Interrupted")}]
    return [{"k": "user", "text": _PASTED.sub("", stripped).strip()}]


def _uid(uuid, n: int):
    """A stable anchor for notes: the entry's uuid plus the item's place inside that entry."""
    return f"{uuid}#{n}" if uuid else None


def _render_entry(entry: dict, items: list, tools: dict):
    """Add the display items of one transcript entry; tool results go into their tool's item."""
    kind, ts = entry.get("type"), entry.get("timestamp")
    uuid = entry.get("uuid")
    if kind == "system" and entry.get("subtype") == "compact_boundary":
        meta = entry.get("compactMetadata") or {}
        compact = {"trigger": _str(meta.get("trigger")),
                   "pre": meta.get("preTokens") if isinstance(meta.get("preTokens"), int) else None,
                   "post": meta.get("postTokens") if isinstance(meta.get("postTokens"), int) else None}
        items.append({"k": "divider", "text": tr("Kontext komprimiert", "Context compacted"), "ts": ts, "compact": compact})
        return
    if kind not in ("user", "assistant"):
        return
    content = (entry.get("message") or {}).get("content")
    if kind == "user":
        if entry.get("isCompactSummary"):
            # The summary that replaced the conversation, under the boundary just before it. Only by its
            # entry's id: the window loads it when it is opened (see compact_summary).
            if not _summary_text(content) or not _str(uuid):
                return
            last = items[-1] if items else None
            if last and last.get("compact") is not None and "summary_id" not in last:
                last["summary_id"] = uuid
            else:
                items.append({"k": "divider", "text": tr("Kontext komprimiert", "Context compacted"), "ts": ts,
                              "compact": {}, "summary_id": uuid})
            return
        if entry.get("isMeta"):
            return
        if isinstance(content, str):
            for n, item in enumerate(_user_string_items(content)):
                item["ts"], item["uid"] = ts, _uid(uuid, n)
                items.append(item)
            return
        texts = []
        for block in content if isinstance(content, list) else ():
            if not isinstance(block, dict):
                continue
            btype = block.get("type")
            if btype == "tool_result":
                tool = tools.get(block.get("tool_use_id"))
                if tool is not None:
                    tool["result"] = _clip(_ANSI.sub("", _result_text(block.get("content"))), TOOL_TEXT_LIMIT)
                    tool["error"] = bool(block.get("is_error"))
            elif btype == "text":
                texts.extend(i for i in _user_string_items(_str(block.get("text")) or "") if i["k"] == "user")
            elif btype == "image":
                texts.append({"k": "user", "text": tr("[Bild]", "[Image]")})
        for n, item in enumerate(texts):
            item["ts"], item["uid"] = ts, _uid(uuid, n)
            items.append(item)
        return
    for n, block in enumerate(content if isinstance(content, list) else ()):
        if not isinstance(block, dict):
            continue
        btype = block.get("type")
        text = _str(block.get("text")) or ""
        thinking = _str(block.get("thinking")) or ""
        if btype == "text" and text.strip():
            items.append({"k": "assistant", "text": text, "ts": ts, "uid": _uid(uuid, n)})
        elif btype == "thinking" and thinking.strip():
            items.append({"k": "thinking", "text": _clip(thinking, TOOL_TEXT_LIMIT), "ts": ts})
        elif btype == "tool_use":
            name = _str(block.get("name")) or "Tool"
            inp = block.get("input") if isinstance(block.get("input"), dict) else {}
            tool = {"k": "tool", "name": name, "summary": _tool_summary(name, inp),
                    "input": _tool_input(name, inp), "result": None, "error": False, "ts": ts}
            tools[block.get("id")] = tool
            items.append(tool)


def render(path: str) -> dict:
    """Turn a transcript into display items for the history view."""
    items, tools = [], {}
    with open(path, "rb") as f:
        for line in f:
            if line.startswith(_SKIP_PREFIXES) or line.startswith(_META_PREFIXES):
                continue
            entry = _loads(line)
            if entry is None or entry.get("isSidechain"):
                continue
            try:
                _render_entry(entry, items, tools)
            except (AttributeError, TypeError, ValueError):
                continue  # written by another program: skip what does not have the expected shape
    truncated = len(items) > MAX_ITEMS
    return {"items": items[-MAX_ITEMS:], "truncated": truncated}


FILE_HISTORY = CLAUDE_HOME / "file-history"
STEP_LINE_LIMIT = 400  # per tool call
NET_LINE_LIMIT = 3000  # per file
LATER_NO_TTL = 5  # seconds a "no later backups" answer is kept
NET_SIZE_LIMIT = 512 * 1024  # larger files get no diff: difflib grows fast with size
_EDIT_TOOLS = ("Edit", "MultiEdit", "Write", "NotebookEdit")
_SNAPSHOT = b'{"type":"file-history-snapshot"'


def _diff_lines(old: str, new: str) -> list:
    """The changed lines of one edit, unified-diff style without the file header."""
    lines = list(difflib.unified_diff(old.splitlines(), new.splitlines(), n=2, lineterm=""))[2:]
    if not lines:
        return [" " + l for l in new.splitlines()]
    # The @@ line numbers count within the edited snippet, not the file, so they would mislead.
    return [l if not l.startswith("@@") else "⋯" for l in lines[1:]]


def _edit_hunks(name: str, inp: dict) -> list:
    if name == "Edit":
        return [_diff_lines(_str(inp.get("old_string")) or "", _str(inp.get("new_string")) or "")]
    if name == "MultiEdit":
        edits = inp.get("edits") if isinstance(inp.get("edits"), list) else []
        return [_diff_lines(_str(e.get("old_string")) or "", _str(e.get("new_string")) or "")
                for e in edits if isinstance(e, dict)]
    if name == "Write":
        return [["+" + l for l in (_str(inp.get("content")) or "").splitlines()]]
    return [["+" + l for l in (_str(inp.get("new_source")) or "").splitlines()]]  # NotebookEdit


def changes(path: str) -> dict:
    """The files a transcript changed with its edit tools, each with the steps that changed it.

    Only tool calls that succeeded count. "backup" is the file's name in the CLI's file history
    (~/.claude/file-history/<session>/<backup>@v<n>, what /rewind restores from), if it kept one.
    "commands": the chat's shell commands, which name the folders it worked in with sed or a script.
    """
    files, calls, tracked, cwd, commands = {}, {}, {}, None, []
    with open(path, "rb") as f:
        for line in f:
            if line.startswith(_SNAPSHOT):
                # Before each turn the CLI records every file its tools touched so far: the backup's
                # name, or none while the file does not exist.
                entry = _loads(line) or {}
                snapshot = entry.get("snapshot") if isinstance(entry.get("snapshot"), dict) else {}
                backups = snapshot.get("trackedFileBackups")
                for key, backup in (backups.items() if isinstance(backups, dict) else ()):
                    name = _str((backup or {}).get("backupFileName")) if isinstance(backup, dict) else None
                    if name and "@" in name:
                        tracked[key] = name.split("@")[0]
                continue
            if line.startswith(_SKIP_PREFIXES) or line.startswith(_META_PREFIXES):
                continue
            entry = _loads(line)
            if entry is None or entry.get("isSidechain") or entry.get("type") not in ("user", "assistant"):
                continue
            cwd = cwd or _str(entry.get("cwd"))
            content = (entry.get("message") or {}).get("content")
            for block in content if isinstance(content, list) else ():
                if not isinstance(block, dict):
                    continue
                if block.get("type") == "tool_use" and block.get("name") in _EDIT_TOOLS:
                    inp = block.get("input") if isinstance(block.get("input"), dict) else {}
                    target = _str(inp.get("file_path")) or _str(inp.get("notebook_path"))
                    if target:
                        calls[block.get("id")] = (target, block["name"], inp, _str(entry.get("timestamp")))
                elif block.get("type") == "tool_use" and block.get("name") == "Bash":
                    inp = block.get("input") if isinstance(block.get("input"), dict) else {}
                    if _str(inp.get("command")):
                        commands.append(inp["command"])
                elif block.get("type") == "tool_result" and block.get("tool_use_id") in calls:
                    target, name, inp, ts = calls.pop(block["tool_use_id"])
                    if block.get("is_error"):
                        continue
                    try:
                        hunks = _edit_hunks(name, inp)
                    except (AttributeError, TypeError):
                        continue
                    changed = files.setdefault(target, {"path": target, "edits": 0, "created": False, "steps": []})
                    # The tool result says whether Write made the file or replaced one.
                    result = entry.get("toolUseResult") if isinstance(entry.get("toolUseResult"), dict) else {}
                    replaced = name == "Write" and result.get("type") == "update"
                    if not changed["edits"]:
                        # Newer CLIs say "create"; older transcripts say nothing, and a first Write then
                        # most likely made the file (a backup, if any, still wins: see _compare).
                        changed["created"] = name == "Write" and result.get("type") in ("create", None)
                    changed["edits"] += 1
                    for hunk in hunks:
                        cut = len(hunk) - STEP_LINE_LIMIT
                        if cut > 0:
                            hunk = hunk[:STEP_LINE_LIMIT] + ["… " + tr(f"({cut} Zeilen gekürzt)", f"({cut} lines cut)")]
                        changed["steps"].append({"tool": name, "ts": ts, "lines": hunk, "replaced": replaced})
    for changed in files.values():
        target = changed["path"]
        keys = [target] + ([os.path.relpath(target, cwd)] if cwd else [])
        changed["backup"] = next((tracked[k] for k in keys if k in tracked), None)
    return {"files": files, "commands": commands}


def classify(data: bytes):
    """(text, note) of a file's content: note says why it gets no diff (large, binary)."""
    if len(data) > NET_SIZE_LIMIT:
        return None, "large"
    if b"\0" in data[:8192]:
        return None, "binary"
    try:
        return data.decode("utf-8"), None
    except UnicodeDecodeError:
        return None, "binary"


def read_text(path):
    """(text, note) of a file on disk; (None, None) if it does not exist."""
    try:
        if os.path.getsize(path) > NET_SIZE_LIMIT:
            return None, "large"
        data = Path(path).read_bytes()
    except FileNotFoundError:
        return None, None
    except OSError:
        return None, "unreadable"
    return classify(data)


def net_diff(before: str, after: str) -> dict:
    """A unified diff with line numbers: rows of [kind, old line, new line, text], kind @ + - or space."""
    rows, added, removed = [], 0, 0
    old_no = new_no = 0
    # [2:]: without the --- and +++ file header
    for line in list(difflib.unified_diff(before.splitlines(), after.splitlines(), n=3, lineterm=""))[2:]:
        if line.startswith("@@"):
            m = re.match(r"@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@", line)
            old_no, new_no = (int(m.group(1)), int(m.group(2))) if m else (0, 0)
            rows.append(["@", None, None, line])
        elif line.startswith("+"):
            rows.append(["+", None, new_no, line[1:]])
            new_no += 1
            added += 1
        elif line.startswith("-"):
            rows.append(["-", old_no, None, line[1:]])
            old_no += 1
            removed += 1
        else:
            rows.append([" ", old_no, new_no, line[1:]])
            old_no += 1
            new_no += 1
    cut = len(rows) - NET_LINE_LIMIT
    if cut > 0:
        rows = rows[:NET_LINE_LIMIT] + [["@", None, None, tr(f"… ({cut} Zeilen gekürzt)", f"… ({cut} lines cut)")]]
    return {"rows": rows, "added": added, "removed": removed}


class ChangesCache:
    """What a chat changed, like a merge request: each file as it was before the chat against now.

    Transcripts are parsed once per size and mtime; a file's diff is kept until it changes on disk.
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._parsed = {}  # transcript path -> (size, mtime, changes())
        self._nets = {}  # file path -> (key, result)
        self._laters = Lru(2000)  # (backup folder, backup) -> True once later backups seen; False for LATER_NO_TTL

    def _parse(self, path: str) -> dict:
        try:
            st = os.stat(path)
        except OSError:
            return {"files": {}}
        with self._lock:
            hit = self._parsed.get(path)
        if hit and hit[:2] == (st.st_size, st.st_mtime):
            return hit[2]
        parsed = changes(path)
        with self._lock:
            self._parsed[path] = (st.st_size, st.st_mtime, parsed)
        return parsed

    def commands(self, paths: list) -> list:
        """The shell commands of a chat over all its transcripts."""
        return [command for path in paths for command in self._parse(path).get("commands", ())]

    def get(self, session_id: str, paths: list) -> list:
        """The files of a chat over all its transcripts (resuming from another folder can leave two)."""
        merged = {}
        for path in sorted(paths, key=lambda p: os.path.getmtime(p) if os.path.exists(p) else 0):
            for changed in self._parse(path)["files"].values():
                into = merged.get(changed["path"])
                if into is None:
                    merged[changed["path"]] = {**changed, "steps": list(changed["steps"])}
                    continue
                into["edits"] += changed["edits"]
                into["steps"] += changed["steps"]
                into["backup"] = into["backup"] or changed["backup"]
        return [self._net(session_id, changed) for changed in sorted(merged.values(), key=lambda c: c["path"])]

    def _net(self, session_id: str, changed: dict) -> dict:
        path = changed["path"]
        try:
            st = os.stat(path)
            now = (st.st_size, st.st_mtime)
        except OSError:
            now = None
        first = FILE_HISTORY / session_id / f"{changed['backup']}@v1" if changed["backup"] else None
        # Which backups exist decides the result too, and the CLI cleans its file history up.
        key = (now, str(first), changed["created"], first is not None and first.exists(), self._later(first, changed))
        with self._lock:
            hit = self._nets.get(path)
        if hit and hit[0] == key:
            return {**changed, **hit[1]}
        result = self._compare(changed, first, now, later=key[-1])
        with self._lock:
            self._nets[path] = (key, result)
        return {**changed, **result}

    def _later(self, first, changed) -> bool:
        """Whether the file has backups after @v1 but not @v1: the chat created it.

        A yes holds while the session's backup folder is there (the CLI's cleanup takes the whole
        folder); a no for a few seconds only, since a backup may appear within the same second,
        which coarse folder times (/mnt on WSL) cannot tell.
        """
        if first is None or first.exists():
            return False
        if not first.parent.is_dir():
            return False
        slot = (str(first.parent), changed["backup"])
        if self._laters.get(slot, "yes"):
            return True
        no = ("no", int(time.monotonic() // LATER_NO_TTL))
        if self._laters.get(slot, no) is False:
            return False
        found = bool(glob.glob(os.path.join(glob.escape(str(first.parent)), glob.escape(changed["backup"]) + "@v*")))
        self._laters.put(slot, "yes" if found else no, found)
        return found

    @staticmethod
    def _compare(changed: dict, first, now, later: bool) -> dict:
        # Before: the first backup is the file as it was before the chat's first edit. A tracked file
        # without one did not exist yet, nor did one that Write created. Else it is not known.
        # A file the chat created has later backups (@v2 …) but no @v1; once the CLI has cleaned
        # its file history up, there are none at all, and the state before is not known. (Where git
        # knows better, app.py takes git's.)
        if first is not None and first.exists():
            before, before_note = read_text(first)
            known = True  # a binary or large before is known too, it just gets no diff
        elif later or (changed["created"] and not changed["backup"]):
            before, before_note, known = None, None, True
        else:
            before, before_note, known = None, None, False
        after, after_note = read_text(changed["path"]) if now is not None else (None, None)
        exists = now is not None
        note = before_note or after_note
        if not exists:
            status = "deleted" if (before is not None or not known or before_note) else "gone"
        elif known and before is None and not before_note:
            status = "added"
        else:
            status = "modified"
        out = {"status": status, "note": note, "known": known, "net": None, "added": None, "removed": None}
        if note or not known:
            return out
        diff = net_diff(before or "", after or "")
        if exists and before is not None and not diff["rows"]:
            out["status"] = "unchanged"  # edited, and back to how it was
        out.update(net=diff["rows"], added=diff["added"], removed=diff["removed"])
        return out
