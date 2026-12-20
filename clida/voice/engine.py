"""Talks to the whisper.cpp worker (native/worker.cpp, built by install.py): starts it with the
model the settings name, sends it recordings, and ends it after a while without one, since it holds
the model in memory (half a gigabyte and more).

One recording at a time. A worker that crashes, hangs (also while it is being written to) or
answers out of step is killed; the next recording starts a new one. Its log (whisper.cpp's own: the
model, the CPU, no text) is ~/.clida/voice/worker.log, new with each start; the calibration's
engines write worker-calibration.log, so they do not cut the main one short.
"""

import functools
import hashlib
import itertools
import json
import os
import queue
import subprocess
import threading
import time
import traceback
from pathlib import Path

from ..settings import tr
from . import HOME
from .core import EngineError, EngineMissing

BIN = HOME / "bin" / "clida-whisper"
NATIVE = Path(__file__).parent / "native"  # the worker's sources; install.py writes their digest next to BIN
MODELS_DIR = HOME / "models"
LOG = HOME / "worker.log"
CALIBRATION_LOG = HOME / "worker-calibration.log"
DIAG = HOME / "diag"  # while this file is there, the core logs each dictation's figures (never its text)

# Where the models come from: a fixed revision of each repository on Hugging Face (both MIT), and the
# SHA-256 of each file, checked after the download (install.py).
HF = "https://huggingface.co"
MODEL_REPO = ("ggerganov/whisper.cpp", "5359861c739e955e79d9a303bcbc70fb988958b1")
VAD_REPO = ("ggml-org/whisper-vad", "9ffd54a1e1ee413ddf265af9913beaf518d1639b")
# The setting's choices: quantized models, for they run faster on a CPU and take less memory.
MODELS = {
    "small": ("ggml-small-q5_1.bin", "ae85e4a935d7a567bd102fe55afc16bb595bdb618e11b2fc7591bc08120411bb", 190085487),
    "medium": ("ggml-medium-q5_0.bin", "19fea4b380c3a618ec4723c3eef2eb785ffba0d0538cf43f8f235e7b3b34220f", 539212467),
    "turbo": ("ggml-large-v3-turbo-q5_0.bin", "394221709cd5ad1f40c46e6031ca61bce88931e6e088c188294c6d5a55ffa7e2",
              574041195),
}
# Measured on a Ryzen 5 7600X (6 cores, AVX-512) in WSL, 5.7 s of German speech, language "auto"
# (fixed: less): small 1.3 s (0.8), medium 3.7 s (2.3), turbo 5.8 s (3.6); memory 390, 970, 720 MB.
DEFAULT_MODEL = "small"
VAD = ("ggml-silero-v6.2.0.bin", "2aa269b785eeb53a82983a20501ddf7c1d9c48e33ab63a41391ac6c9f7fb6987", 885098)
# Tells German from English, with the full window (native/worker.cpp says why): 0.6 s whatever model
# transcribes. Without it the transcribing model does it, slower (small: 2.2 s, turbo: far more).
DETECT = ("ggml-base-q5_1.bin", "422f1ae452ade6f30a004d7e5c6a43195e4433bc370bf23fac9cc591f01a8898", 59707625)

LOAD_TIMEOUT = 120  # seconds to load a model
ANSWER_BASE = 30  # seconds a transcription may take, and two more per second of audio
IDLE = 30 * 60  # seconds without a recording until the worker ends
PROMPT_MAX = 4096  # bytes of the vocabulary passed on (the worker's limit)
STOP_WAIT = 2  # seconds stop() waits for a transcription to finish before it kills the worker


@functools.lru_cache(maxsize=1)
def worker_digest() -> str:
    """What the worker is built from: a new CLIDA with other sources needs `clida voice install`."""
    digest = hashlib.sha256()
    for path in sorted(NATIVE.iterdir()):
        if path.is_file():
            digest.update(path.name.encode() + b"\0" + path.read_bytes())
    return digest.hexdigest()


def stamp(binary) -> Path:
    return Path(str(binary) + ".src")


