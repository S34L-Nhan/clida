"""The working state of the chats CLIDA starts: a short Markdown file per chat that Claude keeps
itself (goal, decisions, next steps), so what it was doing survives the CLI's compaction, which
replaces the conversation with a summary (/compact, or on its own when the context is full).

Each CLI CLIDA starts gets these for it (see cli_args), none of them in ~/.claude:
- --append-system-prompt names the file and says how to keep it. The system prompt is not part of
  the conversation, so a compaction leaves it as it is.
- a PreCompact hook (precompact.py, by --settings) puts the file into the summary's instructions,
  and the same script as SessionStart hook for "compact" puts it into the context after each
  compaction (after the CLI's own there is nothing else that does). As Stop hook it can ask for the
  file before a compaction of the CLI's own (precompact.remind), but is not given that job: measured,
  it made things worse (bench/results-2026-12-18.md).
- a permission rule for the file it starts with, and a PreToolUse hook (permit.py) for the file
  of whichever chat it runs later, let Claude read and edit it without asking.

Which file a chat uses has one answer, precompact.state_key (here key_for): links.json, a file of
its own, or the one its recorded system prompt names. The CLI records the system prompt in the
transcript and sends that one until the next compaction, also when the chat is resumed with other
arguments (precompact.named_state); so the record is what Claude keeps. And the conversation names
the file too, where Claude wrote it: a resumed chat goes on with the file it wrote before, all the
more as the CLI tells it when that one changed since. So where CLIDA gives a chat another file, it
changes both in the transcript (_patch, moved):
- After /clear the CLI goes on under a new id with the system prompt of its start, so with the
  same file (links.json maps the new id to it). The chat it left keeps a copy of the file as it is
  then, its transcript now naming the copy (went_on): the new conversation may well replace the file.
- A fork gets the state as it was where it branches off, under its own name (fork, and
  transcripts.fork and transcripts.state_at).
- A chat whose record names another file than its own (a fork from before forks got their own)
  is set right when it starts (align).
A switch of the setting reaches a resumed chat only with its next compaction; until then it keeps
the file it was told of (cli_args, permit.py).
"""

import json
import os
import re
import shlex
import shutil
import sys
import threading
import time
import uuid
from pathlib import Path

from . import STATE_DIR, precompact, storage, transcripts
from .settings import SETTINGS_FILE, tr

DIR = STATE_DIR / "memory"
LINKS_FILE = DIR / "links.json"  # session id -> key: the file a /clear went on with, or a chat's own copy
LOG_FILE = DIR / "hook.log"  # one line per run of the hooks (precompact.log); SessionStart's say so (event)
HOOK = Path(__file__).resolve().with_name("precompact.py")
PERMIT = Path(__file__).resolve().with_name("permit.py")
REPORT_PARTS = 2  # hooks that give the subagents' reports back after a compaction: 10,000 characters each
TEXT_MAX = 64 * 1024  # what the window gets of a state; the file is Claude's, it may grow past that
ORPHAN_AGE = 30 * 86400  # seconds a state no chat uses stays (the CLI deletes old transcripts itself)
SID = precompact.SID
# A working state's path as a transcript line holds it (JSON-escaped): for retarget.
_NAMED = re.compile(re.escape(json.dumps(os.path.join(str(DIR), ""), ensure_ascii=False)[1:-1].encode())
                    + rb"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\.md")
_PROMPT_KEY = precompact.state_pattern(str(DIR))


def _mention(key: str) -> bytes:
    """How a transcript line mentions key's working state, whatever the path before it."""
    return f"{DIR.name}/{key}.md".encode()


def _valid_links(data) -> bool:
    return isinstance(data, dict) and all(SID.fullmatch(str(k)) and isinstance(v, str) and SID.fullmatch(v)
                                          for k, v in data.items())


def _mtime(path) -> float:
    try:
        return os.path.getmtime(path)
    except OSError:
        return 0.0


