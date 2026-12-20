"""What happens between a key and a text, the same for every host bridge.

A bridge only reports its hotkey and records on command. The core decides when a recording starts
and ends (by the hotkey or the window's button: held, toggled, or tapped once and ended by a pause,
see Endpointer), gathers the audio, keeps the limits, and hands the recording to the engine and the
cleanup. Windows follow along through events:

    window   the first event a window gets: its number, which other events name
    state    phase (idle, recording, stopping, processing), the bridge, the hotkey, the engine,
             whether a calibration is open
    level    how loud the last audio frame was (dBFS), a few times a second while recording
    result   what was heard (raw) and the text after the rules; pending: Claude smooths it still;
             window: the window it is for (the one whose button began it, or the one in front)
    cleaned  Claude's version of a result's text, or why there is none (failed)
    error    something the user should know (code, message in the language set)
    notice   something that only did not happen (too short, nothing heard, busy); raw: what was
             heard and thrown away, to be shown on request

Messages to the bridge and events for the windows are queued under the lock and sent after it,
in order, so a slow socket never holds the core.

Whatever a bridge says counts only from the bridge connected now (a replaced one may still be
talking), and only as fast as speech comes: audio faster than real time breaks the protocol.
A calibration belongs to the window that began it: it ends with that window, after a while without
use, or when cancelled, and a recording goes where it was meant to go when it began.
"""

import array
import itertools
import math
import sys
import threading
import time
import traceback

from ..settings import effective, tr
from . import HOME, calibrate, vocabulary
from . import protocol as P

MIN_SECONDS = 0.35  # shorter is a tap, not speech: dropped
MAX_SECONDS = 120  # a recording ends by itself here
START_WAIT = 3.0  # seconds for the bridge to confirm a start
STOP_WAIT = 3.0  # seconds for the bridge to send the rest after a stop
SILENT_DBFS = -50.0  # no frame louder than this: only silence, not worth transcribing
LEVEL_EVERY = 0.08  # seconds between level events
NO_SPEECH = 8.0  # tapped ("auto"), and nothing said for this long: it ends, nothing to transcribe
REAL_TIME = 1.5  # audio may come this much faster than speech (a bridge catching up)
REAL_TIME_SLACK = 5.0  # seconds of audio ahead that are always fine
SMALL_FRAME = P.BYTES_PER_SECOND // 100  # bytes: a frame shorter than 10 ms
SMALL_FRAMES_MAX = 50  # of those in one recording (the last of each stop is often short)
CALIBRATION_IDLE = 15 * 60  # seconds a calibration lives without anything happening in it
SMOOTHING_MAX = 2  # Claude smooths at most this many texts at once (each call costs)
SMOOTHING_WAIT = 60  # seconds a text waits for its turn, then stays as the rules left it

MESSAGES = {
    "no_bridge": ("Die Voice-Bridge ist nicht verbunden.", "The voice bridge is not connected."),
    "bridge_lost": ("Die Verbindung zur Voice-Bridge brach während der Aufnahme ab; die Aufnahme ist verworfen.",
                    "The connection to the voice bridge broke during the recording; the recording is dropped."),
    "mic_denied": ("Windows verweigert den Zugriff aufs Mikrofon (Einstellungen › Datenschutz › Mikrofon).",
                   "Windows denies access to the microphone (Settings › Privacy › Microphone)."),
    "mic_missing": ("Kein Mikrofon gefunden.", "No microphone found."),
    "mic_error": ("Das Mikrofon ließ sich nicht öffnen.", "The microphone could not be opened."),
    "mic_no_start": ("Die Aufnahme hat nicht begonnen: die Bridge hat nicht geantwortet.",
                     "The recording did not begin: the bridge did not answer."),
    "silent": ("Nur Stille aufgenommen. Ist das richtige Mikrofon gewählt und nicht stummgeschaltet?",
               "Only silence was recorded. Is the right microphone chosen, and not muted?"),
    "hotkey_taken": ("Die Tastenkombination ist schon von einem anderen Programm belegt.",
                     "Another program has taken the key combination already."),
    "hotkey_invalid": ("Die Bridge kann diese Tastenkombination nicht registrieren.",
                       "The bridge cannot register this key combination."),
    "engine_missing": ("Die Spracherkennung ist nicht installiert (clida voice install).",
                       "Speech recognition is not installed (clida voice install)."),
    "transcribe_failed": ("Die Spracherkennung schlug fehl.", "Speech recognition failed."),
}


