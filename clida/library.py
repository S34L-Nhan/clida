"""How the sidebar is organised: folders and the archive (~/.clida/library.json), and what sorting
chats into folders (sorting.py) has to remember: since when it runs on its own, which chats the
user placed by hand (never sorted again) and what it decided for which chat."""

import secrets
import threading
import time

from . import STATE_DIR, storage

LIBRARY_FILE = STATE_DIR / "library.json"


class Library:
    def __init__(self):
        self._lock = threading.Lock()
        data = storage.load(LIBRARY_FILE, lambda d: isinstance(d, dict) and isinstance(d.get("folders", []), list)
                            and isinstance(d.get("archived", {}), dict)) or {}
        self._folders = data.get("folders", [])    # [{"id", "name", "sessions": [ids]}], in display order
        self._archived = data.get("archived", {})  # session id -> archived at (unix time)
        sorting = data.get("sorting") if isinstance(data.get("sorting"), dict) else {}
        since = sorting.get("since")
        self._since = since if isinstance(since, (int, float)) else None  # automatic sorting on since
        manual = sorting.get("manual")
        self._manual = manual if isinstance(manual, dict) else {}  # session id -> placed by hand at
        decided = sorting.get("decided")
        # session id -> {"folder": id or None, "by": "rule"|"claude"|"failed", "reason", "at", "sig", "mtime"}
        self._decided = {sid: d for sid, d in decided.items() if isinstance(d, dict)} if isinstance(decided, dict) else {}

    def _save(self):
        storage.save(LIBRARY_FILE, {"folders": self._folders, "archived": self._archived,
                                    "sorting": {"since": self._since, "manual": self._manual, "decided": self._decided}})

    def _folder(self, folder_id):
        return next((f for f in self._folders if f["id"] == folder_id), None)

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "folders": [{"id": f["id"], "name": f["name"]} for f in self._folders],
                "folder_of": {sid: f["id"] for f in self._folders for sid in f["sessions"]},
                "archived": set(self._archived),
                "manual": set(self._manual),
                "decided": {sid: dict(d) for sid, d in self._decided.items()},
                "since": self._since,
            }

    def create_folder(self, name: str) -> dict:
        with self._lock:
            folder = {"id": "f" + secrets.token_hex(6), "name": name, "sessions": []}
            self._folders.append(folder)
            self._save()
            return {"id": folder["id"], "name": name}

    def rename_folder(self, folder_id: str, name: str) -> bool:
        with self._lock:
            folder = self._folder(folder_id)
            if folder is None:
                return False
            folder["name"] = name
            self._save()
            return True

    def delete_folder(self, folder_id: str) -> bool:
        """Remove the folder only; its chats go back to the main list."""
        with self._lock:
            folder = self._folder(folder_id)
            if folder is None:
                return False
            self._folders.remove(folder)
            self._save()
            return True

    def move(self, session_id: str, folder_id, by_hand: bool = False) -> bool:
        """Put a chat into a folder, or back into the main list when folder_id is None. A chat the
        user placed by hand is never sorted again."""
        with self._lock:
            target = self._folder(folder_id) if folder_id else None
            if folder_id and target is None:
                return False
            for folder in self._folders:
                if session_id in folder["sessions"]:
                    folder["sessions"].remove(session_id)
            if target is not None:
                target["sessions"].append(session_id)
            if by_hand:
                self._manual[session_id] = time.time()
            self._save()
            return True

    def decide(self, session_id: str, decision: dict) -> bool:
        """Keep what sorting decided for a chat, and put it into the folder decided on, if it is in
        none and was not placed by hand meanwhile (the decision may have taken a while). True if moved."""
        with self._lock:
            self._decided[session_id] = decision
            target = self._folder(decision.get("folder"))
            moved = (target is not None and session_id not in self._manual
                     and not any(session_id in f["sessions"] for f in self._folders))
            if moved:
                target["sessions"].append(session_id)
            self._save()
            return moved

    def set_sort_since(self, when):
        """Automatic sorting is on from when on (None: off): it takes only chats begun since."""
        with self._lock:
            self._since = when
            self._save()

    def set_archived(self, session_id: str, archived: bool):
        with self._lock:
            if archived:
                self._archived[session_id] = time.time()
            else:
                self._archived.pop(session_id, None)
            self._save()

    def forget(self, session_id: str):
        with self._lock:
            for folder in self._folders:
                if session_id in folder["sessions"]:
                    folder["sessions"].remove(session_id)
            self._archived.pop(session_id, None)
            self._manual.pop(session_id, None)
            self._decided.pop(session_id, None)
            self._save()
