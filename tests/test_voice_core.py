"""The voice core: when a recording starts and ends (hotkey and button, held and toggled), its limits,
what a bridge that goes or misbehaves does to it, and what the windows hear. The bridge, the engine
and the cleanup are stand-ins; the clock is the test's."""

import math
import struct
import unittest

from clida.voice import core as C
from clida.voice import protocol as P
from clida.voice import vocabulary

FRAME = P.BYTES_PER_SECOND // 10  # 100 ms, as a bridge sends


def tone(seconds: float, amplitude: int = 8000) -> bytes:
    n = int(P.RATE * seconds)
    return struct.pack(f"<{n}h", *(int(amplitude * math.sin(2 * math.pi * 440 * i / P.RATE)) for i in range(n)))


class Link:
    def __init__(self):
        self.sent, self.closed = [], None

    def send(self, msg):
        self.sent.append(msg)

    def close(self, code, reason):
        self.closed = (code, reason)

    def kinds(self):
        return [m["type"] for m in self.sent]


class Engine:
    def __init__(self, text="Äh, öffne die die Datei.", language="de", error=None):
        self.text, self.language, self.error = text, language, error
        self.calls, self.warmed = [], 0

    def transcribe(self, pcm, language, prompt):
        self.calls.append((len(pcm), language, prompt))
        if self.error:
            raise self.error
        return {"text": self.text, "language": self.language if language == "auto" else language}

    def status(self):
        return {"installed": True, "model": "small"}

    def warm(self):
        self.warmed += 1


class Cleaner:
    def __init__(self, smoothed="Öffne die Datei.", error=None):
        self.smoothed, self.error, self.asked = smoothed, error, []

    def rules(self, text, language):
        return text.replace("Äh, ö", "Ö")

    def hallucination(self, text):
        return "ZDF" in text

    def claude(self, text, language):
        self.asked.append(text)
        if self.error:
            raise self.error
        return self.smoothed


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class Base(unittest.TestCase):
    def setUp(self):
        self.values = {"voice": "on", "voiceCleanup": "off", "voiceMode": "hold", "voiceHotkey": None,
                       "voiceLanguage": "auto", "voiceVocabulary": "CLIDA", "voiceMicrophone": None,
                       "voiceSilence": "1.2", "voiceSend": "preview"}
        self.engine, self.cleaner, self.clock = Engine(), Cleaner(), Clock()
        self.stored = []
        self.core = C.VoiceCore(lambda: self.values, self.engine, self.cleaner, clock=self.clock,
                                spawn=lambda fn, *args: fn(*args), store=self.store)
        self.events = []
        self.core.subscribe(self.events.append)
        self.link = Link()
        self.core.attach(self.link, {"os": "windows", "version": "1.0"}, 1)

    def store(self, changes):
        self.stored.append(changes)
        self.values.update(changes)

    def of(self, kind):
        return [e for e in self.events if e["type"] == kind]

    def phase(self):
        return self.core.snapshot()["phase"]

    def record(self, seconds=1.0, pcm=None, source="hotkey", end=True):
        """Start by the hotkey (or button), send the audio as the bridge would, let go, end."""
        press = self.core.hotkey if source == "hotkey" else self.core.button
        press("down")
        uid = self.link.sent[-1]["id"]
        self.core.rec_started(self.link, uid)
        data = tone(seconds) if pcm is None else pcm
        frames = 0
        for at in range(0, len(data), FRAME):
            self.clock.now += len(data[at:at + FRAME]) / P.BYTES_PER_SECOND  # as fast as speech comes
            self.core.audio(self.link, uid, frames, data[at:at + FRAME])
            frames += 1
        press("up")
        if end:
            self.core.rec_ended(self.link, uid, frames, "stopped")
        return uid


