"""Transcripts and working states made up for the tests (see tests/__init__.py for where they go)."""

import datetime
import json
import os
import shutil
import uuid

from clida import CLAUDE_HOME, STATE_DIR, memory, transcripts

PROJECT = "-tmp-clida-tests"


def ts(seconds_ago: float = 0) -> str:
    when = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(seconds=seconds_ago)
    return when.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def sid() -> str:
    return str(uuid.uuid4())


def reset():
    """No transcripts, states or links from another test."""
    for folder in (CLAUDE_HOME / "projects", CLAUDE_HOME / "file-history", CLAUDE_HOME / "sessions", memory.DIR):
        shutil.rmtree(folder, ignore_errors=True)
    memory.DIR.mkdir(parents=True, exist_ok=True)
    (STATE_DIR / "index.json").unlink(missing_ok=True)


def path_of(session: str) -> str:
    return str(CLAUDE_HOME / "projects" / PROJECT / f"{session}.jsonl")


def write(session: str, entries: list, append: bool = False) -> str:
    """The transcript of session, one JSON entry per line, as the CLI writes it."""
    path = path_of(session)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a" if append else "w", encoding="utf-8") as f:
        for entry in entries:
            f.write(json.dumps({**entry, "sessionId": session} if "sessionId" not in entry and entry.get("type") != "file-history-snapshot" else entry,
                               ensure_ascii=False, separators=(",", ":")) + "\n")
    return path


def snapshot(key, at: str = None) -> dict:
    """A recorded system prompt (2.1.352: an attachment "prompt_snapshot") naming key's working state."""
    prompt = memory.system_prompt(str(memory.DIR / f"{key}.md")) if key else "no working state"
    return {"type": "attachment", "attachment": {"type": "prompt_snapshot", "systemPrompt": ["You are Claude Code.", prompt]},
            "timestamp": at or ts(), "uuid": sid()}


def user(uid: str, text: str, parent=None, at: str = None) -> dict:
    return {"type": "user", "uuid": uid, "parentUuid": parent, "timestamp": at or ts(), "cwd": "/tmp",
            "message": {"role": "user", "content": text}}


def assistant(uid: str, text: str, parent=None, at: str = None, model: str = "claude-opus-5-5", context: int = 1000,
              tools=()) -> dict:
    content = [{"type": "text", "text": text}] + list(tools)
    return {"type": "assistant", "uuid": uid, "parentUuid": parent, "timestamp": at or ts(), "cwd": "/tmp",
            "message": {"id": "msg_" + uid, "model": model, "role": "assistant", "content": content,
                        "usage": {"input_tokens": context, "output_tokens": 10}}}


def boundary(trigger: str, pre: int, post: int, at: str = None) -> dict:
    return {"type": "system", "subtype": "compact_boundary", "uuid": sid(), "timestamp": at or ts(),
            "compactMetadata": {"trigger": trigger, "preTokens": pre, "postTokens": post}}


def file_snapshot(message_id: str, backups: dict) -> dict:
    """What the CLI records before a prompt: path -> backup name (None: no file then)."""
    tracked = {path: {"backupFileName": name, "version": 1, "backupTime": ts(),
                      "realParentDir": os.path.dirname(path)} for path, name in backups.items()}
    return {"type": "file-history-snapshot", "messageId": message_id,
            "snapshot": {"messageId": message_id, "trackedFileBackups": tracked, "timestamp": ts()},
            "isSnapshotUpdate": False}


def state(key: str, text: str = None):
    """key's working state file, with text (None: none)."""
    path = memory.DIR / f"{key}.md"
    if text is None:
        path.unlink(missing_ok=True)
    else:
        path.write_text(text, encoding="utf-8")
    return path


def named_on_disk(session: str):
    """What the transcript's record names, read afresh (not through a cache)."""
    return transcripts.precompact.named_state(path_of(session), str(memory.DIR))


def read_bytes(session: str) -> bytes:
    with open(path_of(session), "rb") as f:
        return f.read()


def write_tool(path: str, content: str) -> dict:
    """A Write tool call, as in an assistant message."""
    return {"type": "tool_use", "id": "toolu_" + sid()[:8], "name": "Write", "input": {"file_path": path, "content": content}}


def mentions(session: str, key: str) -> int:
    """How often the transcript mentions key's working state file."""
    return read_bytes(session).count(f"memory/{key}.md".encode())
