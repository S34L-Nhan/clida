"""Sorting chats into folders (sorting.py): the rules, Claude's answer, the button and the
automatic run after a chat's first answer."""

import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

from tests import support as S
from clida import CLAUDE_HOME, STATE_DIR, sorting, transcripts
from clida.app import Desk, HttpError

WORK = "/home/u/work"  # where the made-up chats run: no git repository, not a temporary folder


def chat(**fields) -> dict:
    return {"id": S.sid(), "title": "", "repos": [], "tickets": [], "mrs": [], **fields}


class Rules(unittest.TestCase):
    def setUp(self):
        self.folders = [{"id": "f1", "name": "CLIDA"}, {"id": "f2", "name": "Kochen"}, {"id": "f3", "name": "AI"}]

    def test_name_in_title(self):
        self.assertEqual(sorting.by_rule(chat(title="clida: Ordner sortieren"), self.folders, {}), ("f1", "name:CLIDA"))
        self.assertIsNone(sorting.by_rule(chat(title="clidagram"), self.folders, {}))  # a word, not part of one
        self.assertIsNone(sorting.by_rule(chat(title="AI im ERP"), self.folders, {}))  # too short to look for
        self.assertIsNone(sorting.by_rule(chat(title="CLIDA kann Kochen"), self.folders, {}))  # two folders: no rule

    def test_repo_name(self):
        self.assertEqual(sorting.by_rule(chat(title="x", repos=["/src/clida"]), self.folders, {}), ("f1", "repo:clida"))

    def test_what_a_folders_chats_share(self):
        members = {"f2": [chat(tickets=["WAWI-1"], repos=["/src/wawi"])], "f1": [chat(repos=["/src/shop"])]}
        self.assertEqual(sorting.by_rule(chat(tickets=["WAWI-1"]), self.folders, members), ("f2", "ticket:WAWI-1"))
        self.assertEqual(sorting.by_rule(chat(repos=["/src/wawi"]), self.folders, members), ("f2", "repo:wawi"))
        members["f1"].append(chat(repos=["/src/wawi"]))  # chats of both folders worked there
        self.assertIsNone(sorting.by_rule(chat(repos=["/src/wawi"]), self.folders, members))
        # The ticket points to Kochen, the title to CLIDA: Claude decides.
        self.assertIsNone(sorting.by_rule(chat(title="clida", tickets=["WAWI-1"]), self.folders, members))

    def test_answer(self):
        chats = [chat(), chat(), chat(), chat()]
        got = sorting.parse_answer('Here: {"C1": "F2", "C2": null, "C3": "F9"}', chats, self.folders)
        self.assertEqual(got, {chats[0]["id"]: "f2", chats[1]["id"]: None, chats[2]["id"]: None, chats[3]["id"]: None})
        with self.assertRaises(ValueError):
            sorting.parse_answer("keine Ahnung", chats, self.folders)

    def test_input(self):
        members = {"f2": [chat(title="Kürbissuppe", mtime=1)]}
        text = sorting.claude_input([chat(title="Brot", first_prompt="Rezept\nfür Brot", repos=["/src/x"])],
                                    self.folders, members)
        self.assertIn('F2 "Kochen"\n  - Kürbissuppe\n', text)
        self.assertIn('F1 "CLIDA"\n  (no chats yet)\n', text)
        self.assertIn("C1\n  title: Brot\n  first prompt: Rezept für Brot\n  repositories: x\n", text)


