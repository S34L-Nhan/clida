"""clida voice install [--model small|medium|turbo] [--no-bridge]
clida voice status

install builds what voice input needs, on this machine, into ~/.clida/voice:
1. whisper.cpp, as source at a fixed tag whose commit is checked, built with cmake for this CPU (on a
   Mac with Metal), together with CLIDA's worker (native/worker.cpp);
2. the model the settings name (or --model), the VAD model and the small model that tells German from
   English, from Hugging Face at a fixed revision, checked by SHA-256;
3. the host bridge for the platform the window runs on (launch.py; Windows so far, compiled in WSL with
   MinGW-w64).
Nothing of it goes into the repository or a package: each machine fetches its own (see
THIRD_PARTY_NOTICES.md). Running it again only does what is missing or changed.
"""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request

from .. import STATE_DIR
from ..settings import Settings, effective
from . import HOME, NATIVE, engine, launch

WHISPER_REPO = "https://github.com/ggml-org/whisper.cpp.git"
WHISPER_TAG = "v1.9.6"
WHISPER_COMMIT = "96ec4d9823e9d0211944172da35f9f29134af990"
SRC = HOME / "src" / "whisper.cpp"
BUILD = HOME / "build"
COMPILERS = ("c++", "g++", "clang++")


class InstallError(Exception):
    pass


def say(text: str = ""):
    print(text, flush=True)


def missing_tools(bridge: bool) -> list:
    out = [tool for tool in ("git", "cmake") if not shutil.which(tool)]
    if not any(shutil.which(c) for c in COMPILERS):
        out.append("c++")
    if bridge and launch.supported() and not launch.compiler():
        out.append("mingw-w64")  # builds the Windows bridge in WSL
    return out


def tools_hint(missing: list) -> str:
    if sys.platform == "darwin":
        return "xcode-select --install   # git, clang\n  brew install cmake"
    packages = {"git": "git", "cmake": "cmake", "c++": "g++", "mingw-w64": "mingw-w64"}
    return "sudo apt install " + " ".join(packages[tool] for tool in missing)


def _run(argv, **kwargs):
    done = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, text=True, **kwargs)
    if done.returncode != 0:
        tail = "\n".join((done.stdout + done.stderr).strip().splitlines()[-25:])
        raise InstallError(f"{' '.join(str(a) for a in argv[:3])} … failed:\n{tail}")
    return done.stdout.strip()


def source_commit():
    if not (SRC / ".git").exists():
        return None
    try:
        return _run(["git", "-C", str(SRC), "rev-parse", "HEAD"])
    except InstallError:
        return None


def fetch_source():
    if source_commit() == WHISPER_COMMIT:
        say(f"  whisper.cpp {WHISPER_TAG}: there")
        return
    shutil.rmtree(SRC, ignore_errors=True)
    SRC.parent.mkdir(parents=True, exist_ok=True)
    say(f"  whisper.cpp {WHISPER_TAG}: cloning …")
    _run(["git", "-c", "advice.detachedHead=false", "clone", "--quiet", "--depth", "1", "--branch", WHISPER_TAG,
          WHISPER_REPO, str(SRC)], timeout=600)
    commit = source_commit()
    if commit != WHISPER_COMMIT:
        shutil.rmtree(SRC, ignore_errors=True)
        raise InstallError(f"whisper.cpp {WHISPER_TAG} is commit {commit}, expected {WHISPER_COMMIT}: not used")


def build_worker():
    say("  cmake: configuring …")
    _run(["cmake", "-S", str(NATIVE), "-B", str(BUILD), f"-DWHISPER_SOURCE={SRC}", "-DCMAKE_BUILD_TYPE=Release"],
         timeout=600)
    say("  cmake: building the worker (a minute or two) …")
    _run(["cmake", "--build", str(BUILD), "--target", "clida-whisper", "-j", str(os.cpu_count() or 2)], timeout=3600)
    built = BUILD / "clida-whisper"
    engine.BIN.parent.mkdir(parents=True, exist_ok=True)
    tmp = engine.BIN.with_suffix(".new")
    shutil.copy2(built, tmp)
    os.chmod(tmp, 0o755)
    os.replace(tmp, engine.BIN)
    engine.stamp(engine.BIN).write_text(engine.worker_digest())
    say(f"  worker: {engine.BIN}")


