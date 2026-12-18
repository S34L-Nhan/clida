"""The PreCompact hook of the CLIs CLIDA starts (see memory.py).

Before the CLI compacts a conversation (/compact, or on its own when the context is full), it runs
this; what it prints goes into the instructions for the summary that replaces the conversation.
It prints what the summary has to keep, and the chat's working state, so the summary takes over
what the chat was doing even when the conversation says little about it.

The CLI runs it as  python3 -I precompact.py <memory folder> <key> <since> <language> <session id>,
with the hook's JSON on stdin (session_id, transcript_path, trigger). Standalone, the standard library only:
-I keeps the user's site-packages and PYTHON* variables out. It always exits 0: exit 2 would stop
the compaction, and an error would only show in the terminal and leave the summary without it.
"""

import datetime
import json
import os
import re
import sys

STATE_MAX = 8000  # characters of the working state put into the instructions; the file has it all
SID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")

TEXTS = {
    "de": {
        "keep": "Hinweise von CLIDA für diese Zusammenfassung:\n"
                "- Behalte: das aktuelle Ziel, getroffene Entscheidungen mit Begründung, offene Aufgaben und "
                "nächste Schritte, geänderte Dateien (nur ihre Pfade), ungelöste Fehler und Korrekturen des "
                "Nutzers (wörtlich).\n"
                "- Lass weg: Tool-Ausgaben und Dateiinhalte, die sich neu lesen lassen; verworfene Ansätze "
                "höchstens als eine Zeile.",
        "state": "Arbeitsstand, den Claude in {path} führt (zuletzt geändert {when}):",
        "cut": "… (gekürzt; vollständig in der Datei)",
        "use": "Übernimm daraus Ziel, Entscheidungen und nächste Schritte in die Zusammenfassung; wo der "
               "Verlauf neuer ist, gilt der Verlauf. Nenne am Ende die Datei, damit es danach dort weitergeht.",
    },
    "en": {
        "keep": "Notes from CLIDA for this summary:\n"
                "- Keep: the current goal, decisions made and why, open tasks and next steps, changed files "
                "(their paths only), unsolved errors, and the user's corrections (verbatim).\n"
                "- Leave out: tool output and file contents that can be read again; rejected approaches in one "
                "line at most.",
        "state": "Working state Claude keeps in {path} (last changed {when}):",
        "cut": "… (cut short; all of it is in the file)",
        "use": "Take its goal, decisions and next steps into the summary; where the conversation is newer, it "
               "wins. Name the file at the end, so the work goes on there.",
    },
}


def _epoch(timestamp) -> float:
    """Seconds since the epoch of a transcript timestamp (2026-12-18T00:41:02.123Z); ValueError if none."""
    if not isinstance(timestamp, str):
        raise ValueError(timestamp)
    return datetime.datetime.fromisoformat(timestamp.replace("Z", "+00:00")).timestamp()


def _begun_since(transcript, since: float) -> bool:
    """Whether the conversation in transcript began after since: one /clear began in this CLI. A
    transcript that does not tell counts as begun here, as /clear is what changes the id most."""
    try:
        with open(transcript, encoding="utf-8", errors="replace") as f:
            for n, line in enumerate(f):
                if n >= 200:
                    break
                try:
                    entry = json.loads(line)
                    return _epoch(entry.get("timestamp")) >= since - 5
                except (ValueError, AttributeError):
                    continue
    except (OSError, TypeError):
        pass
    return True


def _key(folder: str, launched: str, started_on: str, since: float, hook: dict) -> str:
    """Whose working state: the conversation's system prompt names the file of the CLI's start, also
    after /clear; one resumed with /resume from before has the file of its own chain."""
    sid = hook.get("session_id")
    if not isinstance(sid, str) or not SID.fullmatch(sid) or sid in (launched, started_on):
        return launched
    if _begun_since(hook.get("transcript_path"), since):
        return launched
    try:
        with open(os.path.join(folder, "links.json"), encoding="utf-8") as f:
            key = json.load(f).get(sid)
    except (OSError, ValueError, AttributeError):
        key = None
    return key if isinstance(key, str) and SID.fullmatch(key) else sid


def instructions(argv: list, stdin) -> str:
    folder, launched, since, language = argv[1], argv[2], float(argv[3]), argv[4]
    started_on = argv[5] if len(argv) > 5 else launched
    texts = TEXTS.get(language, TEXTS["en"])
    try:
        hook = json.loads(stdin.read(1_000_000) or "{}")
    except ValueError:
        hook = {}
    if not isinstance(hook, dict):
        hook = {}
    out = [texts["keep"]]
    path = os.path.join(folder, _key(folder, launched, started_on, since, hook) + ".md")
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            state = f.read(STATE_MAX + 1).strip()
        when = datetime.datetime.fromtimestamp(os.stat(path).st_mtime).strftime("%Y-%m-%d %H:%M")
    except OSError:
        state = ""
    if state:
        if len(state) > STATE_MAX:
            state = state[:STATE_MAX].rstrip() + "\n" + texts["cut"]
        out += ["", texts["state"].format(path=path, when=when), "<<<", state, ">>>", texts["use"]]
    return "\n".join(out) + "\n"


def main():
    try:
        text = instructions(sys.argv, sys.stdin)
    except Exception:  # whatever it is, the compaction goes on, only without these instructions
        return
    try:
        sys.stdout.write(text)
        sys.stdout.flush()
    except OSError:
        pass


if __name__ == "__main__":
    main()
    sys.exit(0)
