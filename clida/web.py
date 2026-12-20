"""HTTP + WebSocket front door. Only reachable from this machine, and only with the token cookie."""

import hmac
import json
import mimetypes
import re
import secrets
import sys
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from . import ROOT, ws
from .app import HttpError, feature_refused
from .settings import blocked_by, effective, switched_off, tr
from .voice import bridge as voice_bridge

STATIC = ROOT / "static"
MODULES = ROOT / "node_modules"
VENDOR = {
    "xterm.mjs": "@xterm/xterm/lib/xterm.mjs",
    "xterm.css": "@xterm/xterm/css/xterm.css",
    "addon-fit.mjs": "@xterm/addon-fit/lib/addon-fit.mjs",
    "addon-web-links.mjs": "@xterm/addon-web-links/lib/addon-web-links.mjs",
    "marked.esm.js": "marked/lib/marked.esm.js",
    "purify.es.mjs": "dompurify/dist/purify.es.mjs",
    "highlight.mjs": "@highlightjs/cdn-assets/es/highlight.min.js",
}
COOKIE = "clida_token"
TICKET_TTL = 60  # seconds a launcher login link stays valid
_TICKETS = {}  # one-time login ticket -> expiry (monotonic)
_TICKET_LOCK = threading.Lock()
SID = r"(?P<sid>[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})"
FID = r"(?P<fid>f[0-9a-f]{12})"
NID = r"(?P<nid>n[0-9a-f]{12})"
WID = r"(?P<wid>[0-9a-f]{16})"
UID = r"(?P<uid>[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})"  # a transcript entry
WINDOW_HEADER = re.compile(r"[0-9a-f]{16}")
BRIDGE_PATH = "/ws/voice/bridge"
ROUTES = [(method, re.compile(pattern + r"\Z"), name) for method, pattern, name in [
    ("GET", r"/", "index"),
    ("GET", r"/static/(?P<name>[\w.-]+)", "static"),
    ("GET", r"/vendor/(?P<name>[\w.-]+)", "vendor"),
    ("GET", r"/api/sessions", "sessions"),
    ("GET", r"/api/status", "status"),
    ("GET", r"/api/cwds", "cwds"),
    ("GET", r"/api/branches", "branches"),
    ("POST", r"/api/branches/fetch", "fetch_branches"),
    ("GET", r"/api/search", "search"),
    ("GET", rf"/api/sessions/{SID}/messages", "messages"),
    ("GET", rf"/api/sessions/{SID}/changes", "changes"),
    ("GET", rf"/api/sessions/{SID}/where", "where"),
    ("GET", r"/api/mr", "mr_state"),
    ("GET", r"/api/mrs", "mr_inbox"),
    ("POST", r"/api/mrs/action", "mr_action"),
    ("GET", r"/api/repos", "repos"),
    ("GET", r"/api/worktrees", "worktree_list"),
    ("POST", r"/api/worktrees/remove", "worktree_remove"),
    ("POST", r"/api/worktrees/pull", "worktree_pull"),
    ("POST", r"/api/worktrees/size", "worktree_size"),
    ("GET", r"/api/journal/month", "journal_month"),
    ("GET", r"/api/journal/day", "journal_day"),
    ("POST", r"/api/journal/summary", "journal_summary"),
    ("GET", r"/api/retention", "retention"),
    ("PUT", r"/api/retention", "set_retention"),
    ("PUT", rf"/api/sessions/{SID}/title", "rename"),
    ("PUT", rf"/api/sessions/{SID}/folder", "move_session"),
    ("PUT", rf"/api/sessions/{SID}/archived", "archive_session"),
    ("DELETE", rf"/api/sessions/{SID}", "delete_session"),
    ("POST", rf"/api/sessions/{SID}/worktree", "add_worktree"),
    ("POST", rf"/api/sessions/{SID}/worktree/merge", "merge_worktree"),
    ("POST", rf"/api/sessions/{SID}/fork", "fork"),
    ("POST", rf"/api/sessions/{SID}/rewind-files", "rewind_files"),
    ("DELETE", rf"/api/sessions/{SID}/worktree", "remove_worktree"),
    ("POST", rf"/api/sessions/{SID}/commit", "commit"),
    ("POST", rf"/api/sessions/{SID}/push", "push"),
    ("GET", rf"/api/sessions/{SID}/memory", "memory"),
    ("GET", rf"/api/sessions/{SID}/summaries/{UID}", "compact_summary"),
    ("GET", rf"/api/sessions/{SID}/notes", "notes"),
    ("PUT", rf"/api/sessions/{SID}/notes/session", "session_note"),
    ("POST", rf"/api/sessions/{SID}/notes", "add_note"),
    ("PUT", rf"/api/sessions/{SID}/notes/{NID}", "edit_note"),
    ("DELETE", rf"/api/sessions/{SID}/notes/{NID}", "delete_note"),
    ("POST", r"/api/folders", "create_folder"),
    ("PUT", rf"/api/folders/{FID}", "rename_folder"),
    ("DELETE", rf"/api/folders/{FID}", "delete_folder"),
    ("POST", r"/api/folders/sort", "sort_chats"),
    ("GET", r"/api/settings", "settings"),
    ("PUT", r"/api/settings", "update_settings"),
    ("GET", r"/api/keybindings", "keybindings"),
    ("PUT", r"/api/keybindings", "update_keybindings"),
    ("GET", r"/api/connectors/(?P<kind>gitlab|github|mcp)", "connectors"),
    ("POST", r"/api/connectors/(?P<kind>gitlab|github|mcp)/(?P<action>renew|revoke|signin)", "connector_action"),
    ("POST", r"/api/terminals", "start_terminal"),
    ("POST", r"/api/terminals/theme", "push_theme"),
    ("POST", rf"/api/terminals/{SID}/upload", "upload"),
    ("POST", r"/api/locate-folder", "locate_folder"),
    ("POST", r"/api/open-url", "open_url"),
    ("POST", rf"/api/windows/{WID}/closed", "window_closed"),
    ("POST", r"/api/login-ticket", "login_ticket"),
    ("DELETE", rf"/api/terminals/{SID}", "stop_terminal"),
    ("POST", rf"/api/terminals/{SID}/prompt", "send_prompt"),
    ("GET", rf"/ws/terminals/{SID}", "attach"),
    ("GET", r"/ws/voice/events", "voice_events"),
    ("POST", r"/api/voice/bridge", "voice_start_bridge"),
]]

