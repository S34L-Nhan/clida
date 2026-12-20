"""Calibration: the user reads sentences CLIDA knows, and CLIDA measures what to set.

Whisper itself cannot learn a voice from a few sentences; what can be set around it can: whether the
microphone is too quiet, too loud or noisy, how long the user pauses inside a sentence (the pause
that ends a tapped recording must be longer), which words whisper gets wrong (into the vocabulary,
kept only if they then come out right), whether the language is told right, and how exact and fast
each installed model is with this voice. The recordings stay in memory for the calibration only.

Everything here is plain computation on recordings and texts; core.py runs it, engines come from a
factory (tests give stand-ins).
"""

import difflib
import re
import time

from . import protocol as P
from . import vocabulary

# The sentences read, with their language and the terms in them (what may go into the vocabulary;
# "Datei" whisper glued to the next word once, but it is no term): developer terms, numbers, a file
# and a function name, a class, English, a sentence asking for a pause, a short one. Who calibrates
# adds their own.
SENTENCES = (
    ("de", "Bitte committe die Änderungen und erstelle einen Merge Request für den Branch feature-login.",
     ("committe", "Merge Request", "Branch", "feature-login")),
    ("de", "Der Build in der Pipeline schlägt fehl, schau dir den Stacktrace an.", ("Build", "Pipeline", "Stacktrace")),
    ("de", "Setze das Timeout auf 30 Sekunden und den Port auf 8080.", ("Timeout", "Port")),
    ("de", "Öffne die Datei settings.py und suche die Funktion load_config.", ("settings.py", "load_config")),
    ("de", "Refaktoriere die Klasse UserService und schreib dazu Unit-Tests.", ("Refaktoriere", "UserService", "Unit-Tests")),
    ("en", "Please run the tests and tell me which ones fail.", ()),
    ("de", "Erstelle ein Ticket in Jira, und dann, wenn du fertig bist, deploye auf Staging.",
     ("Ticket", "Jira", "deploye", "Staging")),
    ("de", "Ja, mach weiter.", ()),
)
PAUSE_HINT = 6  # the sentence read with a pause for thought (after "und dann"), by index

SILENCE_CHOICES = (0.8, 1.2, 2.0, 3.0)  # as settings.SCHEMA["voiceSilence"]
VOCABULARY_MAX = 500  # characters of the setting voiceVocabulary (settings.SCHEMA)
MODEL_WORDS_MIN = 40  # words read, at least, before one model is proposed over another
PAUSE_ROOM = 0.4  # seconds above the longest pause inside a sentence
QUIET_MARGIN = 12.0  # dB above the noise that still count as a pause (as core.Endpointer.MARGIN)
STOPWORDS = set("""der die das den dem des ein eine einen einem einer und oder aber auf für mit von zu im in an am
ist sind bitte dir mir du ich wir ihr sie es er dann wenn bist auch nicht noch schon nur the a an and or to of in on
for me my you your which ones please tell run""".split())


def tokens(text: str) -> list:
    """The words of a text, compared without case and punctuation: "feature-login" is two words,
    "settings.py" two, "load_config" two; digits stay as they are."""
    return [t for t in re.split(r"[^\wäöüß]+|_", text.lower()) if t]


def errors(reference: str, heard: str) -> tuple:
    """(word errors, reference words): substitutions, deletions and insertions."""
    ref, hyp = tokens(reference), tokens(heard)
    previous = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, 1):
        current = [i] + [0] * len(hyp)
        for j, h in enumerate(hyp, 1):
            current[j] = min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (r != h))
        previous = current
    return previous[-1], len(ref)


def missed_words(reference: str, heard: str, terms=None) -> list:
    """The terms of the reference, as written there, that whisper did not get: candidates for the
    vocabulary. terms: those of a fixed sentence; for the user's own, what looks like a term."""
    ref, hyp = tokens(reference), tokens(heard)
    missed = set()
    for op, i1, i2, _, _ in difflib.SequenceMatcher(None, ref, hyp, autojunk=False).get_opcodes():
        if op in ("replace", "delete"):
            missed.update(ref[i1:i2])
    candidates = list(terms) if terms is not None else [w.strip(".,!?;:") for w in reference.split()]
    out = []
    for word in candidates:
        parts = tokens(word)
        if not parts or not any(p in missed for p in parts):
            continue
        if terms is None and not looks_like_a_term(word):
            continue
        if word not in out:
            out.append(word)
    return out


