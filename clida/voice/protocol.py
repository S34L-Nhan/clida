"""The messages between the server and a host bridge, version 2 (described for people in
bridge/PROTOCOL.md; bridge/fixtures/messages.json holds examples both sides test against).

Control messages are JSON objects in text frames, {"type": ..., ...}. Audio goes in binary frames:
an 8-byte header (kind, reserved, utterance id, sequence number; little-endian) and then PCM,
signed 16-bit little-endian, mono, 16 kHz.

A field the receiver does not know is ignored, and so is a message of a type it does not know:
adding either needs no new version. Only a change the other side cannot ignore raises PROTOCOL.
"""

import json
import re
import struct

PROTOCOL = 2  # the newest version this server speaks (2: both sides prove they know the token)
MIN_PROTOCOL = 2  # the oldest: a bridge of version 1 sent its token to whoever listened

RATE = 16000  # samples per second
SAMPLE_BYTES = 2  # s16le, mono
BYTES_PER_SECOND = RATE * SAMPLE_BYTES

AUDIO = 1  # the one kind of binary frame so far
HEADER = struct.Struct("<BBHI")  # kind, reserved, utterance id, sequence number
FRAME_PCM_MAX = BYTES_PER_SECOND  # a bridge sends about 100 ms a frame; one second at most
TEXT_MAX = 16 * 1024  # bytes of one JSON message
FIELD_MAX = 200  # characters of a string field
LIST_MAX = 32  # entries of a list field (the microphones)
ID_MAX = 0xFFFF

# WebSocket close codes (4000-4999 are for applications).
CLOSE_UNSUPPORTED = 4001  # no protocol version in common; the reason names the server's range
CLOSE_REPLACED = 4002  # another bridge connected
CLOSE_PROTOCOL = 4003  # a message broke the protocol
CLOSE_TIMEOUT = 4004  # nothing heard for too long
CLOSE_UNAUTHORIZED = 4005  # the hello's proof is wrong: the bridge has another server's token (end)

# What a bridge may send: type -> {field: (kind, required)}. kind is int, str, list (of str), bool,
# or a tuple of the allowed strings.
FROM_BRIDGE = {
    "hello": {"protocol": (int, True), "min": (int, True), "os": (str, True), "version": (str, True),
              "caps": (list, False), "proof": (str, False)},
    "hotkey": {"state": (("down", "up"), True)},
    "rec.started": {"id": (int, True)},
    "rec.ended": {"id": (int, True), "frames": (int, True), "reason": (str, False)},
    "status": {"mic": (("ok", "denied", "missing", "error"), False), "hotkey": (("registered", "taken", "invalid"), False),
               "devices": (list, False), "device": (str, False)},
    "error": {"code": (str, True), "message": (str, False), "id": (int, False)},  # id: the recording it ended
    "device": {"device": (str, True)},  # the microphone chosen in the bridge's menu ("": the default)
    "ping": {},
    "pong": {},
}

# What the window may send on its events socket.
FROM_WINDOW = {
    "button": {"state": (("down", "up"), True)},
    "cancel": {},
    "active": {},  # the window has the focus: a dictation from the hotkey goes to it
    "ping": {},
    # The calibration (calibrate.py): begin it with the user's own sentences, say which sentence the
    # next recording is for, measure, drop it, fetch a model to compare.
    "calib.start": {"own": (list, False)},  # the core answers calib.state with the calibration's id
    "calib.expect": {"index": (int, True)},
    "calib.analyze": {"models": (list, False)},
    "calib.cancel": {},
    "calib.download": {"model": (str, True)},
}

_TYPE = re.compile(r"[a-z][a-z.]{0,31}")


class ProtocolError(ValueError):
    """A message that breaks the protocol: the connection is closed with CLOSE_PROTOCOL."""


class Unsupported(ValueError):
    """No version both sides speak."""


def parse(payload: bytes, table: dict):
    """The message in a text frame, its fields checked against table; None for a type not in it
    (ignored, see the module's docstring). Fields not in the table are dropped. Raises ProtocolError."""
    if len(payload) > TEXT_MAX:
        raise ProtocolError("message too long")
    try:
        msg = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise ProtocolError("not JSON")
    if not isinstance(msg, dict):
        raise ProtocolError("not an object")
    kind = msg.get("type")
    if not isinstance(kind, str) or not _TYPE.fullmatch(kind):
        raise ProtocolError("no type")
    fields = table.get(kind)
    if fields is None:
        return None
    out = {"type": kind}
    for name, (expected, required) in fields.items():
        if name not in msg:
            if required:
                raise ProtocolError(f"{kind}: {name} missing")
            continue
        out[name] = _check(kind, name, msg[name], expected)
    return out