def threads() -> int:
    """Half the logical CPUs (about the physical cores), at most 8: more do not help whisper."""
    return max(1, min(8, (os.cpu_count() or 2) // 2))


def model_url(name: str) -> str:
    repo, revision = MODEL_REPO
    return f"{HF}/{repo}/resolve/{revision}/{MODELS[name][0]}"


def detect_url() -> str:
    repo, revision = MODEL_REPO
    return f"{HF}/{repo}/resolve/{revision}/{DETECT[0]}"


def vad_url() -> str:
    repo, revision = VAD_REPO
    return f"{HF}/{repo}/resolve/{revision}/{VAD[0]}"


class Engine:
    """settings: returns the settings' values (voiceModel names the model)."""

    def __init__(self, settings, binary=None, models=None, idle=IDLE, popen=subprocess.Popen, log=None):
        """idle: seconds without a recording until the worker ends; None for an engine used once
        and stopped (the calibration's), which then needs no thread watching it. log: the worker's
        log file (LOG)."""
        self._settings = settings
        self._log = log or LOG
        self._bin = binary or BIN
        self._models = models or MODELS_DIR
        self._idle = idle
        self._popen = popen
        self._lock = threading.Lock()  # one recording at a time; guards the process too
        self._proc = None
        self._lines = None
        self._model = None  # the model the running worker holds
        self._ids = itertools.count(1)
        self._used = time.monotonic()
        if idle:
            threading.Thread(target=self._reap, name="voice-engine-idle", daemon=True).start()

    # -- what is there ----------------------------------------------------------------------

    def model_name(self) -> str:
        name = self._settings().get("voiceModel")
        return name if name in MODELS else DEFAULT_MODEL

    def missing(self) -> list:
        """What `clida voice install` still has to bring."""
        out = []
        if not os.access(self._bin, os.X_OK):
            out.append("clida-whisper")
        if not (self._models / MODELS[self.model_name()][0]).is_file():
            out.append(MODELS[self.model_name()][0])
        if not (self._models / VAD[0]).is_file():
            out.append(VAD[0])
        return out

    def models(self) -> list:
        """The models to choose from, and which are there."""
        return [{"name": name, "installed": (self._models / file).is_file(), "size": size}
                for name, (file, _, size) in MODELS.items()]

    def status(self) -> dict:
        proc = self._proc
        return {"installed": not self.missing(), "missing": self.missing(), "model": self.model_name(),
                "detector": (self._models / DETECT[0]).is_file(), "running": proc is not None and proc.poll() is None,
                "stale": self.stale()}

    def stale(self) -> bool:
        """Whether the worker there was built from other sources than CLIDA's now."""
        try:
            return os.access(self._bin, os.X_OK) and stamp(self._bin).read_text().strip() != worker_digest()
        except OSError:
            return True

    # -- use --------------------------------------------------------------------------------

    def warm(self):
        """Load the model now, in the background, if it is not loaded: a recording has begun."""
        if self.missing() or self.status()["running"] and self._model == self.model_name():
            return

        def load():
            if not self._lock.acquire(timeout=1):
                return  # a transcription is running: it loads what it needs
            try:
                self._ensure()
            except (EngineError, OSError):
                traceback.print_exc()
            finally:
                self._lock.release()
        threading.Thread(target=load, name="voice-engine-warm", daemon=True).start()

    def transcribe(self, pcm: bytes, language: str, prompt: str = "") -> dict:
        """{"text", "language", "ms"} for PCM (s16le, mono, 16 kHz). Raises EngineMissing, EngineError."""
        missing = self.missing()
        if missing:
            raise EngineMissing(tr("Es fehlt: ", "Missing: ") + ", ".join(missing))
        if language not in ("auto", "de", "en"):
            language = "auto"
        words = (prompt or "").encode("utf-8")[:PROMPT_MAX].decode("utf-8", "ignore").encode("utf-8")
        with self._lock:
            self._ensure()
            uid = next(self._ids)
            head = f"T {uid} {len(pcm) // 2} {language} {len(words)}\n".encode()
            # Written by a thread of its own: a worker that stops reading would hold this one for good;
            # the answer's timeout covers the writing too, and killing the worker ends the write.
            broken = []
            writer = threading.Thread(target=_write, args=(self._proc.stdin, head + words + pcm[: len(pcm) - len(pcm) % 2],
                                                           broken), name="voice-engine-write", daemon=True)
            writer.start()
            seconds = len(pcm) / 32000
            answer = self._read(ANSWER_BASE + 2 * seconds)
            self._used = time.monotonic()
            if answer is None:
                self._kill()
                writer.join(2)
                if broken:
                    raise EngineError(tr("Der Whisper-Prozess ist abgestürzt.", "The whisper process crashed."))
                raise EngineError(tr("Whisper hat nicht rechtzeitig geantwortet.", "Whisper did not answer in time."))
            if answer.get("id") != uid:
                self._kill()
                raise EngineError(tr("Whisper antwortete aus dem Takt.", "Whisper answered out of step."))
            if not answer.get("ok"):
                raise EngineError(str(answer.get("error") or "failed"))
            return {"text": str(answer.get("text") or ""), "language": answer.get("language") or language,
                    "ms": answer.get("ms"), "p": answer.get("p")}

    def stop(self):
        """End the worker. A transcription under way is not waited for long (the server stops):
        the worker is killed, and the transcription fails."""
        if self._lock.acquire(timeout=STOP_WAIT):
            try:
                self._kill()
            finally:
                self._lock.release()
            return
        proc = self._proc
        if proc is not None:
            try:
                proc.kill()  # its reader sees the end; transcribe() cleans up under the lock
            except OSError:
                pass

    # -- the process ------------------------------------------------------------------------

    def _ensure(self):
        """A worker with the model set, started and loaded if need be. With the lock held."""
        want = self.model_name()
        if self._proc is not None and self._proc.poll() is None and self._model == want:
            return
        self._kill()
        HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
        argv = [str(self._bin), "--model", str(self._models / MODELS[want][0]),
                "--vad-model", str(self._models / VAD[0]), "--threads", str(threads())]
        if (self._models / DETECT[0]).is_file():
            argv += ["--detect-model", str(self._models / DETECT[0])]
        with open(self._log, "wb") as log:
            self._proc = self._popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log,
                                     start_new_session=True)
        lines = queue.Queue()
        threading.Thread(target=_pump, args=(self._proc.stdout, lines), name="voice-engine-read", daemon=True).start()
        self._lines = lines
        ready = self._read(LOAD_TIMEOUT)
        if not ready or not ready.get("ready"):
            self._kill()
            detail = (ready or {}).get("error") or tr("keine Antwort", "no answer")
            raise EngineError(tr("Whisper ließ sich nicht starten: ", "Whisper could not start: ") + str(detail)
                              + tr(" (siehe ~/.clida/voice/worker.log)", " (see ~/.clida/voice/worker.log)"))
        self._model = want
        self._used = time.monotonic()

    def _read(self, timeout: float):
        """The worker's next answer, or None when it ended, hung or wrote something else."""
        try:
            line = self._lines.get(timeout=timeout)
        except queue.Empty:
            return None
        if line is None:
            return None
        try:
            answer = json.loads(line.decode("utf-8", "replace"))
        except ValueError:
            return None
        return answer if isinstance(answer, dict) else None

    def _kill(self):
        proc, self._proc, self._model = self._proc, None, None
        if proc is None:
            return
        try:
            if proc.poll() is None:
                try:
                    proc.stdin.write(b"Q\n")
                    proc.stdin.flush()
                    proc.wait(timeout=2)
                except (OSError, subprocess.TimeoutExpired):
                    proc.kill()
                    proc.wait(timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            pass
        for stream in (proc.stdin, proc.stdout):
            try:
                stream.close()
            except OSError:
                pass

    def _reap(self):
        while True:
            time.sleep(min(60, max(1, self._idle / 4)))
            if self._proc is None or time.monotonic() - self._used < self._idle:
                continue
            if self._lock.acquire(blocking=False):
                try:
                    if time.monotonic() - self._used >= self._idle:
                        self._kill()
                finally:
                    self._lock.release()


def _write(stream, data: bytes, broken: list):
    try:
        stream.write(data)
        stream.flush()
    except (OSError, ValueError):
        broken.append(True)


def _pump(stream, lines):
    """The worker's lines into a queue; None at its end."""
    try:
        for line in iter(stream.readline, b""):
            lines.put(line)
    except (OSError, ValueError):
        pass
    lines.put(None)
