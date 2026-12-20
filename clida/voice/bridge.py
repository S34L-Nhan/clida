"""The WebSocket endpoints of voice input: /ws/voice/bridge for the host bridge, /ws/voice/events
for the windows.

The bridge does not log in with the window's cookie: it gets a token of its own, new with each
start of the server and only in its memory (and the environment of the bridge it starts), which
opens this one channel and nothing else, never the terminals. Neither side sends it: each proves
it knows it (an HMAC over a nonce from both), so a program that listens on the port while the
server is away learns nothing, and the bridge does not record for it (challenge()). web.py also
checks the Host header and that no Origin header came (a browser always sends one).

A connection begins with the bridge's hello and its proof; the server answers welcome (or closes
with 4005 for a wrong proof, 4001 when no version fits). Then both ping now and then; 45 seconds
without a word from the bridge close it (4004). A message that breaks the protocol closes it too
(4003). See bridge/PROTOCOL.md.
"""

import hashlib
import hmac
import queue
import re
import secrets
import socket
import threading
import time
import traceback

from .. import ws
from . import HOME
from . import protocol as P

OLD_TOKEN_FILE = HOME / "bridge-token"  # where version 1 kept a token that never changed: removed
SCHEME = "Clida-Bridge"  # Authorization: Clida-Bridge <the bridge's nonce>
_NONCE = re.compile(r"[0-9a-f]{32}")
HELLO_WAIT = 10  # seconds the bridge has to say hello
SILENCE_MAX = 45  # seconds without a message from the bridge until it counts as gone
PING_EVERY = 15  # seconds between the server's pings
TICK = 0.5  # seconds between the core's checks of what the bridge did not do in time
WINDOW_QUEUE = 256  # events waiting for a slow window: it is dropped beyond (level events at half)
BRIDGE_QUEUE = 512  # messages waiting for a bridge that does not read: it is dropped beyond
STATUS_MAX = 20  # status and device messages a bridge may send in STATUS_WINDOW seconds
STATUS_WINDOW = 10.0

_token_lock = threading.Lock()
_token = None


def token() -> str:
    """The bridge's token: new with each start of the server, in memory only."""
    global _token
    with _token_lock:
        if _token is None:
            _token = secrets.token_urlsafe(32)
            OLD_TOKEN_FILE.unlink(missing_ok=True)
        return _token


def proof(role: str, bridge_nonce: str, server_nonce: str, key: str = None) -> str:
    """What proves that `role` ("server" or "bridge") knows the token: HMAC-SHA256 over both nonces,
    the role first, so one side's proof is never the other's."""
    message = f"clida-voice-{role} {bridge_nonce} {server_nonce}".encode()
    return hmac.new((key or token()).encode(), message, hashlib.sha256).hexdigest()


class Challenge:
    """The upgrade's part of proving (PROTOCOL.md#connecting): the server's nonce and proof go back in
    the 101's headers; the bridge's proof is expected in its hello."""

    def __init__(self, bridge_nonce: str):
        self.server_nonce = secrets.token_hex(16)
        self.server_proof = proof("server", bridge_nonce, self.server_nonce)
        self.bridge_proof = proof("bridge", bridge_nonce, self.server_nonce)

    def headers(self) -> dict:
        return {"X-Clida-Nonce": self.server_nonce, "X-Clida-Proof": self.server_proof}

    def accepts(self, hello: dict) -> bool:
        return hmac.compare_digest(str(hello.get("proof", "")).encode(), self.bridge_proof.encode())


def challenge(header):
    """A Challenge for an Authorization header of the form "Clida-Bridge <32 hex digits>"; None for
    anything else (a token sent as it is, as version 1 did, is refused)."""
    if not isinstance(header, str):
        return None
    scheme, _, nonce = header.partition(" ")
    if scheme != SCHEME or not _NONCE.fullmatch(nonce):
        return None
    return Challenge(nonce)