class Attach(Base):
    def test_welcome_with_the_config(self):
        self.assertEqual(self.link.sent[0], {"type": "welcome", "protocol": 1,
                                             "config": {"hotkey": "ctrl+alt+space", "device": "", "max_seconds": 120}})
        state = self.of("state")[-1]
        self.assertTrue(state["bridge"]["connected"])
        self.assertEqual((state["bridge"]["os"], state["phase"], state["enabled"]), ("windows", "idle", True))

    def test_a_second_bridge_replaces_the_first(self):
        second = Link()
        self.core.hotkey("down")
        self.core.attach(second, {"os": "windows", "version": "1.1"}, 1)
        self.assertEqual(self.link.closed, (P.CLOSE_REPLACED, "replaced"))
        self.assertEqual(self.of("error")[-1]["code"], "bridge_lost", "its recording is gone")
        self.assertEqual(self.phase(), "idle")
        self.core.detach(self.link)  # the old one's reader ends later: changes nothing
        self.assertTrue(self.core.bridge_connected())

    def test_detach_while_recording(self):
        self.core.hotkey("down")
        self.core.detach(self.link)
        self.assertEqual((self.phase(), self.of("error")[-1]["code"]), ("idle", "bridge_lost"))
        self.assertFalse(self.core.snapshot()["bridge"]["connected"])
        self.core.hotkey("down")
        self.assertEqual(self.of("error")[-1]["code"], "no_bridge")

    def test_config_follows_the_settings(self):
        self.values.update(voiceHotkey="f9", voiceMicrophone="USB")
        self.core.settings_changed()
        self.assertEqual(self.link.sent[-1], {"type": "config", "config": {"hotkey": "f9", "device": "USB", "max_seconds": 120}})

    def test_switched_off_sends_it_away(self):
        self.values["voice"] = "off"
        self.core.settings_changed()
        self.assertEqual(self.link.sent[-1], {"type": "bye", "reason": "disabled"})
        self.assertEqual(self.link.closed, (1000, "disabled"))
        sent = len(self.link.sent)
        self.core.hotkey("down")
        self.assertEqual(len(self.link.sent), sent, "keys do nothing while off")

    def test_shutdown(self):
        self.core.shutdown()
        self.assertEqual((self.link.sent[-1], self.link.closed), ({"type": "bye", "reason": "shutdown"}, (1001, "shutdown")))


class Keys(Base):
    def test_hold(self):
        uid = self.record(1.0)
        self.assertEqual(self.link.kinds()[1:], ["rec.start", "rec.stop", "focus"])
        self.assertEqual(self.link.sent[1]["id"], uid)
        self.assertEqual(self.engine.warmed, 1, "the model loads while the user speaks")
        result = self.of("result")[-1]
        self.assertEqual((result["raw"], result["text"], result["language"], result["pending"]),
                         ("Äh, öffne die die Datei.", "Öffne die die Datei.", "de", False))
        self.assertEqual(self.engine.calls, [(P.BYTES_PER_SECOND, "auto", vocabulary.prompt("CLIDA"))])
        self.assertEqual(self.phase(), "idle")
        phases = [e["phase"] for e in self.of("state")]
        self.assertLess(phases.index("recording"), phases.index("stopping"))
        self.assertLess(phases.index("stopping"), phases.index("processing"))

    def test_toggle(self):
        self.values["voiceMode"] = "toggle"
        self.core.hotkey("down")
        self.core.hotkey("up")
        self.assertEqual(self.phase(), "recording", "letting go does not stop it")
        uid = self.link.sent[-1]["id"]
        self.core.audio(self.link, uid, 0, tone(0.5))
        self.core.hotkey("down")
        self.assertEqual((self.phase(), self.link.sent[-1]), ("stopping", {"type": "rec.stop", "id": uid}))

    def test_button_and_hotkey_do_not_stop_each_other(self):
        self.core.button("down")
        self.core.hotkey("up")
        self.assertEqual(self.phase(), "recording", "the hotkey's release does not end the button's recording")
        self.core.hotkey("down")
        self.assertEqual(self.phase(), "recording")
        self.core.button("up")
        self.assertEqual(self.phase(), "stopping")

    def test_the_button_does_not_bring_the_window_up(self):
        self.record(1.0, source="button")
        self.assertNotIn("focus", self.link.kinds(), "the user is in the window already")

    def test_busy_while_processing(self):
        def slow(pcm, language, prompt):
            self.core.hotkey("down")  # pressed again during the transcription
            return {"text": "Hallo.", "language": "de"}
        self.engine.transcribe = slow
        self.record(1.0)
        self.assertEqual(self.of("notice")[-1]["code"], "busy")
        self.assertEqual(self.link.kinds().count("rec.start"), 1)

    def test_ids_wrap(self):
        self.core._ids = iter([P.ID_MAX - 1, P.ID_MAX, P.ID_MAX + 1])
        seen = []
        for _ in range(3):
            self.core.hotkey("down")
            seen.append(self.link.sent[-1]["id"])
            self.core.cancel()
        self.assertEqual(seen, [P.ID_MAX, 1, 2])


