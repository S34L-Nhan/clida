"""Text sent into a CLI (Desk.send_prompt): the review comments, a dictation. What may not go in
(control characters, C1 too, lone surrogates), and that two sends at once do not both go in."""

import threading
import unittest
from types import SimpleNamespace
from unittest import mock

from clida import app
from clida.web import HttpError


class Term:
    alive, pid, draft = True, 1, 0

    def __init__(self):
        self.input_lock = threading.RLock()
        self.written = []

    def write(self, data):
        self.written.append(data)


class SendPrompt(unittest.TestCase):
    def setUp(self):
        self.term = Term()
        self.desk = SimpleNamespace(terminals=SimpleNamespace(get=lambda terminal_id: self.term),
                                    _cli_idle=app.Desk._cli_idle, _check_no_draft=lambda term: None)
        for name, value in (("running", {1: "entry"}), ("cli_status", "idle")):
            patcher = mock.patch.object(app.registry, name, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = mock.patch.object(app.time, "sleep")
        patcher.start()
        self.addCleanup(patcher.stop)

    def send(self, text, submit=True):
        return app.Desk.send_prompt(self.desk, "t", text, submit)

    def test_control_characters_c1_and_surrogates_go(self):
        self.send("a\x1b[31mb\x9b2Jc\ud800d\x85e")
        self.assertEqual(self.term.written[0], b"\x1b[200~a[31mb2Jcde\x1b[201~", "no ESC, no CSI, no NEL, no surrogate")
        self.assertEqual(self.term.written[1], b"\r")

    def test_nothing_left(self):
        with self.assertRaises(HttpError) as caught:
            self.send("\x9b\ud800")
        self.assertEqual(caught.exception.status, 400)

    def test_a_second_send_right_after_waits(self):
        self.send("first")
        with self.assertRaises(HttpError) as caught:
            self.send("second")  # the CLI's own report still says idle: the prompt went in just now
        self.assertEqual(caught.exception.status, 409)
        self.assertEqual(len(self.term.written), 2, "only the first went in")
        self.term.submitted -= app.SUBMIT_SETTLE + 1
        self.send("later")
        self.assertEqual(len(self.term.written), 4)


if __name__ == "__main__":
    unittest.main()