class EngineMissing(Exception):
    """whisper.cpp or a model is not there: `clida voice install` brings it."""


class EngineError(Exception):
    """The engine failed on this recording."""


class CleanupError(Exception):
    """Claude did not smooth the text; the text after the rules stands."""


def level_dbfs(pcm: bytes) -> float:
    """How loud PCM (s16le) is: its RMS in dB below full scale; -120 for nothing."""
    samples = array.array("h")
    samples.frombytes(pcm[: len(pcm) - len(pcm) % 2])
    if sys.byteorder == "big":
        samples.byteswap()
    if not samples:
        return -120.0
    rms = math.sqrt(sum(s * s for s in samples) / len(samples))
    return round(max(-120.0, 20 * math.log10(rms / 32768)) if rms else -120.0, 1)


class Endpointer:
    """When a speaker has finished: speech heard, then a pause of `silence` seconds. Speech is a level
    well above the noise floor, which follows the quietest frames down at once and creeps up slowly
    (so a loud room does not count as speaking for long). Frames come every 100 ms or so."""

    FLOOR_START_MAX = -45.0  # the first frame may be speech already: the floor starts no higher
    MARGIN = 12.0  # dB above the floor that count as speech
    SPEECH_MIN = -55.0  # never quieter than this, however quiet the room
    FLOOR_RISE = 3.0  # dB a second the floor creeps up
    SPEECH_LENGTH = 0.2  # seconds above the threshold, in a row, that are speech (not a click)

    def __init__(self, silence: float):
        self.silence = silence
        self.floor = None
        self.loud = 0.0
        self.quiet = 0.0
        self.heard = False

    def feed(self, db: float, seconds: float) -> bool:
        """Take a frame; True once the speaker has finished."""
        if self.floor is None:
            self.floor = min(db, self.FLOOR_START_MAX)
        elif db < self.floor:
            self.floor = db
        else:
            self.floor = min(db, self.floor + self.FLOOR_RISE * seconds)
        if db >= max(self.floor + self.MARGIN, self.SPEECH_MIN):
            self.loud += seconds
            self.quiet = 0.0
            if self.loud >= self.SPEECH_LENGTH - 1e-9:
                self.heard = True
        else:
            self.loud = 0.0
            if self.heard:
                self.quiet += seconds
        return self.heard and self.quiet >= self.silence - 1e-9


TRIM_QUIET = 8.0  # dB above the room's noise that still count as quiet, at a recording's ends
TRIM_LEAD = 0.3  # seconds of quiet kept before the speech
TRIM_TAIL = 0.4  # and after it


