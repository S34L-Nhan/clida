"""A fork starts with the working state as it was where it branches off (finding 2): from the CLI's
backups of the files its tools change (file-history), not the file as it is now."""

import os
import time
import unittest

from tests import support as S
from clida import CLAUDE_HOME, memory, transcripts


class StateAt(unittest.TestCase):
    """Turn 1 writes v1, turn 2 v2, turn 3 v3; before each prompt the CLI records the backups."""

    def setUp(self):
        S.reset()
        self.m = memory.Memory()
        self.chat = S.sid()
        self.file = str(memory.DIR / f"{self.chat}.md")
        backups = CLAUDE_HOME / "file-history" / self.chat
        backups.mkdir(parents=True)
        for n in (1, 2):
            (backups / f"abc@v{n}").write_text(f"- Stand v{n}\n")
        u1, a1, u2, a2, u3, a3 = (S.sid() for _ in range(6))
        self.ids = dict(u1=u1, a1=a1, u2=u2, a2=a2, u3=u3, a3=a3)
        S.write(self.chat, [
            S.snapshot(self.chat, at=S.ts(600)),
            S.user(u1, "eins", at=S.ts(600)),
            S.file_snapshot(u1, {}),
            S.assistant(a1, "v1 geschrieben", u1, at=S.ts(500)),
            # an update for u1 during its turn (the backup from before its edit): not the state after it
            S.file_snapshot(u1, {self.file: None}),
            S.user(u2, "zwei", a1, at=S.ts(400)),
            S.file_snapshot(u2, {self.file: "abc@v1"}),
            S.assistant(a2, "v2 geschrieben", u2, at=S.ts(300)),
            S.user(u3, "drei", a2, at=S.ts(200)),
            S.file_snapshot(u3, {self.file: "abc@v2"}),
            S.assistant(a3, "v3 geschrieben", u3, at=S.ts(100)),
        ])
        S.state(self.chat, "- Stand v3\n")

    def at(self, message, before=False):
        return transcripts.state_at(S.path_of(self.chat), self.ids[message], before, str(memory.DIR), self.file)

    def test_after_an_answer(self):
        data, when = self.at("a1")
        self.assertEqual(data, b"- Stand v1\n")
        self.assertAlmostEqual(when, time.time() - 500, delta=5, msg="the time of the message forked at")
        self.assertEqual(self.at("a2")[0], b"- Stand v2\n")
        self.assertIsNone(self.at("a3"), "the last answer: the file as it is now")

    def test_before_a_prompt(self):
        self.assertEqual(self.at("u2", before=True)[0], b"- Stand v1\n")
        self.assertEqual(self.at("u3", before=True)[0], b"- Stand v2\n")

    def test_no_file_then(self):
        S.write(self.chat, [S.file_snapshot(S.sid(), {})], append=True)
        other = S.sid()
        S.write(other, [S.user(self.ids["u1"], "eins"), S.assistant(self.ids["a1"], "a", self.ids["u1"]),
                        S.user(S.sid(), "zwei", self.ids["a1"]), S.file_snapshot("x", {self.file: None})])
        data, _ = transcripts.state_at(S.path_of(other), self.ids["a1"], False, str(memory.DIR), self.file)
        self.assertIsNone(data)

    def test_the_fork_gets_it(self):
        fork = S.sid()
        self.m.fork(self.chat, fork, self.at("a1"))
        path = memory.DIR / f"{fork}.md"
        self.assertEqual(path.read_text(), "- Stand v1\n")
        self.assertAlmostEqual(os.path.getmtime(path), time.time() - 500, delta=5)
        later = S.sid()
        self.m.fork(self.chat, later, None)
        self.assertEqual((memory.DIR / f"{later}.md").read_text(), "- Stand v3\n")
        none = S.sid()
        self.m.fork(self.chat, none, (None, time.time()))
        self.assertFalse((memory.DIR / f"{none}.md").exists())

    def test_the_fork_names_its_own(self):
        fork = S.sid()
        S.write(self.chat, [S.assistant(S.sid(), "w", self.ids["a3"], tools=[S.write_tool(self.file, "x")])], append=True)
        olds = {self.m.key_for(self.chat), self.m.named(self.chat)}
        path = transcripts.fork(S.path_of(self.chat), self.ids["a3"], False, fork,
                                change=lambda line: self.m.moved(line, olds, fork))
        self.assertEqual(transcripts.precompact.named_state(path, str(memory.DIR)), fork)
        with open(path, encoding="utf-8") as f:
            text = f.read()
        self.assertNotIn(f"{self.chat}.md", text, "no mention of the parent's file is left, backups included")
        self.assertIn(f'"{memory.DIR}/{fork}.md":', text)
        self.assertIn(f'"sessionId":"{fork}"', text)


if __name__ == "__main__":
    unittest.main()