class Outlet:
    """What goes out on one WebSocket, sent by a thread of its own, in order: a peer that reads
    slowly never holds the core. When the queue is full the peer is hopelessly behind and dropped
    (it connects again and starts afresh); droppable items (level events) go first, at half. A close
    is the last item: after it the socket is shut, so the reader ends too and nothing the peer still
    says (a replaced bridge) reaches the core."""

    def __init__(self, sock, size: int, name: str, droppable=lambda item: False):
        self._sock = sock
        self._size = size
        self._droppable = droppable
        self._queue = queue.Queue(size)
        self._gone = False  # dropped or closed: nothing more goes out
        self._thread = threading.Thread(target=self._run, name=name, daemon=True)
        self._thread.start()

    def put(self, item):
        """item: a message (dict), or ("close", code, reason)."""
        if self._gone:
            return
        if self._droppable(item) and self._queue.qsize() > self._size // 2:
            return
        try:
            self._queue.put_nowait(item)
        except queue.Full:
            self.abort()

    def abort(self):
        """Dropped at once, without a close."""
        self._gone = True
        self._sock.abort()
        self.end()

    def end(self):
        """No more items: what is queued still goes, then the thread ends. Never blocks."""
        try:
            self._queue.put_nowait(None)
        except queue.Full:
            self._gone = True

    def finish(self, timeout: float = 3.0):
        """end(), and wait until what is queued is out (the connection closes when the handler returns)."""
        self.end()
        self._thread.join(timeout)

    def _run(self):
        while True:
            try:
                item = self._queue.get(timeout=1)
            except queue.Empty:
                if self._gone:
                    return
                continue
            if item is None or self._gone:
                return
            try:
                if isinstance(item, tuple):
                    self._gone = True
                    self._sock.close(item[1], item[2])
                    self._sock.abort()
                    return
                self._sock.send_json(item)
            except OSError:
                self._gone = True
                self._sock.abort()
                return


class Link:
    """The server's side of one bridge connection, as the core sees it: sends queue up (Outlet)."""

    def __init__(self, sock):
        self._out = Outlet(sock, BRIDGE_QUEUE, "voice-bridge-send")

    def send(self, msg: dict):
        self._out.put(msg)

    def close(self, code: int, reason: str):
        self._out.put(("close", code, reason))

    def finish(self):
        self._out.finish()


class Pace:
    """At most `most` messages in `window` seconds (status, device): a bridge that sends more is broken."""

    def __init__(self, most: int, window: float, clock=time.monotonic):
        self._most, self._window, self._clock = most, window, clock
        self._times = []

    def ok(self) -> bool:
        now = self._clock()
        self._times = [t for t in self._times if now - t < self._window]
        self._times.append(now)
        return len(self._times) <= self._most