def speech_span(levels: list) -> tuple:
    """The bytes of a recording to transcribe, as (start, end): without the quiet before and after
    the speech, but a little of it. levels: (bytes, dBFS) of each frame. Whisper decides the language
    on the first seconds: a second or two of quiet there (tapped, then a moment to gather) and it
    takes German for English, and translates. Quiet is what is near the recording's noise floor, so
    a soft first word is not cut."""
    total = sum(n for n, _ in levels)
    if not levels:
        return 0, total
    ordered = sorted(db for _, db in levels)
    noise = ordered[len(ordered) // 20]  # near the quietest, without a stray empty buffer
    quiet = [db < noise + TRIM_QUIET for _, db in levels]
    if all(quiet):
        return 0, total
    offsets, at = [], 0
    for n, _ in levels:
        offsets.append(at)
        at += n
    first = quiet.index(False)
    last = len(quiet) - 1 - quiet[::-1].index(False)
    start = max(0, offsets[first] - int(TRIM_LEAD * P.BYTES_PER_SECOND))
    end = min(total, offsets[last] + levels[last][0] + int(TRIM_TAIL * P.BYTES_PER_SECOND))
    return start - start % P.SAMPLE_BYTES, end - end % P.SAMPLE_BYTES


class Utterance:
    def __init__(self, uid: int, source: str, now: float, limit: int, endpoint: Endpointer = None, window=None,
                 calibration=None, sentence=None):
        self.id, self.source, self.began, self.limit = uid, source, now, limit
        self.endpoint = endpoint  # tapped: ends by itself at a pause
        self.window = window  # the window the result is for
        self.calibration, self.sentence = calibration, sentence  # a calibration's recording, for this sentence
        self.levels = []  # (bytes, dBFS) of each frame kept
        self.pcm = bytearray()
        self.next_seq = 0
        self.received = 0  # bytes that came, kept or not
        self.small_frames = 0
        self.confirmed = False  # the bridge said rec.started
        self.stop_sent = None  # when rec.stop went out
        self.loudest = -120.0

    @property
    def seconds(self) -> float:
        return len(self.pcm) / P.BYTES_PER_SECOND


class VoiceCore:
    """settings: returns the settings' values (Settings.snapshot). engine: transcribe(pcm, language,
    prompt) -> {"text", "language"}, status() -> dict, warm(). cleaner: rules(text, language) -> str,
    hallucination(text) -> bool, claude(text, language) -> str. spawn runs the processing of a
    recording (a thread; tests run it at once). store(changes) saves settings the bridge chose (its
    microphone menu)."""

    def __init__(self, settings, engine, cleaner, clock=time.monotonic, spawn=None, store=None, engine_for=None,
                 download=None):
        self._settings = settings
        self._store = store
        self._engine_for = engine_for  # model -> an engine used once (the calibration's comparison)
        self._download = download  # (model, progress) -> fetches a model (the calibration's)
        self._calibration = None  # a calibration under way: recordings go to it (calibrate.py)
        self._calibrations = itertools.count(1)
        self._calibrating = threading.Lock()  # one analysis or download at a time
        self._smoothing = threading.BoundedSemaphore(SMOOTHING_MAX)
        self._engine = engine
        self._cleaner = cleaner
        self._clock = clock
        self._spawn = spawn or (lambda fn, *args: threading.Thread(target=fn, args=args, name="voice-process",
                                                                    daemon=True).start())
        self._lock = threading.RLock()
        self._deliver = threading.RLock()  # a recording processed at once (tests) flushes inside a flush
        self._outbox = []
        self._subscribers = {}  # window number -> deliver(event)
        self._windows = itertools.count(1)
        self._active = None  # the window in front last (a dictation from the hotkey goes to it)
        self._link = None  # the bridge connected now
        self._bridge = {}  # what it told about itself
        self._phase = "idle"
        self._utt = None
        self._processing = None  # the recording being transcribed (its id) while the phase is "processing"
        self._ids = itertools.count(1)
        self._last_level = 0.0

    # -- reading ----------------------------------------------------------------------------

    def enabled(self) -> bool:
        return effective(self._settings(), "voice")

    def config(self) -> dict:
        """What a bridge needs to know of the settings."""
        values = self._settings()
        try:  # in its normal form: the bridge's parser knows ASCII only
            hotkey = P.parse_hotkey(values.get("voiceHotkey") or P.HOTKEY_DEFAULT)
        except ValueError:
            hotkey = P.HOTKEY_DEFAULT
        return {"hotkey": hotkey, "device": values.get("voiceMicrophone") or "", "max_seconds": MAX_SECONDS}

    def bridge_connected(self) -> bool:
        return self._link is not None

    def snapshot(self) -> dict:
        with self._lock:
            return self._state()

    def _state(self) -> dict:
        values = self._settings()
        bridge = {"connected": self._link is not None, **self._bridge}
        try:
            engine = self._engine.status()
        except Exception:
            traceback.print_exc()
            engine = {"installed": False}
        cal = self._calibration
        return P.message("state", enabled=effective(values, "voice"), phase=self._phase,
                         source=self._utt.source if self._utt else None, bridge=bridge,
                         hotkey=values.get("voiceHotkey") or P.HOTKEY_DEFAULT, mode=values.get("voiceMode", "auto"),
                         send=values.get("voiceSend", "preview"), smoothing=effective(values, "voiceCleanup"),
                         engine=engine, calibrating=cal.id if cal is not None else None)

    # -- the windows ------------------------------------------------------------------------

    def subscribe(self, deliver) -> int:
        """deliver(event) gets every event from now on: first "window" with the window's number, then
        the current state. Returns the number (for unsubscribe and what the window sends)."""
        with self._lock:
            window = next(self._windows)
            self._subscribers[window] = deliver
            self._outbox.append(("one", deliver, P.message("window", id=window)))
            self._outbox.append(("one", deliver, self._state()))
        self._flush()
        return window

    def unsubscribe(self, window: int):
        """The window went: no more events, and its calibration ends."""
        with self._lock:
            self._subscribers.pop(window, None)
            if self._active == window:
                self._active = None
            if self._calibration is not None and self._calibration.owner == window:
                self._end_calibration()
        self._flush()

    def window_active(self, window: int):
        """The window came to the front: a dictation from the hotkey goes to it."""
        with self._lock:
            if window in self._subscribers:
                self._active = window

    def button(self, state: str, window: int = None):
        self._key("button", state, window)

    def cancel(self):
        """The window dropped the recording (Esc): nothing of it is transcribed."""
        with self._lock:
            self._cancel_recording()
        self._flush()

    def _cancel_recording(self):
        if self._utt and self._phase in ("recording", "stopping"):
            self._to_bridge(P.message("rec.cancel", id=self._utt.id))
            self._utt, self._phase = None, "idle"
            self._event(self._state())

    # -- the bridge -------------------------------------------------------------------------

    def attach(self, link, hello: dict, version: int):
        """A bridge said hello: it is the one from now on; one before it is closed (and its socket
        shut: what it still says does not reach the core)."""
        with self._lock:
            old, self._link = self._link, link
            if old is not None:
                self._outbox.append(("close", old, P.CLOSE_REPLACED, "replaced"))
                self._drop("bridge_lost")
            self._bridge = {"os": hello["os"], "version": hello["version"], "protocol": version}
            self._outbox.append(("bridge", link, P.message("welcome", protocol=version, config=self.config())))
            self._event(self._state())
        self._flush()

    def _current(self, link) -> bool:
        """Whether a message comes from the bridge connected now; with the lock held."""
        return link is not None and link is self._link

    def detach(self, link):
        with self._lock:
            if self._link is not link:
                return
            self._link, self._bridge = None, {}
            self._drop("bridge_lost")
            self._event(self._state())
        self._flush()

    def bridge_status(self, link, msg: dict):
        with self._lock:
            if not self._current(link):
                return
            before = self._bridge.get("hotkey")
            self._bridge.update({key: value for key, value in msg.items() if key != "type"})
            self._event(self._state())
            if msg.get("hotkey") in ("taken", "invalid") and msg["hotkey"] != before:
                self._error(f"hotkey_{msg['hotkey']}")  # once, not again with each config
        self._flush()

    def bridge_error(self, link, msg: dict):
        """The bridge could not do what it should; the recording it names (or, naming none, the one
        it was making) is gone."""
        with self._lock:
            if not self._current(link):
                return
            code = msg["code"] if msg["code"] in MESSAGES else None
            named = msg.get("id")
            if self._utt and self._phase in ("recording", "stopping") and named in (None, self._utt.id):
                self._utt, self._phase = None, "idle"
                self._event(self._state())
            if code:
                self._error(code)
            else:
                self._event(P.message("error", code=msg["code"], message=msg.get("message") or msg["code"]))
        self._flush()

    def hotkey(self, state: str, link=None):
        """The bridge's hotkey; link: the bridge that says so (None: a test, or a caller without one)."""
        with self._lock:
            if link is not None and not self._current(link):
                return
            window = self._active
        self._key("hotkey", state, window)

    def choose_device(self, link, name: str):
        """The microphone chosen in the bridge's menu ("": Windows' default): stored as the setting,
        which sends the bridge its config again."""
        with self._lock:
            if not self._current(link):
                return
        if self._store is not None and self.enabled() and (self._settings().get("voiceMicrophone") or "") != name:
            self._store({"voiceMicrophone": name or None})

    def rec_started(self, link, uid: int):
        with self._lock:
            if self._current(link) and self._utt and self._utt.id == uid:
                self._utt.confirmed = True

    def audio(self, link, uid: int, seq: int, pcm: bytes):
        """A frame of the recording. Frames of one cancelled or dropped come late and are ignored;
        a gap in the sequence, audio faster than speech or a flood of tiny frames is a broken bridge
        (ProtocolError)."""
        with self._lock:
            utt = self._utt
            if not self._current(link) or not utt or utt.id != uid or self._phase not in ("recording", "stopping"):
                return
            if seq != utt.next_seq:
                raise P.ProtocolError(f"audio: frame {seq}, expected {utt.next_seq}")
            utt.next_seq += 1
            utt.confirmed = True
            utt.received += len(pcm)
            if utt.received > ((self._clock() - utt.began) * REAL_TIME + REAL_TIME_SLACK) * P.BYTES_PER_SECOND:
                raise P.ProtocolError("audio: faster than real time")
            if len(pcm) < SMALL_FRAME:
                utt.small_frames += 1
                if utt.small_frames > SMALL_FRAMES_MAX:
                    raise P.ProtocolError("audio: too many tiny frames")
            room = utt.limit - len(utt.pcm)
            kept = pcm[:max(0, room)]
            if not kept and self._phase == "stopping":
                return  # beyond the limit, after the stop: nothing to keep or measure
            utt.pcm += kept
            level = level_dbfs(pcm)
            if kept:
                utt.levels.append((len(kept), level))
            utt.loudest = max(utt.loudest, level)
            now = self._clock()
            if now - self._last_level >= LEVEL_EVERY:
                self._last_level = now
                self._event(P.message("level", db=level))
            if len(pcm) >= room and self._phase == "recording":
                self._event(P.message("notice", code="too_long"))
                self._stop()
            elif utt.endpoint is not None and self._phase == "recording":
                finished = utt.endpoint.feed(level, len(pcm) / P.BYTES_PER_SECOND)
                if finished or (not utt.endpoint.heard and utt.seconds >= NO_SPEECH):
                    self._stop()  # a pause after speech; or no speech at all
        self._flush()

    def rec_ended(self, link, uid: int, frames: int, reason: str = ""):
        """The bridge sent all of a recording (after rec.stop, or on its own: reason says why)."""
        with self._lock:
            utt = self._utt
            if not self._current(link) or not utt or utt.id != uid or self._phase not in ("recording", "stopping"):
                return
            if frames != utt.next_seq:
                raise P.ProtocolError(f"rec.ended: {frames} frames said, {utt.next_seq} came")
            if reason == "error":
                self._utt, self._phase = None, "idle"
                self._event(self._state())
            else:
                self._finish()
        self._flush()

    def tick(self):
        """Now and then (the bridge's heartbeat): what the bridge did not do in time, and a
        calibration left alone too long."""
        with self._lock:
            utt, now = self._utt, self._clock()
            cal = self._calibration
            if cal is not None and now - cal.used > CALIBRATION_IDLE and not (utt and utt.calibration is cal):
                self._end_calibration()
            if utt and self._phase == "stopping" and now - utt.stop_sent > STOP_WAIT:
                self._finish()  # what came is what there is
            elif utt and self._phase == "recording":
                if not utt.confirmed and now - utt.began > START_WAIT:
                    self._to_bridge(P.message("rec.cancel", id=utt.id))
                    self._utt, self._phase = None, "idle"
                    self._error("mic_no_start")
                    self._event(self._state())
                elif now - utt.began > MAX_SECONDS + STOP_WAIT:
                    self._stop()
        self._flush()

    # -- the calibration (calibrate.py) ------------------------------------------------------
    # It belongs to the window that began it (owner): its events go there only, carry its number
    # (calib), and what another window sends about it is ignored.

    def calib_start(self, own: list, window: int = None):
        """Begin a calibration: from now on recordings are for its sentences, not the preview. One
        open before (another window's, or left behind) ends."""
        with self._lock:
            if not self.enabled():
                return
            if self._calibration is not None:
                self._end_calibration()
            cal = calibrate.Calibration(own)
            cal.id, cal.owner, cal.used = next(self._calibrations), window, self._clock()
            self._calibration = cal
            self._calib_event(cal, self._calib_state())
            self._event(self._state())
        self._flush()

    def calib_expect(self, index: int, window: int = None):
        with self._lock:
            cal = self._owned(window)
            if cal is not None and 0 <= index < len(cal.sentences):
                cal.expected = index
                cal.used = self._clock()

    def calib_cancel(self, window: int = None):
        """The calibration's end: its recordings are dropped, and a measurement stops."""
        with self._lock:
            if self._owned(window) is not None:
                self._end_calibration()
        self._flush()

    def calib_analyze(self, models: list, window: int = None):
        with self._lock:
            cal = self._owned(window)
            if cal is None:
                return
            cal.used = self._clock()
        if self._engine_for is None or not cal.done() or not self.enabled():
            return self._calib_tell(cal, P.message("calib.error", code="nothing"))
        if not self._calibrating.acquire(blocking=False):
            return self._calib_tell(cal, P.message("calib.error", code="busy"))
        installed = {m["name"] for m in self._models() if m["installed"]}
        wanted = list(dict.fromkeys(m for m in models if m in installed))  # each once

        def run():
            try:
                report = cal.analyze(self._engine_for, wanted, self._settings(),
                                     lambda step, done, total: self._calib_tell(cal, P.message("calib.progress", step=step,
                                                                                               done=done, total=total)),
                                     stopped=lambda: cal.stopped)
                if report is not None:
                    self._calib_tell(cal, P.message("calib.report", report=report))
            except Exception as e:
                traceback.print_exc()
                self._calib_tell(cal, P.message("calib.error", code="failed", message=str(e)))
            finally:
                self._calibrating.release()
        self._spawn(run)

    def calib_download(self, model: str, window: int = None):
        with self._lock:
            cal = self._owned(window)
        if cal is None or not self.enabled() or self._download is None or model not in {m["name"] for m in self._models()}:
            return
        if not self._calibrating.acquire(blocking=False):
            return self._calib_tell(cal, P.message("calib.error", code="busy"))

        def run():
            try:
                self._download(model, lambda got, size: self._calib_tell(cal, P.message("calib.download", model=model,
                                                                                        got=got, size=size)))
                with self._lock:
                    if cal is self._calibration:
                        self._calib_event(cal, self._calib_state())
                self._flush()
            except Exception as e:
                self._calib_tell(cal, P.message("calib.error", code="download", message=str(e)))
            finally:
                self._calibrating.release()
        self._spawn(run)

    def _owned(self, window):
        """The calibration open now if `window` may speak for it (its owner; None: a test or the core
        itself); with the lock held."""
        cal = self._calibration
        if cal is None or (window is not None and cal.owner is not None and window != cal.owner):
            return None
        return cal

    def _end_calibration(self):
        """With the lock held: the calibration is over; a recording for it is cancelled, a measurement
        stops at its next step, its window is told."""
        cal, self._calibration = self._calibration, None
        if cal is None:
            return
        cal.stopped = True
        if self._utt and self._utt.calibration is cal:
            self._cancel_recording()
        self._calib_event(cal, P.message("calib.state", active=False))
        self._event(self._state())

    def _calib_event(self, cal, event: dict):
        """An event of a calibration, for its window only; with the lock held."""
        event = {**event, "calib": cal.id}
        deliver = self._subscribers.get(cal.owner) if cal.owner is not None else None
        if deliver is not None:
            self._outbox.append(("one", deliver, event))
        elif cal.owner is None:
            self._event(event)

    def _calib_tell(self, cal, event: dict):
        with self._lock:
            if cal is self._calibration:
                self._calib_event(cal, event)
        self._flush()

    def _models(self) -> list:
        try:
            return self._engine.models()
        except Exception:
            return []

    def _calib_state(self) -> dict:
        cal = self._calibration
        return P.message("calib.state", active=True, sentences=cal.sentences, takes=cal.done(), expected=cal.expected,
                         models=self._models(), model=self._settings().get("voiceModel") or "small")

    def _calib_take(self, utt: Utterance):
        """A recording for the calibration: kept for the sentence it was meant for, and what the model
        in use heard shown at once."""
        cal = utt.calibration
        try:
            if utt.seconds < MIN_SECONDS:
                return self._calib_tell(cal, P.message("notice", code="too_short"))
            with self._lock:
                if cal is not self._calibration:
                    return  # the calibration ended while this was recorded
                index = cal.take(bytes(utt.pcm), utt.levels, utt.sentence)
            start, end = speech_span(utt.levels)
            values = self._settings()
            heard = None
            try:
                heard = self._engine.transcribe(bytes(utt.pcm[start:end]), "auto",
                                                vocabulary.prompt(values.get("voiceVocabulary"),
                                                                  values.get("voiceDevWords", "on") == "on")).get("text", "").strip()
            except Exception:
                traceback.print_exc()
            self._calib_tell(cal, P.message("calib.take", index=index, seconds=round(utt.seconds, 1), heard=heard,
                                            pause=calibrate.pauses(utt.levels)))
        finally:
            with self._lock:
                self._release(utt)
            self._flush()

    def settings_changed(self):
        """The settings changed: a bridge gets its new config; if voice is off now, a recording and a
        calibration end, and the bridge is sent away (what it still says is ignored from now)."""
        with self._lock:
            if self.enabled():
                if self._link is not None:
                    self._to_bridge(P.message("config", config=self.config()))
            else:
                self._cancel_recording()
                self._end_calibration()
                if self._link is not None:
                    self._to_bridge(P.message("bye", reason="disabled"))
                    self._outbox.append(("close", self._link, 1000, "disabled"))
                    self._link, self._bridge = None, {}
            self._event(self._state())
        self._flush()

    def shutdown(self, reason: str = "shutdown"):
        """The server stops: the bridge quits (bye, then close 1001)."""
        with self._lock:
            if self._link is not None:
                self._to_bridge(P.message("bye", reason=reason))
                self._outbox.append(("close", self._link, 1001, reason))
        self._flush()

    # -- inside, with the lock held ---------------------------------------------------------

    def _key(self, source: str, state: str, window=None):
        with self._lock:
            if not self.enabled():
                return
            mode = self._settings().get("voiceMode", "auto")
            if state == "down":
                if self._phase == "idle":
                    self._start(source, mode, window)
                elif self._phase == "recording" and mode != "hold":
                    self._stop()  # toggled off, or tapped again before the pause
                elif self._phase in ("stopping", "processing"):
                    self._event(P.message("notice", code="busy"))
            elif mode == "hold" and self._phase == "recording" and self._utt.source == source:
                self._stop()
        self._flush()

    def _start(self, source: str, mode: str, window=None):
        if self._link is None:
            self._error("no_bridge")
            return
        uid = next(self._ids) % P.ID_MAX + 1  # 1 to 65535, then again
        # For the calibration when one is open, unless another window's button began it. Decided
        # now: a calibration that ends meanwhile does not turn its sentence into a dictation.
        cal = self._calibration
        if cal is not None and source == "button" and window is not None and cal.owner not in (None, window):
            cal = None
        endpoint = None
        if mode == "auto":
            try:
                endpoint = Endpointer(float(self._settings().get("voiceSilence") or 1.2))
            except ValueError:
                endpoint = Endpointer(1.2)
            if cal is not None:
                endpoint = Endpointer(3.0)  # the calibration measures the pauses: none may end it
        if window is None or window not in self._subscribers:
            window = self._active if self._active in self._subscribers else max(self._subscribers, default=None)
        self._utt = Utterance(uid, source, self._clock(), MAX_SECONDS * P.BYTES_PER_SECOND, endpoint, window,
                              cal, cal.expected if cal is not None else None)
        if cal is not None:
            cal.used = self._clock()
        self._phase = "recording"
        self._to_bridge(P.message("rec.start", id=uid))
        self._outbox.append(("warm",))  # the model loads while the user speaks
        self._event(self._state())

    def _stop(self):
        self._utt.stop_sent = self._clock()
        self._phase = "stopping"
        self._to_bridge(P.message("rec.stop", id=self._utt.id))
        self._event(self._state())

    def _finish(self):
        utt, self._utt = self._utt, None
        if utt.calibration is not None and utt.calibration is not self._calibration:
            self._phase = "idle"  # for a calibration that ended meanwhile: dropped
            self._event(self._state())
            return
        self._phase, self._processing = "processing", utt.id
        self._event(self._state())
        self._outbox.append(("calib" if utt.calibration is not None else "process", utt))

    def _release(self, utt: Utterance):
        """With the lock held: the phase back to idle, if it is still this recording's processing (a
        later recording may be processed already)."""
        if self._phase == "processing" and self._processing == utt.id:
            self._phase, self._processing = "idle", None
            self._event(self._state())

    def _drop(self, code: str):
        """A recording that cannot be finished (the bridge went): gone, and the user is told."""
        if self._utt and self._phase in ("recording", "stopping"):
            self._utt, self._phase = None, "idle"
            self._error(code)

    def _to_bridge(self, msg: dict):
        if self._link is not None:
            self._outbox.append(("bridge", self._link, msg))

    def _event(self, event: dict):
        self._outbox.append(("all", event))

    def _error(self, code: str):
        self._event(P.message("error", code=code, message=tr(*MESSAGES[code])))

    def _flush(self):
        """Send what is queued, in order; one thread at a time."""
        with self._deliver:
            while True:
                with self._lock:
                    if not self._outbox:
                        return
                    item, subscribers = self._outbox.pop(0), list(self._subscribers.values())
                kind = item[0]
                try:
                    if kind == "bridge":
                        item[1].send(item[2])
                    elif kind == "close":
                        item[1].close(item[2], item[3])
                    elif kind == "one":
                        item[1](item[2])
                    elif kind == "all":
                        for deliver in subscribers:
                            try:
                                deliver(item[1])
                            except Exception:  # one window's trouble is not the others'
                                traceback.print_exc()
                    elif kind == "process":
                        self._spawn(self._process, item[1])
                    elif kind == "calib":
                        self._spawn(self._calib_take, item[1])
                    elif kind == "warm":
                        self._engine.warm()
                except OSError:
                    pass  # a socket that went: its reader notices and detaches
                except Exception:
                    traceback.print_exc()

    # -- the processing of a recording (a thread of its own) ---------------------------------

    def _process(self, utt: Utterance):
        try:
            self._transcribe(utt)
        finally:
            with self._lock:
                self._release(utt)
            self._flush()

    def _transcribe(self, utt: Utterance):
        if utt.endpoint is not None and not utt.endpoint.heard:
            return self._tell(P.message("notice", code="nothing_heard", window=utt.window))  # tapped, nothing said
        if utt.seconds < MIN_SECONDS:
            return self._tell(P.message("notice", code="too_short", window=utt.window))
        if utt.loudest < SILENT_DBFS:
            return self._tell_error("silent")
        values = self._settings()
        language = values.get("voiceLanguage", "auto")
        start, end = speech_span(utt.levels)
        pcm = bytes(utt.pcm[start:end]) if end - start >= MIN_SECONDS * P.BYTES_PER_SECOND else bytes(utt.pcm)
        try:
            words = vocabulary.prompt(values.get("voiceVocabulary"), values.get("voiceDevWords", "on") == "on")
            heard = self._engine.transcribe(pcm, language, words)
        except EngineMissing as e:
            return self._tell_error("engine_missing", str(e))
        except EngineError as e:
            return self._tell_error("transcribe_failed", str(e))
        except Exception as e:
            traceback.print_exc()
            return self._tell_error("transcribe_failed", str(e))
        raw = (heard.get("text") or "").strip()
        if (HOME / "diag").exists():
            # Figures only, never the text: to see why a dictation went wrong (docs/voice.md).
            ordered = sorted(db for _, db in utt.levels) or [-120.0]
            print(f"clida voice: {utt.seconds:.1f} s, kept {start / P.BYTES_PER_SECOND:.1f}-{end / P.BYTES_PER_SECOND:.1f} s, "
                  f"noise {ordered[len(ordered) // 20]:.0f} dBFS, loudest {ordered[-1]:.0f} dBFS, asked {language}, "
                  f"heard {heard.get('language')} {heard.get('p')}, {heard.get('ms')} ms",
                  file=sys.stderr, flush=True)
        language = heard.get("language") or language
        if not raw:
            return self._tell(P.message("notice", code="nothing_heard", window=utt.window))
        if self._cleaner.hallucination(raw):
            # What whisper makes of noise ("Untertitel von ..."): not taken, but shown on request.
            return self._tell(P.message("notice", code="nothing_heard", raw=raw, window=utt.window))
        # The rules, then the user's terms where whisper got them a letter off ("VoiceCorr").
        text = vocabulary.fix_terms(self._cleaner.rules(raw, language), values.get("voiceVocabulary"))
        if not text.strip():
            return self._tell(P.message("notice", code="only_fillers", raw=raw, window=utt.window))
        smooth = effective(values, "voiceCleanup")
        with self._lock:
            self._release(utt)  # the next recording may begin while Claude smooths this one
            self._event(P.message("result", id=utt.id, raw=raw, text=text, language=language,
                                  seconds=round(utt.seconds, 1), pending=smooth, window=utt.window))
            if utt.source == "hotkey" and values.get("voiceSend", "preview") != "direct":
                self._to_bridge(P.message("focus"))  # the preview waits in CLIDA's window: bring it up
        self._flush()
        if not smooth:
            return
        if not self._smoothing.acquire(timeout=SMOOTHING_WAIT):
            return self._tell(P.message("cleaned", id=utt.id, failed=tr("zu viele auf einmal", "too many at once")))
        began = time.monotonic()
        try:
            self._tell(P.message("cleaned", id=utt.id, text=self._cleaner.claude(text, language)))
            outcome = "smoothed"
        except CleanupError as e:
            self._tell(P.message("cleaned", id=utt.id, failed=str(e)))
            outcome = f"not smoothed: {e}"  # the reason names no text
        except Exception as e:
            traceback.print_exc()
            self._tell(P.message("cleaned", id=utt.id, failed=str(e)))
            outcome = f"failed: {type(e).__name__}"
        finally:
            self._smoothing.release()
        if (HOME / "diag").exists():
            print(f"clida voice: Claude {outcome}, {time.monotonic() - began:.1f} s", file=sys.stderr, flush=True)

    def _tell(self, event: dict):
        with self._lock:
            self._event(event)
        self._flush()

    def _tell_error(self, code: str, detail: str = ""):
        message = tr(*MESSAGES[code]) + (f" {detail}" if detail else "")
        self._tell(P.message("error", code=code, message=message))
