"""User settings (~/.clida/settings.json), and server texts in the chosen language.

SCHEMA holds every setting with its allowed values and default. A new setting is one entry here,
one in SETTINGS in static/app.js (control and effect) and its texts in static/i18n.js.

What else the file holds stays in it: settings of another version of CLIDA (`clida main` and
`clida dev` switch between them, and dev has more) and values this one cannot use.
"""

import threading

from . import STATE_DIR, storage

SETTINGS_FILE = STATE_DIR / "settings.json"
SCHEMA = {
    "language": {"choices": ("de", "en"), "default": "de"},
    "theme": {"choices": ("system", "light", "dark", "solarized-light", "solarized-dark", "catppuccin-latte",
                          "catppuccin-mocha", "nord", "dracula", "gruvbox-dark", "tokyo-night"), "default": "system"},
    "diffColors": {"choices": ("subtle", "normal", "strong", "vivid"), "default": "normal"},
    "notifications": {"choices": ("all", "waiting", "off"), "default": "all"},
}

_language = "de"  # what tr() answers in; read by every request thread


def tr(de: str, en: str) -> str:
    """A text for the UI (error messages, made-up titles) in the language set in the settings."""
    return en if _language == "en" else de


class Settings:
    def __init__(self):
        self._lock = threading.Lock()
        data = storage.load(SETTINGS_FILE) or {}
        self._values = {key: data[key] for key in SCHEMA if _valid(key, data.get(key))}  # only what was chosen
        # Written back as they are: another version's settings, and values not valid here.
        self._others = {key: value for key, value in data.items() if key not in self._values}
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
            self._apply()
            return self._effective()


def _valid(key, value) -> bool:
    return key in SCHEMA and value in SCHEMA[key]["choices"]