class Limits(Base):
    def test_too_short(self):
        self.record(0.2)
        self.assertEqual(self.of("notice")[-1]["code"], "too_short")
        self.assertEqual(self.engine.calls, [])

    def test_silence_is_not_transcribed(self):
        self.record(1.0, pcm=b"\0" * P.BYTES_PER_SECOND)
        self.assertEqual(self.of("error")[-1]["code"], "silent")
        self.assertEqual(self.engine.calls, [])

    def test_too_long_stops_by_itself(self):
        self.core.hotkey("down")
        uid = self.link.sent[-1]["id"]
        second = tone(1.0)
        for seq in range(C.MAX_SECONDS + 1):
            self.clock.now += 1
            self.core.audio(self.link, uid, seq, second)
        self.assertEqual(self.of("notice")[-1]["code"], "too_long")
        self.assertEqual(self.link.sent[-1], {"type": "rec.stop", "id": uid})
        self.core.rec_ended(self.link, uid, C.MAX_SECONDS + 1)
        self.assertEqual(self.engine.calls[0][0], C.MAX_SECONDS * P.BYTES_PER_SECOND, "cut at the limit")

    def test_no_start_from_the_bridge(self):
        self.core.hotkey("down")
        self.clock.now += C.START_WAIT + 0.1
        self.core.tick()
        self.assertEqual((self.phase(), self.of("error")[-1]["code"]), ("idle", "mic_no_start"))
        self.assertEqual(self.link.kinds()[-1], "rec.cancel")

    def test_no_end_from_the_bridge(self):
        uid = self.record(1.0, end=False)
        self.assertEqual(self.phase(), "stopping")
        self.clock.now += C.STOP_WAIT + 0.1
        self.core.tick()
        self.assertEqual(len(self.engine.calls), 1, "what came is transcribed")
        self.core.rec_ended(self.link, uid, 10)  # late: nothing happens
        self.assertEqual(len(self.engine.calls), 1)

    def test_levels_are_throttled(self):
        self.core.hotkey("down")
        uid = self.link.sent[-1]["id"]
        for seq in range(5):
            self.core.audio(self.link, uid, seq, tone(0.1))
        self.assertEqual(len(self.of("level")), 1, "the clock did not move")
        self.clock.now += C.LEVEL_EVERY
        self.core.audio(self.link, uid, 5, tone(0.1))
        self.assertEqual(len(self.of("level")), 2)
        self.assertLess(self.of("level")[-1]["db"], 0)


