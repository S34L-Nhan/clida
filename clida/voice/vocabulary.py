"""What whisper is told to expect: a few built-in sentences with developer terms, then the user's own
words.

whisper takes them as its initial prompt, which biases it towards these spellings ("Build", not
"Bild"; "Stacktrace", not "Stockdrese"). It also imitates the prompt's form: a long list of terms
made it write lists ("Refaktorieren, Bugend, Depeloyen, Staging,"), so the built-in terms stand in
plain sentences. And it reads the prompt as the start of the text: one ending without a full stop
made it go on in lower case ("refaktoriere das …"), so the user's words end with one.

whisper keeps at most 224 tokens of a prompt, the last ones: the user's words come last, and the
built-in sentences give way first when the whole is too long.
"""

import re

# German, as most dictation here is; English dictation keeps its spelling with it (tested).
DEVELOPER = (
    "Ich committe die Änderungen, pushe den Branch und erstelle einen Merge Request auf GitLab.",
    "Der Build in der Pipeline schlägt fehl, im Stacktrace steht eine Exception.",
    "Wir refaktorieren das Backend und deployen das Release mit Docker auf Staging.",
    "Das Ticket in Jira betrifft die API, den Endpoint und die Config in JSON und YAML.",
    "Claude Code läuft in CLIDA unter WSL.",
)
BUDGET = 700  # characters of the whole: about 200 tokens, below whisper's 224


def words(text) -> list:
    """The words of the setting: separated by commas or new lines."""
    return [w.strip() for w in re.split(r"[,\n]", text or "") if w.strip()]


def prompt(user_words, built_in: bool = True) -> str:
    """The prompt for whisper: the built-in sentences (if built_in), then the user's words, each
    once, ending with a full stop."""
    mine = []
    for word in words(user_words):
        if word.lower() not in {w.lower() for w in mine}:
            mine.append(word)
    tail = ", ".join(mine)
    if tail and tail[-1] not in ".!?":
        tail += "."
    base = list(DEVELOPER) if built_in else []
    while base and len(" ".join(base + [tail]).strip()) > BUDGET:
        base.pop(0)  # whisper would drop the first ones anyway; the user's words stay
    return " ".join(base + [tail]).strip()
