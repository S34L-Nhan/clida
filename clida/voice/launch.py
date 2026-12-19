"""Builds and starts the host bridge on the machine the window runs on.

On WSL that is the Windows bridge (bridge/windows): C# for the .NET Framework 4.8 every Windows 10
and 11 has, compiled from source by the framework's own csc.exe into %LOCALAPPDATA%\\clida\\voice-bridge,
and started with Start-Process. Its token goes along in the environment (WSLENV), never on a command
line or the Windows disk. On macOS there is no bridge yet (bridge/macos/README.md).

This module and install.py are the only places in clida/voice that know a platform; the core, the
protocol and the endpoint do not (tests/test_voice_platform.py).
"""

import os
import shutil
import subprocess
import threading
import time
import traceback
from pathlib import Path

from .. import ROOT, locate
from ..settings import effective
from . import bridge

SOURCES = ROOT / "bridge" / "windows"
EXE = "clida-voice.exe"
CSC = Path("/mnt/c/Windows/Microsoft.NET/Framework64/v4.0.30319/csc.exe")
REFERENCES = ("System.Web.Extensions.dll", "System.Windows.Forms.dll", "System.Drawing.dll")
RETRY = 20  # seconds between two starts, so a bridge that cannot connect is not started again and again


def supported() -> bool:
    """Whether there is a host bridge for this platform (so far: Windows, for CLIDA on WSL)."""
    return locate.on_wsl()


def _powershell(command: str, env: dict = None, timeout: float = 30) -> str:
    done = subprocess.run([locate.POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", command],
                          env=env, cwd="/mnt/c", stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout)
    return done.stdout.decode("utf-8", "replace").strip()


def _wslpath(flag: str, path: str) -> str:
    return subprocess.run(["wslpath", flag, path], capture_output=True, text=True, check=True, timeout=10).stdout.strip()


_home = None


def windows_home() -> Path:
    """%LOCALAPPDATA%\\clida\\voice-bridge, as a path in WSL."""
    global _home
    if _home is None:
        local = _powershell("[Environment]::GetFolderPath('LocalApplicationData')")
        if not local:
            raise OSError("LOCALAPPDATA not found")
        _home = Path(_wslpath("-u", local)) / "clida" / "voice-bridge"
    return _home


def built() -> bool:
    try:
        return supported() and (windows_home() / EXE).is_file()
    except (OSError, subprocess.SubprocessError):
        return False


def stop_running():
    """End a running bridge, so its file can be replaced; the server starts it again."""
    _powershell("Get-Process -Name clida-voice -ErrorAction SilentlyContinue | Stop-Process -Force")
    time.sleep(0.5)


def build(say=print):
    """Compile bridge/windows/*.cs into %LOCALAPPDATA%\\clida\\voice-bridge\\clida-voice.exe.
    Raises OSError with csc's messages."""
    if not CSC.exists():
        raise OSError(f"{CSC} not found (.NET Framework 4.8)")
    home = windows_home()
    src = home / "src"
    shutil.rmtree(src, ignore_errors=True)
    src.mkdir(parents=True)
    for file in sorted(SOURCES.glob("*.cs")):
        shutil.copy2(file, src / file.name)
    out = home / (EXE + ".new")
    argv = [str(CSC), "/nologo", "/target:winexe", "/optimize+", "/codepage:65001",
            f"/out:{_wslpath('-w', str(out))}", *(f"/r:{ref}" for ref in REFERENCES),
            _wslpath("-w", str(src)) + "\\*.cs"]
    say("  csc " + " ".join(argv[1:4]) + " …")
    done = subprocess.run(argv, cwd="/mnt/c", stdin=subprocess.DEVNULL, capture_output=True, timeout=300)
    text = done.stdout.decode("utf-8", "replace") + done.stderr.decode("utf-8", "replace")
    if done.returncode != 0 or not out.is_file():
        raise OSError("csc failed:\n" + text.strip())
    target = home / EXE
    if target.exists():
        stop_running()
    os.replace(out, target)
    return target


class Launcher:
    """Starts the bridge when voice input is on and none is connected. connected: whether the core
    has a bridge now."""

    def __init__(self, settings, connected):
        self._settings = settings
        self._connected = connected
        self.port = int(os.environ.get("CLIDA_PORT", 47321))  # __main__ sets the one it listens on
        self._lock = threading.Lock()
        self._last = 0.0

    def wanted(self) -> bool:
        return effective(self._settings(), "voice") and supported()

    def start_soon(self):
        """Start the bridge in the background if it is wanted, built, and not connected."""
        if self.wanted():
            threading.Thread(target=self.start, name="voice-bridge-start", daemon=True).start()

    def start(self, force: bool = False) -> dict:
        """{"started": bool, "reason": ...}; force: also within RETRY of the last start."""
        with self._lock:
            if not self.wanted():
                return {"started": False, "reason": "off"}
            if self._connected():
                return {"started": False, "reason": "connected"}
            if not force and time.monotonic() - self._last < RETRY:
                return {"started": False, "reason": "recently"}
            if not built():
                return {"started": False, "reason": "not_built"}
            self._last = time.monotonic()
            env = dict(os.environ)
            env.update(CLIDA_BRIDGE_URL=f"ws://127.0.0.1:{self.port}/ws/voice/bridge",
                       CLIDA_BRIDGE_TOKEN=bridge.token(), CLIDA_BRIDGE_EXE=_wslpath("-w", str(windows_home() / EXE)),
                       WSLENV=":".join(filter(None, [env.get("WSLENV"), "CLIDA_BRIDGE_URL", "CLIDA_BRIDGE_TOKEN",
                                                    "CLIDA_BRIDGE_EXE"])))
            try:
                _powershell("Start-Process -FilePath $env:CLIDA_BRIDGE_EXE", env=env)
            except (OSError, subprocess.SubprocessError) as e:
                traceback.print_exc()
                return {"started": False, "reason": "error", "message": str(e)}
            return {"started": True}
