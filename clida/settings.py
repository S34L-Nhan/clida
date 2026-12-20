"""User settings (~/.clida/settings.json), and server texts in the chosen language.

SCHEMA holds every setting with its allowed values and default. A new setting is one entry here,
one in SETTINGS in static/app.js (control and effect) and its texts in static/i18n.js; a new
feature is one entry in FEATURES (see docs/development.md, "Adding a feature"). A setting has a list of
choices, or is free text of at most "text" characters (None: not set, so its default applies).

What else the file holds stays in it: settings of another version of CLIDA (`clida main` and
`clida dev` switch between them) and values this one cannot use, which it names in the log.
"""

import sys
import threading

from . import STATE_DIR, storage
from .voice.protocol import valid_hotkey

SETTINGS_FILE = STATE_DIR / "settings.json"
SWITCH = ("on", "off")
TEXT_MAX = 4000  # characters of the summary's instructions; precompact.py checks the same

# The switches of the settings' features tab, in its order and groups; the window gets this table
# from GET /api/settings. Off holds for the server too: web.py refuses a feature's routes
# (FEATURE_ROUTES), work it does on its own asks effective(), and the window hides the feature's
# controls (class f-<name>, see app.css). Off by default is what does something on its own, without
# a click, that costs money, sends data out or changes the CLI, and a new feature, marked
# experimental, until it has proved itself; the working state is on, the one exception (docs/settings.md).
# requires: a feature that does nothing without another is off in effect while that one is off.
FEATURES = {
    # The start page's calendar, month and day (journal.py), and Claude's summary of a day on a click.
    "startPage": {"default": "on", "group": "overview"},
    "standupSummary": {"default": "on", "group": "overview", "requires": "startPage"},
    # The sidebar's wand (sorting.py; claude -p for what no rule places, on a click), and the same
    # for each new chat on its own after its first answer.
    "sortChats": {"default": "on", "group": "folders"},
    "autoSort": {"default": "off", "group": "folders", "requires": "sortChats"},
    # Claude keeps a working state per chat, through compactions (memory.py); for CLIs started from now on.
    "workingState": {"default": "on", "group": "chats"},
    # Hard links of all transcripts in ~/.clida/archive, so the CLI's cleanup cannot take them.
    "keepChats": {"default": "on", "group": "chats"},
    # Forms under Claude's last answer, buttons on code blocks.
    "answerHelpers": {"default": "on", "group": "chats"},
    # A new chat from a message of the history.
    "fork": {"default": "on", "group": "chats"},
    # Files back to before a prompt: an option of the CLI that is not documented.
    "restoreFiles": {"default": "off", "group": "chats", "experimental": True},
    # The tickets, merge requests and Sentry issues a chat names, as chips under its header.
    "refChips": {"default": "on", "group": "git"},
    # Merge requests through glab: the page, the chips' state (asked without a click), review, approval.
    "gitlab": {"default": "off", "group": "git"},
    # A chat in a worktree of its own: new, moved there later, the worktrees page.
    "worktrees": {"default": "on", "group": "git"},
    # Committing and pushing from the changes view.
    "commitPush": {"default": "on", "group": "git"},
    # The connectors tab's renewing and signing in; revoking stays, also while this is off.
    "connectors": {"default": "on", "group": "git"},
    # Dictating to a chat: a hotkey or the window's button, the host bridge records, whisper.cpp
    # transcribes on this machine, a preview to check (clida/voice). Smoothing by Claude costs money.
    "voice": {"default": "off", "group": "chats", "experimental": True},
    "voiceCleanup": {"default": "off", "group": "chats", "requires": "voice", "experimental": True},
}

