"""Builds and starts the host bridge on the machine the window runs on.

On WSL that is the Windows bridge (bridge/windows): C, Win32 only, compiled in WSL with MinGW-w64
(statically, one .exe without DLLs) into %LOCALAPPDATA%\\clida\\voice-bridge, and started with
Start-Process. Its token goes along in the environment (WSLENV), never on a command
line or the Windows disk. Next to the .exe a stamp names the sources it was built from: when they
changed (a CLIDA update), the bridge is built again before it is started, since an old one may not
speak the server's protocol any more. On macOS there is no bridge yet (bridge/macos/README.md).

This module and install.py are the only places in clida/voice that know a platform; the core, the
protocol and the endpoint do not (tests/test_voice_platform.py).
"""

import base64
import hashlib
import os
import shutil
import subprocess
import tempfile
import threading
import time
import traceback
from pathlib import Path

from .. import ROOT, locate
from ..settings import effective
from . import bridge

SOURCES = ROOT / "bridge" / "windows"
EXE = "clida-voice.exe"
CC = "x86_64-w64-mingw32-gcc"  # Debian and Ubuntu: apt install mingw-w64
CFLAGS = ("-std=c11", "-O2", "-Wall", "-Wextra", "-municode", "-mwindows", "-static", "-s")
LIBS = ("-lwinhttp", "-lwinmm", "-lshell32", "-lgdi32", "-luser32", "-ladvapi32", "-lole32", "-lbcrypt", "-lm")
RETRY = 20  # seconds between two starts, so a bridge that cannot connect is not started again and again
STAMP = EXE + ".src"  # the digest of the sources the .exe was built from


def supported() -> bool:
    """Whether there is a host bridge for this platform (so far: Windows, for CLIDA on WSL)."""
    return locate.on_wsl()


def _powershell(command: str, env: dict = None, timeout: float = 30, check: bool = False) -> str:
    """What the command wrote. check: a failing command (exit code, or an error PowerShell wrote)
    raises OSError with its message."""
    done = subprocess.run([locate.POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", command],
                          env=env, cwd="/mnt/c", stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout)
    if check and (done.returncode or done.stderr.strip()):
        message = done.stderr.decode("utf-8", "replace").strip().splitlines()
        raise OSError((message[0] if message else f"exit {done.returncode}")[:300])
    return done.stdout.decode("utf-8", "replace").strip()


def _powershell_text(expression: str) -> str:
    """A string PowerShell computes, through base64: its console output mangles umlauts on the way
    into WSL (a user folder like C:\\Users\\Jürgen), as locate.py says."""
    out = _powershell(f"[Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes([string]({expression})))")
    return base64.b64decode(out).decode("utf-8") if out else ""


def _wslpath(flag: str, path: str) -> str:
    return subprocess.run(["wslpath", flag, path], capture_output=True, text=True, check=True, timeout=10).stdout.strip()


_home = None


def windows_home() -> Path:
    """%LOCALAPPDATA%\\clida\\voice-bridge, as a path in WSL."""
    global _home
    if _home is None:
        local = _powershell_text("[Environment]::GetFolderPath('LocalApplicationData')")
        if not local:
            raise OSError("LOCALAPPDATA not found")
        _home = Path(_wslpath("-u", local)) / "clida" / "voice-bridge"
    return _home


def built() -> bool:
    try:
        return supported() and (windows_home() / EXE).is_file()
    except (OSError, subprocess.SubprocessError):
        return False


def sources_digest() -> str:
    """What the bridge is built from, and how: a new CLIDA with other sources builds it again."""
    digest = hashlib.sha256(" ".join(CFLAGS + LIBS).encode())
    for path in sorted(SOURCES.glob("*.[ch]")):
        digest.update(path.name.encode() + b"\0" + path.read_bytes())
    return digest.hexdigest()


def stale() -> bool:
    """Whether the .exe there was built from other sources than CLIDA's now (or from unknown ones)."""
    try:
        return (windows_home() / STAMP).read_text().strip() != sources_digest()
    except OSError:
        return True


def stop_running() -> bool:
    """End the bridge started from this .exe (not another CLIDA's), so its file can be replaced.
    Whether one ran: then it is up to the caller to start the new one."""
    env = dict(os.environ, CLIDA_BRIDGE_EXE=_wslpath("-w", str(windows_home() / EXE)))
    env["WSLENV"] = ":".join(filter(None, [env.get("WSLENV"), "CLIDA_BRIDGE_EXE"]))
    count = _powershell("$p = @(Get-Process -Name clida-voice -ErrorAction SilentlyContinue | "
                        "Where-Object { $_.Path -eq $env:CLIDA_BRIDGE_EXE }); $p | Stop-Process -Force; $p.Count",
                        env=env)
    if count in ("", "0"):
        return False
    time.sleep(0.5)
    return True


def _replace(source: Path, target: Path):
    """os.replace, a few times: Windows may hold the file of a process that just ended for a moment."""
    for attempt in range(10):
        try:
            os.replace(source, target)
            return
        except PermissionError:
            if attempt == 9:
                raise
            time.sleep(0.5)


def compiler():
    return shutil.which(CC)


def build(say=print) -> tuple:
    """Compile bridge/windows/*.c into %LOCALAPPDATA%\\clida\\voice-bridge\\clida-voice.exe:
    (its path, whether a bridge that ran from it was stopped for that). Raises OSError with the
    compiler's messages."""
    cc = compiler()
    if not cc:
        raise OSError(f"{CC} not found: sudo apt install mingw-w64")
    home = windows_home()
    home.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / EXE
        argv = [cc, *CFLAGS, "-o", str(out), *sorted(str(p) for p in SOURCES.glob("*.c")), *LIBS]
        say(f"  {CC} … {EXE}")
        done = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=300)
        if done.returncode != 0 or not out.is_file():
            raise OSError("compiling the bridge failed:\n" + (done.stdout + done.stderr).strip()[-4000:])
        target = home / EXE
        stopped = target.exists() and stop_running()
        fresh = home / (EXE + ".new")
        shutil.copyfile(out, fresh)
        _replace(fresh, target)
        (home / STAMP).write_text(sources_digest())
    return target, stopped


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
        """Start the bridge in the background if it is wanted, built, and not connected; one such
        thread at a time (each settings change asks)."""
        if self.wanted() and not self._connected() and not self._lock.locked():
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
            if stale():
                if not compiler():
                    return {"started": False, "reason": "not_built"}  # an old bridge would not connect
                try:
                    build(say=lambda text: None)
                except (OSError, subprocess.SubprocessError) as e:
                    traceback.print_exc()
                    return {"started": False, "reason": "error", "message": str(e)}
            self._last = time.monotonic()
            env = dict(os.environ)
            env.update(CLIDA_BRIDGE_URL=f"ws://127.0.0.1:{self.port}/ws/voice/bridge",
                       CLIDA_BRIDGE_TOKEN=bridge.token(), CLIDA_BRIDGE_EXE=_wslpath("-w", str(windows_home() / EXE)),
                       WSLENV=":".join(filter(None, [env.get("WSLENV"), "CLIDA_BRIDGE_URL", "CLIDA_BRIDGE_TOKEN",
                                                    "CLIDA_BRIDGE_EXE"])))
            try:
                # Blocked (SmartScreen, AppLocker, a virus scanner): PowerShell says so, and so do we.
                _powershell("Start-Process -FilePath $env:CLIDA_BRIDGE_EXE -ErrorAction Stop", env=env, check=True)
            except (OSError, subprocess.SubprocessError) as e:
                traceback.print_exc()
                return {"started": False, "reason": "error", "message": str(e)}
            return {"started": True}
