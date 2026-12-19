"""Platform code only in the bridges: the core of voice input imports none (it is the same on every
platform). And the Windows bridge itself, where it can run (WSL, once built; or CLIDA_TEST_BRIDGE_EXE
naming one): its self-test against the shared examples, and a session with a real server. Recording
from the real microphone only with CLIDA_TEST_MIC=1 (it opens the microphone for a second; the
audio goes to a stand-in engine that only counts it)."""

import ast
import json
import os
import socket
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from tests import support as S
from clida import ROOT, settings, web
from clida.app import Desk
from clida.voice import bridge as B
from clida.voice import launch

VOICE = ROOT / "clida" / "voice"
# What knows a platform on purpose: starting and building the bridge, and the install.
PLATFORM_AWARE = {"launch.py", "install.py"}
FORBIDDEN_MODULES = {"ctypes", "winreg", "msvcrt", "_winapi", "winsound", "termios", "tty", "pty", "fcntl",
                     "AppKit", "Foundation", "objc", "Quartz", "sounddevice", "pyaudio", "keyboard", "pynput",
                     "win32api", "win32con", "win32gui", "platform", "clida.locate", "clida.voice.launch"}
FORBIDDEN_NAMES = {("sys", "platform"), ("os", "name"), ("sys", "getwindowsversion")}


def imports(tree, package: str):
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield alias.name
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                parts = package.split(".")[: len(package.split(".")) - node.level + 1]
                base = ".".join(parts + ([base] if base else []))
            yield base
            for alias in node.names:
                yield f"{base}.{alias.name}"


class Core(unittest.TestCase):
    def test_no_platform_in_the_core(self):
        checked = []
        for path in sorted(VOICE.glob("*.py")):
            if path.name in PLATFORM_AWARE:
                continue
            tree = ast.parse(path.read_text(), str(path))
            names = set(imports(tree, "clida.voice"))
            bad = {n for n in names if n in FORBIDDEN_MODULES or n.split(".")[0] in FORBIDDEN_MODULES}
            self.assertEqual(bad, set(), path.name)
            for node in ast.walk(tree):
                if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
                    self.assertNotIn((node.value.id, node.attr), FORBIDDEN_NAMES, f"{path.name}:{node.lineno}")
            checked.append(path.name)
        self.assertLessEqual({"core.py", "protocol.py", "bridge.py", "engine.py", "cleanup.py"}, set(checked))

    def test_the_worker_has_no_platform_code(self):
        source = (VOICE / "native" / "worker.cpp").read_text()
        for marker in ("#include <windows.h>", "#ifdef _WIN32", "__APPLE__", "#include <unistd.h>"):
            self.assertNotIn(marker, source)

    def test_bridges_are_apart(self):
        # The bridges' own code lives in bridge/<platform>, never in the server's package.
        self.assertTrue((ROOT / "bridge" / "windows" / "Program.cs").exists())
        self.assertEqual(list(VOICE.rglob("*.cs")) + list(VOICE.rglob("*.swift")), [])


def bridge_exe():
    """The Windows bridge to test, as a path in WSL, or None."""
    named = os.environ.get("CLIDA_TEST_BRIDGE_EXE")
    if named:
        return Path(named)
    with mock.patch.object(launch, "_home", None):
        if launch.supported() and launch.built():
            return launch.windows_home() / launch.EXE
    return None


EXE = bridge_exe() if launch.supported() else None


def winpath(path) -> str:
    return subprocess.run(["wslpath", "-w", str(path)], capture_output=True, text=True, check=True).stdout.strip()


@unittest.skipUnless(EXE, "the Windows bridge runs only on WSL, once built (clida voice install)")
class WindowsBridge(unittest.TestCase):
    def test_selftest(self):
        folder = Path(tempfile.mkdtemp(dir=EXE.parent))
        self.addCleanup(lambda: __import__("shutil").rmtree(folder, True))
        fixtures = folder / "messages.json"
        fixtures.write_bytes((ROOT / "bridge" / "fixtures" / "messages.json").read_bytes())
        result = folder / "result.txt"
        done = subprocess.run([str(EXE), "--selftest", winpath(fixtures), winpath(result)], cwd="/mnt/c", timeout=60)
        text = result.read_text(encoding="utf-8-sig")
        self.assertEqual(done.returncode, 0, text)
        self.assertIn("PASSED", text)


