"""The calibration: word errors, what whisper missed, pauses and the microphone from the levels,
the comparison of models and the check of vocabulary, what it proposes, and the core's mode for it.
Engines are stand-ins that answer per sentence, model and prompt."""

import math
import struct
import unittest

from clida.voice import calibrate as K
from clida.voice import core as C
from clida.voice import protocol as P
from tests.test_voice_core import Base, Engine as CoreEngine, QUIET, SPEECH, tone

FRAME = P.BYTES_PER_SECOND // 10


class Words(unittest.TestCase):
    def test_tokens(self):
        self.assertEqual(K.tokens("Merge Request für feature-login, settings.py und load_config."),
                         ["merge", "request", "für", "feature", "login", "settings", "py", "und", "load", "config"])

    def test_errors(self):
        self.assertEqual(K.errors("Setze das Timeout auf 30", "Setze das Timeout auf 30."), (0, 5))
        self.assertEqual(K.errors("Setze das Timeout auf 30", "Setze das Teamout auf 30"), (1, 5))
        self.assertEqual(K.errors("Ja, mach weiter", "Ja mach bitte weiter"), (1, 3), "one inserted")
        self.assertEqual(K.errors("Ja, mach weiter", "Ja"), (2, 3), "two missing")

    def test_missed_words(self):
        reference = K.SENTENCES[0][1]
        heard = "Bitte kommen Mitte die Änderungen und erstelle einen Merch-Request für den Branch Feature Login."
        self.assertEqual(K.missed_words(reference, heard, K.SENTENCES[0][2]), ["committe", "Merge Request"])
        self.assertEqual(K.missed_words("Öffne die Datei settings.py", "Öffne die Dateisettings.py", ("settings.py",)),
                         ["settings.py"], "a fixed sentence: only its terms, not the word whisper glued to one (Datei)")
        # The user's own sentences: what looks like a term.
        self.assertEqual(K.missed_words("Die Datei ist da.", "Datei ist da."), [], "common words are no vocabulary")
        self.assertEqual(K.missed_words("Suche load_config.", "Suche Load Konfik."), ["load_config"])
        self.assertEqual(K.missed_words("Prüfe die Pausenerkennung im VoiceCore", "Prüfe die Partnerkennung im Voicecore"),
                         ["Pausenerkennung"], "case does not count: Voicecore is no error")

    def test_looks_like_a_term(self):
        for word in ("load_config", "settings.py", "WMS-1234", "VoiceCore", "API", "Pausenerkennung"):
            self.assertTrue(K.looks_like_a_term(word), word)
        for word in ("Datei", "bitte", "Haus", "fertig"):
            self.assertFalse(K.looks_like_a_term(word), word)


def levels(*parts):
    """(bytes, dBFS) frames of 100 ms: ("s", n) speech, ("q", n) quiet."""
    out = []
    for kind, n in parts:
        out += [(FRAME, -25.0 if kind == "s" else -70.0)] * n
    return out


class Sound(unittest.TestCase):
    def test_longest_pause_inside_speech(self):
        self.assertEqual(K.pauses(levels(("q", 10), ("s", 10), ("q", 7), ("s", 5), ("q", 3), ("s", 4), ("q", 20))), 0.7,
                         "the quiet before and after the speech does not count")
        self.assertEqual(K.pauses(levels(("q", 10))), 0.0)
        self.assertEqual(K.pauses([]), 0.0)

    def test_silence_for(self):
        self.assertEqual(K.silence_for(0.3), "0.8")
        self.assertEqual(K.silence_for(0.7), "1.2")
        self.assertEqual(K.silence_for(1.1), "2")
        self.assertEqual(K.silence_for(5.0), "3")

    def test_microphone(self):
        good = {"pcm": tone(1.0, 8000), "levels": levels(("q", 5), ("s", 10))}
        mic = K.microphone([good])
        self.assertEqual((mic["noise"], mic["speech"], mic["clipped"]), (-70.0, -25.0, 0.0))
        self.assertEqual(K.microphone_advice(mic), ["good"])
        loud = {"pcm": struct.pack("<4h", 32767, -32768, 32767, -32768), "levels": levels(("s", 1))}
        self.assertIn("loud", K.microphone_advice(K.microphone([loud])))
        self.assertIn("quiet", K.microphone_advice({"noise": -80, "speech": -45, "clipped": 0}))
        self.assertIn("noisy", K.microphone_advice({"noise": -40, "speech": -25, "clipped": 0}))


