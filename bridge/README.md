# Host bridges

[← Voice input](../docs/voice.md) · [Protocol](PROTOCOL.md)

CLIDA's server runs in WSL (or natively on a Mac), its window in the browser on the host. Neither can register a global hotkey or reliably record the host's microphone: a Python library such as `keyboard` sees no Windows keys from inside WSL, and WSLg's audio bridge is fragile. So that part is a small native program for each host, a *bridge*, which talks to the server over one WebSocket ([PROTOCOL.md](PROTOCOL.md)). Everything else, from when a recording starts to what happens to its text, is the server's (`clida/voice`), the same on every platform.

| Folder | Platform | State |
|---|---|---|
| [`windows/`](windows) | Windows 10 and 11, for CLIDA on WSL | Done |
| [`macos/`](macos/README.md) | macOS | Planned, to be built once it can be tested on a Mac |
| — | Linux | Later; the protocol is ready for it |

`fixtures/messages.json` holds examples of the protocol; the server's tests and each bridge's self-test check against them.

## The Windows bridge

C11 and the Win32 API only: no runtime to install, no third-party code. `clida voice install` compiles it in WSL with MinGW-w64 (`sudo apt install mingw-w64`), statically, into one `clida-voice.exe` without DLLs in `%LOCALAPPDATA%\clida\voice-bridge` (`clida/voice/launch.py`). No binary is kept in the repository.

| File | What it does |
|---|---|
| `main.c` | Entry point (one instance at a time), the bridge's logic between server, hotkey and microphone, and `--selftest` |
| `link.c` | The WebSocket over WinHTTP (no proxy: localhost must not go through a company proxy; at most a few seconds for the upgrade, since WSL's relay may take a connection to a port it does not know yet and never answer): hello, pings, connecting again, giving up |
| `mic.c` | `waveIn` at 16 kHz, 16 bits, mono, buffers of 100 ms, open only while recording; the privacy setting checked first; the microphones' whole names from the endpoint behind each waveIn device (waveIn's own stop at 31 characters) |
| `tray.c` | The notification area icon, drawn in code (grey: not connected, green: ready, red: recording, amber: a problem), its menu (the microphones to choose from, quit), and bringing CLIDA's window to the front |
| `json.c` | A small JSON reader and writer, bounds-checked |
| `protocol.c` | Messages, audio frames, the hotkey's rules (the same as `clida/voice/protocol.py`), the self-test |

The hotkey is `RegisterHotKey` on the bridge's hidden window; letting go is noticed with `GetAsyncKeyState` for that one key, only while it is held. `json.c` and `protocol.c` are portable: `tests/test_voice_platform.py` builds them on Linux with the address and undefined-behaviour sanitizers, runs the self-test and feeds them broken messages.

It keeps a log next to itself, `bridge.log` (new at each start, at most 256 KB): its connections, the hotkey and the microphone, never audio, text or the token.

The server starts the bridge with `Start-Process`, the URL and token in its environment by way of `WSLENV`. It ends on the server's `bye`, when the server refuses it, when another bridge takes over, after ten minutes without reaching the server, or from its icon's menu.

`clida voice install` builds it; `clida-voice.exe --selftest <path to messages.json> <result file>` checks it against the examples, and `tests/test_voice_platform.py` runs that and a session with a real server. `clida-voice.exe --devices <file>` writes the microphones it sees, also while another bridge runs.

## Adding a bridge

1. Speak [PROTOCOL.md](PROTOCOL.md); pass `fixtures/messages.json` in a self-test.
2. Its files go in `bridge/<platform>/`, and only there: `tests/test_voice_platform.py` checks that `clida/voice` has no platform code beyond `launch.py` and `install.py`.
3. `launch.py`: how to build and start it on that platform (`supported()`, `build()`, `Launcher.start`); `install.py` calls `build()`.
4. A session test in `tests/test_voice_platform.py`, skipped where it cannot run.