class Bridge(Base):
    def test_gap_in_the_audio_breaks_the_protocol(self):
        self.core.hotkey("down")
        uid = self.link.sent[-1]["id"]
        self.core.audio(self.link, uid, 0, tone(0.1))
        with self.assertRaises(P.ProtocolError):
            self.core.audio(self.link, uid, 2, tone(0.1))

    def test_frames_said_must_match(self):
        self.core.hotkey("down")
        uid = self.link.sent[-1]["id"]
        self.core.audio(self.link, uid, 0, tone(0.1))
        with self.assertRaises(P.ProtocolError):
            self.core.rec_ended(self.link, uid, 3)

    def test_late_frames_of_a_cancelled_recording(self):
        self.core.hotkey("down")
        uid = self.link.sent[-1]["id"]
        self.core.cancel()
        self.assertEqual(self.link.sent[-1], {"type": "rec.cancel", "id": uid})
        self.core.audio(self.link, uid, 0, tone(0.1))  # still on its way: ignored, no error
        self.core.rec_ended(self.link, uid, 1)
        self.assertEqual((self.phase(), self.engine.calls), ("idle", []))

    def test_bridge_error_drops_the_recording(self):
        self.core.hotkey("down")
        self.core.bridge_error(self.link, {"type": "error", "code": "mic_denied", "message": "no"})
        self.assertEqual(self.phase(), "idle")
        error = self.of("error")[-1]
        self.assertEqual(error["code"], "mic_denied")
        self.assertIn("Mikrofon", error["message"], "in the language set (German by default)")

    def test_unknown_bridge_error_keeps_its_message(self):
        self.core.bridge_error(self.link, {"type": "error", "code": "strange", "message": "something odd"})
        self.assertEqual(self.of("error")[-1], {"type": "error", "code": "strange", "message": "something odd"})

    def test_status(self):
        self.core.bridge_status(self.link, {"type": "status", "mic": "ok", "hotkey": "taken", "devices": ["A", "B"]})
        state = self.of("state")[-1]
        self.assertEqual((state["bridge"]["devices"], state["bridge"]["hotkey"]), (["A", "B"], "taken"))
        self.assertEqual(self.of("error")[-1]["code"], "hotkey_taken")

    def test_ended_with_an_error(self):
        self.core.hotkey("down")
        uid = self.link.sent[-1]["id"]
        self.core.audio(self.link, uid, 0, tone(0.5))
        self.core.rec_ended(self.link, uid, 1, "error")
        self.assertEqual((self.phase(), self.engine.calls), ("idle", []))


class Processing(Base):
    def test_engine_missing(self):
        self.engine.error = C.EngineMissing("Es fehlt: clida-whisper")
        self.record(1.0)
        error = self.of("error")[-1]
        self.assertEqual(error["code"], "engine_missing")
        self.assertIn("clida-whisper", error["message"])
        self.assertEqual(self.phase(), "idle")

    def test_engine_fails(self):
        self.engine.error = C.EngineError("crashed")
        self.record(1.0)
        self.assertEqual(self.of("error")[-1]["code"], "transcribe_failed")

    def test_nothing_heard(self):
        for text in ("", "   ", "Untertitel im Auftrag des ZDF"):
            self.engine.text = text
            self.record(1.0)
            self.assertEqual(self.of("notice")[-1]["code"], "nothing_heard", text)
        self.assertEqual(self.of("result"), [])

    def test_smoothing_by_claude(self):
        self.values["voiceCleanup"] = "on"
        uid = self.record(1.0)
        result = self.of("result")[-1]
        self.assertTrue(result["pending"])
        self.assertEqual(self.cleaner.asked, ["Öffne die die Datei."], "Claude gets the text after the rules")
        self.assertEqual(self.of("cleaned")[-1], {"type": "cleaned", "id": uid, "text": "Öffne die Datei."})

    def test_terms_put_right_before_claude(self):
        # whisper got the user's term a letter off: the preview and Claude get it right, raw stays.
        self.values.update(voiceCleanup="on", voiceVocabulary="CLIDA, VoiceCore")
        self.engine.text = "Äh, öffne den VoiceCorr."
        self.record(1.0)
        result = self.of("result")[-1]
        self.assertEqual((result["raw"], result["text"]), ("Äh, öffne den VoiceCorr.", "Öffne den VoiceCore."))
        self.assertEqual(self.cleaner.asked, ["Öffne den VoiceCore."])

    def test_smoothing_fails(self):
        self.values["voiceCleanup"] = "on"
        self.cleaner.error = C.CleanupError("Claude rephrased the text.")
        uid = self.record(1.0)
        self.assertEqual(self.of("cleaned")[-1], {"type": "cleaned", "id": uid, "failed": "Claude rephrased the text."})

    def test_smoothing_needs_voice(self):
        self.values.update(voiceCleanup="on", voice="on")
        self.record(1.0)
        self.assertTrue(self.of("result")[-1]["pending"])
        self.values["voice"] = "off"
        self.assertFalse(self.core.snapshot()["smoothing"], "requires voice")

    def test_a_late_subscriber_gets_its_number_and_the_state_first(self):
        later = []
        window = self.core.subscribe(later.append)
        self.assertEqual(later[0], {"type": "window", "id": window})
        self.assertEqual(later[1]["type"], "state")
        self.assertTrue(later[1]["bridge"]["connected"])

    def test_unsubscribe(self):
        later = []
        window = self.core.subscribe(later.append)
        self.core.unsubscribe(window)
        self.record(1.0)
        self.assertEqual(len(later), 2)