# The routes of features the settings switch off (settings.FEATURES): refused while the feature is
# off in effect (settings.effective: also while one it requires is off). Routes that finish what was
# begun stay open: a chat's worktree can still be merged and removed, an archived chat resumed. Two
# features are checked inside routes that stay open: worktrees in start_terminal (a new chat in a
# worktree), connectors in connector_action (all but revoking).
FEATURE_ROUTES = {
    "journal_month": "startPage",
    "journal_day": "startPage",
    "journal_summary": "standupSummary",
    "sort_chats": "sortChats",
    "retention": "keepChats",
    "set_retention": "keepChats",
    "mr_state": "gitlab",
    "mr_inbox": "gitlab",
    "mr_action": "gitlab",
    "branches": "worktrees",
    "fetch_branches": "worktrees",
    "add_worktree": "worktrees",
    "repos": "worktrees",
    "worktree_list": "worktrees",
    "worktree_remove": "worktrees",
    "worktree_pull": "worktrees",
    "worktree_size": "worktrees",
    "commit": "commitPush",
    "push": "commitPush",
    "fork": "fork",
    "rewind_files": "restoreFiles",
    "voice_events": "voice",
    "voice_start_bridge": "voice",
}


def feature_off(settings: dict, route: str):
    """The switched-off feature that keeps the route's feature from working (itself, or one it
    requires); None if it works or the route belongs to none."""
    name = FEATURE_ROUTES.get(route)
    return blocked_by(settings, name) if name else None


mimetypes.add_type("text/javascript", ".mjs")

LOCKED_PAGE = """<!doctype html><meta charset="utf-8"><title>CLIDA</title>
<body style="font:15px system-ui;padding:40px;background:#262624;color:#ecebe6">
<h2>CLIDA</h2><p>{}</p>"""


