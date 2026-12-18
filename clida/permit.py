"""The PreToolUse hook of the CLIs CLIDA starts: Claude may read and edit its chat's working state
without being asked, whichever chat the CLI runs now (see memory.py).

The --settings rule a CLI gets names one file, the state of the chat it started on. After /resume
inside the CLI, or once a chat kept a copy of its state (/clear, see Memory.went_on), the system
prompt names another file, which that rule does not cover. This hook allows the file the chat uses
(precompact.state_key) and says nothing about any other, so everything else goes as before.

The CLI runs it as
  python3 -I permit.py <memory folder> <key> <since>
with the hook's JSON on stdin (session_id, transcript_path, cwd, tool_name, tool_input); key "-" for
a CLI started without the working state: then only a file the chat's recorded system prompt still
names (it is sent until the next compaction). It runs before every Read, Edit, Write and MultiEdit,
so a path outside the folder ends it before anything is read. It always exits 0, printing nothing
or the decision as JSON.
"""

import importlib.util
import json
import os
import sys


def _precompact():
    # -I leaves this folder off sys.path, and the folder holds modules named like the standard
    # library's: precompact.py is loaded by its path, nothing else from here.
    spec = importlib.util.spec_from_file_location("clida_precompact", os.path.join(os.path.dirname(__file__), "precompact.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def decision(argv: list, hook: dict):
    """The hook's answer as a dict, or None to leave the decision to the CLI."""
    folder, launched, since = argv[1], argv[2], float(argv[3])
    tool_input = hook.get("tool_input") if isinstance(hook.get("tool_input"), dict) else {}
    target = tool_input.get("file_path")
    if not isinstance(target, str) or not target:
        return None
    cwd = hook.get("cwd") if isinstance(hook.get("cwd"), str) else ""
    target = os.path.realpath(os.path.join(cwd, os.path.expanduser(target)))
    home = os.path.realpath(folder)
    if os.path.dirname(target) != home or not target.endswith(".md"):
        return None
    pre = _precompact()
    sid, transcript = hook.get("session_id"), hook.get("transcript_path")
    if not isinstance(sid, str) or not pre.SID.fullmatch(sid):
        return None
    named = pre.named_state(transcript, folder)
    key = pre.state_key(folder, sid, pre.links_of(folder), lambda: named, None if launched == "-" else launched,
                        lambda: pre.begun_since(transcript, since))
    if launched == "-" and named != key:
        return None  # without the working state, only the file the system prompt still names
    if target != os.path.join(home, key + ".md"):
        return None
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "allow",
                                   "permissionDecisionReason": "CLIDA: the chat's working state"}}


def main():
    try:
        hook = json.loads(sys.stdin.read(1_000_000) or "{}")
        answer = decision(sys.argv, hook if isinstance(hook, dict) else {})
        if answer:
            sys.stdout.write(json.dumps(answer))
            sys.stdout.flush()
    except Exception:  # no answer: the CLI asks as it would without this hook
        pass


if __name__ == "__main__":
    main()
    sys.exit(0)
