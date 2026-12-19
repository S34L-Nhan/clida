"""The voice bridge protocol as the server reads it, against the examples a bridge tests with too
(bridge/fixtures/messages.json)."""

import json
import unittest

from clida import ROOT
from clida.voice import protocol as P

FIXTURES = json.loads((ROOT / "bridge" / "fixtures" / "messages.json").read_text())


def encoded(msg) -> bytes:
    return json.dumps(msg).encode()


class Messages(unittest.TestCase):
    def test_valid_ones_pass_with_their_fields(self):
        for msg in FIXTURES["from_bridge"]["valid"]:
            parsed = P.parse(encoded(msg), P.FROM_BRIDGE)
            self.assertEqual(parsed["type"], msg["type"])
            self.assertNotIn("extra", parsed, "fields not in the table are dropped")
            for key, value in parsed.items():
                self.assertEqual(value, msg[key])

    def test_unknown_types_are_ignored(self):
        for msg in FIXTURES["from_bridge"]["ignored"]:
            self.assertIsNone(P.parse(encoded(msg), P.FROM_BRIDGE))

    def test_invalid_ones_break_the_protocol(self):
        for msg in FIXTURES["from_bridge"]["invalid"]:
            with self.assertRaises(P.ProtocolError, msg=msg):
                P.parse(encoded(msg), P.FROM_BRIDGE)

    def test_not_json_or_too_long(self):
        for payload in (b"", b"[1]", b"\xff\xfe", b"{", b'"hello"', b'{"type": ""}'):
            with self.assertRaises(P.ProtocolError, msg=payload):
                P.parse(payload, P.FROM_BRIDGE)
        long = encoded({"type": "error", "code": "x", "message": "y" * P.TEXT_MAX})
        with self.assertRaises(P.ProtocolError):
            P.parse(long, P.FROM_BRIDGE)

    def test_limits_of_fields(self):
        with self.assertRaises(P.ProtocolError):
            P.parse(encoded({"type": "error", "code": "x" * (P.FIELD_MAX + 1)}), P.FROM_BRIDGE)
        with self.assertRaises(P.ProtocolError):
            P.parse(encoded({"type": "status", "devices": ["m"] * (P.LIST_MAX + 1)}), P.FROM_BRIDGE)
        with self.assertRaises(P.ProtocolError, msg="a bool is no id"):
            P.parse(encoded({"type": "rec.started", "id": True}), P.FROM_BRIDGE)

    def test_window_messages(self):
        self.assertEqual(P.parse(b'{"type": "button", "state": "down"}', P.FROM_WINDOW), {"type": "button", "state": "down"})
        self.assertIsNone(P.parse(b'{"type": "hotkey", "state": "down"}', P.FROM_WINDOW), "a window has no hotkey")
        with self.assertRaises(P.ProtocolError):
            P.parse(b'{"type": "button"}', P.FROM_WINDOW)


class Versions(unittest.TestCase):
    def test_negotiate(self):
        for case in FIXTURES["negotiate"]:
            newest, oldest = case["hello"]
            hello = {"protocol": newest, "min": oldest}
            if case["result"] is None:
                with self.assertRaises(P.Unsupported):
                    P.negotiate(hello)
            elif case["result"] == "error":
                with self.assertRaises(P.ProtocolError):
                    P.negotiate(hello)
            else:
                self.assertEqual(P.negotiate(hello), case["result"])


class Audio(unittest.TestCase):
    def test_frames(self):
        for case in FIXTURES["audio"]:
            pcm = bytes.fromhex(case["pcm_hex"])
            frame = P.pack_audio(case["id"], case["seq"], pcm)
            self.assertEqual(frame.hex(), case["frame_hex"])
            self.assertEqual(P.unpack_audio(frame), (case["id"], case["seq"], pcm))

    def test_bad_frames(self):
        for hex_frame in FIXTURES["bad_audio_hex"]:
            with self.assertRaises(P.ProtocolError, msg=hex_frame):
                P.unpack_audio(bytes.fromhex(hex_frame))
        with self.assertRaises(P.ProtocolError, msg="more than a second in one frame"):
            P.unpack_audio(P.pack_audio(1, 0, b"\0" * (P.FRAME_PCM_MAX + 2)))


class Hotkeys(unittest.TestCase):
    def test_valid(self):
        for text, normal in FIXTURES["hotkeys"]["valid"].items():
            self.assertEqual(P.parse_hotkey(text), normal, text)
            self.assertTrue(P.valid_hotkey(text))

    def test_invalid(self):
        for text in FIXTURES["hotkeys"]["invalid"] + [None, 5, "ctrl+" * 20 + "a"]:
            with self.assertRaises(ValueError, msg=text):
                P.parse_hotkey(text)
            self.assertFalse(P.valid_hotkey(text))

    def test_default_is_valid(self):
        self.assertEqual(P.parse_hotkey(P.HOTKEY_DEFAULT), "ctrl+alt+space")


if __name__ == "__main__":
    unittest.main()
