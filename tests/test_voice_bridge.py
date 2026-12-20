"""The voice endpoints as a bridge and a window meet them: a real server on a free port, spoken to
over real WebSockets. Who gets in (the proofs, Origin, feature), the hello, versions, broken
messages, silence, a second bridge, a bridge that goes mid-recording, and a whole recording from the
hotkey to the window's result. The engine is a stand-in; no host bridge is started."""

import base64
import json
import os
import socket
import struct
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from tests import support as S
from clida import settings, web
from clida.app import Desk
from clida.voice import bridge as B
from clida.voice import launch
from clida.voice import protocol as P

TOKEN = "t" * 32


class Client:
    """Just enough of a WebSocket client (RFC 6455) for the tests."""

    def __init__(self, address, path, headers):
        self.sock = socket.create_connection(address, timeout=5)
        key = base64.b64encode(os.urandom(16)).decode()
        lines = [f"GET {path} HTTP/1.1", "Host: 127.0.0.1:0", "Upgrade: websocket", "Connection: Upgrade",
                 f"Sec-WebSocket-Key: {key}", "Sec-WebSocket-Version: 13", *(f"{k}: {v}" for k, v in headers.items())]
        self.sock.sendall(("\r\n".join(lines) + "\r\n\r\n").encode())
        self.file = self.sock.makefile("rb")
        self.status = int(self.file.readline().split()[1])
        self.headers = {}
        while (line := self.file.readline()) not in (b"\r\n", b""):
            name, _, value = line.decode().partition(":")
            self.headers[name.strip().lower()] = value.strip()
        length = int(self.headers.get("content-length", 0))
        if self.status != 101:
            self.file.read(length)  # read all: a socket closed with unread data ends with a reset
        self.close_code = None

    def send(self, payload, opcode=1):
        data = json.dumps(payload).encode() if isinstance(payload, dict) else payload
        mask = os.urandom(4)
        n = len(data)
        head = struct.pack("!B", 0x80 | opcode)
        head += struct.pack("!B", 0x80 | n) if n < 126 else struct.pack("!BH", 0x80 | 126, n)
        self.sock.sendall(head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def recv(self, timeout=5):
        """The next text message as a dict; None once the server closed (close_code says how)."""
        self.sock.settimeout(timeout)
        while True:
            head = self.file.read(2)
            if len(head) < 2:
                return None
            opcode, n = head[0] & 0x0F, head[1] & 0x7F
            if n == 126:
                n = struct.unpack("!H", self.file.read(2))[0]
            elif n == 127:
                n = struct.unpack("!Q", self.file.read(8))[0]
            data = self.file.read(n)
            if opcode == 8:
                self.close_code = struct.unpack("!H", data[:2])[0] if len(data) >= 2 else None
                return None
            if opcode == 1:
                return json.loads(data)

    def until(self, kind, timeout=5):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            msg = self.recv(deadline - time.monotonic())
            if msg is None:
                raise AssertionError(f"closed ({self.close_code}) before {kind}")
            if msg["type"] == kind:
                return msg
        raise AssertionError(f"no {kind}")

    def close(self):
        """Gone, as a process that ends is: no close frame. shutdown, since the file keeps the socket open."""
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.file.close()
        self.sock.close()


class Engine:
    def transcribe(self, pcm, language, prompt):
        return {"text": f"Äh, ich habe {len(pcm)} Bytes gesagt.", "language": "de"}

    def status(self):
        return {"installed": True, "model": "small"}

    def warm(self):
        pass


HELLO = {"type": "hello", "protocol": 2, "min": 2, "os": "windows", "version": "test", "caps": ["hotkey", "mic"]}
NONCE = "0123456789abcdef" * 2


class Base(unittest.TestCase):
    def setUp(self):
        S.reset()
        settings.SETTINGS_FILE.unlink(missing_ok=True)
        self.addCleanup(settings.SETTINGS_FILE.unlink, missing_ok=True)
        patcher = mock.patch.object(launch, "supported", return_value=False)  # no host bridge is started
        patcher.start()
        self.addCleanup(patcher.stop)
        self.desk = Desk("claude")
        self.desk.voice._engine = Engine()
        self.desk.settings.update({"voice": "on", "voiceMode": "hold"})  # the tests of tapping say so
        self.server = web.make_server(self.desk, TOKEN, "127.0.0.1", 0)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def bridge(self, hello=True, proof=None, **headers):
        """A bridge as PROTOCOL.md#connecting says: its nonce, the server's proof checked, its own in
        the hello. proof: another one to send (a bridge with another token)."""
        client = Client(self.server.server_address, "/ws/voice/bridge", {"Authorization": f"Clida-Bridge {NONCE}", **headers})
        self.addCleanup(client.close)
        if client.status == 101:
            server_nonce = client.headers["x-clida-nonce"]
            self.assertEqual(client.headers["x-clida-proof"], B.proof("server", NONCE, server_nonce), "the server knows the token")
            client.proof = B.proof("bridge", NONCE, server_nonce) if proof is None else proof
            if hello:
                client.send({**HELLO, "proof": client.proof})
                client.welcome = client.until("welcome")
        return client

    def window(self, **headers):
        client = Client(self.server.server_address, "/ws/voice/events",
                        {"Cookie": f"clida_token={TOKEN}", "Origin": "http://localhost:0", **headers})
        self.addCleanup(client.close)
        return client


class Gate(Base):
    def test_proofs_and_no_origin(self):
        def status(headers):
            client = Client(self.server.server_address, "/ws/voice/bridge", headers)
            self.addCleanup(client.close)
            return client.status
        self.assertEqual(status({}), 403)
        self.assertEqual(status({"Authorization": f"Bearer {B.token()}"}), 403, "version 1's token as it is: refused")
        fixtures = json.loads((Path(__file__).parent.parent / "bridge" / "fixtures" / "messages.json").read_text())
        for header in fixtures["auth"]["bad_headers"]:
            self.assertEqual(status({"Authorization": header}), 403, header)
        self.assertEqual(self.bridge(hello=False, Origin="http://localhost:0").status, 403,
                         "a browser always sends Origin: no web page gets in")
        self.assertEqual(status({"Cookie": f"clida_token={TOKEN}"}), 403, "the window's cookie does not open the bridge's channel")
        self.assertEqual(self.bridge(hello=False).status, 101)

    def test_a_wrong_or_missing_proof(self):
        for proof in ("0" * 64, ""):
            client = self.bridge(hello=False, proof=proof)
            client.send({**HELLO, "proof": proof} if proof else HELLO)
            self.assertIsNone(client.recv())
            self.assertEqual(client.close_code, P.CLOSE_UNAUTHORIZED)
        self.assertFalse(self.desk.voice.bridge_connected())

    def test_the_proofs_of_the_fixtures(self):
        auth = json.loads((Path(__file__).parent.parent / "bridge" / "fixtures" / "messages.json").read_text())["auth"]
        for role in ("server", "bridge"):
            self.assertEqual(B.proof(role, auth["bridge_nonce"], auth["server_nonce"], auth["token"]), auth[f"{role}_proof"])

    def test_the_token_lives_in_memory_only(self):
        B.OLD_TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
        B.OLD_TOKEN_FILE.write_text("left by version 1")
        with mock.patch.object(B, "_token", None):
            first = B.token()
            self.assertEqual(B.token(), first)
            self.assertGreaterEqual(len(first), 40)
            self.assertFalse(B.OLD_TOKEN_FILE.exists(), "the one version 1 kept on disk is gone")
        with mock.patch.object(B, "_token", None):
            self.assertNotEqual(B.token(), first, "a new one with each start of the server")

    def test_feature_off(self):
        self.desk.settings.update({"voice": "off"})
        self.assertEqual(self.bridge(hello=False).status, 403)
        self.assertEqual(self.window().status, 403)

    def test_window_needs_cookie_and_origin(self):
        self.assertEqual(Client(self.server.server_address, "/ws/voice/events", {"Origin": "http://localhost:0"}).status, 403)
        no_origin = Client(self.server.server_address, "/ws/voice/events", {"Cookie": f"clida_token={TOKEN}"})
        self.addCleanup(no_origin.close)
        self.assertEqual(no_origin.status, 403)
        self.assertEqual(self.window(Origin="http://evil.example").status, 403)
        self.assertEqual(self.window().status, 101)


class Handshake(Base):
    def test_welcome(self):
        client = self.bridge()
        self.assertEqual(client.welcome, {"type": "welcome", "protocol": 2,
                                          "config": {"hotkey": "ctrl+alt+space", "device": "", "max_seconds": 120}})
        client.send({"type": "ping"})
        self.assertEqual(client.until("pong"), {"type": "pong"})

    def test_no_version_in_common(self):
        client = self.bridge(hello=False)
        client.send({**HELLO, "protocol": 4, "min": 3, "proof": client.proof})
        error = client.until("error")
        self.assertEqual((error["code"], error["min"], error["protocol"]), ("protocol_unsupported", 2, 2))
        self.assertIsNone(client.recv())
        self.assertEqual(client.close_code, P.CLOSE_UNSUPPORTED)

    def test_something_else_first(self):
        client = self.bridge(hello=False)
        client.send({"type": "hotkey", "state": "down"})
        self.assertIsNone(client.recv())
        self.assertEqual(client.close_code, P.CLOSE_PROTOCOL)

    def test_no_hello_in_time(self):
        with mock.patch.object(B, "HELLO_WAIT", 0.3):
            client = self.bridge(hello=False)
            self.assertIsNone(client.recv())
        self.assertEqual(client.close_code, P.CLOSE_TIMEOUT)

    def test_broken_message(self):
        client = self.bridge()
        client.send({"type": "rec.started", "id": "seven"})
        self.assertIsNone(client.recv())
        self.assertEqual(client.close_code, P.CLOSE_PROTOCOL)
        # The close frame goes out first, the bridge is let go of after it: wait for that.
        deadline = time.monotonic() + 3
        while self.desk.voice.bridge_connected() and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertFalse(self.desk.voice.bridge_connected())

    def test_frames_a_client_may_not_send(self):
        ping = json.dumps({"type": "ping"}).encode()
        for raw in (bytes([0x81, len(ping)]) + ping,  # not masked
                    bytes([0xC1, 0x80 | len(ping)]) + bytes(4) + ping,  # a reserved bit
                    bytes([0x89, 0x80 | 126]) + (126).to_bytes(2, "big") + bytes(4) + bytes(126)):  # a long ping
            client = self.bridge()
            client.sock.sendall(raw)
            while client.recv() is not None:
                pass

    def test_unknown_types_are_fine(self):
        client = self.bridge()
        client.send({"type": "telemetry", "x": 1})
        client.send({"type": "ping"})
        self.assertEqual(client.until("pong")["type"], "pong")


class Heartbeat(Base):
    def test_server_pings(self):
        with mock.patch.object(B, "PING_EVERY", 0.2):
            client = self.bridge()
            self.assertEqual(client.until("ping", timeout=3), {"type": "ping"})

    def test_silent_bridge_is_dropped(self):
        with mock.patch.object(B, "SILENCE_MAX", 0.5):
            client = self.bridge()
            deadline = time.monotonic() + 5
            while client.recv(deadline - time.monotonic()) is not None:
                pass
        self.assertEqual(client.close_code, P.CLOSE_TIMEOUT)
        deadline = time.monotonic() + 3
        while self.desk.voice.bridge_connected() and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertFalse(self.desk.voice.bridge_connected())


class Recording(Base):
    def speak(self, client, seconds=1.0):
        """What a bridge does after rec.start: confirm, send audio in frames of 100 ms."""
        start = client.until("rec.start")
        client.send({"type": "rec.started", "id": start["id"]})
        frame = struct.pack("<1600h", *([4000, -4000] * 800))
        frames = int(seconds * 10)
        for seq in range(frames):
            client.send(P.pack_audio(start["id"], seq, frame), opcode=2)
        return start["id"], frames

    def test_from_the_hotkey_to_the_window(self):
        window = self.window()
        self.assertFalse(window.until("state")["bridge"]["connected"])
        bridge = self.bridge()
        self.assertTrue(window.until("state")["bridge"]["connected"])
        bridge.send({"type": "hotkey", "state": "down"})
        uid, frames = self.speak(bridge)
        bridge.send({"type": "hotkey", "state": "up"})
        self.assertEqual(bridge.until("rec.stop")["id"], uid)
        bridge.send({"type": "rec.ended", "id": uid, "frames": frames, "reason": "stopped"})
        result = window.until("result")
        self.assertEqual((result["id"], result["raw"], result["text"]),
                         (uid, "Äh, ich habe 32000 Bytes gesagt.", "Ich habe 32000 Bytes gesagt."))
        self.assertEqual(bridge.until("focus"), {"type": "focus"}, "the window comes up for the preview")

    def test_the_windows_button(self):
        window = self.window()
        bridge = self.bridge()
        window.send({"type": "button", "state": "down"})
        uid, frames = self.speak(bridge)
        window.send({"type": "button", "state": "up"})
        bridge.until("rec.stop")
        bridge.send({"type": "rec.ended", "id": uid, "frames": frames})
        self.assertEqual(window.until("result")["id"], uid)

    def test_a_window_that_goes_lets_go_of_its_button(self):
        window = self.window()
        bridge = self.bridge()
        window.send({"type": "button", "state": "down"})
        bridge.until("rec.start")
        window.close()
        self.assertEqual(bridge.until("rec.stop")["type"], "rec.stop")

    def test_bridge_goes_mid_recording(self):
        window = self.window()
        bridge = self.bridge()
        bridge.send({"type": "hotkey", "state": "down"})
        self.speak(bridge, 0.5)
        bridge.close()
        self.assertEqual(window.until("error")["code"], "bridge_lost")
        self.assertFalse(window.until("state")["bridge"]["connected"])

    def test_a_second_bridge_replaces_the_first(self):
        first = self.bridge()
        self.bridge()
        while first.recv() is not None:
            pass
        self.assertEqual(first.close_code, P.CLOSE_REPLACED)
        self.assertTrue(self.desk.voice.bridge_connected())

    def test_gap_in_the_audio(self):
        bridge = self.bridge()
        bridge.send({"type": "hotkey", "state": "down"})
        start = bridge.until("rec.start")
        bridge.send(P.pack_audio(start["id"], 1, b"\0\0"), opcode=2)
        while bridge.recv() is not None:
            pass
        self.assertEqual(bridge.close_code, P.CLOSE_PROTOCOL)

    def test_tapped_ends_at_a_pause(self):
        self.desk.settings.update({"voiceMode": "auto", "voiceSilence": "0.8"})
        window = self.window()
        bridge = self.bridge()
        bridge.send({"type": "hotkey", "state": "down"})
        bridge.send({"type": "hotkey", "state": "up"})
        uid, frames = self.speak(bridge, 1.0)  # speech, a second
        quiet = struct.pack("<1600h", *([3, -3] * 800))
        for seq in range(frames, frames + 9):
            bridge.send(P.pack_audio(uid, seq, quiet), opcode=2)
        self.assertEqual(bridge.until("rec.stop")["id"], uid, "the pause ended it, not the key")
        bridge.send({"type": "rec.ended", "id": uid, "frames": frames + 9})
        self.assertEqual(window.until("result")["id"], uid)

    def test_the_bridge_chooses_the_microphone(self):
        bridge = self.bridge()
        bridge.send({"type": "device", "device": "Mikrofon (DGM20 USB Microphone)"})
        config = bridge.until("config")["config"]
        self.assertEqual(config["device"], "Mikrofon (DGM20 USB Microphone)")
        self.assertEqual(self.desk.settings.snapshot()["voiceMicrophone"], "Mikrofon (DGM20 USB Microphone)")
        bridge.send({"type": "device", "device": ""})
        self.assertEqual(bridge.until("config")["config"]["device"], "")
        self.assertIsNone(self.desk.settings.snapshot()["voiceMicrophone"], "the default again")

    def test_switched_off_sends_the_bridge_away(self):
        bridge = self.bridge()
        self.desk.update_settings({"voice": "off"})
        self.assertEqual(bridge.until("bye"), {"type": "bye", "reason": "disabled"})
        self.assertIsNone(bridge.recv())
        self.assertEqual(bridge.close_code, 1000)

    def test_too_many_status_messages(self):
        bridge = self.bridge()
        for _ in range(B.STATUS_MAX + 1):
            bridge.send({"type": "status", "mic": "ok"})
        while bridge.recv() is not None:
            pass
        self.assertEqual(bridge.close_code, P.CLOSE_PROTOCOL)

    def test_a_window_is_told_its_number(self):
        window = self.window()
        first = window.recv()
        self.assertEqual(first["type"], "window")
        self.assertIsInstance(first["id"], int)


class Calibration(Base):
    def test_window_drives_the_calibration(self):
        window = self.window()
        bridge = self.bridge()
        window.send({"type": "calib.start", "own": ["Prüfe WMS-1234."]})
        state = window.until("calib.state")
        self.assertTrue(state["active"])
        self.assertEqual(state["sentences"][-1]["text"], "Prüfe WMS-1234.")
        window.send({"type": "calib.expect", "index": 3})
        bridge.send({"type": "hotkey", "state": "down"})
        uid, frames = Recording.speak(self, bridge)
        bridge.send({"type": "hotkey", "state": "up"})
        bridge.until("rec.stop")
        bridge.send({"type": "rec.ended", "id": uid, "frames": frames})
        take = window.until("calib.take")
        self.assertEqual(take["index"], 3)
        self.assertIn("Bytes gesagt", take["heard"])
        window.send({"type": "calib.cancel"})
        self.assertFalse(window.until("calib.state")["active"])

    def test_a_reloaded_window_ends_its_calibration(self):
        window = self.window()
        self.bridge()
        window.send({"type": "calib.start", "own": []})
        self.assertTrue(window.until("calib.state")["active"])
        self.assertTrue(self.desk.voice.snapshot()["calibrating"])
        window.close()  # F5: no close event of the dialog, no calib.cancel
        deadline = time.monotonic() + 3
        while self.desk.voice.snapshot()["calibrating"] and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertIsNone(self.desk.voice.snapshot()["calibrating"])

    def test_a_broken_calibration_message(self):
        window = self.window()
        window.send({"type": "calib.expect", "index": "drei"})
        while window.recv() is not None:  # the state first, then the close
            pass
        self.assertEqual(window.close_code, P.CLOSE_PROTOCOL)


class Outlets(unittest.TestCase):
    """A peer that does not read: the core is never held, and ending never blocks (the review's V-09)."""

    class Stuck:
        def __init__(self):
            self.release, self.aborted, self.sent = threading.Event(), False, []

        def send_json(self, msg):
            self.release.wait(5)
            self.sent.append(msg)

        def close(self, code, reason):
            self.sent.append(("close", code))

        def abort(self):
            self.aborted = True
            self.release.set()

    def test_full_queue_drops_the_peer_and_end_returns(self):
        sock = self.Stuck()
        out = B.Outlet(sock, 4, "test")
        for n in range(10):
            out.put({"n": n})
        self.assertTrue(sock.aborted, "hopelessly behind: dropped")
        began = time.monotonic()
        out.end()
        out.finish(2)
        self.assertLess(time.monotonic() - began, 2.5)

    def test_levels_go_first(self):
        sock = self.Stuck()
        out = B.Outlet(sock, 4, "test", droppable=lambda e: e.get("type") == "level")
        for _ in range(6):
            out.put({"type": "level"})
        self.assertFalse(sock.aborted, "level events are dropped, the window is not")
        sock.release.set()
        out.finish()

    def test_a_close_ends_it(self):
        sock = self.Stuck()
        sock.release.set()
        out = B.Outlet(sock, 4, "test")
        out.put({"a": 1})
        out.put(("close", 4002, "replaced"))
        out.put({"b": 2})
        out.finish()
        self.assertEqual(sock.sent, [{"a": 1}, ("close", 4002)])
        self.assertTrue(sock.aborted, "shut after the close: the reader ends too")


class Routes(Base):
    def test_start_bridge_route(self):
        import http.client
        connection = http.client.HTTPConnection(*self.server.server_address, timeout=5)
        connection.request("POST", "/api/voice/bridge", "{}", {"Cookie": f"clida_token={TOKEN}", "Host": "localhost:0",
                                                               "Content-Type": "application/json"})
        answer = connection.getresponse()
        self.assertEqual((answer.status, json.loads(answer.read())), (200, {"started": False, "reason": "off"}))
        connection.close()


if __name__ == "__main__":
    unittest.main()