def sha256(path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def download(url: str, path, sha: str, size: int, progress=None):
    """path from url, unless it is there with the right SHA-256. Raises InstallError. progress(got,
    size) hears how far it is (the calibration's download of a model to compare)."""
    if path.is_file() and path.stat().st_size == size and sha256(path) == sha:
        say(f"  {path.name}: there")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    say(f"  {path.name}: downloading {size / 1e6:.0f} MB …")
    request = urllib.request.Request(url, headers={"User-Agent": "clida"})
    digest, got, shown = hashlib.sha256(), 0, -1
    try:
        with urllib.request.urlopen(request, timeout=60) as response, open(part, "wb") as out:
            for block in iter(lambda: response.read(1 << 20), b""):
                out.write(block)
                digest.update(block)
                got += len(block)
                step = got * 100 // size
                if step != shown:
                    shown = step
                    if progress:
                        progress(got, size)
                    elif sys.stdout.isatty() and step % 10 == 0:
                        print(f"\r    {min(100, step)} %", end="", flush=True)
        if sys.stdout.isatty():
            print()
    except OSError as e:
        part.unlink(missing_ok=True)
        raise InstallError(f"{path.name}: download failed: {e}")
    if digest.hexdigest() != sha:
        part.unlink(missing_ok=True)
        raise InstallError(f"{path.name}: SHA-256 does not match; the file is not used")
    os.replace(part, path)


def fetch_model(model: str, progress=None):
    """One model, as the calibration fetches it to compare. Raises InstallError."""
    name, sha, size = engine.MODELS[model]
    download(engine.model_url(model), engine.MODELS_DIR / name, sha, size, progress)


def restart_bridge(wait: float = 10.0) -> str:
    """Building stopped the bridge that ran, and nothing else would start the new one before the next
    `clida restart`: ask the running CLIDA to. What to tell the user."""
    port = int(os.environ.get("CLIDA_PORT", 47321))
    try:
        token = (STATE_DIR / "token").read_text().strip()
    except OSError:
        token = ""
    request = urllib.request.Request(f"http://127.0.0.1:{port}/api/voice/bridge", data=b"{}", method="POST",
                                     headers={"Cookie": f"clida_token={token}", "Content-Type": "application/json"})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # never through a proxy
    deadline = time.monotonic() + wait
    while True:
        try:
            with opener.open(request, timeout=60) as response:
                answer = json.load(response)
        except (OSError, ValueError):
            return "the bridge that ran was stopped; CLIDA starts the new one with: clida restart"
        reason = answer.get("reason")
        if answer.get("started"):
            return "bridge started again"
        if reason != "connected" or time.monotonic() > deadline:
            break
        time.sleep(0.5)  # the server has not yet noticed that the old bridge is gone
    if reason == "connected":
        return "a bridge is connected"
    if reason == "off":
        return "voice input is off: no bridge started"
    return f"the bridge did not start again ({answer.get('message') or reason}): clida restart"


def install(model: str, bridge: bool) -> int:
    say("CLIDA voice input: install")
    missing = missing_tools(bridge)
    if missing:
        say(f"Missing: {', '.join(missing)}. Install with:\n  {tools_hint(missing)}")
        return 1
    try:
        say("1. Speech recognition (whisper.cpp)")
        fetch_source()
        build_worker()
        say("2. Models")
        download(engine.vad_url(), engine.MODELS_DIR / engine.VAD[0], engine.VAD[1], engine.VAD[2])
        download(engine.detect_url(), engine.MODELS_DIR / engine.DETECT[0], engine.DETECT[1], engine.DETECT[2])
        name, sha, size = engine.MODELS[model]
        download(engine.model_url(model), engine.MODELS_DIR / name, sha, size)
        say("3. Host bridge")
        if not bridge:
            say("  skipped (--no-bridge)")
        elif launch.supported():
            if launch.built() and not launch.stale():
                say(f"  up to date: {launch.windows_home() / launch.EXE}")
            else:
                target, stopped = launch.build(say)
                say(f"  built: {target}")
                if stopped:
                    say(f"  {restart_bridge()}")
        else:
            say("  none for this platform yet (bridge/macos/README.md)")
    except (InstallError, OSError, subprocess.SubprocessError) as e:
        say(f"\nFailed: {e}")
        return 1
    say("\nDone. Switch voice input on in CLIDA: Settings › Features › Voice input (Einstellungen › Funktionen › Spracheingabe).")
    return 0


def status() -> int:
    values = Settings().snapshot()
    check = engine.Engine(lambda: values)
    commit = source_commit()
    rows = [
        ("feature", "on" if effective(values, "voice") else "off"),
        ("whisper.cpp", WHISPER_TAG if commit == WHISPER_COMMIT else (commit or "not fetched")),
        ("worker", (str(engine.BIN) + (" (out of date: clida voice install)" if check.stale() else ""))
         if os.access(engine.BIN, os.X_OK) else "not built"),
        ("model", f"{check.model_name()} " + ("there" if (engine.MODELS_DIR / engine.MODELS[check.model_name()][0]).is_file() else "missing")),
        ("VAD model", "there" if (engine.MODELS_DIR / engine.VAD[0]).is_file() else "missing"),
        ("language", "base there" if (engine.MODELS_DIR / engine.DETECT[0]).is_file() else "base missing (slower)"),
        ("host bridge", (("built" + (" (out of date: built again when it starts)" if launch.stale() else ""))
                         if launch.built() else "not built") if launch.supported() else "none for this platform yet"),
    ]
    for key, value in rows:
        say(f"{key:12} {value}")
    return 0 if check.status()["installed"] else 1


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="clida voice")
    sub = parser.add_subparsers(dest="command", required=True)
    inst = sub.add_parser("install", help="build whisper.cpp and the host bridge, fetch the model")
    inst.add_argument("--model", choices=tuple(engine.MODELS), help="instead of the one the settings name")
    inst.add_argument("--no-bridge", action="store_true", help="do not build the host bridge")
    sub.add_parser("status", help="what is installed")
    args = parser.parse_args(argv)
    if args.command == "status":
        return status()
    model = args.model or engine.Engine(Settings().snapshot).model_name()
    return install(model, not args.no_bridge)


if __name__ == "__main__":
    sys.exit(main())
