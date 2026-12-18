"""The server's side: /clear noticed in the status (finding 1), the compaction from the window
(finding 5), the context meter's figures (finding 4) and how the state went into a summary (9)."""

import json
import os
import time
import unittest

from tests import support as S
from clida import CLAUDE_HOME, memory, registry
from clida.app import Desk


def proc_start() -> str:
    with open("/proc/self/stat") as f:
        stat = f.read()
    return stat[stat.rindex(")") + 2:].split()[19]


class FakeTerm:
    """One of the server's terminals, without a CLI: the CLI's report comes from a registry file."""

    def __init__(self, desk, session_id, state=True):
        self.id = S.sid()
        self.pid = os.getpid()
        self.session_id = session_id
        args, settings = desk.memory.cli_args(session_id, time.time(), state=state)
        self.argv = ["--resume", session_id, *args, "--settings", json.dumps(settings)]
        self.started = time.time() - 1000
        self.cwd, self.exit_code, self.exited_at, self.compacting, self.watched = "/tmp", None, None, None, False
        desk.terminals._by_id[self.id] = self

    alive = True

    def status(self, entry):
        return registry.cli_status(entry) if entry else "idle"

    def report(self, session_id, status="idle"):
        """What the CLI says in ~/.claude/sessions/<pid>.json: the session it runs now."""
        folder = CLAUDE_HOME / "sessions"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{self.pid}.json").write_text(json.dumps(
            {"pid": self.pid, "procStart": proc_start(), "sessionId": session_id, "status": status}))


class Status(unittest.TestCase):
    def setUp(self):
        S.reset()
        self.desk = Desk("claude")
        self.k = S.sid()
        S.write(self.k, [S.snapshot(self.k, at=S.ts(2000)), S.user(S.sid(), "Aufgabe A", at=S.ts(2000))])
        S.state(self.k, "- Aufgabe A\n")
        self.term = FakeTerm(self.desk, self.k)

    def test_clear_noticed(self):
        x2 = S.sid()
        self.term.report(x2)  # /clear: a new id, no transcript yet
        self.desk.status()
        self.assertEqual(self.term.session_id, x2)
        S.state(self.k, "- Aufgabe B\n")  # Claude in x2 writes the file its system prompt names
        self.assertIn("Aufgabe A", self.desk.memory_of(self.k)["text"])
        self.assertIn("Aufgabe B", self.desk.memory_of(x2)["text"])
        self.assertNotEqual(S.named_on_disk(self.k), self.k)

    def test_resume_is_no_clear(self):
        y = S.sid()
        S.write(y, [S.snapshot(y, at=S.ts(5000)), S.user(S.sid(), "Y", at=S.ts(5000))])
        S.state(y, "- Y\n")
        self.term.report(y)
        self.desk.status()
        self.assertEqual(self.desk.memory.key_for(self.k), self.k, "the chat left keeps its file")
        self.assertEqual(self.desk.memory.key_for(y), y)
        # A younger chat resumed (begun after this CLI started), with its own record: no /clear either.
        z = S.sid()
        S.write(z, [S.snapshot(z), S.user(S.sid(), "Z")])
        self.term.report(z)
        self.desk.status()
        self.assertEqual(self.desk.memory.key_for(z), z)

    def tearDown(self):
        (CLAUDE_HOME / "sessions" / f"{os.getpid()}.json").unlink(missing_ok=True)