class Engine:
    def __init__(self):
        self.heard = []

    def transcribe(self, pcm, language, prompt):
        self.heard.append(len(pcm))
        return {"text": "Gehört.", "language": "de"}

    def status(self):
        return {"installed": True}

    def warm(self):
        pass


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@unittest.skipUnless(EXE, "the Windows bridge runs only on WSL, once built (clida voice install)")
class WindowsSession(unittest.TestCase):
    """The real bridge against a real server: hello, its status, a recording (opt-in), bye."""

    def setUp(self):
        S.reset()
        settings.SETTINGS_FILE.unlink(missing_ok=True)
        self.addCleanup(settings.SETTINGS_FILE.unlink, missing_ok=True)
        patcher = mock.patch.object(launch, "supported", return_value=False)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.desk = Desk("claude")
        self.engine = Engine()
        self.desk.voice._engine = self.engine
        self.desk.settings.update({"voice": "on", "voiceHotkey": "ctrl+alt+shift+f11"})  # unlikely to be taken
        self.port = free_port()
        self.server = web.make_server(self.desk, "t" * 32, "127.0.0.1", self.port)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.events = []
        self.desk.voice.subscribe(self.events.append)
        env = dict(os.environ, CLIDA_BRIDGE_URL=f"ws://127.0.0.1:{self.port}/ws/voice/bridge",
                   CLIDA_BRIDGE_TOKEN=B.token())
        env["WSLENV"] = ":".join(filter(None, [env.get("WSLENV"), "CLIDA_BRIDGE_URL", "CLIDA_BRIDGE_TOKEN"]))
        self.proc = subprocess.Popen([str(EXE)], env=env, cwd="/mnt/c", stdin=subprocess.DEVNULL)
        self.addCleanup(self.stop)

    def stop(self):
        if self.proc.poll() is None:
            self.desk.voice.shutdown()
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.kill()

    def wait(self, predicate, timeout=20):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            found = predicate()
            if found:
                return found
            if self.proc.poll() == 0 and not self.desk.voice.bridge_connected() and not self.events_from_bridge():
                self.skipTest("a voice bridge runs already (one at a time): quit it from its icon to run this test")
            time.sleep(0.05)
        self.fail(f"waited in vain; events: {[e['type'] for e in self.events][-20:]}")

    def state(self):
        return self.desk.voice.snapshot()

    def events_from_bridge(self):
        return any(e["type"] == "state" and e["bridge"].get("connected") for e in self.events)

    def test_session(self):
        self.wait(lambda: self.state()["bridge"].get("hotkey"))  # connected, and its status came
        bridge = self.state()["bridge"]
        self.assertEqual((bridge["os"].split()[0], bridge["protocol"], bridge["hotkey"]), ("windows", 1, "registered"))
        self.assertIn(bridge["mic"], ("ok", "denied", "missing"))
        self.assertIsInstance(bridge["devices"], list)

        self.desk.update_settings({"voiceHotkey": "ctrl+alt+shift+f10"})
        self.wait(lambda: any(e["type"] == "state" and e["bridge"].get("hotkey") == "registered"
                              and e["hotkey"] == "ctrl+alt+shift+f10" for e in self.events))

        if os.environ.get("CLIDA_TEST_MIC") == "1" and bridge["mic"] == "ok":
            self.desk.voice.button("down")
            time.sleep(1.2)
            self.desk.voice.button("up")
            done = self.wait(lambda: [e for e in self.events if e["type"] in ("result", "error", "notice")])[0]
            if done["type"] == "error":
                self.assertEqual(done["code"], "silent", done)  # a muted microphone records only silence
            else:
                self.assertEqual(done["type"], "result", done)
                self.assertGreaterEqual(self.engine.heard[0], 32000, "about a second came, frame by frame")

        self.desk.voice.shutdown()
        self.assertEqual(self.proc.wait(timeout=10), 0, "bye shutdown ends the bridge")


if __name__ == "__main__":
    unittest.main()
