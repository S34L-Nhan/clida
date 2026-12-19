"""Which working state a chat uses, and what /clear, forks, deleting and time do to it (memory.py)."""

import os
import time
import unittest

from tests import support as S
from clida import memory, precompact


class StateKey(unittest.TestCase):
    def setUp(self):
        S.reset()
        self.m = memory.Memory()

    def key(self, sid, links=None, named=None, launched=None, begun=None):
        return precompact.state_key(str(memory.DIR), sid, links or {}, lambda: named, launched,
                                    None if begun is None else lambda: begun)

    def test_order(self):
        a, b, c = S.sid(), S.sid(), S.sid()
        self.assertEqual(self.key(a, links={a: b}, named=c), b, "a link wins")
        S.state(a, "own")
        self.assertEqual(self.key(a, named=c), a, "then a file of its own")
        S.state(a, None)
        self.assertEqual(self.key(a, named=c), c, "then what the record names")
        self.assertEqual(self.key(a, named="", launched=b, begun=True), a, "a record naming none: its own")
        self.assertEqual(self.key(a, named=None, launched=b, begun=True), b, "no record, begun in the CLI: the CLI's")
        self.assertEqual(self.key(a, named=None, launched=b, begun=False), a)

    def test_named_reads_on_and_again(self):
        k1, k2, chat = S.sid(), S.sid(), S.sid()
        S.write(chat, [S.snapshot(k1), S.user(S.sid(), "hi")])
        self.assertEqual(self.m.named(chat), k1)
        S.write(chat, [S.snapshot(k2)], append=True)
        self.assertEqual(self.m.named(chat), k2, "read on from where it stopped")
        S.write(chat, [S.snapshot(k1)])  # written anew, shorter: read from the start
        self.assertEqual(self.m.named(chat), k1)
        S.write(chat, [S.user(S.sid(), "no record")])
        self.assertIsNone(self.m.named(chat))


class Clear(unittest.TestCase):
    """/clear: the CLI goes on with its start's file; the chat it left keeps a copy (finding 1)."""

    def setUp(self):
        S.reset()
        self.m = memory.Memory()
        self.k = S.sid()
        S.write(self.k, [S.snapshot(self.k), S.user(S.sid(), "Aufgabe A")])
        S.state(self.k, "# Ziel\n- Aufgabe A\n")

    def test_left_chat_keeps_its_state(self):
        x2 = S.sid()
        file = str(memory.DIR / f"{self.k}.md")
        u = S.sid()
        S.write(self.k, [S.assistant(u, "ok", tools=[S.write_tool(file, "- Aufgabe A")]),
                         S.file_snapshot(u, {file: "abc@v1"}),
                         {"type": "attachment", "uuid": S.sid(), "attachment": {
                             "type": "compact_file_reference", "filename": file,
                             "displayPath": f"../../.clida/memory/{self.k}.md"}}], append=True)
        with open(S.path_of(self.k), "a") as f:
            f.write(f'{{"type":"user","note":"{file}"')  # a line the CLI has not ended yet
        size = os.path.getsize(S.path_of(self.k))
        self.m.went_on(self.k, x2)
        own = self.m.key_for(self.k)
        self.assertNotEqual(own, self.k)
        self.assertEqual(self.m.key_for(x2), self.k, "the new chat has the CLI's file")
        self.assertEqual(S.named_on_disk(self.k), own, "the record of the chat left behind names its copy")
        self.assertEqual(os.path.getsize(S.path_of(self.k)), size, "patched in place")
        # The conversation too: the Write, the backup's key, the relative path. Not the open line.
        self.assertEqual(S.mentions(self.k, self.k), 1)
        self.assertEqual(S.mentions(self.k, own), 5)
        self.assertIn(f'"sessionId":"{self.k}"', S.read_bytes(self.k).decode())
        S.state(self.k, "# Ziel\n- Aufgabe B\n")  # Claude in x2 replaces it, as its system prompt says
        self.assertIn("Aufgabe A", self.m.read(self.k)["text"])
        self.assertIn("Aufgabe B", self.m.read(x2)["text"])

    def test_second_clear_and_hook(self):
        x2, x3 = S.sid(), S.sid()
        self.m.went_on(self.k, x2)
        S.write(x2, [S.snapshot(self.k), S.user(S.sid(), "Aufgabe B")])
        S.state(self.k, "- Aufgabe B\n")
        self.m.went_on(self.k, x3)
        S.state(self.k, "- Aufgabe C\n")
        self.assertIn("Aufgabe A", self.m.read(self.k)["text"])
        self.assertIn("Aufgabe B", self.m.read(x2)["text"])
        self.assertIn("Aufgabe C", self.m.read(x3)["text"])
        # The hook answers the same, from links.json and the records on disk.
        for chat, text in ((self.k, "Aufgabe A"), (x2, "Aufgabe B"), (x3, "Aufgabe C")):
            key = precompact.state_key(str(memory.DIR), chat, precompact.links_of(str(memory.DIR)),
                                       lambda c=chat: precompact.named_state(S.path_of(c), str(memory.DIR)))
            self.assertIn(text, (memory.DIR / f"{key}.md").read_text())

    def test_nothing_to_keep_without_a_message(self):
        empty, x2 = S.sid(), S.sid()
        self.m.went_on(empty, x2)  # /clear right after the start: no transcript, nothing kept
        self.assertEqual(self.m.key_for(empty), empty)
        self.assertEqual(self.m.key_for(x2), empty)

    @staticmethod
    def listed(sid):  # as the server asks: is there such a chat
        return bool(memory.transcripts.transcript_paths(sid))

    def test_forget(self):
        x2 = S.sid()
        self.m.went_on(self.k, x2)
        own = self.m.key_for(self.k)
        self.m.forget(x2, listed=self.listed)
        self.assertFalse((memory.DIR / f"{self.k}.md").exists(), "nobody uses the CLI's file any more")
        self.assertTrue((memory.DIR / f"{own}.md").exists())
        self.m.forget(self.k, listed=self.listed)
        self.assertFalse((memory.DIR / f"{own}.md").exists())

    def test_forget_keeps_a_file_in_use(self):
        x2, x3 = S.sid(), S.sid()
        self.m.went_on(self.k, x2)
        self.m.went_on(self.k, x3)  # x2 has no transcript: it keeps sharing, and x3 uses the file
        self.m.forget(x2, listed=self.listed)
        self.assertTrue((memory.DIR / f"{self.k}.md").exists())


