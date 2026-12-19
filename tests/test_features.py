"""Features switched off in the settings: off for the server too, not only hidden in the window."""

import shutil
import unittest

from tests import support as S
from clida import settings, transcripts, web
from clida.app import Desk, HttpError


class Defaults(unittest.TestCase):
    def test_every_feature_is_a_setting(self):
        for name, default in settings.FEATURES.items():
            self.assertEqual(settings.SCHEMA[name], {"choices": ("on", "off"), "default": default})
        self.assertEqual([name for name, value in settings.FEATURES.items() if value == "off"], ["restoreFiles"],
                         "off by default: only what is experimental")


class Routes(unittest.TestCase):
    def test_every_switched_route_exists(self):
        names = {name for _, _, name in web.ROUTES}
        self.assertEqual(set(web.FEATURE_ROUTES) - names, set())
        self.assertEqual({f for needed in web.FEATURE_ROUTES.values() for f in needed} - set(settings.FEATURES), set())

    def test_refused_while_off(self):
        values = {name: "on" for name in settings.FEATURES}
        self.assertIsNone(web.feature_off(values, "mr_inbox"))
        self.assertEqual(web.feature_off({**values, "gitlab": "off"}, "mr_inbox"), "gitlab")
        self.assertIsNone(web.feature_off({**values, "gitlab": "off"}, "sessions"), "the core has no switch")
        self.assertEqual(web.feature_off({**values, "startPage": "off"}, "journal_summary"), "startPage",
                         "the summary needs the start page too")
        self.assertEqual(web.feature_off({**values, "standupSummary": "off"}, "journal_summary"), "standupSummary")
        self.assertIsNone(web.feature_off({**values, "standupSummary": "off"}, "journal_day"))

    def test_finishing_stays(self):
        for route in ("merge_worktree", "remove_worktree", "start_terminal", "send_prompt"):
            self.assertNotIn(route, web.FEATURE_ROUTES)


class Server(unittest.TestCase):
    def setUp(self):
        S.reset()
        settings.SETTINGS_FILE.unlink(missing_ok=True)
        self.addCleanup(settings.SETTINGS_FILE.unlink, missing_ok=True)
        self.desk = Desk("claude")

    def test_no_new_worktree(self):
        self.desk.settings.update({"worktrees": "off"})
        with self.assertRaises(HttpError) as caught:
            self.desk.start_terminal({"cwd": "/tmp", "worktree": True})
        self.assertEqual(caught.exception.code, "feature_off")

    def test_sorting_back_on_takes_only_new_chats(self):
        # Sorting on its own needs the wand's sorting too: while that is off, it stops, and back on
        # it starts from then, not from when autoSort was switched on (no backlog of paid calls).
        since = lambda: self.desk.library.snapshot()["since"]
        self.desk.settings.update({"sortChats": "on", "autoSort": "off"})
        self.desk.update_settings({"autoSort": "on"})
        self.assertIsNotNone(since())
        self.desk.library.set_sort_since(1000.0)  # switched on long ago
        self.desk.update_settings({"sortChats": "off"})
        self.assertIsNone(since())
        self.desk.update_settings({"sortChats": "on"})
        self.assertGreater(since(), 1000.0)
        again = since()
        self.desk.update_settings({"language": "en"})
        self.assertEqual(since(), again, "another setting leaves it")
        self.desk.update_settings({"language": "de"})

    def test_working_state_off_hooks_only_for_own_instructions(self):
        chat = S.sid()
        self.desk.settings.update({"workingState": "off"})
        self.assertEqual(self.desk._cli_extra(chat), ([], {}))
        self.desk.settings.update({"compactInstructions": ""})
        self.assertEqual(self.desk._cli_extra(chat), ([], {}), "none at all: nothing to hand over")
        self.desk.settings.update({"compactInstructions": "Behalte die Ticketnummern."})
        args, extra = self.desk._cli_extra(chat)
        self.assertEqual((args, list(extra["hooks"])), ([], ["PreCompact"]))
        self.desk.settings.update({"workingState": "on", "compactInstructions": None})
        args, extra = self.desk._cli_extra(chat)
        self.assertIn("--append-system-prompt", args)
        self.assertEqual(sorted(extra["hooks"]), ["PreCompact", "PreToolUse", "SessionStart"])


class Archive(unittest.TestCase):
    def setUp(self):
        S.reset()
        shutil.rmtree(transcripts.ARCHIVE, ignore_errors=True)
        self.chat = S.sid()
        S.write(self.chat, [S.user(S.sid(), "hallo"), S.assistant(S.sid(), "ja")])
        self.kept = transcripts.ARCHIVE / S.PROJECT / f"{self.chat}.jsonl"

    def test_off_keeps_nothing_new(self):
        transcripts.Index(keeping=lambda: False).scan()
        self.assertFalse(self.kept.exists())

    def test_on_keeps(self):
        transcripts.Index().scan()
        self.assertTrue(self.kept.exists())


if __name__ == "__main__":
    unittest.main()