def serve_bridge(sock, conn, core, challenge: Challenge):
    """Talk with one bridge until it goes. sock: the WebSocket after the upgrade; conn: its socket,
    for the read timeouts; challenge: what its hello has to prove."""
    link = Link(sock)
    attached = False
    stop = threading.Event()
    pace = Pace(STATUS_MAX, STATUS_WINDOW)
    try:
        conn.settimeout(HELLO_WAIT)
        is_text, payload = sock.recv()
        hello = P.parse(payload, P.FROM_BRIDGE) if is_text else None
        if not hello or hello["type"] != "hello":
            raise P.ProtocolError("hello expected")
        if not challenge.accepts(hello):
            link.close(P.CLOSE_UNAUTHORIZED, "unauthorized")
            return
        try:
            version = P.negotiate(hello)
        except P.Unsupported as e:
            link.send(P.message("error", code="protocol_unsupported", message=str(e),
                                min=P.MIN_PROTOCOL, protocol=P.PROTOCOL))
            link.close(P.CLOSE_UNSUPPORTED, f"{P.MIN_PROTOCOL}-{P.PROTOCOL}")
            return
        conn.settimeout(SILENCE_MAX)
        core.attach(link, hello, version)
        attached = True
        threading.Thread(target=_heartbeat, args=(link, core, stop), name="voice-heartbeat", daemon=True).start()
        while True:
            is_text, payload = sock.recv()
            if not is_text:
                core.audio(link, *P.unpack_audio(payload))
                continue
            msg = P.parse(payload, P.FROM_BRIDGE)
            kind = msg and msg["type"]
            if kind in ("status", "device") and not pace.ok():
                raise P.ProtocolError(f"more than {STATUS_MAX} status messages in {STATUS_WINDOW:.0f} s")
            if kind == "hotkey":
                core.hotkey(msg["state"], link)
            elif kind == "rec.started":
                core.rec_started(link, msg["id"])
            elif kind == "rec.ended":
                core.rec_ended(link, msg["id"], msg["frames"], msg.get("reason", ""))
            elif kind == "status":
                core.bridge_status(link, msg)
            elif kind == "error":
                core.bridge_error(link, msg)
            elif kind == "device":
                core.choose_device(link, msg["device"])
            elif kind == "ping":
                link.send(P.message("pong"))
            elif kind == "hello":
                raise P.ProtocolError("hello twice")
    except P.ProtocolError as e:
        link.close(P.CLOSE_PROTOCOL, str(e)[:100])
    except (socket.timeout, TimeoutError):
        link.close(P.CLOSE_TIMEOUT, "silent too long")
    except (ws.Closed, OSError):
        pass
    except Exception:
        traceback.print_exc()
    finally:
        stop.set()
        if attached:
            core.detach(link)
        link.close(1000, "")  # after what is queued; nothing if a close went out already
        link.finish()


def _heartbeat(link, core, stop):
    last_ping = time.monotonic()
    while not stop.wait(TICK):
        try:
            core.tick()
            if time.monotonic() - last_ping >= PING_EVERY:
                last_ping = time.monotonic()
                link.send(P.message("ping"))
        except OSError:
            return  # the reader sees the socket go and ends the connection
        except Exception:
            traceback.print_exc()


def serve_window(sock, core):
    """A window's events socket: the core's events go out, its button, Esc and calibration come in.
    The core knows the window by a number (its first event, "window", tells it): a dictation goes to
    the window it came from, a calibration belongs to the window that began it and ends with it."""
    feed = Outlet(sock, WINDOW_QUEUE, "voice-window", droppable=lambda e: isinstance(e, dict) and e.get("type") == "level")
    window = core.subscribe(feed.put)
    holding = False  # this window pressed the button and has not let go
    try:
        while True:
            is_text, payload = sock.recv()
            if not is_text:
                raise P.ProtocolError("text expected")
            msg = P.parse(payload, P.FROM_WINDOW)
            kind = msg and msg["type"]
            if kind == "button":
                holding = msg["state"] == "down"
                core.button(msg["state"], window)
            elif kind == "cancel":
                core.cancel()
            elif kind == "active":
                core.window_active(window)
            elif kind == "calib.start":
                core.calib_start(msg.get("own", []), window)
            elif kind == "calib.expect":
                core.calib_expect(msg["index"], window)
            elif kind == "calib.analyze":
                core.calib_analyze(msg.get("models", []), window)
            elif kind == "calib.cancel":
                core.calib_cancel(window)
            elif kind == "calib.download":
                core.calib_download(msg["model"], window)
            elif kind == "ping":
                feed.put(P.message("pong"))
    except P.ProtocolError as e:
        feed.put(("close", P.CLOSE_PROTOCOL, str(e)[:100]))
    except (ws.Closed, OSError):
        pass
    except Exception:
        traceback.print_exc()
    finally:
        if holding:
            core.button("up", window)  # a window that went while its button was held lets go
        core.unsubscribe(window)  # and its calibration ends
        feed.put(("close", 1000, ""))
        feed.finish()
