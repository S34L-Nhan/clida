"""The working state of the chats CLIDA starts: a short Markdown file per chat that Claude keeps
itself (goal, decisions, next steps), so what it was doing survives the CLI's compaction, which
replaces the conversation with a summary (/compact, or on its own when the context is full).

Each CLI CLIDA starts gets three things for it (see cli_args), none of them in ~/.claude:
- --append-system-prompt names the file and says how to keep it. The system prompt is not part of
  the conversation, so a compaction leaves it as it is.
- a PreCompact hook (precompact.py, by --settings) puts the file into the summary's instructions.
- a permission rule (--settings too) lets Claude read and edit that one file without asking.

A chat's file is named after the first id of its chain, its key. After /clear the CLI goes on
under a new id but with the system prompt of its start, so with the same file: links.json maps
such ids to their key, for the next start and for the hook. A fork gets a copy of the file.

The CLI records the system prompt in the transcript and sends that one until the next compaction,
also when the chat is resumed with other arguments (see precompact.named_state). So a fork's copy
of the transcript gets its own file named in it (retarget), and a switch of the setting reaches a
resumed chat only with its next compaction; until then it keeps the file it was told of (cli_args).
"""

import json
import os
import re
import shlex
import shutil
import sys
import threading
from pathlib import Path

from . import STATE_DIR, storage
from .settings import SETTINGS_FILE, tr

DIR = STATE_DIR / "memory"
LINKS_FILE = DIR / "links.json"  # session id -> key, for the ids a chat went on under (/clear)
HOOK = Path(__file__).resolve().with_name("precompact.py")
TEXT_MAX = 64 * 1024  # what the window gets of a state; the file is Claude's, it may grow past that
SID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
# A working state's path as a transcript line holds it (JSON-escaped): for retarget.
_NAMED = re.compile(re.escape(json.dumps(os.path.join(str(DIR), ""), ensure_ascii=False)[1:-1].encode())
                    + rb"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\.md")


def _valid_links(data) -> bool:
    return isinstance(data, dict) and all(SID.fullmatch(str(k)) and isinstance(v, str) and SID.fullmatch(v)
                                          for k, v in data.items())


class Memory:
    def __init__(self):
        self._lock = threading.Lock()
        DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
        self._links = storage.load(LINKS_FILE, valid=_valid_links) or {}

    def key_for(self, session_id: str) -> str:
        with self._lock:
            return self._links.get(session_id, session_id)

    def path_for(self, session_id: str) -> Path:
        return DIR / f"{self.key_for(session_id)}.md"

    @staticmethod
    def owns(path) -> bool:
        """Whether path is a working state: the changes view leaves those out, they are no work."""
        return os.path.realpath(str(path)).startswith(os.path.realpath(DIR) + os.sep)

    def follow(self, session_id: str, new_id: str):
        """The CLI that ran session_id goes on under new_id after /clear: same file from now on.
        Not for an id that has a state of its own already (a chat /resume went back to)."""
        with self._lock:
            key = self._links.get(session_id, session_id)
            if new_id == key or new_id in self._links or (DIR / f"{new_id}.md").exists():
                return
            self._links[new_id] = key
            storage.save(LINKS_FILE, self._links)

    def copy(self, session_id: str, new_id: str):
        """A fork starts with the state of the chat it came from, as a file of its own."""
        source = self.path_for(session_id)
        if source.is_file():
            shutil.copy2(source, DIR / f"{new_id}.md")

    @staticmethod
    def retarget(line: bytes, new_id: str) -> bytes:
        """line, a system prompt recorded in a transcript, with the working state it names replaced by
        new_id's: for a fork, whose copy of the transcript would otherwise send the original's."""
        target = json.dumps(str(DIR / f"{new_id}.md"), ensure_ascii=False)[1:-1].encode()
        return _NAMED.sub(lambda match: target, line)

    def forget(self, session_id: str, listed=lambda sid: True):
        """The chat is deleted: its file goes too, unless another chat of its chain still uses it
        (listed(id) says whether the chain's first chat is still there)."""
        with self._lock:
            key = self._links.pop(session_id, session_id)
            if key != session_id:
                storage.save(LINKS_FILE, self._links)
            users = [sid for sid, k in self._links.items() if k == key]
            if key != session_id and listed(key):
                users.append(key)
            if not users:
                (DIR / f"{key}.md").unlink(missing_ok=True)

    def read(self, session_id: str) -> dict:
        path = self.path_for(session_id)
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                text = f.read(TEXT_MAX + 1)
            mtime = path.stat().st_mtime
        except OSError:
            return {"path": str(path), "text": None, "mtime": None, "truncated": False}
        return {"path": str(path), "text": text[:TEXT_MAX], "mtime": mtime, "truncated": len(text) > TEXT_MAX}

    def cli_args(self, session_id: str, since: float, state: bool = True, named=None) -> tuple:
        """What a CLI that starts now on session_id gets (see the module): its arguments, and its
        settings, which go into the CLI's one --settings (see Terminals.start). The hook comes in
        any case, for the compact instructions; the working state only with state. named: the key
        of the working state the chat's recorded system prompt names (precompact.named_state), which
        the CLI goes on sending: switched off, Claude may still keep its own file until the next
        compaction, without being asked each time."""
        key = self.key_for(session_id)
        path = str(DIR / f"{key}.md")
        hook = " ".join(shlex.quote(part) for part in
                        (sys.executable, "-I", str(HOOK), str(DIR), key if state else "-", f"{since:.0f}",
                         tr("de", "en"), session_id, str(SETTINGS_FILE)))
        settings = {"hooks": {"PreCompact": [{"hooks": [{"type": "command", "command": hook, "timeout": 10}]}]}}
        # "//" starts an absolute path in a rule; Edit covers Write too.
        allow = {"permissions": {"allow": [f"Read(/{path})", f"Edit(/{path})"]}}
        if not state:
            return [], {**settings, **allow} if named == key else settings
        return ["--append-system-prompt", system_prompt(path)], {**settings, **allow}