def _locked_page() -> bytes:
    return LOCKED_PAGE.format(tr("Bitte über <code>clida</code> öffnen, damit das Fenster angemeldet wird.",
                                 "Please open it with <code>clida</code>, so the window gets signed in.")).encode()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "clida"
    # A connection that sends nothing must not hold a thread and a file descriptor forever.
    # The browser polls every 2 s, so its keep-alive connections never get this idle.
    timeout = 60
    desk = None
    token = ""
    port = 0
    csp = ""

    def log_message(self, fmt, *args):
        pass

    def log_error(self, fmt, *args):
        if fmt.startswith("Request timed out"):
            return  # an idle keep-alive connection ending, not an error
        sys.stderr.write("%s %s\n" % (self.log_date_time_string(), fmt % args))

    def do_GET(self):
        self._dispatch("GET")

    def do_POST(self):
        self._dispatch("POST")

    def do_PUT(self):
        self._dispatch("PUT")

    def do_DELETE(self):
        self._dispatch("DELETE")

    # -- plumbing ---------------------------------------------------------------------------

    def _dispatch(self, method):
        # A body left unread would be taken for the start of the next request on this connection.
        self._body_read = self.headers.get("Transfer-Encoding") is None and self._content_length() == 0
        try:
            url = urlsplit(self.path)
            if url.path == "/healthz":
                return self._send(200, b"ok", "text/plain")
            # A foreign Host header means DNS rebinding; a foreign Origin means another site.
            if self.headers.get("Host") not in (f"localhost:{self.port}", f"127.0.0.1:{self.port}"):
                return self._send(403, b"forbidden", "text/plain")
            origin = self.headers.get("Origin")
            if origin is not None and origin not in (f"http://localhost:{self.port}", f"http://127.0.0.1:{self.port}"):
                return self._send(403, b"forbidden", "text/plain")
            if method == "GET" and url.path == BRIDGE_PATH:
                return self._voice_bridge()  # the host bridge: its own token, not the window's cookie
            query = parse_qs(url.query)
            if method == "GET" and url.path == "/" and "ticket" in query:
                return self._login(query["ticket"][0])
            if not self._authed():
                return self._send(403, _locked_page(), "text/html; charset=utf-8")
            window = self.headers.get("X-Clida-Window") or ""  # every request of a page is a sign of life
            if WINDOW_HEADER.fullmatch(window):
                self.desk.window_seen(window)
            for route_method, pattern, name in ROUTES:
                match = pattern.match(url.path)
                if match and route_method == method:
                    off = feature_off(self.desk.settings.snapshot(), name)
                    if off:
                        raise feature_refused(off)
                    return getattr(self, "route_" + name)(**match.groupdict())
            # The code tells the page that this server runs older code than the page itself.
            self._send_json(404, {"error": tr("Nicht gefunden", "Not found"), "code": "no_route"})
        except HttpError as e:
            self._send_json(e.status, {"error": e.message, **({"code": e.code} if e.code else {}), **e.extra})
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception:
            traceback.print_exc()
            try:
                self._send_json(500, {"error": tr("Interner Fehler, siehe server.log", "Internal error, see server.log")})
            except OSError:
                pass

    def _authed(self) -> bool:
        # By hand: localhost cookies are shared by all ports, and http.cookies drops every cookie
        # (or raises) when another local app's cookie has a space, quotes or an odd name.
        for part in (self.headers.get("Cookie") or "").split(";"):
            name, _, value = part.strip().partition("=")
            if name == COOKIE and hmac.compare_digest(value.encode(), self.token.encode()):
                return True
        return False

    def _login(self, ticket):
        """Swap a one-time ticket from the launcher for the session cookie.

        Tickets keep the real token out of URLs, so browser history and process lists
        only ever see a link that is already used up.
        """
        with _TICKET_LOCK:
            expiry = _TICKETS.pop(ticket, 0)
        valid = expiry > time.monotonic()
        if not valid and not self._authed():
            return self._send(403, _locked_page(), "text/html; charset=utf-8")
        self.send_response(303)
        self.send_header("Location", "/")
        if valid:
            self.send_header("Set-Cookie", f"{COOKIE}={self.token}; Path=/; HttpOnly; SameSite=Strict; Max-Age=31536000")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _send(self, status, body: bytes, ctype, cache=False):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "max-age=3600" if cache else "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", self.csp)
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        if not self._body_read:
            self.send_header("Connection", "close")
            self.close_connection = True
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _send_json(self, status, obj):
        # ASCII escapes: a transcript may hold half an emoji (a lone surrogate), which UTF-8 cannot encode.
        self._send(status, json.dumps(obj).encode(), "application/json; charset=utf-8")

    def _content_length(self) -> int:
        """The declared body size: 0 without the header, -1 if it is not a number."""
        try:
            return max(int(self.headers.get("Content-Length") or 0), -1)
        except ValueError:
            return -1

    def _body(self) -> dict:
        length = self._content_length()
        if length < 0:
            raise HttpError(400, tr("Ungültige Länge", "Invalid length"))
        if length > 1024 * 1024:
            raise HttpError(413, tr("Anfrage zu groß", "Request too large"))
        try:
            data = self.rfile.read(length)
            self._body_read = True
            body = json.loads(data or b"{}")
        except ValueError:
            body = None
        if not isinstance(body, dict):
            raise HttpError(400, tr("Ungültiges JSON", "Invalid JSON"))
        return body

    def _file(self, path, cache=False):
        try:
            body = path.read_bytes()
        except OSError:
            raise HttpError(404, tr("Nicht gefunden", "Not found"))
        ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        if ctype.startswith("text/"):
            ctype += "; charset=utf-8"
        self._send(200, body, ctype, cache=cache)

    # -- routes -----------------------------------------------------------------------------

    def route_index(self):
        # The features switched off go on <html> as the page comes (data-off, see app.css): their
        # controls never show for a moment before the window has loaded the settings.
        try:
            page = (STATIC / "index.html").read_text()
        except OSError:
            raise HttpError(404, tr("Nicht gefunden", "Not found"))
        off = " ".join(switched_off(self.desk.settings.snapshot()))
        page = page.replace("<html ", f'<html data-off="{off}" ', 1)
        self._send(200, page.encode(), "text/html; charset=utf-8")

    def route_static(self, name):
        if name.startswith("."):
            raise HttpError(404, tr("Nicht gefunden", "Not found"))
        self._file(STATIC / name)

    def route_vendor(self, name):
        if name not in VENDOR:
            raise HttpError(404, tr("Nicht gefunden", "Not found"))
        self._file(MODULES / VENDOR[name], cache=True)

    def route_sessions(self):
        self._send_json(200, self.desk.sessions())

    def route_status(self):
        self._send_json(200, self.desk.status())

    def route_cwds(self):
        self._send_json(200, {"cwds": self.desk.cwds()})

    def route_branches(self):
        cwd = parse_qs(urlsplit(self.path).query).get("cwd", [""])[0]
        self._send_json(200, self.desk.branches(cwd))

    def route_fetch_branches(self):
        self._send_json(200, self.desk.fetch_branches(self._body()))

    def route_search(self):
        query = parse_qs(urlsplit(self.path).query).get("q", [""])[0]
        self._send_json(200, self.desk.search_messages(query))

    def route_messages(self, sid):
        self._send_json(200, self.desk.messages(sid))

    def route_changes(self, sid):
        brief = parse_qs(urlsplit(self.path).query).get("brief", [""])[0] == "1"
        self._send_json(200, self.desk.changes(sid, brief))

    def _query(self, name: str) -> str:
        return parse_qs(urlsplit(self.path).query).get(name, [""])[0]

    def route_where(self, sid):
        self._send_json(200, self.desk.where(sid))

    def route_mr_state(self):
        self._send_json(200, self.desk.mr_state(self._query("url"), fresh=self._query("fresh") == "1"))

    def route_mr_inbox(self):
        self._send_json(200, self.desk.mr_inbox(fresh=self._query("fresh") == "1", last=self._query("last") == "1"))

    def route_mr_action(self):
        self._send_json(200, self.desk.mr_action(self._body()))

    def route_repos(self):
        self._send_json(200, {"repos": self.desk.repos()})

    def route_worktree_list(self):
        self._send_json(200, self.desk.worktree_list(self._query("top")))

    def route_worktree_remove(self):
        self._send_json(200, self.desk.worktree_remove(self._body()))

    def route_worktree_pull(self):
        self._send_json(200, self.desk.worktree_pull(self._body()))

    def route_worktree_size(self):
        self._send_json(200, self.desk.worktree_size(self._body()))

    def route_retention(self):
        self._send_json(200, self.desk.retention())

    def route_set_retention(self):
        self._send_json(200, self.desk.set_retention(self._body()))

    def route_rename(self, sid):
        self._send_json(200, self.desk.rename(sid, self._body().get("title")))

    def route_move_session(self, sid):
        self._send_json(200, self.desk.move_session(sid, self._body().get("folder")))

    def route_archive_session(self, sid):
        self._send_json(200, self.desk.archive_session(sid, self._body().get("archived")))

    def route_delete_session(self, sid):
        keep = parse_qs(urlsplit(self.path).query).get("keep_worktree", [""])[0] == "1"
        self._send_json(200, self.desk.delete_session(sid, keep))

    def route_add_worktree(self, sid):
        self._send_json(200, self.desk.add_worktree(sid, self._body()))

    def route_merge_worktree(self, sid):
        self._send_json(200, self.desk.merge_worktree(sid))

    def route_remove_worktree(self, sid):
        self._send_json(200, self.desk.remove_worktree(sid))

    def route_commit(self, sid):
        self._send_json(200, self.desk.commit(sid, self._body()))

    def route_push(self, sid):
        self._send_json(200, self.desk.push(sid, self._body()))

    def route_fork(self, sid):
        self._send_json(200, self.desk.fork(sid, self._body()))

    def route_rewind_files(self, sid):
        self._send_json(200, self.desk.rewind_files(sid, self._body()))

    def route_compact_summary(self, sid, uid):
        self._send_json(200, self.desk.compact_summary(sid, uid))

    def route_memory(self, sid):
        self._send_json(200, self.desk.memory_of(sid))

    def route_notes(self, sid):
        self._send_json(200, self.desk.notes_of(sid))

    def route_session_note(self, sid):
        self._send_json(200, self.desk.set_session_note(sid, self._body().get("body")))

    def route_add_note(self, sid):
        self._send_json(200, self.desk.add_note(sid, self._body()))

    def route_edit_note(self, sid, nid):
        self._send_json(200, self.desk.edit_note(sid, nid, self._body().get("body")))

    def route_delete_note(self, sid, nid):
        self._send_json(200, self.desk.delete_note(sid, nid))

    def route_create_folder(self):
        self._send_json(200, self.desk.create_folder(self._body().get("name")))

    def route_rename_folder(self, fid):
        self._send_json(200, self.desk.rename_folder(fid, self._body().get("name")))

    def route_delete_folder(self, fid):
        self._send_json(200, self.desk.delete_folder(fid))

    def route_journal_month(self):
        self._send_json(200, self.desk.journal_month(self._query("m")))

    def route_journal_day(self):
        self._send_json(200, self.desk.journal_day(self._query("d")))

    def route_journal_summary(self):
        self._send_json(200, self.desk.journal_summary(self._body()))

    def route_sort_chats(self):
        self._send_json(200, self.desk.sort_chats())

    def route_settings(self):
        self._send_json(200, self.desk.get_settings())

    def route_keybindings(self):
        self._send_json(200, self.desk.get_keybindings())

    def route_update_keybindings(self):
        self._send_json(200, self.desk.update_keybindings(self._body()))

    def route_connectors(self, kind):
        self._send_json(200, self.desk.connectors(kind))

    def route_connector_action(self, kind, action):
        self._send_json(200, self.desk.connector_action(kind, action, self._body()))

    def route_update_settings(self):
        self._send_json(200, self.desk.update_settings(self._body()))

    def route_push_theme(self):
        self._send_json(200, self.desk.push_theme(self._body().get("mode")))

    def route_start_terminal(self):
        self._send_json(200, self.desk.start_terminal(self._body()))

    def route_upload(self, sid):
        name = parse_qs(urlsplit(self.path).query).get("name", [""])[0]
        length = self._content_length() if "Content-Length" in self.headers else -1
        saved = self.desk.save_upload(sid, name, length, self.rfile)
        self._body_read = True  # an error above leaves it unread, and _send closes the connection
        self._send_json(200, saved)

    def route_window_closed(self, wid):
        self._send_json(200, self.desk.window_closed(wid))

    def route_open_url(self):
        self._send_json(200, self.desk.open_url(self._body().get("url")))

    def route_locate_folder(self):
        self._send_json(200, self.desk.locate_folder(self._body()))

    def route_login_ticket(self):
        ticket = secrets.token_urlsafe(24)
        with _TICKET_LOCK:
            now = time.monotonic()
            for stale in [t for t, expiry in _TICKETS.items() if expiry <= now]:
                del _TICKETS[stale]
            _TICKETS[ticket] = now + TICKET_TTL
        self._send_json(200, {"ticket": ticket})

    def route_send_prompt(self, sid):
        body = self._body()
        self._send_json(200, self.desk.send_prompt(sid, body.get("text"), body.get("submit") is not False))

    def route_stop_terminal(self, sid):
        self._send_json(200, self.desk.stop_terminal(sid))

    def route_attach(self, sid):
        term = self.desk.terminals.get(sid)
        key = self.headers.get("Sec-WebSocket-Key")
        if self.headers.get("Upgrade", "").lower() != "websocket" or not key:
            raise HttpError(400, tr("WebSocket erwartet", "WebSocket expected"))
        if self.headers.get("Origin") is None:
            raise HttpError(403, tr("Origin fehlt", "Origin missing"))
        if term is None:
            raise HttpError(404, tr("Terminal läuft nicht", "Terminal is not running"))
        self.send_response(101, "Switching Protocols")
        self.send_header("Upgrade", "websocket")
        self.send_header("Connection", "Upgrade")
        self.send_header("Sec-WebSocket-Accept", ws.accept_value(key))
        self.end_headers()
        self.connection.settimeout(None)  # a terminal may sit quiet for hours
        sock = ws.WebSocket(self.connection, self.rfile)
        self.close_connection = True
        term.attach(sock)
        try:
            while True:
                is_text, payload = sock.recv()
                if not is_text:
                    self.desk.type_into(term, payload)
                    continue
                try:
                    msg = json.loads(payload)
                    if msg.get("t") == "i":
                        self.desk.type_into(term, str(msg.get("d", "")).encode())
                    elif msg.get("t") == "r":
                        term.resize(int(msg.get("c", 0)), int(msg.get("r", 0)))
                except (ValueError, TypeError, AttributeError, OverflowError):
                    continue  # not a message the page sends; ignore it
        except (ws.Closed, OSError, ValueError):
            pass
        except Exception:  # after the 101 an HTTP error response would only garble the stream
            traceback.print_exc()
        finally:
            term.detach(sock)
            sock.close()


    # -- voice input (clida/voice) ----------------------------------------------------------

    def _websocket(self, headers: dict = None):
        """Answer the upgrade and hand back the WebSocket; this connection serves nothing else after."""
        key = self.headers.get("Sec-WebSocket-Key")
        if self.headers.get("Upgrade", "").lower() != "websocket" or not key:
            raise HttpError(400, tr("WebSocket erwartet", "WebSocket expected"))
        self.send_response(101, "Switching Protocols")
        self.send_header("Upgrade", "websocket")
        self.send_header("Connection", "Upgrade")
        self.send_header("Sec-WebSocket-Accept", ws.accept_value(key))
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.close_connection = True
        return ws.WebSocket(self.connection, self.rfile)

    def _voice_bridge(self):
        # A browser always sends Origin with a WebSocket: none here means no web page, whatever it knows.
        # The bridge proves it knows its token in the hello; the server proves it here (challenge()).
        challenge = voice_bridge.challenge(self.headers.get("Authorization"))
        if self.headers.get("Origin") is not None or challenge is None:
            return self._send(403, b"forbidden", "text/plain")
        if not effective(self.desk.settings.snapshot(), "voice"):
            raise feature_refused("voice")
        sock = self._websocket(challenge.headers())
        voice_bridge.serve_bridge(sock, self.connection, self.desk.voice, challenge)

    def route_voice_start_bridge(self):
        self._send_json(200, self.desk.voice_bridge.start(force=True))

    def route_voice_events(self):
        if self.headers.get("Origin") is None:
            raise HttpError(403, tr("Origin fehlt", "Origin missing"))
        sock = self._websocket()
        self.connection.settimeout(None)  # a window may sit quiet for hours
        voice_bridge.serve_window(sock, self.desk.voice)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def _csp(port: int) -> str:
    # Script only from this server: even if sanitizing ever failed, injected markup could not run.
    sockets = f"ws://localhost:{port} ws://127.0.0.1:{port}"
    return ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
            f"connect-src 'self' {sockets}; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; "
            "form-action 'self'")


def make_server(desk, token: str, host: str, port: int) -> Server:
    handler = type("BoundHandler", (Handler,), {"desk": desk, "token": token, "port": port, "csp": _csp(port)})
    return Server((host, port), handler)
