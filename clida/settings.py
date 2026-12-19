"""User settings (~/.clida/settings.json), and server texts in the chosen language.

SCHEMA holds every setting with its allowed values and default; nothing else gets stored. A new
setting is one entry here, one in SETTINGS in static/app.js (control and effect) and its texts
in static/i18n.js. A setting has a list of choices, or is free text of at most "text" characters
(None: not set, so its default applies).
"""

import threading

from . import STATE_DIR, storage

SETTINGS_FILE = STATE_DIR / "settings.json"
SWITCH = ("on", "off")

# What the settings' features tab switches on and off, with its default. Off holds for the server
# too: web.py refuses the feature's routes (FEATURE_ROUTES), the window hides its controls (FEATURES
# in static/app.js). Off by default is what does on its own, without a click, what costs money,
# sends data out or changes the CLI; and a new feature, as experimental, until it has proved itself.
FEATURES = {
    "startPage": "on",       # the start page's calendar, month and day (journal.py)
    "standupSummary": "on",  # "Mit Claude zusammenfassen" on the start page: claude -p, on a click
    "sortChats": "on",       # the sidebar's wand (sorting.py): claude -p for what no rule places, on a click
    "keepChats": "on",       # hard links of all transcripts in ~/.clida/archive, so the CLI's cleanup cannot take them
    "refChips": "on",        # the tickets, merge requests and Sentry issues a chat names, as chips under its header
    "gitlab": "on",          # merge requests through glab: the page, the chips' state, review and approval
    "worktrees": "on",       # a chat in a worktree of its own: new, moved there later, the worktrees page
    "commitPush": "on",      # committing and pushing from the changes view
    "fork": "on",            # a new chat from a message of the history
    "restoreFiles": "off",   # files back to before a prompt: an option of the CLI that is not documented
    "answerHelpers": "on",   # forms under Claude's last answer, buttons on code blocks
    "connectors": "on",      # the settings' connectors tab: renews and revokes tokens
}

SCHEMA = {
    "language": {"choices": ("de", "en"), "default": "de"},
    "theme": {"choices": ("system", "light", "dark", "solarized-light", "solarized-dark", "catppuccin-latte",
                          "catppuccin-mocha", "nord", "dracula", "gruvbox-dark", "tokyo-night"), "default": "system"},
    "diffColors": {"choices": ("subtle", "normal", "strong", "vivid"), "default": "normal"},
    "notifications": {"choices": ("all", "waiting", "off"), "default": "all"},
    # Chats begun from the time it is switched on go into one of the user's folders after their first
    # answer (sorting.py; Claude decides what no rule does, which costs a little). Off: only the button.
    "autoSort": {"choices": SWITCH, "default": "off"},
    # Claude keeps a working state per chat, through compactions (memory.py); for CLIs started from now on.
    "workingState": {"choices": SWITCH, "default": "on"},
    # The CLI's autoCompactWindow for the CLIs CLIDA starts: "auto", or the tokens it compacts at.
    "autoCompact": {"choices": ("auto", "100000", "150000", "200000", "300000", "500000", "1000000"), "default": "auto"},
    # What a compaction's summary is to keep, for the PreCompact hook (precompact.py reads it from
    # this file at each compaction). None: CLIDA's own, in the language set; "": none.
    "compactInstructions": {"text": 4000, "default": None},
    **{key: {"choices": SWITCH, "default": default} for key, default in FEATURES.items()},
}

_language = "de"  # what tr() answers in; read by every request thread


def tr(de: str, en: str) -> str:
    """A text for the UI (error messages, made-up titles) in the language set in the settings."""
    return en if _language == "en" else de


class Settings:
    def __init__(self):
        self._lock = threading.Lock()
        data = storage.load(SETTINGS_FILE) or {}
        self._values = {key: data[key] for key in SCHEMA if key in data and _valid(key, data[key])}  # only what was chosen
        self._apply()

    def _effective(self) -> dict:
        return {key: self._values.get(key, spec["default"]) for key, spec in SCHEMA.items()}

    def _apply(self):
        global _language
        _language = self._effective()["language"]

    def snapshot(self) -> dict:
        with self._lock:
            return self._effective()

    def update(self, changes: dict) -> dict:
        """Store the given settings; raises ValueError naming the first bad key, storing nothing."""
        for key, value in changes.items():
            if not _valid(key, value):
                raise ValueError(key)
        with self._lock:
            self._values.update(changes)
            self._apply()
            storage.save(SETTINGS_FILE, self._values)
            return self._effective()


def _valid(key, value) -> bool:
    spec = SCHEMA.get(key)
    if spec is None:
        return False
    if "text" in spec:
        return value is None or (isinstance(value, str) and len(value) <= spec["text"])
    return value in spec["choices"]
