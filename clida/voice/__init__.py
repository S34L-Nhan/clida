"""Voice input: a key held down (or the window's button), speech recorded by a host bridge, turned into
text by whisper.cpp on this machine, cleaned, shown for a check, then sent to the chat.

- protocol.py: the messages between the server and a host bridge (bridge/PROTOCOL.md).
- core.py: what happens between the key and the text, the same for every platform.
- bridge.py: the WebSocket endpoint a host bridge connects to, and its token.
- engine.py: talks to the whisper.cpp worker (native/worker.cpp), a process of its own.
- cleanup.py: filler words and repeats by rule; smoothing by Claude when switched on.
- install.py: builds the worker and the Windows bridge, fetches the models (`clida voice install`).

Platform code lives only in the bridges (bridge/windows, later bridge/macos); nothing in this
package imports any (tests/test_voice_platform.py checks that).
"""

from pathlib import Path

from .. import STATE_DIR

HOME = STATE_DIR / "voice"  # worker, models, bridge token; see install.py
NATIVE = Path(__file__).resolve().parent / "native"