class Review(Base):
    """What the review of 2026-12-20 found, each case as it went wrong."""

    def window(self):
        events = []
        return self.core.subscribe(events.append), events

    def test_a_result_is_for_the_window_it_came_from(self):
        a, _ = self.window()
        b, _ = self.window()
        self.core.button("down", b)
        uid = self.link.sent[-1]["id"]
        self.clock.now += 1
        self.core.audio(self.link, uid, 0, tone(1.0))
        self.core.button("up", b)
        self.core.rec_ended(self.link, uid, 1)
        self.assertEqual(self.of("result")[-1]["window"], b)
        self.core.window_active(a)
        self.record(1.0)
        self.assertEqual(self.of("result")[-1]["window"], a, "the hotkey's: the window in front")

    def test_a_replaced_bridge_says_nothing_more(self):
        old = self.link
        self.link = Link()
        self.core.attach(self.link, {"os": "windows", "version": "2"}, 2)
        self.core.hotkey("down", old)
        self.assertEqual(self.phase(), "idle", "the old one's hotkey starts nothing")
        self.core.bridge_status(old, {"type": "status", "mic": "denied"})
        self.assertNotIn("mic", self.core.snapshot()["bridge"])
        self.core.choose_device(old, "X")
        self.assertEqual(self.stored, [])
        self.core.hotkey("down", self.link)
        uid = self.link.sent[-1]["id"]
        self.core.audio(old, uid, 0, tone(0.1))  # no gap for the new one, no error
        self.core.rec_ended(old, uid, 5)
        self.assertEqual(self.phase(), "recording")

    def test_audio_faster_than_speech_breaks_the_protocol(self):
        self.core.hotkey("down")
        uid = self.link.sent[-1]["id"]
        second = tone(1.0)
        with self.assertRaises(P.ProtocolError):
            for seq in range(10):
                self.core.audio(self.link, uid, seq, second)  # ten seconds at once

    def test_a_flood_of_tiny_frames_breaks_the_protocol(self):
        self.core.hotkey("down")
        uid = self.link.sent[-1]["id"]
        with self.assertRaises(P.ProtocolError):
            for seq in range(C.SMALL_FRAMES_MAX + 1):
                self.core.audio(self.link, uid, seq, b"\0\0")

    def test_smoothing_one_does_not_free_the_next(self):
        self.values["voiceCleanup"] = "on"
        later = []

        def claude(text, language):
            # While Claude smooths the first, the second recording ends and waits to be transcribed.
            self.core._spawn = lambda fn, *args: later.append((fn, args))
            self.record(1.0)
            return "Geglättet."
        self.cleaner.claude = claude
        self.record(1.0)
        self.assertEqual(self.phase(), "processing", "the second is still being transcribed")
        self.core.hotkey("down")
        self.assertEqual(self.of("notice")[-1]["code"], "busy", "no third recording meanwhile")
        self.cleaner.claude = lambda text, language: "Zwei."
        fn, args = later[0]
        fn(*args)
        self.assertEqual(self.phase(), "idle")
        self.assertEqual(len(self.of("result")), 2)

    def test_a_late_bridge_error_keeps_the_next_recording(self):
        self.core.hotkey("down")
        uid = self.link.sent[-1]["id"]
        self.core.bridge_error(self.link, {"type": "error", "code": "mic_error", "id": uid + 1000})
        self.assertEqual(self.phase(), "recording")
        self.core.bridge_error(self.link, {"type": "error", "code": "mic_error", "id": uid})
        self.assertEqual(self.phase(), "idle")

    def test_switched_off_while_recording(self):
        self.core.hotkey("down")
        uid = self.link.sent[-1]["id"]
        self.values["voice"] = "off"
        self.core.settings_changed()
        self.assertEqual(self.phase(), "idle")
        self.assertIn({"type": "rec.cancel", "id": uid}, self.link.sent)
        self.assertEqual(self.link.closed, (1000, "disabled"))
        self.assertNotIn("bridge_lost", [e["code"] for e in self.of("error")], "not a lost bridge: switched off")
        self.core.audio(self.link, uid, 0, tone(0.1))  # still coming: ignored
        self.core.detach(self.link)
        self.assertNotIn("bridge_lost", [e["code"] for e in self.of("error")])

    def test_a_taken_hotkey_is_said_once(self):
        self.core.bridge_status(self.link, {"type": "status", "hotkey": "taken"})
        self.core.bridge_status(self.link, {"type": "status", "hotkey": "taken"})  # again after a config
        self.assertEqual([e["code"] for e in self.of("error")], ["hotkey_taken"])

    def test_only_fillers_and_noise_are_offered_not_dropped(self):
        self.engine.text = "Untertitel im Auftrag des ZDF"
        self.record(1.0)
        self.assertEqual(self.of("notice")[-1], {"type": "notice", "code": "nothing_heard", "raw": "Untertitel im Auftrag des ZDF",
                                                 "window": 1})
        self.cleaner.rules = lambda text, language: ""
        self.engine.text = "Äh."
        self.record(1.0)
        self.assertEqual((self.of("notice")[-1]["code"], self.of("notice")[-1]["raw"]), ("only_fillers", "Äh."))
        self.assertEqual(self.of("result"), [])

    def test_smoothing_waits_its_turn(self):
        self.values["voiceCleanup"] = "on"
        for _ in range(C.SMOOTHING_MAX):
            self.core._smoothing.acquire()
        original, C.SMOOTHING_WAIT = C.SMOOTHING_WAIT, 0.01
        try:
            self.record(1.0)
        finally:
            C.SMOOTHING_WAIT = original
        self.assertIn("failed", self.of("cleaned")[-1])
        self.assertEqual(self.cleaner.asked, [], "Claude was not called")

    def test_busy_while_stopping(self):
        self.values["voiceMode"] = "toggle"
        self.core.hotkey("down")
        self.core.hotkey("up")
        self.core.hotkey("down")  # stops
        self.assertEqual(self.phase(), "stopping")
        self.core.hotkey("down")
        self.assertEqual(self.of("notice")[-1]["code"], "busy")

