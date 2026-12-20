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


# -- putting the user's terms right -------------------------------------------------------------
# The prompt only biases whisper: a term the speaker says a little differently still comes out a
# letter off ("VoiceCorr", "VoiceCor" for VoiceCore), or in two words ("Voice Core"). Such a near
# miss is put right after the rules, for the user's distinctive terms only.

TERM_LENGTH = 6  # a shorter term is one letter from too much (CMake: make)
_CAMEL = re.compile(r"[a-zäöü][A-ZÄÖÜ]|^[A-ZÄÖÜ]{2,}[a-zäöü]")
_TOKEN = re.compile(r"\w(?:[\w.]*\w)?")  # a word, a file name (settings.py), an identifier (parse_config)


def terms(user_words) -> list:
    """The user's words that look like no ordinary word: in camel case (VoiceCore, NewEye) or with
    a dot, an underscore or a digit (settings.py, parse_config), at least TERM_LENGTH long and of
    one piece (no space, no hyphen). An ordinary word one letter from another is a word of its own
    (Commit, Commits; Refaktoriere, Refaktoriert), and so is a capital acronym (WMS, CMS)."""
    found = []
    for word in words(user_words):
        if (len(word) >= TERM_LENGTH and not re.search(r"[\s\-]", word)
                and (_CAMEL.search(word) or re.search(r"[._\d]", word))
                and word.lower() not in {w.lower() for w in found}):
            found.append(word)
    return found


def _one_off(a: str, b: str) -> bool:
    """Whether a and b, case aside, differ by one letter: one changed, missing or extra, or two
    next to each other swapped. Their digits must be the same (config1.py is not config2.py)."""
    a, b = a.lower(), b.lower()
    if a == b:
        return True
    if re.sub(r"\D", "", a) != re.sub(r"\D", "", b) or abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        diff = [i for i in range(len(a)) if a[i] != b[i]]
        return len(diff) == 1 or (len(diff) == 2 and diff[1] == diff[0] + 1
                                  and a[diff[0]] == b[diff[1]] and a[diff[1]] == b[diff[0]])
    short, long = sorted((a, b), key=len)
    return any(long[:i] + long[i + 1:] == short for i in range(len(long)))


def _term_for(heard: str, targets: list, known: set, split: int = 0):
    """The term heard is (nearly), or None. split: heard was two words, the first this long; only
    where the term has a hump there ("Voice Core", not "Voi Cecore")."""
    candidates = [t for t in targets if not split or (split < len(t) and t[split].isupper())]
    for term in candidates:
        if heard.lower() == term.lower():
            return term
    if heard.lower() in known:
        return None  # another of the user's words, as it is
    for term in candidates:
        if len(heard) > len(term) and heard.lower().startswith(term.lower()):
            continue  # the term with an ending (des VoiceCores): kept as said
        if _one_off(heard, term):
            return term
    return None


def fix_terms(text: str, user_words) -> str:
    """text with the user's terms (terms()) put right where whisper got one a letter off or wrote it
    in two words: "VoiceCorr", "voicecore", "Voice Core" and "Voice-Core" become VoiceCore, and
    "NewEy-Mikrofon" NewEye-Mikrofon."""
    targets = terms(user_words)
    if not targets or not text:
        return text
    known = {w.lower() for w in words(user_words)}
    tokens = list(_TOKEN.finditer(text))
    out, at, i = [], 0, 0
    while i < len(tokens):
        token, found, end, step = tokens[i], None, tokens[i].end(), 1
        if i + 1 < len(tokens):  # two words whisper heard apart: "Voice Core", "Voice-Core"
            following = tokens[i + 1]
            gap = text[token.end():following.start()]
            if gap == "-" or (gap == " " and following.group()[:1].isupper()):
                found = _term_for(token.group() + following.group(), targets, known, split=len(token.group()))
                if found:
                    end, step = following.end(), 2
        if not found:
            found = _term_for(token.group(), targets, known)
        if found and text[token.start():end] != found:
            out += [text[at:token.start()], found]
            at = end
        i += step
    out.append(text[at:])
    return "".join(out)