def launch_key(argv: list):
    """The key of the file a CLI's own system prompt names (what it started with), or None."""
    try:
        match = _PROMPT_KEY.search(argv[argv.index("--append-system-prompt") + 1])
    except (ValueError, IndexError, TypeError):
        return None
    return match.group(1) if match else None


class Memory:
    def __init__(self):
        self._lock = threading.Lock()
        DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
        self._links = storage.load(LINKS_FILE, valid=_valid_links) or {}
        self._records = {}  # transcript path -> (size, mtime_ns, offset read, key named so far)
        self._records_lock = threading.Lock()

    # -- which file -------------------------------------------------------------------------

    def named(self, session_id: str):
        """The key the chat's recorded system prompt names (precompact.named_state): "" none, None no
        record. Read on from where it was read last: transcripts only grow, and this runs often."""
        for path in sorted(transcripts.transcript_paths(session_id), key=_mtime, reverse=True):
            try:  # the newest transcript of the chat says what it sends now
                st = os.stat(path)
            except OSError:
                continue
            with self._records_lock:
                size, mtime, offset, found = self._records.get(path, (0, 0, 0, None))
            if st.st_size < offset or (st.st_size == size and st.st_mtime_ns != mtime):
                offset, found = 0, None  # changed, not grown: read it again
            if st.st_size != size or st.st_mtime_ns != mtime:
                try:
                    offset, found = precompact.scan_snapshots(path, str(DIR), offset, found)
                except OSError:
                    continue
                with self._records_lock:
                    self._records[path] = (st.st_size, st.st_mtime_ns, offset, found)
            if found is not None:
                return found
        return None

    def key_for(self, session_id: str) -> str:
        with self._lock:
            links = dict(self._links)
        return precompact.state_key(str(DIR), session_id, links, lambda: self.named(session_id))

    def path_for(self, session_id: str) -> Path:
        return DIR / f"{self.key_for(session_id)}.md"

    @staticmethod
    def owns(path) -> bool:
        """Whether path is a working state: the changes view leaves those out, they are no work."""
        return os.path.realpath(str(path)).startswith(os.path.realpath(DIR) + os.sep)

    # -- giving chats their own file --------------------------------------------------------

    def went_on(self, launched: str, new_id: str):
        """A CLI whose system prompt names launched's file began new_id (/clear): new_id uses that
        file from now on, and every other chat that did keeps a copy of it as it is now, its record
        naming the copy. Claude replaces the file when the new conversation is about another task,
        and a chat left behind would otherwise get that task's state the next time it runs."""
        with self._lock:
            if new_id != launched:
                self._links[new_id] = launched
            users = [sid for sid, key in self._links.items() if key == launched and sid != new_id]
            if launched != new_id and launched not in self._links:
                users.append(launched)
            for sid in users:
                if transcripts.transcript_paths(sid):  # a chat without a message has nothing to keep
                    self._split(sid, launched, self.named(sid))
            storage.save(LINKS_FILE, self._links)

    def _split(self, session_id: str, key: str, named=None):
        """session_id gets a copy of key's file as its own, and its conversation names the copy."""
        own = str(uuid.uuid4())
        source = DIR / f"{key}.md"
        try:
            if source.is_file():
                shutil.copy2(source, DIR / f"{own}.md")
        except OSError:
            return  # it keeps the shared file rather than none
        self._links[session_id] = own
        self._patch(session_id, {key, named}, own)

    def _patch(self, session_id: str, olds, key: str):
        """The chat's transcripts name key's file where they named one of olds' (see moved). Not only
        the recorded system prompt: a conversation that wrote to the old file would go on with it,
        and the CLI tells a resumed chat when a file it wrote has changed since."""
        olds = {old for old in olds if old and old != key}
        needles = [_mention(old) for old in olds] + [transcripts._SNAPSHOT_LINE]
        for path in transcripts.transcript_paths(session_id):
            try:
                transcripts.patch_lines(path, needles, lambda line: self.moved(line, olds, key))
            except OSError:
                pass  # align() tries again when the chat starts
            with self._records_lock:
                self._records.pop(path, None)

    def align(self, session_id: str):
        """Before a CLI starts on session_id: its transcript names the file it uses (key_for), as the
        CLI sends the record, not the arguments it gets."""
        named, key = self.named(session_id), self.key_for(session_id)
        if named and named != key:
            self._patch(session_id, {named}, key)

    def fork(self, session_id: str, new_id: str, version=None):
        """A fork starts with the state of the chat it came from as it was where it branches off, as
        a file of its own. version: (bytes, or None if there was no file then; its time) from
        transcripts.state_at, None for the file as it is now (a fork from the end)."""
        source, target = self.path_for(session_id), DIR / f"{new_id}.md"
        if version is None:
            if source.is_file():
                shutil.copy2(source, target)
            return
        data, when = version
        if data is None:
            return
        target.write_bytes(data)
        if when:
            os.utime(target, (when, when))  # the hook tells the summary how old it is

    @staticmethod
    def retarget(line: bytes, new_id: str) -> bytes:
        """line, a system prompt recorded in a transcript, with the working state it names replaced by
        new_id's: the same length, only the id differs."""
        target = json.dumps(str(DIR / f"{new_id}.md"), ensure_ascii=False)[1:-1].encode()
        return _NAMED.sub(lambda match: target, line)

    @classmethod
    def moved(cls, line: bytes, olds, new_id: str) -> bytes:
        """line, from a transcript, naming new_id's working state where it named one of olds': in any
        form it holds the path (absolute, relative, the key of a file backup, quoted in a text), and
        in a recorded system prompt whichever file it names. The same length: only the id differs
        (see transcripts.patch_lines)."""
        if transcripts._SNAPSHOT_LINE in line:
            line = cls.retarget(line, new_id)
        for old in olds:
            if old and old != new_id:
                line = line.replace(_mention(old), _mention(new_id))
        return line

    # -- the end of a chat ------------------------------------------------------------------

    def forget(self, session_id: str, listed=lambda sid: True):
        """The chat is deleted: its file goes too, unless another chat still uses it (listed(id) says
        whether a chat is still there; the key's own chat uses it unless it keeps a copy)."""
        with self._lock:
            key = self._links.pop(session_id, None)
            if key is not None:
                storage.save(LINKS_FILE, self._links)
            key = key or session_id
            users = [sid for sid, k in self._links.items() if k == key]
            if key != session_id and key not in self._links and listed(key):
                users.append(key)
            if not users:
                (DIR / f"{key}.md").unlink(missing_ok=True)

    def collect(self, in_use=(), now=None):
        """Remove what no chat uses any more, once untouched for ORPHAN_AGE: links of chats whose
        transcript is gone (the CLI deletes old ones itself), and state files of no chat. in_use:
        keys of running CLIs, kept in any case."""
        now = now or time.time()
        has = {}

        def listed(sid):
            if sid not in has:
                has[sid] = bool(transcripts.transcript_paths(sid))
            return has[sid]

        def old(key):
            return now - _mtime(DIR / f"{key}.md") > ORPHAN_AGE
        with self._lock:
            stale = [sid for sid, key in self._links.items() if key not in in_use and not listed(sid) and old(key)]
            for sid in stale:
                del self._links[sid]
            if stale:
                storage.save(LINKS_FILE, self._links)
            used = set(self._links.values()) | set(in_use)
            for path in DIR.glob("*.md"):
                key = path.stem
                if not SID.fullmatch(key) or key in used or (key not in self._links and listed(key)):
                    continue  # a chat's file: linked to, run now, or its own chat's
                if old(key):
                    path.unlink(missing_ok=True)

    # -- what the window shows --------------------------------------------------------------

    def read(self, session_id: str) -> dict:
        path = self.path_for(session_id)
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                text = f.read(TEXT_MAX + 1)
            mtime = path.stat().st_mtime
        except OSError:
            return {"path": str(path), "text": None, "mtime": None, "truncated": False}
        return {"path": str(path), "text": text[:TEXT_MAX], "mtime": mtime, "truncated": len(text) > TEXT_MAX}

    @staticmethod
    def handovers(session_id: str) -> list:
        """The PreCompact runs for this chat in hook.log, oldest first: {at, key, chars, error, ...}."""
        out = []
        for path in (Path(f"{LOG_FILE}.1"), LOG_FILE):
            try:
                lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
            except OSError:
                continue
            for line in lines:
                if session_id not in line:
                    continue
                try:
                    record = json.loads(line)
                except ValueError:
                    continue
                if isinstance(record, dict) and record.get("session") == session_id \
                        and record.get("event", "PreCompact") == "PreCompact":
                    out.append(record)
        return out

    # -- what a CLI gets --------------------------------------------------------------------

    def cli_args(self, session_id: str, since: float, state: bool = True, named=None) -> tuple:
        """What a CLI that starts now on session_id gets (see the module): its arguments, and its
        settings, which go into the CLI's one --settings (see Terminals.start). The hooks come in
        any case, the compact one for the compact instructions; the working state only with state.
        named: the key of the working state the chat's recorded system prompt names, which the CLI
        goes on sending: switched off, Claude may still keep its own file until the next
        compaction, without being asked each time."""
        key = self.key_for(session_id)
        path = str(DIR / f"{key}.md")

        def command(script, *args):
            return " ".join(shlex.quote(part) for part in (sys.executable, "-I", str(script), *args))
        launched = key if state else "-"
        compact = command(HOOK, str(DIR), launched, f"{since:.0f}", tr("de", "en"), session_id, str(SETTINGS_FILE))
        permit = command(PERMIT, str(DIR), launched, f"{since:.0f}")
        settings = {"hooks": {
            "PreCompact": [{"hooks": [{"type": "command", "command": compact, "timeout": 10}]}],
            "PreToolUse": [{"matcher": "Read|Edit|Write|MultiEdit",
                            "hooks": [{"type": "command", "command": permit, "timeout": 10}]}],
        }}
        # "//" starts an absolute path in a rule; Edit covers Write too. Also with hooks turned off
        # by the user, the file the CLI starts with needs no asking.
        allow = {"permissions": {"allow": [f"Read(/{path})", f"Edit(/{path})"]}}
        if not state:
            return [], {**settings, **allow} if named == key else settings
        # After a compaction, the state into the new context: the same script, told by the CLI's JSON;
        # and the subagents' reports, word for word, in budgets of their own (more hooks).
        settings["hooks"]["SessionStart"] = [{"matcher": "compact", "hooks": [
            {"type": "command", "command": compact, "timeout": 10}] + [
            {"type": "command", "command": f"{compact} reports {i}/{REPORT_PARTS}", "timeout": 10}
            for i in range(1, REPORT_PARTS + 1)]}]
        return ["--append-system-prompt", system_prompt(path)], {**settings, **allow}


