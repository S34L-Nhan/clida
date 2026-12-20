"""`clida voice install`, step 3: a bridge that is up to date is left running; one that has to be
built again is stopped for that, and the running CLIDA is asked to start the new one (nothing else
would before the next `clida restart`). Against a stand-in server; nothing is built or started."""

import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from clida.voice import install, launch


class Server:
    """Answers POST /api/voice/bridge with the next of `answers` (the last one again and again)."""

    def __init__(self, answers):
        self.answers = list(answers)
        self.requests = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                outer.requests.append((self.path, self.headers.get("Cookie"), body))
                answer = outer.answers.pop(0) if len(outer.answers) > 1 else outer.answers[0]
                data = json.dumps(answer).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):
                pass

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


class RestartBridge(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp())
        (self.home / "token").write_text("the-token\n")
        patches = [mock.patch.object(install, "STATE_DIR", self.home), mock.patch.object(install.time, "sleep")]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def ask(self, answers, **kwargs):
        server = Server(answers)
        self.addCleanup(server.close)
        with mock.patch.dict(os.environ, {"CLIDA_PORT": str(server.port)}):
            return install.restart_bridge(**kwargs), server.requests

    def test_started(self):
        said, requests = self.ask([{"started": True}])
        self.assertEqual(said, "bridge started again")
        self.assertEqual(requests, [("/api/voice/bridge", "clida_token=the-token", b"{}")])

    def test_waits_until_the_server_sees_the_old_bridge_gone(self):
        said, requests = self.ask([{"started": False, "reason": "connected"}] * 2 + [{"started": True}])
        self.assertEqual(said, "bridge started again")
        self.assertEqual(len(requests), 3)

    def test_gives_up_waiting(self):
        said, requests = self.ask([{"started": False, "reason": "connected"}], wait=0)
        self.assertEqual(said, "a bridge is connected")
        self.assertEqual(len(requests), 1)

    def test_voice_off(self):
        said, _ = self.ask([{"started": False, "reason": "off"}])
        self.assertEqual(said, "voice input is off: no bridge started")

    def test_failed_start_says_why(self):
        said, _ = self.ask([{"started": False, "reason": "error", "message": "blocked by policy"}])
        self.assertIn("blocked by policy", said)
        self.assertIn("clida restart", said)

    def test_no_server(self):
        server = Server([{"started": True}])
        port = server.port
        server.close()
        with mock.patch.dict(os.environ, {"CLIDA_PORT": str(port)}):
            said = install.restart_bridge()
        self.assertIn("clida restart", said)


class BridgeStep(unittest.TestCase):
    """Step 3 of install() alone: steps 1 and 2 are stood in for."""

    def run_install(self, built, stale, stopped):
        said = []
        with mock.patch.object(install, "missing_tools", return_value=[]), \
                mock.patch.object(install, "fetch_source"), mock.patch.object(install, "build_worker"), \
                mock.patch.object(install, "download"), mock.patch.object(install, "say", said.append), \
                mock.patch.object(launch, "supported", return_value=True), \
                mock.patch.object(launch, "windows_home", return_value=Path("/w")), \
                mock.patch.object(launch, "built", return_value=built), \
                mock.patch.object(launch, "stale", return_value=stale), \
                mock.patch.object(launch, "build", return_value=(Path("/w/clida-voice.exe"), stopped)) as build, \
                mock.patch.object(install, "restart_bridge", return_value="bridge started again") as restart:
            code = install.install("small", bridge=True)
        self.assertEqual(code, 0)
        return said, build.called, restart.called

    def test_up_to_date_is_left_running(self):
        said, built, restarted = self.run_install(built=True, stale=False, stopped=False)
        self.assertFalse(built)
        self.assertFalse(restarted)
        self.assertIn("  up to date: /w/clida-voice.exe", said)

    def test_stale_and_running_is_started_again(self):
        said, built, restarted = self.run_install(built=True, stale=True, stopped=True)
        self.assertTrue(built)
        self.assertTrue(restarted)
        self.assertIn("  bridge started again", said)

    def test_stale_but_not_running_is_only_built(self):
        _, built, restarted = self.run_install(built=True, stale=True, stopped=False)
        self.assertTrue(built)
        self.assertFalse(restarted)

    def test_first_build(self):
        _, built, restarted = self.run_install(built=False, stale=True, stopped=False)
        self.assertTrue(built)
        self.assertFalse(restarted)


if __name__ == "__main__":
    unittest.main()