def looks_like_a_term(word: str) -> bool:
    """A word of the user's own sentences worth telling whisper: a name or a technical word (with a
    digit, _ . -, a capital inside, all capitals), or a long compound noun ("Pausenerkennung").
    Whether telling it helps is checked after."""
    if re.search(r"[\d_./-]", word) or re.search(r"[a-zäöü][A-ZÄÖÜ]", word) or (word.isupper() and len(word) >= 2):
        return True
    return len(word) >= 10 and word[:1].isupper()


def pauses(levels: list) -> float:
    """The longest pause inside the speech of one recording, in seconds. levels: (bytes, dBFS)."""
    if not levels:
        return 0.0
    ordered = sorted(db for _, db in levels)
    noise = ordered[len(ordered) // 20]
    loud = [db >= max(noise + QUIET_MARGIN, -55.0) for _, db in levels]
    if True not in loud:
        return 0.0
    first, last = loud.index(True), len(loud) - 1 - loud[::-1].index(True)
    longest = run = 0.0
    for (n, _), speaking in zip(levels[first:last + 1], loud[first:last + 1]):
        run = 0.0 if speaking else run + n / P.BYTES_PER_SECOND
        longest = max(longest, run)
    return round(longest, 2)


def microphone(takes: list) -> dict:
    """How the microphone sounds over all recordings: noise, speech level, clipping."""
    levels = [db for take in takes for _, db in take["levels"]]
    if not levels:
        return {}
    ordered = sorted(levels)
    noise = ordered[len(ordered) // 20]
    speech = ordered[int(len(ordered) * 0.95)]
    total = sum(len(t["pcm"]) // 2 for t in takes) or 1
    clipped = sum(_clipped(t["pcm"]) for t in takes)
    return {"noise": round(noise, 1), "speech": round(speech, 1), "clipped": round(clipped / total, 5)}


def _clipped(pcm: bytes) -> int:
    near = (b"\xff\x7f", b"\x00\x80", b"\xfe\x7f", b"\x01\x80")  # 32767, -32768, 32766, -32767 (s16le)
    return sum(pcm[i:i + 2] in near for i in range(0, len(pcm) - 1, 2))


def microphone_advice(mic: dict) -> list:
    """What to say about it: codes the window has texts for."""
    if not mic:
        return []
    out = []
    if mic["clipped"] > 0.001:
        out.append("loud")
    if mic["speech"] < -40:
        out.append("quiet")
    if mic["speech"] - mic["noise"] < 20:
        out.append("noisy")
    return out or ["good"]


def silence_for(longest_pause: float) -> str:
    """The setting voiceSilence that does not end a recording in such a pause."""
    wanted = longest_pause + PAUSE_ROOM
    for choice in SILENCE_CHOICES:
        if choice >= wanted:
            return _choice(choice)
    return _choice(SILENCE_CHOICES[-1])


def _choice(value: float) -> str:
    return str(int(value)) if value == int(value) else str(value)


class Calibration:
    """One calibration: its sentences and the recordings of them, in memory only."""

    def __init__(self, own: list):
        self.sentences = [{"language": lang, "text": text, "terms": list(terms), "own": False, "pause": i == PAUSE_HINT}
                          for i, (lang, text, terms) in enumerate(SENTENCES)]
        self.sentences += [{"language": "auto", "text": text, "terms": None, "own": True, "pause": False}
                           for text in own if text.strip()]
        self.takes = {}  # index -> {"pcm", "levels", "seconds"}
        self.expected = 0  # the sentence the next recording is for
        self.report = None
        # The core's: its number, the window it belongs to, when it was used last, and whether it
        # ended (a measurement under way stops then).
        self.id, self.owner, self.used, self.stopped = None, None, 0.0, False

    def take(self, pcm: bytes, levels: list, index: int = None) -> int:
        """Keep a recording for a sentence (the one expected when it began: index); returns the index.
        Only the speech and a little around it is kept and measured, as a dictation is transcribed."""
        if index is None or not 0 <= index < len(self.sentences):
            index = self.expected
        from .core import speech_span  # here: the core needs this module
        start, end = speech_span(levels)
        if end - start < P.BYTES_PER_SECOND // 4:
            start, end = 0, len(pcm)
        # levels stay whole: the quiet before and after tells the room's noise (microphone()).
        self.takes[index] = {"pcm": pcm[start:end], "levels": list(levels),
                             "seconds": round((end - start) / P.BYTES_PER_SECOND, 1)}
        return index

    def done(self) -> list:
        return sorted(self.takes)

    # -- the analysis ---------------------------------------------------------------------

    def analyze(self, engine_for, models: list, values: dict, progress=lambda step, done, total: None,
                stopped=lambda: False):
        """Measure what the recordings say. engine_for(model) gives an engine (transcribe, stop).
        models: those to compare; values: the settings now. Returns the report, or None when
        stopped() said so between two recordings (the calibration was cancelled)."""
        indexes = self.done()
        if not indexes:
            raise ValueError("no recordings")
        current = values.get("voiceModel") or "small"
        order = [current] + [m for m in models if m != current]
        prompt = vocabulary.prompt(values.get("voiceVocabulary"), values.get("voiceDevWords", "on") == "on")
        runs = {}
        for model in order:
            runs[model] = self._run(engine_for, model, indexes, prompt, lambda d, m=model: progress(f"model:{m}", d, len(indexes)),
                                    stopped, values.get("voiceVocabulary"))
            if runs[model] is None:
                return None
        base = runs[current]

        # Words whisper missed with the model in use: told to it, do they come out right?
        candidates = []
        for i in indexes:
            for word in missed_words(self.sentences[i]["text"], base["heard"][i], self.sentences[i]["terms"]):
                if word not in candidates:
                    candidates.append(word)
        # What whisper is told already needs no second mention: the user's words, and the built-in ones.
        known = " ".join(vocabulary.words(values.get("voiceVocabulary"))).lower()
        if values.get("voiceDevWords", "on") == "on":
            known += " " + " ".join(vocabulary.DEVELOPER).lower()
        candidates = [w for w in candidates
                      if not re.search(r"(?<![\w-])" + re.escape(w.lower()) + r"(?![\w-])", known)]
        helped = []
        if candidates:
            extra = ", ".join(vocabulary.words(values.get("voiceVocabulary")) + candidates)
            retry = self._run(engine_for, current, indexes,
                              vocabulary.prompt(extra, values.get("voiceDevWords", "on") == "on"),
                              lambda d: progress("vocabulary", d, len(indexes)), stopped, extra)
            if retry is None:
                return None
            for word in candidates:
                parts = tokens(word)
                for i in indexes:
                    if word in self.sentences[i]["text"] and all(p in tokens(retry["heard"][i]) for p in parts) \
                            and errors(self.sentences[i]["text"], retry["heard"][i])[0] <= errors(self.sentences[i]["text"], base["heard"][i])[0]:
                        helped.append(word)
                        break
            after = retry
        else:
            after = base

        wrong_language = [i for i in indexes if self.sentences[i]["language"] != "auto"
                          and base["language"][i] != self.sentences[i]["language"]]
        longest = max(pauses(self.takes[i]["levels"]) for i in indexes)
        mic = microphone([self.takes[i] for i in indexes])
        models_report = [{"model": m, "errors": r["rate"], "per6s": r["per6s"]} for m, r in runs.items()]
        self.report = {
            "sentences": [{"index": i, "text": self.sentences[i]["text"], "heard": base["heard"][i],
                           "language": base["language"][i], "expected": self.sentences[i]["language"],
                           "errors": errors(self.sentences[i]["text"], base["heard"][i])[0]} for i in indexes],
            "models": models_report,
            "microphone": {**mic, "advice": microphone_advice(mic)},
            "pause": {"longest": longest, "current": values.get("voiceSilence") or "1.2", "proposed": silence_for(longest),
                      "beyond": longest + PAUSE_ROOM > SILENCE_CHOICES[-1]},  # even the longest setting ends such a pause
            "vocabulary": {"tried": candidates, "helped": helped, "errors_before": base["rate"],
                           "errors_after": round(_rate(after, indexes, self.sentences), 3) if candidates else base["rate"]},
            "language": {"wrong": wrong_language, "current": values.get("voiceLanguage") or "auto"},
            "proposals": [],
        }
        self.report["proposals"] = proposals(self.report, values)
        return self.report

    def _run(self, engine_for, model: str, indexes: list, prompt: str, step, stopped=lambda: False, words=""):
        """One model over all recordings; None if stopped() before one of them. words: the user's
        words told to whisper, whose terms are put right as in a dictation."""
        engine = engine_for(model)
        heard, language, seconds, audio = {}, {}, 0.0, 0.0
        try:
            for n, i in enumerate(indexes):
                if stopped():
                    return None
                take = self.takes[i]
                began = time.monotonic()
                result = engine.transcribe(take["pcm"], "auto", prompt)
                seconds += time.monotonic() - began
                audio += take["seconds"]
                language[i] = result.get("language")
                # As the user would get it: after the rules (a loop of a large model is gone then).
                from . import cleanup  # here: cleanup needs the core, which needs this module
                heard[i] = vocabulary.fix_terms(cleanup.rules((result.get("text") or "").strip(), language[i] or "de"), words)
                step(n + 1)
        finally:
            engine.stop()
        run = {"heard": heard, "language": language, "per6s": round(seconds / max(audio, 0.1) * 6, 2)}
        run["rate"] = round(_rate(run, indexes, self.sentences), 3)
        return run


def _rate(run: dict, indexes: list, sentences: list) -> float:
    wrong = words = 0
    for i in indexes:
        e, n = errors(sentences[i]["text"], run["heard"][i])
        wrong, words = wrong + e, words + n
    return wrong / max(words, 1)


def proposals(report: dict, values: dict) -> list:
    """What to change, each with the setting, its value and whether it is ticked at first."""
    out = []
    pause = report["pause"]
    if pause["proposed"] != pause["current"]:
        out.append({"key": "voiceSilence", "value": pause["proposed"], "ticked": True, "why": "pause"})
    helped = report["vocabulary"]["helped"]
    if helped:
        words = vocabulary.words(values.get("voiceVocabulary"))
        added = []
        for word in helped:  # as many as the setting holds
            if len(", ".join(words + added + [word])) <= VOCABULARY_MAX:
                added.append(word)
        if added:
            out.append({"key": "voiceVocabulary", "value": ", ".join(words + added), "add": added, "ticked": True,
                        "why": "vocabulary"})
    current = values.get("voiceModel") or "small"
    models = {m["model"]: m for m in report["models"]}
    best = min(report["models"], key=lambda m: (m["errors"], m["per6s"]))
    read = sum(len(tokens(s["text"])) for s in report["sentences"])
    # A few sentences say little: with 30 words, two make 6.7 points. Proposed only on enough words.
    if best["model"] != current and models[current]["errors"] - best["errors"] >= 0.05 and read >= MODEL_WORDS_MIN:
        # Clearly more exact: proposed, but ticked only when not much slower.
        out.append({"key": "voiceModel", "value": best["model"], "ticked": best["per6s"] <= 4.5, "why": "model"})
    # German told as English: fixed German helps (not ticked: English dictation would suffer). English
    # told as German (short English sentences often are) is only reported: fixed German would not help.
    wrong = report["language"]["wrong"]
    expected = {s["index"]: s["expected"] for s in report["sentences"]}
    if wrong and report["language"]["current"] == "auto" and all(expected.get(i) == "de" for i in wrong):
        out.append({"key": "voiceLanguage", "value": "de", "ticked": False, "why": "language"})
    return out


def own_sentences(text) -> list:
    """The user's own sentences from the setting: one a line."""
    return [line.strip() for line in (text or "").splitlines() if line.strip()][:20]