class Compact(unittest.TestCase):
    def setUp(self):
        S.reset()
        self.desk = Desk("claude")
        self.k = S.sid()
        S.write(self.k, [S.snapshot(self.k), S.user(S.sid(), "hi")])
        self.term = FakeTerm(self.desk, self.k)
        self.term.compacting = {"id": 1, "phase": "state", "error": None, "at": time.time()}
        self.sent = []

    def await_turn(self, compacts_meanwhile):
        def fake(term, text, limit, done=None):
            self.sent.append(text)
            if compacts_meanwhile and not text.startswith("/compact"):
                S.write(self.k, [S.boundary("auto", 330_000, 20_000)], append=True)
        return fake

    def test_no_second_compaction(self):
        self.desk._await_turn = self.await_turn(compacts_meanwhile=True)
        self.desk._compact_run(self.term, "", True)
        self.assertEqual(len(self.sent), 1, self.sent)
        self.assertEqual((self.term.compacting["phase"], self.term.compacting.get("note")), ("done", "auto"))

    def test_otherwise_compacts(self):
        self.desk._await_turn = self.await_turn(compacts_meanwhile=False)
        self.desk._compact_run(self.term, "API", True)
        self.assertEqual(self.sent[-1], "/compact API")
        self.assertEqual(self.term.compacting["phase"], "done")


class Meter(unittest.TestCase):
    def setUp(self):
        S.reset()
        self.desk = Desk("claude")

    def test_where_the_cli_compacts_on_its_own(self):
        chat = S.sid()
        S.write(chat, [S.user(S.sid(), "hi", at=S.ts(300)), S.assistant(S.sid(), "a", at=S.ts(300), context=317_572),
                       S.boundary("auto", 320_830, 15_000, at=S.ts(200)),
                       S.assistant(S.sid(), "b", at=S.ts(100), context=40_000)])
        self.desk.index.scan()
        ctx = self.desk.index.usage()["chats"][chat]["context"]
        self.assertEqual((ctx["tokens"], ctx["early"], ctx["auto_pre"]), (40_000, 0.8, 320_830))
        self.assertAlmostEqual(self.desk.index.get(chat)["compacted_at"], time.time() - 200, delta=5)

    def test_another_model_tells_nothing(self):
        chat = S.sid()
        S.write(chat, [S.user(S.sid(), "hi"), S.assistant(S.sid(), "a", model="claude-haiku-5-5", context=300_000),
                       S.boundary("auto", 300_000, 15_000), S.assistant(S.sid(), "b", context=40_000)])
        self.desk.index.scan()
        self.assertIsNone(self.desk.index.usage()["chats"][chat]["context"]["auto_pre"])


class Window(unittest.TestCase):
    def test_compact_at_one_million(self):
        S.reset()
        desk = Desk("claude")
        desk.settings.update({"autoCompact": "1000000"})
        _, settings = desk._cli_extra(S.sid())
        self.assertEqual(settings["autoCompactWindow"], 1_000_000)
        desk.settings.update({"autoCompact": "auto"})
        self.assertNotIn("autoCompactWindow", desk._cli_extra(S.sid())[1])


class Handover(unittest.TestCase):
    def setUp(self):
        S.reset()
        self.desk = Desk("claude")
        self.k = S.sid()
        S.write(self.k, [S.snapshot(self.k), S.user(S.sid(), "hi", at=S.ts(900)), S.boundary("auto", 300_000, 20_000, at=S.ts(100))])
        self.desk.index.scan()

    def log(self, **record):
        with open(memory.LOG_FILE, "a") as f:
            f.write(json.dumps({"session": self.k, "key": self.k, **record}) + "\n")

    def test_missing_while_our_cli_ran_it(self):
        FakeTerm(self.desk, self.k)
        self.assertEqual(self.desk.memory_of(self.k)["handover"]["status"], "missing")
        self.log(at=time.time() - 140, chars=120, error=None)
        self.assertEqual(self.desk.memory_of(self.k)["handover"]["status"], "ok")
        self.log(at=time.time() - 10, chars=0, error="ValueError: x")
        handover = self.desk.memory_of(self.k)["handover"]
        self.assertEqual((handover["status"], handover["error"]), ("failed", "ValueError: x"))

    def test_nothing_to_tell_for_a_chat_not_ours(self):
        self.assertIsNone(self.desk.memory_of(self.k)["handover"])


if __name__ == "__main__":
    unittest.main()
