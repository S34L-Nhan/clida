"""What the user may have left in the CLI's input, from the keys the window sends (Terminal.typed):
the window's terminal answers the CLI's queries over the same channel (finding 3), and keys and
CLIDA's own text go in one at a time (finding 10)."""

import threading
import time
import unittest

from clida.terminals import DRAFT_UNKNOWN, Terminal


def terminal():
    """A Terminal without a CLI behind it: what typed() needs."""
    term = Terminal.__new__(Terminal)
    term.draft, term.stashed, term.input_lock, term.exit_code = 0, False, threading.RLock(), None
    term.written = []
    term.write = term.written.append
    return term


class Answers(unittest.TestCase):
    def keys(self, *chunks):
        term = terminal()
        for chunk in chunks:
            term.typed(chunk.encode())
        return term.draft

    def test_terminal_answers_are_no_draft(self):
        # Captured: claude 2.1.352 with /theme auto asks ESC ] 11 ; ? BEL at start; xterm.js 6.0 answers
        # with the background color, ended by ST. Also over again for the scrollback a reconnect replays.
        self.assertEqual(self.keys("\x1b]11;rgb:1e1e/1e1e/1e1e\x1b\\"), 0)
        self.assertEqual(self.keys("\x1b]10;rgb:ffff/ffff/ffff\x07"), 0)
        self.assertEqual(self.keys("\x1bP1$r0m\x1b\\"), 0, "DCS (DECRQSS)")
        self.assertEqual(self.keys("\x1b[?1;2c", "\x1b[O", "\x1b[I", "\x1b[?2026;2$y"), 0, "CSI answers, focus")
        self.assertEqual(self.keys("ab\x1b]11;rgb:0000/0000/0000\x1b\\c"), 3, "keys around an answer still count")

    def test_alt_keys_are_no_string(self):
        self.assertEqual(self.keys("\x1bP", "abc"), 3, "Alt+Shift+P, then text: not swallowed")
        self.assertEqual(self.keys("\x1b]", "x"), 1)
        self.assertEqual(self.keys("\x1b_x"), 1, "Alt+_, then x: an unended string is a key")

    def test_what_the_keys_leave(self):
        self.assertEqual(self.keys("hallo", "\x7f\x7f"), 3)
        self.assertEqual(self.keys("hallo", "\r"), 0)
        self.assertEqual(self.keys("\x1b[200~zwei\nzeilen\x1b[201~"), 11)
        self.assertEqual(self.keys("\x1b[A"), DRAFT_UNKNOWN, "up in an empty input: a prompt from the history")
        term = terminal()
        term.typed(b"entwurf")
        term.typed(b"\x13")
        self.assertEqual((term.draft, term.stashed), (0, True), "Ctrl+S puts it aside")
        term.typed(b"x\r")
        self.assertEqual((term.draft, term.stashed), (DRAFT_UNKNOWN, False), "and the CLI puts it back after a prompt")

    def test_keys_wait_for_text_being_sent(self):
        term = terminal()
        order = []
        term.write = lambda data: order.append(data)
        with term.input_lock:  # as Desk.send_prompt holds it from the check to the Enter
            typing = threading.Thread(target=term.typed, args=(b"x",))
            typing.start()
            time.sleep(0.2)
            order.append(b"/compact\r")
        typing.join(2)
        self.assertEqual(order, [b"/compact\r", b"x"])


if __name__ == "__main__":
    unittest.main()