SCHEMA = {
    "language": {"choices": ("de", "en"), "default": "de"},
    "theme": {"choices": ("system", "light", "dark", "solarized-light", "solarized-dark", "catppuccin-latte",
                          "catppuccin-mocha", "nord", "dracula", "gruvbox-dark", "tokyo-night"), "default": "system"},
    "diffColors": {"choices": ("subtle", "normal", "strong", "vivid"), "default": "normal"},
    "notifications": {"choices": ("all", "waiting", "off"), "default": "all"},
    # The CLI's autoCompactWindow for the CLIs CLIDA starts: "auto", or the tokens it compacts at.
    "autoCompact": {"choices": ("auto", "100000", "150000", "200000", "300000", "500000", "1000000"), "default": "auto"},
    # What a compaction's summary is to keep, for the PreCompact hook (precompact.py reads it from
    # this file at each compaction). None: CLIDA's own, in the language set; "": none.
    "compactInstructions": {"text": TEXT_MAX, "default": None},
    # Voice input (clida/voice): the host bridge's hotkey (None: HOTKEY_DEFAULT); held, toggled, or
    # tapped and ended by a pause of voiceSilence seconds ("auto"); what happens after it (a preview,
    # one that sends by itself after a countdown, or sending at once); the language whisper listens
    # for (auto: German or English), its model, words it should know, the microphone (None: the
    # system's default).
    "voiceHotkey": {"text": 40, "default": None, "check": valid_hotkey},
    "voiceMode": {"choices": ("auto", "hold", "toggle"), "default": "auto"},
    "voiceSilence": {"choices": ("0.8", "1.2", "2", "3"), "default": "1.2"},
    "voiceSend": {"choices": ("preview", "countdown", "direct"), "default": "preview"},
    "voiceLanguage": {"choices": ("auto", "de", "en"), "default": "auto"},
    "voiceModel": {"choices": ("small", "medium", "turbo"), "default": "small"},  # engine.MODELS
    "voiceVocabulary": {"text": 500, "default": None},
    "voiceDevWords": {"choices": ("on", "off"), "default": "on"},  # vocabulary.DEVELOPER before the user's words
    "voiceOwnSentences": {"text": 2000, "default": None},  # the calibration's sentences of the user's, one a line
    "voiceMicrophone": {"text": 200, "default": None},
}
assert not set(SCHEMA) & set(FEATURES), "a feature must not have the name of another setting"
SCHEMA.update({key: {"choices": SWITCH, "default": spec["default"]} for key, spec in FEATURES.items()})


def blocked_by(values: dict, name: str):
    """What keeps a feature from working: itself switched off, or a feature it requires; None if it works."""
    if values.get(name) != "on":
        return name
    required = FEATURES[name].get("requires")
    return blocked_by(values, required) if required else None


def effective(values: dict, name: str) -> bool:
    """Whether a feature works: switched on, and so is what it requires."""
    return blocked_by(values, name) is None


def switched_off(values: dict) -> list:
    """The features that do not work with these settings: switched off, or one they require is."""
    return [name for name in FEATURES if not effective(values, name)]


def feature_table() -> list:
    """FEATURES for the window: each feature with its default, group, and what it requires."""
    return [{"key": key, "default": spec["default"], "group": spec["group"], "requires": spec.get("requires"),
             "experimental": bool(spec.get("experimental"))} for key, spec in FEATURES.items()]


_language = "de"  # what tr() answers in; read by every request thread


def tr(de: str, en: str) -> str:
    """A text for the UI (error messages, made-up titles) in the language set in the settings."""
    return en if _language == "en" else de


class Settings:
    def __init__(self):
        self._lock = threading.Lock()
        data = storage.load(SETTINGS_FILE) or {}
        self._values = {key: value for key, value in data.items() if key in SCHEMA and _valid(key, value)}  # only what was chosen
        # Written back as they are: another version's settings, and values not valid here.
        self._others = {key: value for key, value in data.items() if key not in self._values}
        bad = sorted(key for key in self._others if key in SCHEMA)
        if bad:
            print(f"clida: {SETTINGS_FILE} holds values it cannot use, the defaults apply: {', '.join(bad)}",
                  file=sys.stderr, flush=True)
        self.revision = 0  # counts the changes since the start: a window that saw another loads them anew
        self._apply()

    def _effective(self) -> dict:
        return {key: self._values.get(key, spec["default"]) for key, spec in SCHEMA.items()}

    def _apply(self):
        global _language
        _language = self._effective()["language"]

    def snapshot(self) -> dict:
        with self._lock:
            return self._effective()

    def revisioned(self) -> tuple:
        """The settings and their revision, taken together: a window that got both may trust them."""
        with self._lock:
            return self._effective(), self.revision

    def chosen(self, key: str) -> bool:
        """Whether the user set it, rather than leaving it to the default."""
        with self._lock:
            return key in self._values

    def update(self, changes: dict) -> dict:
        """Store the given settings, then use them. Raises ValueError naming the first bad key, or
        OSError when the file cannot be written: either way nothing is stored and nothing changes."""
        for key, value in changes.items():
            if not _valid(key, value):
                raise ValueError(key)
        with self._lock:
            values = {**self._values, **changes}
            others = {key: value for key, value in self._others.items() if key not in changes}
            storage.save(SETTINGS_FILE, {**others, **values})
            self._values, self._others = values, others
            self.revision += 1
            self._apply()
            return self._effective()


def _valid(key, value) -> bool:
    spec = SCHEMA.get(key)
    if spec is None:
        return False
    if "text" in spec:
        return value is None or (isinstance(value, str) and len(value) <= spec["text"]
                                 and spec.get("check", lambda _: True)(value))
    return value in spec["choices"]