QUIET = tone(0.1, 10)  # about -73 dBFS: a quiet room
SPEECH = tone(0.1, 6000)  # about -18 dBFS


class Endpoint(unittest.TestCase):
    def feed(self, end, frames):
        return [end.feed(C.level_dbfs(f), len(f) / P.BYTES_PER_SECOND) for f in frames]

    def test_a_pause_after_speech(self):
        end = C.Endpointer(1.2)
        self.assertFalse(any(self.feed(end, [QUIET] * 5 + [SPEECH] * 10)))
        self.assertTrue(end.heard)
        done = self.feed(end, [QUIET] * 12)
        self.assertEqual(done.index(True), 11, "after 1.2 s of quiet, not before")

    def test_a_short_pause_does_not_end_it(self):
        end = C.Endpointer(1.2)
        self.assertFalse(any(self.feed(end, [SPEECH] * 5 + [QUIET] * 8 + [SPEECH] * 5 + [QUIET] * 8)))

    def test_a_click_is_no_speech(self):
        end = C.Endpointer(1.2)
        self.assertFalse(any(self.feed(end, [QUIET] * 3 + [SPEECH] + [QUIET] * 30)))
        self.assertFalse(end.heard)

    def test_speaking_from_the_first_frame(self):
        end = C.Endpointer(0.8)
        done = self.feed(end, [SPEECH] * 10 + [QUIET] * 8)
        self.assertTrue(end.heard and done[-1])

    def test_a_noisy_room_is_no_speech_for_long(self):
        hum = tone(0.1, 900)  # about -31 dBFS, all the time
        end = C.Endpointer(1.2)
        self.feed(end, [hum] * 60)
        before = end.heard
        self.assertGreater(end.floor, -40, "the floor crept up to the hum")
        end2 = C.Endpointer(1.2)
        self.feed(end2, [QUIET] * 3)
        self.assertFalse(any(self.feed(end2, [tone(0.1, 25)] * 20)), "a bit above silence is no speech")
        self.assertIsInstance(before, bool)