def system_prompt(path: str) -> str:
    return tr(
        f"# Arbeitsstand (CLIDA)\n"
        f"CLIDA hebt für diesen Chat einen Arbeitsstand auf: {path}\n"
        f"Damit geht es nach einer Kompaktierung des Kontexts (/compact oder automatisch) ohne Verlust weiter.\n"
        f"- Bei Aufgaben mit mehreren Schritten: anlegen und nach jedem Meilenstein aktualisieren (Lesen und "
        f"Bearbeiten dieser Datei sind ohne Rückfrage erlaubt). Für eine einzelne Frage nicht nötig.\n"
        f"- In Stichpunkten, etwa 40 Zeilen: Ziel · Entscheidungen (mit Grund) · Erledigt · Ergebnisse · "
        f"Nächste Schritte · Offene Fragen.\n"
        f"- Jeder Stichpunkt ist eine ganze Aussage, die ohne das Gespräch eindeutig ist (wer, was, wann), und "
        f"hält einen Sachverhalt fest: zwei nicht in einen Punkt ziehen, auch wenn sie ähnlich klingen.\n"
        f"- Verweise statt Inhalte, wo es sich nachlesen lässt (Pfad:Zeile, Commit, Ticket); nichts, was im "
        f"Code, in git oder in CLAUDE.md steht. Bestehende Punkte ändern statt anhängen, Erledigtes kürzen.\n"
        f"- Was nur im Gespräch steht und sich nicht nachlesen lässt (Ergebnisse von Subagents oder Recherchen, "
        f"Auskünfte des Nutzers): unter Ergebnisse mit den wichtigsten konkreten Angaben festhalten (Zahlen, "
        f"Namen, Daten, Versionen, Gründe, so wie genannt), nicht nur, dass es sie gab; dafür darf der Stand "
        f"länger werden.\n"
        f"- Behalte, ob etwas erledigt, offen oder geplant ist, so wie es gesagt wurde: Was jemand noch tun "
        f"soll, bleibt offen, bis es als erledigt genannt wird.\n"
        f"- Gehört der Stand zu einer anderen Aufgabe (etwa nach /clear), ersetze ihn.\n"
        f"- Nach einer Kompaktierung: lies ihn zuerst, dann mach weiter.\n"
        f"Der Nutzer sieht die Datei in CLIDA.",
        f"# Working state (CLIDA)\n"
        f"CLIDA keeps a working state for this chat: {path}\n"
        f"It lets the work go on without loss after the context is compacted (/compact, or automatically).\n"
        f"- For tasks of several steps: create it and update it after each milestone (reading and editing "
        f"this file is allowed without asking). Not needed for a single question.\n"
        f"- Bullet points, about 40 lines: goal · decisions (and why) · done · results · next steps · "
        f"open questions.\n"
        f"- Each point is a whole statement that is clear without the conversation (who, what, when), and "
        f"holds one matter: do not draw two into one point, even if they sound alike.\n"
        f"- References instead of contents where it can be read again (path:line, commit, ticket); nothing that "
        f"is in the code, in git or in CLAUDE.md. Change existing points instead of appending, shorten what is "
        f"done.\n"
        f"- What is only in the conversation and cannot be read again (results of subagents or research, what "
        f"the user told): under results, with the main particulars (numbers, names, dates, versions, reasons, "
        f"as they were given), not only that it was there; the state may get longer for it.\n"
        f"- Keep whether something is done, open or planned, as it was said: what someone is still to do stays "
        f"open until it is named as done.\n"
        f"- If the state belongs to another task (after /clear, say), replace it.\n"
        f"- After a compaction: read it first, then go on.\n"
        f"The user sees the file in CLIDA.")


def state_update_prompt(path: str) -> str:
    """What the compact button has Claude do first (Desk.compact): a summary cannot write files."""
    return tr(
        f"Bitte bring vor dem Kompaktieren deinen Arbeitsstand in {path} auf den neuesten Stand (Ziel, "
        f"Entscheidungen mit Grund, Erledigt, Ergebnisse, nächste Schritte, offene Fragen). Halte unter "
        f"Ergebnisse fest, was nur im Gespräch steht und danach fehlen würde (etwa Berichte von Subagents), mit "
        f"den konkreten Angaben. Schreib jeden Punkt als ganze Aussage mit einem Sachverhalt, und behalte, ob "
        f"etwas erledigt, offen oder geplant ist. Ändere sonst nichts und antworte danach nur mit "
        f"„Arbeitsstand aktualisiert“.",
        f"Before the compaction, please bring your working state in {path} up to date (goal, decisions and "
        f"why, done, results, next steps, open questions). Under results, keep what is only in the "
        f"conversation and would be missing afterwards (such as subagents' reports), with the particulars. "
        f"Write each point as a whole statement of one matter, and keep whether something is done, open or "
        f"planned. Change nothing else, and then answer only with \"Working state updated\".")
