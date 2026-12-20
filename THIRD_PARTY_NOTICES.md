# Third-party notices

CLIDA itself is MIT licensed ([LICENSE](LICENSE)). It ships no third-party code in this repository; what it uses comes onto each machine from where it is published, and keeps its own license.

## Frontend libraries (`npm install`, in `node_modules`)

| Library | License |
|---|---|
| xterm.js and its addons | MIT |
| marked | MIT |
| highlight.js | BSD-3-Clause |
| DOMPurify | MPL-2.0 or Apache-2.0 |

## Voice input (`clida voice install`, in `~/.clida/voice`)

Fetched and built on the machine that uses it, at fixed versions; nothing of it is part of CLIDA or passed on with it.

| What | Version | From | License |
|---|---|---|---|
| whisper.cpp (with ggml), compiled into `clida-whisper` | v1.9.6, commit `96ec4d9823e9` | github.com/ggml-org/whisper.cpp | MIT, © 2023-2026 The ggml authors |
| Whisper models (`ggml-small-q5_1.bin`, `ggml-medium-q5_0.bin`, `ggml-large-v3-turbo-q5_0.bin`; `ggml-base-q5_1.bin` to tell the language) | revision `5359861c739e` | huggingface.co/ggerganov/whisper.cpp | MIT (OpenAI's Whisper weights, MIT, converted for whisper.cpp) |
| Silero VAD model (`ggml-silero-v6.2.0.bin`) | revision `9ffd54a1e1ee` | huggingface.co/ggml-org/whisper-vad | MIT |

whisper.cpp is built without its optional parts (no FFmpeg, no SDL, no curl, no CUDA). `clida-whisper` contains whisper.cpp and ggml, and uses the system's C and C++ runtime and OpenMP (`libgomp`: GPL-3.0 with the GCC Runtime Library Exception, which allows that). On a Mac, ggml also links Apple's Metal and Accelerate frameworks, part of macOS. Each download is checked against its SHA-256 (`clida/voice/engine.py`), the source against its commit (`clida/voice/install.py`).

The Windows bridge (`bridge/windows`) is CLIDA's own C, using only Windows' libraries (WinHTTP, winmm, user32, shell32, gdi32, advapi32, ole32, bcrypt). `clida voice install` compiles it with the MinGW-w64 cross-compiler of the machine (`apt install mingw-w64`), statically: the `.exe` then holds parts of the MinGW-w64 runtime (ZPL-2.1, public domain, and the permissive licenses of gdtoa and a few other files; see `/usr/share/doc/mingw-w64-common/copyright`) and parts of GCC's runtime (`libgcc`: GPL-3.0 with the GCC Runtime Library Exception, which allows that). The `.exe` is built for the machine it runs on and not passed on; whoever passes one on has to pass on the MinGW-w64 runtime's notices with it (the ZPL-2.1 asks for that). The macOS bridge, when it comes, uses only Apple's frameworks.

## Looked at, not used

[OpenWhispr](https://github.com/OpenWhispr/openwhispr) (MIT) and [PipeVoice](https://github.com/SignalEngine/PipeVoice) (MIT) served as references for what a dictation tool does; no code of theirs is in CLIDA.

faster-whisper was considered and left out: it pulls in about twenty Python packages, and one of them, PyAV, ships FFmpeg with the GPL-licensed libx264 and libx265 in its wheels. whisper.cpp needs none of that.