class Trim(Base):
    """The quiet before and after the speech is not transcribed: whisper took German for English
    after a second or two of it (the user's first test: "Open the data, read me ...")."""

    def send(self, *chunks):
        self.core.hotkey("down")
        uid = self.link.sent[-1]["id"]
        for seq, chunk in enumerate(chunks):
            self.core.audio(self.link, uid, seq, chunk)
        self.core.hotkey("up")
        self.core.rec_ended(self.link, uid, len(chunks))
        return self.engine.calls[-1][0] / P.BYTES_PER_SECOND

    def test_quiet_around_speech_goes(self):
        seconds = self.send(*([QUIET] * 20 + [SPEECH] * 10 + [QUIET] * 12))
        self.assertAlmostEqual(seconds, 0.3 + 1.0 + 0.4, places=2)

    def test_speech_from_the_start_is_untouched(self):
        self.assertAlmostEqual(self.send(*[SPEECH] * 15), 1.5, places=2)

    def test_a_soft_beginning_is_kept(self):
        soft = tone(0.1, 400)  # about -38 dBFS, far above the quiet room
        seconds = self.send(*([QUIET] * 10 + [soft] * 3 + [SPEECH] * 8 + [QUIET] * 2))
        self.assertAlmostEqual(seconds, 0.3 + 1.1 + 0.2, places=2)

    def test_digital_silence_before(self):
        seconds = self.send(*([b"\0" * FRAME] * 15 + [SPEECH] * 10))
        self.assertAlmostEqual(seconds, 0.3 + 1.0, places=2)

    def test_span_of_nothing(self):
        self.assertEqual(C.speech_span([]), (0, 0))
        self.assertEqual(C.speech_span([(3200, -70.0)] * 5), (0, 16000), "all quiet: kept whole (then 'silent')")


