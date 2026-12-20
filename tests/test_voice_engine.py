"""The engine and its worker process: the request's framing, a worker that crashes, hangs, answers out
of step or cannot load, a model change, and what is missing. A stand-in worker (a script) plays
whisper.cpp; the real one runs too when CLIDA_TEST_WHISPER names a folder with bin/clida-whisper and
models/ (as ~/.clida/voice has them), on CLIDA_TEST_WAV's de.wav and en.wav."""

import os
import stat
import struct
import tempfile
import textwrap
import time
import unittest
import wave
from pathlib import Path
from unittest import mock

from clida.voice import core as C
from clida.voice import engine as E

# Plays the worker: the mode is what the model file holds.
WORKER = textwrap.dedent("""\
    #!/usr/bin/env python3
    import json, sys
    args = dict(zip(sys.argv[1::2], sys.argv[2::2]))
    mode = open(args["--model"]).read().strip()
    out = sys.stdout.buffer
    def say(obj):
        out.write(json.dumps(obj).encode() + b"\\n"); out.flush()
    if mode == "notready":
        say({"ready": False, "error": "cannot load"}); sys.exit(1)
    say({"ready": True, "model": args["--model"], "system": "threads=" + args["--threads"] + " vad=" + args["--vad-model"]})
    inp = sys.stdin.buffer
    n = 0
    while True:
        line = inp.readline()
        if not line or line == b"Q\\n":
            break
        op, uid, samples, language, plen = line.split()
        prompt = inp.read(int(plen)).decode()
        pcm = inp.read(int(samples) * 2)
        n += 1
        if mode == "crash":
            sys.exit(3)
        if mode == "hang":
            continue
        if mode == "wrongid":
            uid = int(uid) + 100
        if mode == "fail":
            say({"id": int(uid), "ok": False, "error": "whisper_full failed"}); continue
        lang = "de" if language == b"auto" else language.decode()
        by = args.get("--detect-model", "main").rsplit("/", 1)[-1]
        odds = {"p": {"de": 0.7, "en": 0.3, "by": by}} if language == b"auto" else {}
        say({"id": int(uid), "ok": True, "text": f" {len(pcm)} bytes, {prompt}, call {n}", "language": lang, "ms": 5, **odds})
""")

PCM = struct.pack("<16000h", *([1000, -1000] * 8000))  # a second


class Base(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(self.folder, True))
        self.bin = self.folder / "clida-whisper"
        self.bin.write_text(WORKER)
        self.bin.chmod(self.bin.stat().st_mode | stat.S_IEXEC)
        self.models = self.folder / "models"
        self.models.mkdir()
        for name, (file, _, _) in E.MODELS.items():
            (self.models / file).write_text("normal")
        (self.models / E.VAD[0]).write_text("vad")
        self.values = {"voiceModel": "small"}
        self.engine = E.Engine(lambda: self.values, binary=self.bin, models=self.models, idle=3600)
        self.addCleanup(self.engine.stop)

    def mode(self, model, mode):
        (self.models / E.MODELS[model][0]).write_text(mode)


class Requests(Base):
    def test_transcribe(self):
        result = self.engine.transcribe(PCM, "auto", "CLIDA, WSL")
        self.assertEqual(result, {"text": f" {len(PCM)} bytes, CLIDA, WSL, call 1", "language": "de", "ms": 5,
                                  "p": {"de": 0.7, "en": 0.3, "by": "main"}})
        self.assertEqual(self.engine.transcribe(PCM, "en", "")["text"], f" {len(PCM)} bytes, , call 2",
                         "the same worker: the model stays loaded")
        self.assertTrue(self.engine.status()["running"])

    def test_the_language_model_when_there(self):
        (self.models / E.DETECT[0]).write_text("detector")
        self.assertTrue(self.engine.status()["detector"])
        self.assertEqual(self.engine.transcribe(PCM, "auto")["p"]["by"], E.DETECT[0])
        self.assertEqual(self.engine.missing(), [], "optional: without it the model that transcribes tells the language")

    def test_odd_bytes_and_long_prompts_are_cut(self):
        result = self.engine.transcribe(PCM + b"\x01", "de", "ä" * 5000)
        self.assertTrue(result["text"].startswith(f" {len(PCM)} bytes, "))
        self.assertEqual(len(result["text"].split(", ")[1].encode()), E.PROMPT_MAX, "cut on a character, not in one")

    def test_unknown_language_is_auto(self):
        self.assertEqual(self.engine.transcribe(PCM, "fr")["language"], "de")

    def test_model_change_restarts(self):
        self.engine.transcribe(PCM, "de")
        self.values["voiceModel"] = "turbo"
        self.assertEqual(self.engine.transcribe(PCM, "de")["text"].rsplit(" ", 1)[1], "1", "a new worker")
        self.assertEqual(self.engine.status()["model"], "turbo")

    def test_stop(self):
        self.engine.transcribe(PCM, "de")
        self.engine.stop()
        self.assertFalse(self.engine.status()["running"])