class Repos(unittest.TestCase):
    def test_toplevel(self):
        root = Path(tempfile.mkdtemp())
        (root / "repo" / ".git").mkdir(parents=True)
        (root / "repo" / "src").mkdir()
        (root / "wt").mkdir()
        (root / "wt" / ".git").write_text(f"gitdir: {root}/repo/.git/worktrees/wt\n")
        home = root / "home"
        (home / ".git").mkdir(parents=True)  # dotfiles: home's own repository
        (home / "notes").mkdir()
        seen = {}
        self.assertEqual(sorting.toplevel(str(root / "repo" / "src"), home, seen), str(root / "repo"))
        self.assertEqual(sorting.toplevel(str(root / "wt"), home, seen), str(root / "repo"))  # a worktree: its repository
        self.assertIsNone(sorting.toplevel(str(home / "notes"), home, seen))
        self.assertIsNone(sorting.toplevel(str(root / "elsewhere"), home, seen))
        self.assertEqual(sorting.repos_of({str(root / "wt"): 1, str(root / "repo" / "src"): 5}, str(home), home, seen),
                         [str(root / "repo")])
        shutil.rmtree(root)

    def test_index_keeps_edited_folders(self):
        S.reset()
        a, u = S.sid(), S.sid()
        tools = [{"type": "tool_use", "id": "t1", "name": "Edit", "input": {"file_path": "/src/clida/app.py"}},
                 {"type": "tool_use", "id": "t2", "name": "Write", "input": {"file_path": "rel/x.py"}},
                 {"type": "tool_use", "id": "t3", "name": "Bash", "input": {"command": "ls"}}]
        S.write(a, [S.user(u, "fix"), S.assistant(S.sid(), "ok", parent=u, tools=tools)])
        index = transcripts.Index()
        index.scan()
        self.assertEqual(index.get(a)["edited"], {"/src/clida": 1, "/tmp/rel": 1})  # relative to the chat's folder


# A claude that writes down what it was sent, and puts each chat with a recipe into "Kochen".
FAKE_CLI = """#!{python}
import json, re, sys
text = sys.stdin.read()
with open({calls!r}, "a") as f:
    f.write(text + "---\\n")
with open({calls!r} + ".args", "w") as f:
    json.dump(sys.argv[1:], f)
if open({mode!r}).read().strip() == "fail":
    print(json.dumps({{"type": "result", "is_error": True, "result": "Credit balance is too low"}}))
    sys.exit(1)
folders = {{name: label for label, name in re.findall(r'^(F\\d+) "([^"]*)"', text, re.M)}}
answer = {{label: (folders.get("Kochen") if "Rezept" in block else None)
          for label, block in re.findall(r'^(C\\d+)\\n((?:  .*\\n)*)', text, re.M)}}
print(json.dumps({{"type": "result", "is_error": False, "result": json.dumps(answer), "total_cost_usd": 0.002}}))
"""