class Tapped(Base):
    def setUp(self):
        super().setUp()
        self.values.update(voiceMode="auto", voiceSilence="0.8")

    def frames(self, uid, *chunks):
        seq = self.core._utt.next_seq if self.core._utt else 0
        for chunk in chunks:
            self.clock.now += len(chunk) / P.BYTES_PER_SECOND
            self.core.audio(self.link, uid, seq, chunk)
            seq += 1
        return seq

    def test_ends_at_a_pause(self):
        self.core.hotkey("down")
        self.core.hotkey("up")
        uid = self.link.sent[-1]["id"]
        self.assertEqual(self.phase(), "recording", "letting go does not end it")
        sent = self.frames(uid, *([QUIET] * 3 + [SPEECH] * 10 + [QUIET] * 8))
        self.assertEqual(self.link.sent[-1], {"type": "rec.stop", "id": uid})
        self.core.rec_ended(self.link, uid, sent)
        self.assertEqual(len(self.engine.calls), 1)
        self.assertEqual(self.of("result")[-1]["id"], uid)

    def test_tapped_again_ends_it_at_once(self):
        self.core.button("down")
        uid = self.link.sent[-1]["id"]
        self.frames(uid, *[SPEECH] * 4)
        self.core.button("up")
        self.core.button("down")
        self.assertEqual((self.phase(), self.link.sent[-1]), ("stopping", {"type": "rec.stop", "id": uid}))

    def test_nothing_said(self):
        self.core.hotkey("down")
        uid = self.link.sent[-1]["id"]
        sent = self.frames(uid, *[QUIET] * int(C.NO_SPEECH * 10))
        self.assertEqual(self.link.sent[-1], {"type": "rec.stop", "id": uid}, "it does not wait for ever")
        self.core.rec_ended(self.link, uid, sent)
        self.assertEqual(self.of("notice")[-1]["code"], "nothing_heard")
        self.assertEqual(self.engine.calls, [], "nothing to transcribe")

    def test_the_pause_is_a_setting(self):
        self.values["voiceSilence"] = "3"
        self.core.hotkey("down")
        uid = self.link.sent[-1]["id"]
        self.frames(uid, *([SPEECH] * 5 + [QUIET] * 25))
        self.assertEqual(self.phase(), "recording", "2.5 s of quiet is not 3")
        self.frames(uid, *[QUIET] * 5)
        self.assertEqual(self.phase(), "stopping")

    def test_held_mode_is_unchanged(self):
        self.values["voiceMode"] = "hold"
        self.core.hotkey("down")
        uid = self.link.sent[-1]["id"]
        self.frames(uid, *([SPEECH] * 5 + [QUIET] * 30))
        self.assertEqual(self.phase(), "recording", "no pause ends a held recording")


class Words(Base):
    def test_developer_terms_can_be_switched_off(self):
        self.values["voiceDevWords"] = "off"
        self.record(1.0)
        self.assertEqual(self.engine.calls[-1][2], "CLIDA.")

    def test_with_developer_terms(self):
        self.record(1.0)
        prompt = self.engine.calls[-1][2]
        self.assertTrue(prompt.startswith(vocabulary.DEVELOPER[0]) and prompt.endswith("CLIDA."))


class Sending(Base):
    def test_direct_does_not_bring_the_window_up(self):
        self.values["voiceSend"] = "direct"
        self.record(1.0)
        self.assertNotIn("focus", self.link.kinds())
        self.assertEqual(self.of("state")[-1]["send"], "direct", "the window knows to send at once")

    def test_the_bridge_chooses_the_microphone(self):
        self.core.choose_device(self.link, "Mikrofon (DGM20 USB Microphone)")
        self.core.choose_device(self.link, "")
        self.assertEqual(self.stored, [{"voiceMicrophone": "Mikrofon (DGM20 USB Microphone)"}, {"voiceMicrophone": None}])
        self.values["voice"] = "off"
        self.core.choose_device(self.link, "X")
        self.assertEqual(len(self.stored), 2, "not while voice input is off")


class Level(unittest.TestCase):
    def test_dbfs(self):
        self.assertEqual(C.level_dbfs(b""), -120.0)
        self.assertEqual(C.level_dbfs(b"\0\0" * 100), -120.0)
        full = struct.pack("<2h", 32767, -32768)
        self.assertAlmostEqual(C.level_dbfs(full), 0.0, delta=0.1)
        self.assertAlmostEqual(C.level_dbfs(tone(0.1, 3277)), -23.0, delta=0.5)


if __name__ == "__main__":
    unittest.main()
