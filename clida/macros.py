"""Prompt macros (~/.clida/macros.json): the buttons that type a prompt the user sends again and
again into a chat ("commit and push", "post", "new commits"), with the chat's merge request,
ticket or branch filled in for {mr}, {ticket}, {branch}.

Until the user saves their own list, the defaults below hold, in the language of the settings.
"""

import threading

from . import CLAUDE_HOME, STATE_DIR, storage
from .settings import tr

MACROS_FILE = STATE_DIR / "macros.json"
MAX_MACROS = 30
LABEL_MAX = 40
TEXT_MAX = 4000


def defaults() -> list:
    return [
        {"label": tr("Commit & Push", "Commit & push"), "text": tr("commit und push", "commit and push"), "send": True},
        {"label": tr("Posten", "Post"), "text": "post", "send": True},
        {"label": tr("Neue Commits", "New commits"), "text": tr("{mr} hat neue Commits, bitte erneut prüfen", "{mr} has new commits, please review again"), "send": True},
        {"label": tr("Requested changes", "Requested changes"), "text": tr("es gibt requested changes: {mr}", "there are requested changes: {mr}"), "send": True},
        {"label": tr("Merge-Konflikt", "Merge conflict"), "text": tr("resolve merge conflict: {mr}", "resolve merge conflict: {mr}"), "send": True},
        {"label": tr("Sentry-Issue", "Sentry issue"), "text": tr("nächstes Sentry-Issue: ", "next sentry issue: "), "send": False},
    ]


def default_review() -> str:
    """The prompt that starts a review from the merge requests page: the user's own review skill if
    there is the one this was made with, else the CLI's built-in /code-review."""
    if (CLAUDE_HOME / "skills" / "sherlock-holmes").is_dir():
        return "/sherlock-holmes {url}"
    return "/code-review {url}"


class Macros:
    def __init__(self):
        self._lock = threading.Lock()
        data = storage.load(MACROS_FILE) or {}
        self._list = data.get("macros") if isinstance(data.get("macros"), list) else None
        self._review = data.get("review") if isinstance(data.get("review"), str) else None

    def snapshot(self) -> dict:
        with self._lock:
            own, review = self._list, self._review
        return {"macros": own if own is not None else defaults(), "custom": own is not None,
                "review": review or default_review()}

    def _save(self):
        if self._list is None and self._review is None:
            MACROS_FILE.unlink(missing_ok=True)
        else:
            storage.save(MACROS_FILE, {"macros": self._list, "review": self._review})

    def update(self, items, review=None) -> dict:
        """Store the user's list and review prompt; None goes back to the defaults. ValueError for
        a bad entry."""
        if review is not None:
            review = str(review).strip()[:TEXT_MAX]
            if review and "{url}" not in review and "{mr}" not in review:
                raise ValueError(tr("Der Review-Befehl braucht {url} für die Adresse des Merge Requests.",
                                    "The review command needs {url} for the merge request's address."))
        if items is None:
            with self._lock:
                self._list = None
                self._review = review or None
                self._save()
            return self.snapshot()
        if not isinstance(items, list) or len(items) > MAX_MACROS:
            raise ValueError(tr("Ungültige Makroliste", "Invalid macro list"))
        clean = []
        for item in items:
            if not isinstance(item, dict):
                raise ValueError(tr("Ungültiges Makro", "Invalid macro"))
            label = " ".join(str(item.get("label") or "").split())[:LABEL_MAX]
            text = str(item.get("text") or "").strip()[:TEXT_MAX]
            if not label or not text:
                raise ValueError(tr("Jedes Makro braucht eine Beschriftung und einen Text.", "Every macro needs a label and a text."))
            clean.append({"label": label, "text": text, "send": item.get("send") is not False})
        with self._lock:
            self._list = clean
            self._review = review or None
            self._save()
        return self.snapshot()
