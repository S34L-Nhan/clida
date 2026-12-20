# The macOS bridge (planned)

[← Bridges](../README.md) · [Protocol](../PROTOCOL.md)

Not built yet: it will be once it can be tested on a Mac. Until then, voice input on macOS has the speech recognition (whisper.cpp builds on a Mac and uses Metal) but no bridge, so no hotkey and no recording; the window says so.

## What it will be

A small Swift command-line program with no third-party code, built by `clida voice install` with `swiftc` from the Xcode command line tools into `~/.clida/voice/bridge/clida-voice`, started by the server like the Windows one (`clida/voice/launch.py`: `supported()` true on macOS, `build()` and `Launcher.start` for it).

| Part | macOS API | Notes |
|---|---|---|
| Hotkey | Carbon `RegisterEventHotKey` (pressed), `CGEventSourceKeyState` for that one key (let go) | Needs no accessibility rights and sees no other keys. `win` in a hotkey is the Command key |
| Microphone | `AVAudioEngine` input node, an `AVAudioConverter` to 16 kHz mono Int16, 100 ms a frame | Asks for the microphone once (`NSMicrophoneUsageDescription`; a command-line tool gets the prompt through its parent, so the bridge may need to be a minimal `.app` bundle, to be tried) |
| Connection | `URLSessionWebSocketTask` | `Authorization` header set on the request; no `Origin` |
| Icon | `NSStatusItem` in the menu bar | Same colours and menu as on Windows |
| Bringing CLIDA up | `NSRunningApplication.activate` for the browser that shows CLIDA's app window | |

## Steps

1. `bridge/macos/Sources/*.swift`: the protocol (pass `fixtures/messages.json` in `--selftest`), the link, hotkey, microphone, menu bar icon.
2. `launch.py`: `supported()` on macOS; `build()` runs `swiftc -O -o … Sources/*.swift`; `Launcher.start` starts it with `CLIDA_BRIDGE_URL` and `CLIDA_BRIDGE_TOKEN` in its environment.
3. `tests/test_voice_platform.py`: the self-test and a session with a real server, on a Mac.
4. `docs/voice.md` and `bridge/README.md`: the state from planned to done.
