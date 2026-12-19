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

C# 5 for the .NET Framework 4.8, which every Windows 10 and 11 has: no SDK, no runtime to install, no third-party code. `clida voice install` copies the sources to `%LOCALAPPDATA%\clida\voice-bridge\src` and compiles them there with the framework's own `csc.exe` into `clida-voice.exe` (`clida/voice/launch.py`). No binary is kept in the repository.

| File | What it does |
|---|---|
| `Program.cs` | Entry point (one instance at a time), the bridge's logic between server, hotkey and microphone, and `--selftest` |
| `Protocol.cs` | Messages, audio frames, the hotkey's rules (the same as `clida/voice/protocol.py`) |
| `Link.cs` | The WebSocket: hello, pings, connecting again, giving up |
| `Hotkey.cs` | `RegisterHotKey` on a message-only window; letting go noticed with `GetAsyncKeyState` for that one key, only while held |
| `Microphone.cs` | `waveIn` at 16 kHz, 16 bits, mono, buffers of 100 ms, open only while recording; the privacy setting checked first |
| `Tray.cs` | The notification area icon (grey: not connected, green: ready, red: recording, amber: a problem), its menu, and bringing CLIDA's window to the front |

The server starts it with `Start-Process`, the URL and token in its environment by way of `WSLENV`. It ends on the server's `bye`, when the server refuses it, when another bridge takes over, after ten minutes without reaching the server, or from its icon's menu.

To build it by hand (from WSL): `clida voice install` builds everything; to test it, `clida-voice.exe --selftest <path to messages.json> <result file>` checks it against the examples, and `tests/test_voice_platform.py` runs that and a session with a real server.

## Adding a bridge

1. Speak [PROTOCOL.md](PROTOCOL.md); pass `fixtures/messages.json` in a self-test.
2. Its files go in `bridge/<platform>/`, and only there: `tests/test_voice_platform.py` checks that `clida/voice` has no platform code beyond `launch.py` and `install.py`.
3. `launch.py`: how to build and start it on that platform (`supported()`, `build()`, `Launcher.start`); `install.py` calls `build()`.
4. A session test in `tests/test_voice_platform.py`, skipped where it cannot run.