class Sorting(unittest.TestCase):
    def setUp(self):
        S.reset()
        for name in ("library.json", "titles.json", "settings.json", "notes.json"):
            (STATE_DIR / name).unlink(missing_ok=True)
        shutil.rmtree(STATE_DIR / "archive", ignore_errors=True)  # CLIDA's copies of other tests' chats
        (CLAUDE_HOME / "history.jsonl").unlink(missing_ok=True)
        folder = tempfile.mkdtemp()
        self.calls, self.mode = os.path.join(folder, "calls"), os.path.join(folder, "mode")
        self.failing(False)
        script = os.path.join(folder, "claude")
        with open(script, "w") as f:
            f.write(FAKE_CLI.format(python=sys.executable, calls=self.calls, mode=self.mode))
        os.chmod(script, 0o755)
        self.desk = Desk(script)
        self.clida = self.desk.create_folder("CLIDA")["id"]
        self.cooking = self.desk.create_folder("Kochen")["id"]

    def tearDown(self):
        self.desk.settings.update({"autoSort": "off"})  # the next tests start with the default

    def failing(self, failing: bool):
        with open(self.mode, "w") as f:
            f.write("fail" if failing else "ok")

    def chat(self, prompt: str, seconds_ago: float = 100, answered: bool = True) -> str:
        sid, u = S.sid(), S.sid()
        entries = [{**S.user(u, prompt, at=S.ts(seconds_ago)), "cwd": WORK}]
        if answered:
            entries.append({**S.assistant(S.sid(), "Gern.", parent=u, at=S.ts(seconds_ago - 1)), "cwd": WORK})
        S.write(sid, entries)
        return sid

    def asked(self) -> list:
        """What went to Claude, one text per call."""
        if not os.path.exists(self.calls):
            return []
        with open(self.calls) as f:
            return f.read().split("---\n")[:-1]

    def folder_of(self, sid):
        return self.desk.library.snapshot()["folder_of"].get(sid)

    def test_button(self):
        by_name = self.chat("CLIDA: Knopf zum Einsortieren")
        soup = self.chat("Rezept für Kürbissuppe")
        other = self.chat("Wie spät ist es in Tokio?")
        by_hand = self.chat("Noch ein Rezept: Brot")
        self.desk.move_session(by_hand, self.cooking)
        self.desk.move_session(by_hand, None)  # taken out of the folder by hand: never sorted again
        got = self.desk.sort_chats()
        self.assertEqual((self.folder_of(by_name), self.folder_of(soup)), (self.clida, self.cooking))
        self.assertIsNone(self.folder_of(other))
        self.assertIsNone(self.folder_of(by_hand))
        self.assertEqual(sorted((m["by"], m["reason"]) for m in got["moved"]), [("claude", None), ("rule", "name:CLIDA")])
        self.assertEqual((got["left"], got["cost"], got["error"]), (1, 0.002, None))
        (sent,) = self.asked()
        self.assertIn("Kürbissuppe", sent)
        with open(self.calls + ".args") as f:
            args = json.load(f)
        self.assertEqual(args[args.index("--tools"):], ["--tools", "", "--strict-mcp-config", "--disallowedTools", "mcp__*"])
        self.assertNotIn("Knopf zum Einsortieren", sent)  # placed by a rule, free
        self.assertNotIn("Brot", sent)

        listed = {s["id"]: s for s in self.desk.sessions()["sessions"]}
        self.assertEqual(listed[by_name]["sorted"], {"by": "rule", "reason": "name:CLIDA"})
        self.assertEqual(listed[soup]["sorted"]["by"], "claude")
        self.assertNotIn("sorted", listed[other])

        again = self.desk.sort_chats()  # nothing changed: Claude is not asked again about Tokio
        self.assertEqual((again["moved"], again["left"], len(self.asked())), ([], 1, 1))
        self.desk.rename_folder(self.clida, "Werkzeuge")  # other folders: asked again
        self.desk.sort_chats()
        self.assertEqual(len(self.asked()), 2)
        self.assertIn('"Kochen"\n  - Rezept für Kürbissuppe\n', self.asked()[1])  # the folder's chats as examples

        self.desk.move_session(soup, None)
        self.assertNotIn("sorted", {s["id"]: s for s in self.desk.sessions()["sessions"]}[soup])

    def test_automatic(self):
        old = self.chat("Rezept: Pasta", seconds_ago=1000)
        self.desk.update_settings({"autoSort": "on"})
        self.assertIsNotNone(self.desk.library.snapshot()["since"])
        self.desk.library.set_sort_since(time.time() - 500)  # as if switched on before the chats below began
        unanswered = self.chat("Rezept: Brot", answered=False)
        new = self.chat("Rezept: Kürbissuppe")
        self.desk._sort(auto=True)
        self.assertEqual(self.folder_of(new), self.cooking)
        self.assertIsNone(self.folder_of(old))  # from before: the button's
        self.assertIsNone(self.folder_of(unanswered))  # no answer yet
        self.assertNotIn("Pasta", self.asked()[0])
        self.desk._sort(auto=True)
        self.assertEqual(len(self.asked()), 1)  # each chat once

        self.failing(True)
        cake = self.chat("Rezept: Kuchen")
        got = self.desk._sort(auto=True)
        self.assertIn("Credit balance is too low", got["error"])
        self.assertEqual(self.desk.library.snapshot()["decided"][cake]["by"], "failed")
        self.desk._sort(auto=True)
        self.assertEqual(len(self.asked()), 2)  # a failure is not tried again on its own
        self.failing(False)
        self.desk.sort_chats()  # the button is
        self.assertEqual(self.folder_of(cake), self.cooking)
        self.assertEqual(self.folder_of(old), self.cooking)

        self.desk.update_settings({"autoSort": "off"})
        self.assertIsNone(self.desk.library.snapshot()["since"])

    def test_one_at_a_time(self):
        self.chat("Rezept: Suppe")
        with self.desk._sorting:
            with self.assertRaises(HttpError) as caught:
                self.desk.sort_chats()
            self.assertIsNone(self.desk._sort(auto=True))  # the automatic run waits for its next turn
        self.assertEqual(caught.exception.status, 409)

    def test_no_folders(self):
        for folder in (self.clida, self.cooking):
            self.desk.delete_folder(folder)
        self.chat("Rezept: Suppe")
        self.assertEqual(self.desk.sort_chats()["moved"], [])
        self.assertEqual(self.asked(), [])


if __name__ == "__main__":
    unittest.main()
