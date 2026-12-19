"""The start page: prompts and cost by day (journal.py), a day's chats and its summary (Desk)."""

import datetime
import json
import os
import shutil
import stat
import tempfile
import unittest

from tests import support as S
from clida import CLAUDE_HOME, STATE_DIR, journal, transcripts
from clida.app import JOURNAL_DIR, Desk, HttpError

DAY = "2026-03-10"


def at(hour: int, minute: int = 0, day: str = DAY) -> float:
    """A local time on day, in seconds."""
    return datetime.datetime.combine(datetime.date.fromisoformat(day), datetime.time(hour, minute)).timestamp()


def iso(seconds: float) -> str:
    return datetime.datetime.fromtimestamp(seconds, datetime.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def history(rows):
    """~/.claude/history.jsonl: (session, time in s, text, project) per prompt."""
    with open(CLAUDE_HOME / "history.jsonl", "w", encoding="utf-8") as f:
        for session, when, text, project in rows:
            f.write(json.dumps({"display": text, "pastedContents": {}, "timestamp": int(when * 1000),
                                "project": project, "sessionId": session}) + "\n")
    # Written again within the same clock tick at the same size, the file would look unchanged to
    # prompt_history's cache (size, mtime); the CLI only ever appends to it.
    transcripts._history_cache.update(key=None)


def cost(total: float) -> dict:
    return {"type": "cost-state", "totalCostUSD": total}


class Gather(unittest.TestCase):
    def test_housekeeping_and_scratch(self):
        a, b, c = S.sid(), S.sid(), S.sid()
        found = {
            a: {"project": "/home/u/repo", "prompts": [(at(9), "fix the export"), (at(9, 5), "/clear"), (at(9, 6), "/compact keep the plan")]},
            b: {"project": "/tmp/bench/work", "prompts": [(at(10), "scripted")]},  # only the prompt history knows it
            c: {"project": "/tmp/real", "prompts": [(at(11), "a chat in /tmp")]},
        }
        infos = {c: [{"cost": 1.0, "cost_days": {DAY: 1.0}}]}
        got = journal.gather(found, infos, known=set())
        self.assertEqual(got[a]["prompts"], [(at(9), "fix the export")])
        self.assertNotIn(b, got)
        self.assertIn(c, got)  # it has a transcript: a real chat
        self.assertIn(b, journal.gather(found, infos, known={b}))  # named or filed in CLIDA: kept

    def test_cost_capped_at_the_chats(self):
        a = S.sid()
        # Resumed in another folder: the second transcript starts with the first one's total again.
        infos = {a: [{"cost": 2.0, "cost_days": {DAY: 2.0}}, {"cost": 3.0, "cost_days": {DAY: 2.5, "?": 1}}]}
        self.assertEqual(journal.gather({}, infos, set())[a]["cost_days"], {DAY: 3.0})

    def test_cost_carried_to_a_later_day(self):
        a, mon, tue = S.sid(), "2026-03-09", DAY
        # Resumed on Tuesday in another folder: its first figure there is Monday's total again.
        infos = {a: [{"cost": 2.0, "cost_days": {mon: 2.0}}, {"cost": 2.5, "cost_days": {tue: 2.5}}]}
        self.assertEqual(journal.gather({}, infos, set())[a]["cost_days"], {mon: 2.0, tue: 0.5})
        # The same, with the carried total booked on Monday in the new transcript (its old messages).
        infos = {a: [{"cost": 2.5, "cost_days": {mon: 2.0, tue: 0.5}}, {"cost": 2.0, "cost_days": {mon: 2.0}}]}
        self.assertEqual(journal.gather({}, infos, set())[a]["cost_days"], {mon: 2.0, tue: 0.5})

    def test_deleted_left_out(self):
        a = S.sid()
        found = {a: {"project": "/home/u/repo", "prompts": [(at(9), "secret")]}}
        infos = {a: [{"cost": 1.0, "cost_days": {DAY: 1.0}}]}
        self.assertEqual(journal.gather(found, infos, set(), deleted={a}), {})


class Month(unittest.TestCase):
    def test_figures(self):
        a, b = S.sid(), S.sid()
        activity = {
            a: {"project": "/r/one", "prompts": [(at(9), "x"), (at(9, 30), "y"), (at(14, day="2026-03-11"), "z")], "cost_days": {DAY: 1.5}},
            b: {"project": "/r/two", "prompts": [(at(9, day="2026-02-27"), "old")], "cost_days": {"2026-03-12": 0.25}},
        }
        refs = {a: {"tickets": [["TEST-1", "https://jira/browse/TEST-1"]]}, b: {"tickets": [["TEST-1", "https://jira/browse/TEST-1"]]}}
        got = journal.month(activity, "2026-03", lambda sid, e: e["project"], refs.get)
        self.assertEqual(got["days"][DAY], {"prompts": 2, "chats": 1, "cost": 1.5})
        self.assertEqual(got["days"]["2026-03-12"], {"prompts": 0, "chats": 1, "cost": 0.25})  # worked on, no prompt
        self.assertEqual(got["totals"], {"days": 3, "chats": 2, "prompts": 3, "cost": 1.75})
        self.assertEqual(got["projects"], [{"label": "/r/one", "prompts": 3, "chats": 1}])
        self.assertEqual(got["tickets"], [{"key": "TEST-1", "url": "https://jira/browse/TEST-1", "chats": 2}])
        self.assertEqual(got["hours"][9], 2)
        self.assertEqual(got["first"], "2026-02-27")
        self.assertEqual(got["previous"], "2026-03-11")  # the 12th has cost only: Claude worked on past midnight

    def test_bad_input(self):
        for bad in ("2026-13", "x", None, "2026-3"):
            with self.assertRaises(ValueError):
                journal.parse_month(bad)
        for bad in ("2026-02-30", "../x", None):
            with self.assertRaises(ValueError):
                journal.parse_day(bad)


class SummaryInput(unittest.TestCase):
    def test_long_day_is_cut(self):
        chats = [{"title": f"Chat {i}", "cwd_label": "~/r", "refs": {"tickets": [["TEST-7", "u"]], "mrs": []}, "note": None,
                  "prompts": [(at(9), "p" * 2000)] * 60, "answer": "done " * 1000} for i in range(40)]
        text = journal.summary_input(DAY, chats, "de")
        self.assertLessEqual(len(text), journal.SUMMARY_INPUT_MAX + 2000)
        self.assertIn("Tag: Dienstag, 10.03.2026", text)
        self.assertIn("20 weitere Prompts", text)  # 60 prompts: first and last 20
        self.assertIn("TEST-7", text)
        self.assertIn("Weitere Chats (nur Titel): ", text)
        self.assertIn("Chat 39", text)


class DeskDay(unittest.TestCase):
    def setUp(self):
        S.reset()
        shutil.rmtree(STATE_DIR / "archive", ignore_errors=True)  # CLIDA's copies of other tests' chats
        (CLAUDE_HOME / "history.jsonl").unlink(missing_ok=True)
        for old in JOURNAL_DIR.glob("*.json"):
            old.unlink()
        journal.DELETED_FILE.unlink(missing_ok=True)
        self.a, self.ghost = S.sid(), S.sid()
        u1 = S.sid()
        S.write(self.a, [
            S.user(u1, "Export repariert? TEST-12", at=iso(at(9))),
            S.assistant(S.sid(), "Erst mal schauen.", parent=u1, at=iso(at(9, 1))),
            cost(0.4),
            S.assistant(S.sid(), "Fertig: Export repariert, committed.", parent=u1, at=iso(at(16))),
            {**S.assistant(S.sid(), "Subagent", at=iso(at(17))), "isSidechain": True},
            S.assistant(S.sid(), "Am nächsten Tag", at=iso(at(9, day="2026-03-11"))),
            cost(0.5),
        ])
        history([(self.a, at(9), "Export repariert? TEST-12", "/tmp"),
                 (self.a, at(15), "/clear", "/tmp"),
                 (self.ghost, at(11), "Alte Frage", "/home/u/old"),
                 (S.sid(), at(12), "bench", tempfile.gettempdir() + "/bench")])
        self.desk = Desk("claude")

    def test_day(self):
        got = self.desk.journal_day(DAY)
        ids = [chat["id"] for chat in got["chats"]]
        self.assertEqual(ids, [self.a, self.ghost])  # in the order they began; the scratch one left out
        chat = got["chats"][0]
        self.assertEqual([text for _, text in chat["prompts"]], ["Export repariert? TEST-12"])
        self.assertAlmostEqual(chat["cost"], 0.4)
        self.assertEqual(got["chats"][1]["title"], "Alte Frage")
        self.assertIsNone(got["summary"])
        with self.assertRaises(HttpError):
            self.desk.journal_day("2026-02-30")

    def test_last_answer(self):
        paths = self.desk.index.paths(self.a) or [S.path_of(self.a)]
        self.assertEqual(transcripts.last_answer(paths, DAY), "Fertig: Export repariert, committed.")
        self.assertEqual(transcripts.last_answer(paths, "2026-03-11"), "Am nächsten Tag")
        self.assertIsNone(transcripts.last_answer(paths, "2026-03-12"))

    def fake_cli(self, output: dict) -> str:
        """A claude that records its input and arguments and answers with output."""
        folder = tempfile.mkdtemp()
        script = os.path.join(folder, "claude")
        self.seen = os.path.join(folder, "seen")
        with open(script, "w") as f:
            f.write(f"#!/bin/sh\nprintf '%s\\n' \"$@\" > {self.seen}.args\ncat > {self.seen}.in\n"
                    f"printf '%s' '{json.dumps(output)}'\n")
        os.chmod(script, os.stat(script).st_mode | stat.S_IEXEC)
        return script

    def test_summary(self):
        desk = Desk(self.fake_cli({"type": "result", "is_error": False, "result": "- TEST-12: Export repariert", "total_cost_usd": 0.0123}))
        got = desk.journal_summary({"day": DAY})["summary"]
        self.assertEqual(got["text"], "- TEST-12: Export repariert")
        self.assertEqual(got["cost"], 0.0123)
        self.assertEqual((got["prompts"], got["chats"]), (2, 2))
        with open(self.seen + ".in") as f:
            sent = f.read()
        self.assertIn("Fertig: Export repariert, committed.", sent)  # the day's last answer
        self.assertNotIn("Am nächsten Tag", sent)
        self.assertIn("Alte Frage", sent)
        with open(self.seen + ".args") as f:
            args = f.read().split("\n")
        self.assertIn("--no-session-persistence", args)
        self.assertEqual(args[args.index("--tools") + 1], "")
        self.assertEqual(desk.journal_day(DAY)["summary"]["text"], "- TEST-12: Export repariert")  # kept

    def test_summary_private_and_odd_text(self):
        self.desk.notes.set_session(self.a, "privat: nicht an Claude")
        history([(self.a, at(9), "Export repariert? TEST-12 \ud83d", "/tmp")])  # half an emoji
        verbose = [{"type": "system", "subtype": "init"}, {"type": "assistant"},
                   {"type": "result", "is_error": False, "result": "- erledigt", "total_cost_usd": 0.01}]
        desk = Desk(self.fake_cli(verbose))
        desk.notes = self.desk.notes
        self.assertEqual(desk.journal_summary({"day": DAY})["summary"]["text"], "- erledigt")
        with open(self.seen + ".in", encoding="utf-8") as f:
            sent = f.read()
        self.assertNotIn("privat", sent)
        self.assertIn("TEST-12 ?", sent)  # replaced, no crash
        with open(self.seen + ".args") as f:
            args = f.read().split("\n")
        self.assertIn("--strict-mcp-config", args)
        self.assertEqual(args[args.index("--disallowedTools") + 1], "mcp__*")

    def test_deleted_chat_stays_away(self):
        self.desk.delete_session(self.ghost)  # only its prompts were left
        self.assertEqual([chat["id"] for chat in self.desk.journal_day(DAY)["chats"]], [self.a])

    def test_summary_error(self):
        desk = Desk(self.fake_cli({"type": "result", "is_error": True, "result": "Credit balance is too low"}))
        with self.assertRaises(HttpError) as caught:
            desk.journal_summary({"day": DAY})
        self.assertIn("Credit balance is too low", caught.exception.args[0] if caught.exception.args else str(caught.exception))
        self.assertIsNone(desk.journal_day(DAY)["summary"])
        with self.assertRaises(HttpError):
            desk.journal_summary({"day": "2026-03-20"})  # no chats that day


if __name__ == "__main__":
    unittest.main()