def system_prompt(path: str) -> str:
    return tr(
        f"# Arbeitsstand (CLIDA)\n"
        f"CLIDA hebt für diesen Chat einen Arbeitsstand auf: {path}\n"
        f"Damit geht es nach einer Kompaktierung des Kontexts (/compact oder automatisch) ohne Verlust weiter.\n"
        f"- Bei Aufgaben mit mehreren Schritten: anlegen und nach jedem Meilenstein aktualisieren (Lesen und "
        f"Bearbeiten dieser Datei sind ohne Rückfrage erlaubt). Für eine einzelne Frage nicht nötig.\n"
        f"- Höchstens etwa 40 Zeilen in Stichpunkten: Ziel · Entscheidungen (mit Grund) · Erledigt · "
        f"Nächste Schritte · Offene Fragen.\n"
        f"- Verweise statt Inhalte (Pfad:Zeile, Commit, Ticket); nichts, was im Code, in git oder in CLAUDE.md "
        f"steht. Bestehende Punkte ändern statt anhängen, Erledigtes kürzen.\n"
        f"- Gehört der Stand zu einer anderen Aufgabe (etwa nach /clear), ersetze ihn.\n"
        f"- Nach einer Kompaktierung: lies ihn zuerst, dann mach weiter.\n"
        f"Der Nutzer sieht die Datei in CLIDA.",
        f"# Working state (CLIDA)\n"
        f"CLIDA keeps a working state for this chat: {path}\n"
        f"It lets the work go on without loss after the context is compacted (/compact, or automatically).\n"
        f"- For tasks of several steps: create it and update it after each milestone (reading and editing "
        f"this file is allowed without asking). Not needed for a single question.\n"
        f"- At most about 40 lines of bullet points: goal · decisions (and why) · done · next steps · "
        f"open questions.\n"
        f"- References instead of contents (path:line, commit, ticket); nothing that is in the code, in git "
        f"or in CLAUDE.md. Change existing points instead of appending, shorten what is done.\n"
        f"- If the state belongs to another task (after /clear, say), replace it.\n"
        f"- After a compaction: read it first, then go on.\n"
        f"The user sees the file in CLIDA.")