def _check(kind: str, name: str, value, expected):
    bad = ProtocolError(f"{kind}: {name} invalid")
    if isinstance(expected, tuple):
        if value not in expected:
            raise bad
    elif expected is int:
        if type(value) is not int or not 0 <= value <= 0xFFFFFFFF:
            raise bad
    elif expected is str:
        if not isinstance(value, str) or len(value) > FIELD_MAX:
            raise bad
    elif expected is list:
        if (not isinstance(value, list) or len(value) > LIST_MAX
                or not all(isinstance(item, str) and len(item) <= FIELD_MAX for item in value)):
            raise bad
    elif expected is bool:
        if not isinstance(value, bool):
            raise bad
    return value


def negotiate(hello: dict) -> int:
    """The version to speak with a bridge: the newest in both ranges. Raises Unsupported."""
    newest, oldest = hello["protocol"], hello["min"]
    if oldest > newest:
        raise ProtocolError("hello: min above protocol")
    version = min(newest, PROTOCOL)
    if version < max(oldest, MIN_PROTOCOL):
        raise Unsupported(f"server speaks {MIN_PROTOCOL}-{PROTOCOL}, bridge {oldest}-{newest}")
    return version


def pack_audio(utterance: int, seq: int, pcm: bytes) -> bytes:
    return HEADER.pack(AUDIO, 0, utterance, seq) + pcm


def unpack_audio(frame: bytes) -> tuple:
    """(utterance id, sequence number, PCM) of a binary frame. Raises ProtocolError."""
    if len(frame) < HEADER.size:
        raise ProtocolError("audio frame too short")
    kind, _, utterance, seq = HEADER.unpack_from(frame)
    if kind != AUDIO:
        raise ProtocolError(f"unknown frame kind {kind}")
    pcm = frame[HEADER.size:]
    if len(pcm) > FRAME_PCM_MAX or len(pcm) % SAMPLE_BYTES:
        raise ProtocolError("audio frame of a bad size")
    return utterance, seq, pcm


def message(kind: str, **fields) -> dict:
    """A message for the bridge or the window."""
    return {"type": kind, **fields}


# -- the hotkey, as the settings hold it and a bridge gets it -------------------------------------
# Written like CLIDA's other shortcuts: modifiers, then one key, joined by "+" ("ctrl+alt+space").
# A bridge registers it with the system (Windows: RegisterHotKey), so only keys every platform can
# register: letters, digits, F-keys, space and a few named ones. A key that types something needs Ctrl,
# Alt or Win, or it could not be typed any more (Shift+A would take every capital A). Pause cannot be
# held (Windows reports it pressed and let go at once), so it is no hotkey.

HOTKEY_MODIFIERS = ("ctrl", "alt", "shift", "win")  # in this order; win is Cmd on a Mac
HOTKEY_NAMED = ("space", "insert", "delete", "home", "end", "pageup", "pagedown", "up", "down", "left", "right",
                "scrolllock")
HOTKEY_ALONE = {*(f"f{n}" for n in range(1, 25)), "scrolllock", "insert"}  # need no modifier, or Shift only
HOTKEY_DEFAULT = "ctrl+alt+space"
_KEY = re.compile(r"[a-z0-9]|f(?:[1-9]|1[0-9]|2[0-4])")


def parse_hotkey(text) -> str:
    """The hotkey in its normal form (modifiers in HOTKEY_MODIFIERS' order). Raises ValueError."""
    if not isinstance(text, str) or len(text) > 40:
        raise ValueError("not a hotkey")
    parts = [part.strip().lower() for part in text.split("+")]
    *mods, key = parts
    if not key or (not _KEY.fullmatch(key) and key not in HOTKEY_NAMED):
        raise ValueError(f"unknown key {key!r}")
    if len(set(mods)) != len(mods) or any(mod not in HOTKEY_MODIFIERS for mod in mods):
        raise ValueError("unknown or repeated modifier")
    if not set(mods) - {"shift"} and key not in HOTKEY_ALONE:
        raise ValueError(f"{key} needs ctrl, alt or win")
    return "+".join([mod for mod in HOTKEY_MODIFIERS if mod in mods] + [key])


def valid_hotkey(text) -> bool:
    try:
        parse_hotkey(text)
    except ValueError:
        return False
    return True