class Align(unittest.TestCase):
    def setUp(self):
        S.reset()
        self.m = memory.Memory()

    def test_old_fork_gets_its_own_file(self):
        parent, fork = S.sid(), S.sid()
        file = str(memory.DIR / f"{parent}.md")
        S.write(fork, [S.snapshot(parent), S.user(S.sid(), "hi"),  # forked before forks named their own
                       S.assistant(S.sid(), "ok", tools=[S.write_tool(file, "x")])])
        S.state(fork, "copy")
        self.m.align(fork)
        self.assertEqual(S.named_on_disk(fork), fork)
        self.assertEqual((S.mentions(fork, parent), S.mentions(fork, fork)), (0, 2))

    def test_split_chat_patched_late(self):
        k, own = S.sid(), S.sid()
        S.write(k, [S.snapshot(k), S.user(S.sid(), "hi")])
        self.m._links[k] = own  # a split whose patch did not get through
        self.m.align(k)
        self.assertEqual(S.named_on_disk(k), own)

    def test_nothing_to_set_right(self):
        k = S.sid()
        S.write(k, [S.snapshot(k), S.user(S.sid(), "hi")])
        before = S.read_bytes(k)
        self.m.align(k)
        self.assertEqual(S.read_bytes(k), before)


class Collect(unittest.TestCase):
    def setUp(self):
        S.reset()
        self.m = memory.Memory()

    def old(self, key):
        then = time.time() - memory.ORPHAN_AGE - 60
        os.utime(memory.DIR / f"{key}.md", (then, then))

    def test_orphans_go_in_time(self):
        gone, fresh, own, linked, running = (S.sid() for _ in range(5))
        for key in (gone, fresh, own, linked, running):
            S.state(key, "x")
        for key in (gone, own, linked, running):
            self.old(key)
        S.write(own, [S.user(S.sid(), "hi")])
        child = S.sid()
        S.write(child, [S.user(S.sid(), "hi")])
        self.m._links[child] = linked
        self.m.collect(in_use={running})
        exists = {key: (memory.DIR / f"{key}.md").exists() for key in (gone, fresh, own, linked, running)}
        self.assertEqual(exists, {gone: False, fresh: True, own: True, linked: True, running: True})

    def test_stale_links_and_a_split_chats_old_file(self):
        k, own, x2 = S.sid(), S.sid(), S.sid()
        S.write(k, [S.user(S.sid(), "hi")])
        self.m._links.update({k: own, x2: k})  # x2's transcript is gone (the CLI deleted it)
        S.state(k, "x")
        S.state(own, "y")
        self.old(k)
        self.m.collect()
        self.assertNotIn(x2, self.m._links)
        self.assertFalse((memory.DIR / f"{k}.md").exists(), "k keeps its copy; its old file was x2's only")
        self.assertTrue((memory.DIR / f"{own}.md").exists())


class CliArgs(unittest.TestCase):
    def setUp(self):
        S.reset()
        self.m = memory.Memory()

    def test_hooks_and_launch_key(self):
        chat = S.sid()
        args, settings = self.m.cli_args(chat, time.time())
        self.assertEqual(memory.launch_key(args), chat)
        hooks = settings["hooks"]
        self.assertIn("precompact.py", hooks["PreCompact"][0]["hooks"][0]["command"])
        self.assertEqual(hooks["PreToolUse"][0]["matcher"], "Read|Edit|Write|MultiEdit")
        self.assertIn("permit.py", hooks["PreToolUse"][0]["hooks"][0]["command"])
        off_args, off = self.m.cli_args(chat, time.time(), state=False)
        self.assertEqual((off_args, off), ([], {}), "switched off: no hook at all")
        self.assertIsNone(memory.launch_key(off_args))
        _, own = self.m.cli_args(chat, time.time(), state=False, instructions=True)
        self.assertEqual(list(own["hooks"]), ["PreCompact"], "the user's own instructions: the compaction hook alone")
        self.assertIn(" - ", own["hooks"]["PreCompact"][0]["hooks"][0]["command"])


if __name__ == "__main__":
    unittest.main()