class Stand:
    """An engine for one model: what it hears depends on the sentence (the first byte of the PCM
    says which), the model, and whether the prompt names the word."""

    def __init__(self, model, wrong=None, language=None):
        self.model, self.wrong, self.language, self.stopped = model, wrong or {}, language or {}, False

    def transcribe(self, pcm, language, prompt):
        index = pcm[0]
        text = K.SENTENCES[index][1] if index < len(K.SENTENCES) else "Mein eigener Satz mit WMS."
        for right, heard in self.wrong.items():
            if right not in prompt:
                text = text.replace(right, heard)
        return {"text": text, "language": self.language.get(index, K.SENTENCES[index][0] if index < len(K.SENTENCES) else "de")}

    def stop(self):
        self.stopped = True


class Analysis(unittest.TestCase):
    def calibration(self, own=()):
        cal = K.Calibration(list(own))
        for i in range(len(cal.sentences)):
            cal.expected = i
            pause = ("q", 7) if i == K.PAUSE_HINT else ("q", 3)  # a pause of 0.7 s while thinking
            cal.take(bytes([i]) * 3200 * 4, levels(("q", 5), ("s", 10), pause, ("s", 10), ("q", 20)))
        return cal

    def test_report_and_proposals(self):
        engines = []

        def engine_for(model):
            wrong = {"small": {"committe": "kommen Mitte", "Stacktrace": "Stockdrese", "Build": "Bild",
                               "Timeout": "Teamout", "Staging": "Steaching"}, "turbo": {}}[model]
            engines.append(Stand(model, wrong))
            return engines[-1]
        values = {"voiceModel": "small", "voiceVocabulary": "WMS", "voiceDevWords": "off", "voiceSilence": "2",
                  "voiceLanguage": "auto"}
        progress = []
        report = self.calibration().analyze(engine_for, ["small", "turbo"], values, lambda *a: progress.append(a))
        self.assertTrue(all(e.stopped for e in engines), "every engine let go of its model")
        models = {m["model"]: m for m in report["models"]}
        self.assertGreater(models["small"]["errors"], models["turbo"]["errors"])
        self.assertEqual(models["turbo"]["errors"], 0)
        self.assertEqual(report["vocabulary"]["tried"], ["committe", "Build", "Stacktrace", "Timeout", "Staging"])
        self.assertEqual(report["vocabulary"]["helped"], ["committe", "Build", "Stacktrace", "Timeout", "Staging"])
        self.assertEqual(report["vocabulary"]["errors_after"], 0)
        self.assertEqual(report["pause"]["longest"], 0.7)
        self.assertEqual(report["pause"]["proposed"], "1.2")
        self.assertEqual(report["language"]["wrong"], [])
        keys = {p["key"]: p for p in report["proposals"]}
        self.assertEqual(keys["voiceSilence"]["value"], "1.2")
        self.assertEqual(keys["voiceVocabulary"]["value"], "WMS, committe, Build, Stacktrace, Timeout, Staging")
        self.assertEqual((keys["voiceModel"]["value"], keys["voiceModel"]["ticked"]), ("turbo", True))
        self.assertNotIn("voiceLanguage", keys)
        self.assertIn(("model:turbo", len(K.SENTENCES), len(K.SENTENCES)), progress)
        self.assertIn(("vocabulary", 1, len(K.SENTENCES)), progress)

    def test_a_close_model_is_no_reason_to_change(self):
        wrong = {"small": {"Stacktrace": "Stockdrese"}, "turbo": {}}
        report = self.calibration().analyze(lambda m: Stand(m, wrong[m]), ["small", "turbo"], {"voiceModel": "small"})
        self.assertNotIn("voiceModel", {p["key"] for p in report["proposals"]}, "a few words less wrong: the vocabulary does that")

    def test_words_that_do_not_help_are_not_proposed(self):
        def engine_for(model):
            return Stand(model, {"UserService": "Juser-Service"} if "UserService" else {})
        stubborn = Stand("small", {"UserService": "Juser-Service"})
        stubborn.transcribe = lambda pcm, language, prompt, s=stubborn: {
            "text": K.SENTENCES[pcm[0]][1].replace("UserService", "Juser-Service"), "language": K.SENTENCES[pcm[0]][0]}
        report = self.calibration().analyze(lambda m: stubborn, ["small"], {"voiceModel": "small"})
        self.assertEqual(report["vocabulary"]["tried"], ["UserService"])
        self.assertEqual(report["vocabulary"]["helped"], [], "told, and still wrong: not kept")
        self.assertNotIn("voiceVocabulary", {p["key"] for p in report["proposals"]})

    def test_english_told_as_german_is_only_reported(self):
        report = self.calibration().analyze(lambda m: Stand(m, language={5: "de"}), ["small"],
                                            {"voiceModel": "small", "voiceLanguage": "auto"})
        self.assertEqual(report["language"]["wrong"], [5])
        self.assertNotIn("voiceLanguage", {p["key"] for p in report["proposals"]}, "fixed German would not help English")

    def test_words_whisper_is_told_already_are_not_proposed(self):
        wrong = {"small": {"Stacktrace": "Stockdrese", "UserService": "Juser-Service"}}
        stand = Stand("small", wrong["small"])
        stand.transcribe = lambda pcm, language, prompt: {
            "text": K.SENTENCES[pcm[0]][1].replace("Stacktrace", "Stockdrese").replace("UserService", "Juser-Service"),
            "language": K.SENTENCES[pcm[0]][0]}
        report = self.calibration().analyze(lambda m: stand, ["small"], {"voiceModel": "small", "voiceDevWords": "on",
                                                                          "voiceVocabulary": "userservice"})
        self.assertEqual(report["vocabulary"]["tried"], [], "Stacktrace is a built-in term, UserService the user's")

    def test_language_told_wrong(self):
        report = self.calibration().analyze(lambda m: Stand(m, language={1: "en", 2: "en"}), ["small"],
                                            {"voiceModel": "small", "voiceLanguage": "auto"})
        self.assertEqual(report["language"]["wrong"], [1, 2])
        proposal = [p for p in report["proposals"] if p["key"] == "voiceLanguage"][0]
        self.assertEqual((proposal["value"], proposal["ticked"]), ("de", False), "proposed, not ticked: English dictation too")

    def test_own_sentences(self):
        cal = self.calibration(own=["Mein eigener Satz mit WMS.", " ", "x" * 10])
        self.assertEqual(len(cal.sentences), len(K.SENTENCES) + 2, "blank lines are none")
        self.assertTrue(cal.sentences[-1]["own"])
        report = cal.analyze(lambda m: Stand(m), ["small"], {"voiceModel": "small"})
        self.assertNotIn(len(K.SENTENCES), report["language"]["wrong"], "an own sentence's language is not known")
        self.assertEqual(K.own_sentences("eins\n\n zwei \n"), ["eins", "zwei"])

    def test_nothing_recorded(self):
        with self.assertRaises(ValueError):
            K.Calibration([]).analyze(lambda m: Stand(m), ["small"], {})


