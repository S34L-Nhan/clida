"""The WebSocket endpoints of voice input: /ws/voice/bridge for the host bridge, /ws/voice/events
for the windows.

The bridge does not log in with the window's cookie: it gets a token of its own (made once, kept
in ~/.clida/voice/bridge-token, 0600), which opens this one channel and nothing else, never the
terminals. web.py checks it together with the Host header and that no Origin header came (a
browser always sends one, so no web page gets in, even with the token).

A connection begins with the bridge's hello; the server answers welcome (or closes with 4001 when
no version fits). Then both ping now and then; 45 seconds without a word from the bridge close it
(4004). A message that breaks the protocol closes it too (4003). See bridge/PROTOCOL.md.
"""

import hmac
import os
import queue
import secrets
import socket
import threading
import time
import traceback

from .. import ws
from . import HOME
from . import protocol as P

TOKEN_FILE = HOME / "bridge-token"
HELLO_WAIT = 10  # seconds the bridge has to say hello
SILENCE_MAX = 45  # seconds without a message from the bridge until it counts as gone
PING_EVERY = 15  # seconds between the server's pings
TICK = 0.5  # seconds between the core's checks of what the bridge did not do in time
WINDOW_QUEUE = 256  # events waiting for a slow window; level events are dropped beyond

_token_lock = threading.Lock()


def token() -> str:
    """The bridge's token, made on first use."""
    with _token_lock:
        try:
            value = TOKEN_FILE.read_text().strip()
            if value:
                return value
        except OSError:
            pass
        HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
        value = secrets.token_urlsafe(32)
        fd = os.open(TOKEN_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(value)
        return value


def authorized(header) -> bool:
    """Whether an Authorization header carries the bridge's token."""
    if not isinstance(header, str) or not header.startswith("Bearer "):
        return False
    return hmac.compare_digest(header[len("Bearer "):].strip().encode(), token().encode())


class Link:
    """The server's side of one bridge connection, as the core sees it."""

    def __init__(self, sock):
        self._sock = sock

    def send(self, msg: dict):
        self._sock.send_json(msg)

    def close(self, code: int, reason: str):
        self._sock.close(code, reason)


def serve_bridge(sock, conn, core):
    """Talk with one bridge until it goes. sock: the WebSocket after the upgrade; conn: its socket,
    for the read timeouts."""
    link = Link(sock)
    attached = False
    stop = threading.Event()
    try:
        conn.settimeout(HELLO_WAIT)
        is_text, payload = sock.recv()
        hello = P.parse(payload, P.FROM_BRIDGE) if is_text else None
        if not hello or hello["type"] != "hello":
            raise P.ProtocolError("hello expected")
        try:
            version = P.negotiate(hello)
        except P.Unsupported as e:
            sock.send_json(P.message("error", code="protocol_unsupported", message=str(e),
                                     min=P.MIN_PROTOCOL, protocol=P.PROTOCOL))
            sock.close(P.CLOSE_UNSUPPORTED, f"{P.MIN_PROTOCOL}-{P.PROTOCOL}")
            return
        conn.settimeout(SILENCE_MAX)
        core.attach(link, hello, version)
        attached = True
        threading.Thread(target=_heartbeat, args=(link, core, stop), name="voice-heartbeat", daemon=True).start()
        while True:
            is_text, payload = sock.recv()
            if not is_text:
                core.audio(*P.unpack_audio(payload))
                continue
            msg = P.parse(payload, P.FROM_BRIDGE)
            kind = msg and msg["type"]
            if kind == "hotkey":
                core.hotkey(msg["state"])
            elif kind == "rec.started":
                core.rec_started(msg["id"])
            elif kind == "rec.ended":
                core.rec_ended(msg["id"], msg["frames"], msg.get("reason", ""))
            elif kind == "status":
                core.bridge_status(msg)
            elif kind == "error":
                core.bridge_error(msg)
            elif kind == "device":
                core.choose_device(msg["device"])
            elif kind == "ping":
                link.send(P.message("pong"))
            elif kind == "hello":
                raise P.ProtocolError("hello twice")
    except P.ProtocolError as e:
        sock.close(P.CLOSE_PROTOCOL, str(e)[:100])
    except (socket.timeout, TimeoutError):
        sock.close(P.CLOSE_TIMEOUT, "silent too long")
    except (ws.Closed, OSError):
        pass
    except Exception:
        traceback.print_exc()
    finally:
        stop.set()
        if attached:
            core.detach(link)
        sock.close()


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


class WindowFeed:
    """The events of the core for one window, sent by a thread of its own: a window that reads
    slowly never holds the core. When the queue is full, level events go first."""

    def __init__(self, sock):
        self._sock = sock
        self._queue = queue.Queue(WINDOW_QUEUE)
        self._thread = threading.Thread(target=self._run, name="voice-window", daemon=True)
        self._thread.start()

    def deliver(self, event: dict):
        if event.get("type") == "level" and self._queue.qsize() > WINDOW_QUEUE // 2:
            return
        try:
            self._queue.put_nowait(event)
        except queue.Full:
            self._sock.abort()  # hopelessly behind: it reconnects and gets the state afresh

    def end(self):
        self._queue.put(None)

    def _run(self):
        while True:
            event = self._queue.get()
            if event is None:
                return
            try:
                self._sock.send_json(event)
            except OSError:
                return


def serve_window(sock, core):
    """A window's events socket: the core's events go out, its button and Esc come in."""
    feed = WindowFeed(sock)
    unsubscribe = core.subscribe(feed.deliver)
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
                core.button(msg["state"])
            elif kind == "cancel":
                core.cancel()
            elif kind == "calib.start":
                core.calib_start(msg.get("own", []))
            elif kind == "calib.expect":
                core.calib_expect(msg["index"])
            elif kind == "calib.analyze":
                core.calib_analyze(msg.get("models", []))
            elif kind == "calib.cancel":
                core.calib_cancel()
            elif kind == "calib.download":
                core.calib_download(msg["model"])
            elif kind == "ping":
                feed.deliver(P.message("pong"))
    except P.ProtocolError as e:
        sock.close(P.CLOSE_PROTOCOL, str(e)[:100])
    except (ws.Closed, OSError):
        pass
    except Exception:
        traceback.print_exc()
    finally:
        unsubscribe()
        if holding:
            core.button("up")  # a window that went while its button was held lets go
        feed.end()
        sock.close()