class Failures(Base):
    def test_crash_then_a_new_worker(self):
        self.mode("small", "crash")
        with self.assertRaises(C.EngineError):
            self.engine.transcribe(PCM, "de")
        self.mode("small", "normal")
        self.assertEqual(self.engine.transcribe(PCM, "de")["text"].rsplit(" ", 1)[1], "1")

    def test_hang_is_killed(self):
        self.mode("small", "hang")
        with mock.patch.object(E, "ANSWER_BASE", 0.3):
            began = time.monotonic()
            with self.assertRaisesRegex(C.EngineError, "rechtzeitig|in time"):
                self.engine.transcribe(PCM, "de")
            self.assertLess(time.monotonic() - began, 5)
        self.assertFalse(self.engine.status()["running"])

    def test_out_of_step(self):
        self.mode("small", "wrongid")
        with self.assertRaises(C.EngineError):
            self.engine.transcribe(PCM, "de")
        self.assertFalse(self.engine.status()["running"], "a worker out of step is not trusted again")

    def test_failed_transcription_keeps_the_worker(self):
        self.mode("small", "fail")
        with self.assertRaisesRegex(C.EngineError, "whisper_full failed"):
            self.engine.transcribe(PCM, "de")
        self.assertTrue(self.engine.status()["running"])

    def test_cannot_load(self):
        self.mode("small", "notready")
        with self.assertRaisesRegex(C.EngineError, "cannot load"):
            self.engine.transcribe(PCM, "de")

    def test_missing(self):
        (self.models / E.MODELS["small"][0]).unlink()
        self.assertEqual(self.engine.missing(), [E.MODELS["small"][0]])
        with self.assertRaisesRegex(C.EngineMissing, E.MODELS["small"][0]):
            self.engine.transcribe(PCM, "de")
        self.assertFalse(self.engine.status()["installed"])
        self.bin.unlink()
        self.assertIn("clida-whisper", self.engine.missing())


class Idle(Base):
    def test_ends_after_a_while(self):
        engine = E.Engine(lambda: self.values, binary=self.bin, models=self.models, idle=1)
        self.addCleanup(engine.stop)
        engine.transcribe(PCM, "de")
        deadline = time.monotonic() + 10
        while engine.status()["running"] and time.monotonic() < deadline:
            time.sleep(0.1)
        self.assertFalse(engine.status()["running"])
        self.assertEqual(engine.transcribe(PCM, "de")["text"].rsplit(" ", 1)[1], "1", "and starts again when needed")

    def test_warm(self):
        self.engine.warm()
        deadline = time.monotonic() + 10
        while not self.engine.status()["running"] and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertTrue(self.engine.status()["running"])


@unittest.skipUnless(os.environ.get("CLIDA_TEST_WHISPER") and os.environ.get("CLIDA_TEST_WAV"),
                     "set CLIDA_TEST_WHISPER and CLIDA_TEST_WAV for the real whisper.cpp")
class RealWhisper(unittest.TestCase):
    def test_german_and_english(self):
        home = Path(os.environ["CLIDA_TEST_WHISPER"])
        engine = E.Engine(lambda: {"voiceModel": "small"}, binary=home / "bin" / "clida-whisper", models=home / "models")
        self.addCleanup(engine.stop)
        for name, words, language in (("de", ("Datei", "Abschnitt", "Spracheingabe"), "de"),
                                      ("en", ("unit tests", "voice module"), "en")):
            with wave.open(os.path.join(os.environ["CLIDA_TEST_WAV"], name + ".wav")) as w:
                self.assertEqual((w.getframerate(), w.getnchannels(), w.getsampwidth()), (16000, 1, 2))
                pcm = w.readframes(w.getnframes())
            result = engine.transcribe(pcm, "auto")
            self.assertEqual(result["language"], language, result)
            for word in words:
                self.assertIn(word, result["text"])


if __name__ == "__main__":
    unittest.main()