class Engine(CoreEngine):
    def models(self):
        return [{"name": "small", "installed": True, "size": 1}, {"name": "medium", "installed": False, "size": 2},
                {"name": "turbo", "installed": True, "size": 3}]


class Mode(Base):
    """The core while calibrating: recordings go to the calibration, not to the preview."""

    def setUp(self):
        super().setUp()
        self.engine = Engine(text="So gehört.")
        self.core._engine = self.engine
        self.made = []
        self.core._engine_for = lambda model: self.made.append(model) or Stand(model)
        self.downloads = []
        self.core._download = lambda model, progress: (self.downloads.append(model), progress(1, 2), progress(2, 2))

    def test_recordings_go_to_the_calibration(self):
        self.core.calib_start(["Eigener Satz."])
        state = self.of("calib.state")[-1]
        self.assertEqual((state["active"], len(state["sentences"]), state["expected"]), (True, len(K.SENTENCES) + 1, 0))
        self.assertEqual([m["name"] for m in state["models"] if m["installed"]], ["small", "turbo"])
        self.record(1.0)
        take = self.of("calib.take")[-1]
        self.assertEqual((take["index"], take["heard"]), (0, "So gehört."))
        self.assertEqual(self.of("result"), [], "no preview while calibrating")
        self.core.calib_expect(5)
        self.record(1.0)
        self.assertEqual(self.of("calib.take")[-1]["index"], 5)
        self.assertEqual(self.core._calibration.done(), [0, 5])

    def test_cancel_and_back_to_dictating(self):
        self.core.calib_start([])
        self.core.calib_cancel()
        self.assertEqual(self.of("calib.state")[-1], {"type": "calib.state", "active": False, "calib": 1})
        self.record(1.0)
        self.assertEqual(len(self.of("result")), 1)

    def test_tapped_recordings_end_late_while_calibrating(self):
        self.values.update(voiceMode="auto", voiceSilence="0.8")
        self.core.calib_start([])
        self.core.hotkey("down")
        uid = self.link.sent[-1]["id"]
        for seq, chunk in enumerate([SPEECH] * 5 + [QUIET] * 20):
            self.clock.now += 0.1
            self.core.audio(self.link, uid, seq, chunk)
        self.assertEqual(self.phase(), "recording", "a 2 s pause does not end it: the pauses are measured")

    def test_analyze(self):
        self.core.calib_start([])
        for i in range(3):
            self.core.calib_expect(i)
            self.core._calibration.take(bytes([i]) * 6400, [(3200, -70.0), (3200, -25.0)])
        self.core.calib_analyze(["turbo", "medium", "nonsense"])
        report = self.of("calib.report")[-1]["report"]
        self.assertEqual([m["model"] for m in report["models"]], ["small", "turbo"], "the one in use, then the installed ones asked for")
        self.assertEqual(self.made, ["small", "turbo"])
        self.assertTrue(self.of("calib.progress"))

    def test_analyze_without_recordings(self):
        self.core.calib_start([])
        self.core.calib_analyze(["small"])
        self.assertEqual(self.of("calib.error")[-1]["code"], "nothing")

    def test_download(self):
        self.core.calib_start([])
        self.core.calib_download("medium")
        self.assertEqual(self.downloads, ["medium"])
        self.assertEqual([e["got"] for e in self.of("calib.download")], [1, 2])
        self.core.calib_download("../../etc")
        self.assertEqual(self.downloads, ["medium"], "only the models there are")

    # -- who it belongs to, and where a recording goes (the review's V-01, V-02, V-16, V-17) ------

    def window(self):
        events = []
        return self.core.subscribe(events.append), events

    def test_it_ends_with_its_window(self):
        window, events = self.window()
        self.core.calib_start([], window)
        self.assertEqual(self.core.snapshot()["calibrating"], 1)
        self.core.unsubscribe(window)  # reloaded, closed, crashed: no close event of the dialog comes
        self.assertIsNone(self.core.snapshot()["calibrating"])
        self.record(1.0)
        self.assertEqual(len(self.of("result")), 1, "dictating works again")

    def test_its_events_go_to_its_window_only(self):
        window, events = self.window()
        other, others = self.window()
        self.core.calib_start([], window)
        self.assertEqual([e["calib"] for e in events if e["type"] == "calib.state"], [1])
        self.assertEqual([e for e in others if e["type"].startswith("calib.")], [])
        self.core.calib_cancel(other)  # another window cannot end it
        self.assertEqual(self.core.snapshot()["calibrating"], 1)
        self.core.calib_cancel(window)
        self.assertIsNone(self.core.snapshot()["calibrating"])

    def test_cancelled_while_recording_is_no_dictation(self):
        self.values["voiceSend"] = "direct"
        self.core.calib_start([])
        self.core.hotkey("down")
        uid = self.link.sent[-1]["id"]
        self.core.audio(self.link, uid, 0, tone(0.5))
        self.core.calib_cancel()
        self.assertEqual(self.link.sent[-1], {"type": "rec.cancel", "id": uid}, "the recording for it ends")
        self.core.rec_ended(self.link, uid, 1)
        self.assertEqual(self.of("result"), [], "its sentence never goes to the chat")
        self.assertEqual(self.phase(), "idle")

    def test_a_dictation_under_way_is_not_taken(self):
        self.core.hotkey("down")
        uid = self.link.sent[-1]["id"]
        self.core.calib_start([])
        self.core.audio(self.link, uid, 0, tone(1.0))
        self.core.hotkey("up")
        self.core.rec_ended(self.link, uid, 1)
        self.assertEqual(len(self.of("result")), 1, "begun before the calibration: a dictation")
        self.assertEqual(self.core._calibration.done(), [])

    def test_a_take_is_for_the_sentence_shown_when_it_began(self):
        self.core.calib_start([])
        self.core.calib_expect(2)
        self.core.hotkey("down")
        uid = self.link.sent[-1]["id"]
        self.core.audio(self.link, uid, 0, tone(1.0))
        self.core.calib_expect(3)  # "Next" clicked during the pause that ends it
        self.core.hotkey("up")
        self.core.rec_ended(self.link, uid, 1)
        self.assertEqual(self.of("calib.take")[-1]["index"], 2)
        self.assertEqual(self.core._calibration.done(), [2])

    def test_cancel_stops_the_measuring(self):
        self.core.calib_start([])
        cal = self.core._calibration
        for i in range(3):
            cal.take(bytes([i]) * 6400, [(3200, -70.0), (3200, -25.0)], i)
        later = []
        self.core._spawn = later.append  # the measuring runs when the test says
        self.core.calib_analyze(["turbo"])
        self.core.calib_cancel()
        later[0]()
        self.assertEqual(self.of("calib.report"), [], "no report for a calibration that ended")
        self.assertLessEqual(len(self.made), 1, "it stopped at the next recording")

    def test_busy_and_each_model_once(self):
        self.core.calib_start([])
        for i in range(3):
            self.core._calibration.take(bytes([i]) * 6400, [(3200, -70.0), (3200, -25.0)], i)
        self.core._calibrating.acquire()
        self.core.calib_analyze(["turbo"])
        self.assertEqual(self.of("calib.error")[-1]["code"], "busy", "said, not silently ignored")
        self.core._calibrating.release()
        self.core.calib_analyze(["turbo"] * 30)
        self.assertEqual(self.made, ["small", "turbo"])

    def test_left_alone_it_ends(self):
        self.core.calib_start([])
        self.clock.now += C.CALIBRATION_IDLE + 1
        self.core.tick()
        self.assertIsNone(self.core.snapshot()["calibrating"])

    def test_voice_switched_off_ends_it(self):
        self.core.calib_start([])
        self.values["voice"] = "off"
        self.core.settings_changed()
        self.assertIsNone(self.core._calibration)
        self.core.calib_analyze(["small"])
        self.core.calib_download("medium")
        self.assertEqual(self.downloads, [])


if __name__ == "__main__":
    unittest.main()
