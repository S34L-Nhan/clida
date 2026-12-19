"""Features switched off in the settings: off for the server too, not only hidden in the window; the
settings kept through other versions and failed saves; the window's texts and rules for each."""

import contextlib
import http.client
import io
import json
import os
import re
import shutil
import threading
import unittest
from unittest import mock

from tests import support as S
from clida import ROOT, mrs, settings, storage, transcripts, web
from clida.app import Desk, HttpError

TOKEN = "t" * 32


class Table(unittest.TestCase):
    def test_every_feature_is_a_switch(self):
        for name, spec in settings.FEATURES.items():
            self.assertEqual(settings.SCHEMA[name], {"choices": ("on", "off"), "default": spec["default"]})
            self.assertIn(spec.get("requires"), (None, *settings.FEATURES), name)
        off = {name for name, spec in settings.FEATURES.items() if spec["default"] == "off"}
        self.assertEqual(off, {"autoSort", "restoreFiles", "gitlab", "voice", "voiceCleanup"})
        self.assertLessEqual({n for n, s in settings.FEATURES.items() if s.get("experimental")}, off,
                             "an experimental feature starts off")

    def test_what_the_window_gets(self):
        table = settings.feature_table()
        self.assertEqual([f["key"] for f in table], list(settings.FEATURES))
        self.assertEqual(table[1], {"key": "standupSummary", "default": "on", "group": "overview",
                                    "requires": "startPage", "experimental": False})

    def test_requires(self):
        values = {name: "on" for name in settings.FEATURES}
        self.assertIsNone(settings.blocked_by(values, "standupSummary"))
        self.assertEqual(settings.blocked_by({**values, "startPage": "off"}, "standupSummary"), "startPage")
        self.assertEqual(settings.blocked_by({**values, "standupSummary": "off"}, "standupSummary"), "standupSummary")
        self.assertFalse(settings.effective({**values, "sortChats": "off"}, "autoSort"))


class Routes(unittest.TestCase):
    def test_every_switched_route_exists(self):
        names = {name for _, _, name in web.ROUTES}
        self.assertEqual(set(web.FEATURE_ROUTES) - names, set())
        self.assertEqual(set(web.FEATURE_ROUTES.values()) - set(settings.FEATURES), set())

    def test_each_refused_while_off(self):
        on = {name: "on" for name in settings.FEATURES}
        for route, name in web.FEATURE_ROUTES.items():
            self.assertIsNone(web.feature_off(on, route), route)
            self.assertEqual(web.feature_off({**on, name: "off"}, route), name, route)
        self.assertEqual(web.feature_off({**on, "startPage": "off"}, "journal_summary"), "startPage",
                         "the summary needs the start page: named is what is off")
        self.assertIsNone(web.feature_off({**on, "gitlab": "off"}, "sessions"), "the core has no switch")

    def test_finishing_and_revoking_stay(self):
        for route in ("merge_worktree", "remove_worktree", "start_terminal", "send_prompt", "connectors", "connector_action"):
            self.assertNotIn(route, web.FEATURE_ROUTES)


def fresh_settings_file(test):
    settings.SETTINGS_FILE.unlink(missing_ok=True)
    test.addCleanup(settings.SETTINGS_FILE.unlink, missing_ok=True)


class Stored(unittest.TestCase):
    def setUp(self):
        fresh_settings_file(self)

    def file(self):
        return json.loads(settings.SETTINGS_FILE.read_text())

    def test_kept_over_a_restart(self):
        settings.Settings().update({"fork": "off"})
        self.assertEqual(settings.Settings().snapshot()["fork"], "off")
        self.assertEqual(self.file(), {"fork": "off"}, "only what was chosen")

    def test_one_bad_value_stores_nothing(self):
        s = settings.Settings()
        with self.assertRaises(ValueError):
            s.update({"fork": "off", "gitlab": "maybe"})
        with self.assertRaises(ValueError):
            s.update({"noSuchSetting": "on"})
        self.assertEqual(s.snapshot()["fork"], "on")
        self.assertFalse(settings.SETTINGS_FILE.exists())

    def test_other_versions_and_bad_values_stay_in_the_file(self):
        # `clida main` knows fewer settings, a newer CLIDA more: none of theirs may go with a save
        # here; a value this one cannot use counts as unset, is named in the log, and stays too.
        settings.SETTINGS_FILE.write_text(json.dumps({"futureFlag": "x", "worktrees": "OFF", "gitlab": "on"}))
        log = io.StringIO()
        with contextlib.redirect_stderr(log):
            s = settings.Settings()
        self.assertIn("worktrees", log.getvalue())
        self.assertEqual((s.snapshot()["worktrees"], s.snapshot()["gitlab"]), ("on", "on"))
        s.update({"theme": "dark"})
        self.assertEqual(self.file(), {"futureFlag": "x", "worktrees": "OFF", "gitlab": "on", "theme": "dark"})
        s.update({"worktrees": "off"})
        self.assertEqual(self.file()["worktrees"], "off", "a valid choice takes the bad value's place")

    def test_a_failed_save_changes_nothing(self):
        s = settings.Settings()
        before = (s.snapshot(), s.revision)
        with mock.patch.object(storage, "save", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                s.update({"commitPush": "off"})
        self.assertEqual((s.snapshot(), s.revision), before)

    def test_revision_counts_changes(self):
        s = settings.Settings()
        s.update({"fork": "off"})
        s.update({"fork": "on"})
        self.assertEqual(s.revision, 2)
        values, revision = s.revisioned()
        self.assertEqual((values["fork"], revision), ("on", 2))
        self.assertTrue(s.chosen("fork"))
        self.assertFalse(s.chosen("gitlab"))


def no_glab(test, hosts=()):
    """Which GitLabs glab is signed in to, as the test says, not as this machine has it."""
    patcher = mock.patch.object(mrs, "signed_in_hosts", return_value=hosts)
    patcher.start()
    test.addCleanup(patcher.stop)


class Server(unittest.TestCase):
    def setUp(self):
        S.reset()
        fresh_settings_file(self)
        no_glab(self)
        self.desk = Desk("claude")
        # The sort thread runs on with this desk: it must not sort with a real CLI later.
        self.addCleanup(lambda: self.desk.settings.update({"autoSort": "off"}))

    def test_no_new_worktree(self):
        self.desk.settings.update({"worktrees": "off"})
        with self.assertRaises(HttpError) as caught:
            self.desk.start_terminal({"cwd": "/tmp", "worktree": True})
        self.assertEqual((caught.exception.status, caught.exception.code, caught.exception.extra),
                         (403, "feature_off", {"feature": "worktrees"}))

    def test_connectors_off_only_revoke(self):
        self.desk.settings.update({"connectors": "off"})
        for action in ("renew", "signin"):
            with self.assertRaises(HttpError) as caught:
                self.desk.connector_action("gitlab", action, {"host": "gitlab.example.org"})
            self.assertEqual(caught.exception.code, "feature_off", action)
        with mock.patch("clida.connectors.gitlab_revoke", return_value={"was_valid": True}) as revoke:
            self.assertEqual(self.desk.connector_action("gitlab", "revoke", {"host": "gitlab.example.org"}), {"was_valid": True})
        revoke.assert_called_once()

    def test_gitlab_off_said_once_to_who_uses_it(self):
        self.assertEqual(self.desk.get_settings()["notices"], [], "no glab sign-in: nothing to tell")
        with mock.patch.object(mrs, "signed_in_hosts", return_value=("gitlab.example.org",)):
            self.assertEqual(self.desk.get_settings()["notices"], ["gitlabOff"])
            self.desk.update_settings({"gitlab": "off"})  # chosen now, if only to keep it off
            self.assertEqual(self.desk.get_settings()["notices"], [])

    def test_answer_of_a_change_is_whole(self):
        # The same as GET: the window takes it over, the features table and the revision with it.
        answer = self.desk.update_settings({"fork": "off"})
        self.assertEqual(set(answer), {"settings", "defaults", "features", "revision", "notices"})
        self.assertEqual((answer["settings"]["fork"], answer["revision"]), ("off", self.desk.settings.revision))

    def test_sort_time_not_saved_still_a_change(self):
        # The settings are stored and in force; only the library could not save its time.
        with mock.patch.object(self.desk.library, "set_sort_since", side_effect=OSError("disk full")):
            log = io.StringIO()
            with contextlib.redirect_stderr(log):
                answer = self.desk.update_settings({"autoSort": "on"})
        self.assertEqual(answer["settings"]["autoSort"], "on")
        self.assertIn("disk full", log.getvalue())

    def test_failed_save_is_an_error_of_its_own(self):
        with mock.patch.object(storage, "save", side_effect=OSError("disk full")):
            with self.assertRaises(HttpError) as caught:
                self.desk.update_settings({"gitlab": "on"})
        self.assertEqual(caught.exception.status, 500)
        self.assertEqual(self.desk.settings.snapshot()["gitlab"], "off")

    def test_sorting_back_on_takes_only_new_chats(self):
        # Sorting on its own needs the wand's sorting too: while that is off, it stops, and back on
        # it starts from then, not from when autoSort was switched on (no backlog of paid calls).
        since = lambda: self.desk.library.snapshot()["since"]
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


class Http(unittest.TestCase):
    """The gate as the window meets it: a real server on a free port."""

    def setUp(self):
        S.reset()
        fresh_settings_file(self)
        no_glab(self)
        self.desk = Desk("claude")
        self.addCleanup(lambda: self.desk.settings.update({"autoSort": "off"}))
        self.server = web.make_server(self.desk, TOKEN, "127.0.0.1", 0)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def ask(self, method, path, body=None, raw=False):
        connection = http.client.HTTPConnection(*self.server.server_address, timeout=10)
        headers = {"Cookie": f"clida_token={TOKEN}", "Host": "localhost:0"}  # the port the server was told
        if body is not None:
            headers["Content-Type"] = "application/json"
        connection.request(method, path, json.dumps(body) if body is not None else None, headers)
        answer = connection.getresponse()
        data = answer.read() if raw else json.loads(answer.read() or b"null")
        connection.close()
        return answer.status, data

    def test_the_page_comes_with_what_is_off(self):
        # Marked as it is sent: the controls of switched-off features never show for a moment.
        off = lambda: re.search(rb'<html data-off="([^"]*)" ', self.ask("GET", "/", raw=True)[1]).group(1).decode().split()
        self.assertEqual(off(), ["autoSort", "restoreFiles", "gitlab", "voice", "voiceCleanup"])
        self.ask("PUT", "/api/settings", {"startPage": "off", "gitlab": "on"})
        self.assertEqual(off(), ["startPage", "standupSummary", "autoSort", "restoreFiles", "voice", "voiceCleanup"])

    def test_refused_and_back(self):
        status, data = self.ask("GET", "/api/settings")
        self.assertEqual((status, data["settings"]["gitlab"], data["revision"]), (200, "off", 0))
        self.assertEqual([f["key"] for f in data["features"]], list(settings.FEATURES))
        status, data = self.ask("GET", "/api/mrs")
        self.assertEqual((status, data["code"], data["feature"]), (403, "feature_off", "gitlab"))
        self.assertEqual(self.ask("GET", "/api/sessions")[0], 200)
        status, data = self.ask("PUT", "/api/settings", {"gitlab": "on", "commitPush": "off"})
        self.assertEqual((status, data["revision"]), (200, 1))
        self.assertEqual(self.ask("GET", "/api/status")[1]["settings"], 1, "the status names the revision")
        with mock.patch.object(self.desk, "mr_inbox", return_value={"mrs": []}):  # no glab, no GitLab
            self.assertEqual(self.ask("GET", "/api/mrs"), (200, {"mrs": []}))
        status, data = self.ask("POST", f"/api/sessions/{S.sid()}/commit", {"files": [], "message": "x"})
        self.assertEqual((status, data["feature"]), (403, "commitPush"))

    def test_bad_input_and_strangers(self):
        self.assertEqual(self.ask("PUT", "/api/settings", {"gitlab": "maybe"})[0], 400)
        self.assertEqual(self.ask("PUT", "/api/settings", {"isAdmin": "on"})[0], 400)
        connection = http.client.HTTPConnection(*self.server.server_address, timeout=10)
        connection.request("PUT", "/api/settings", json.dumps({"gitlab": "on"}),
                           {"Host": "localhost:0", "Content-Type": "application/json"})  # no token
        self.assertEqual(connection.getresponse().status, 403)
        connection.close()
        self.assertEqual(self.desk.settings.snapshot()["gitlab"], "off")


class Archive(unittest.TestCase):
    def setUp(self):
        S.reset()
        shutil.rmtree(transcripts.ARCHIVE, ignore_errors=True)
        self.chat = S.sid()
        self.path = S.write(self.chat, [S.user(S.sid(), "hallo"), S.assistant(S.sid(), "ja")])
        self.kept = transcripts.ARCHIVE / S.PROJECT / f"{self.chat}.jsonl"

    def test_off_keeps_nothing_new(self):
        transcripts.Index(keeping=lambda: False).scan()
        self.assertFalse(self.kept.exists())

    def test_on_keeps(self):
        transcripts.Index().scan()
        self.assertTrue(self.kept.exists())

    def test_off_a_link_moves_along(self):
        # Kept while on; then the CLI moves the transcript to the worktree's project (EnterWorktree).
        transcripts.Index().scan()
        moved = S.CLAUDE_HOME / "projects" / "-tmp-clida-tests-wt" / f"{self.chat}.jsonl"
        moved.parent.mkdir(parents=True, exist_ok=True)
        os.replace(self.path, moved)
        self.addCleanup(shutil.rmtree, moved.parent, True)
        transcripts.Index(keeping=lambda: False).scan()
        self.assertFalse(self.kept.exists())
        self.assertTrue((transcripts.ARCHIVE / moved.parent.name / moved.name).samefile(moved))


class Window(unittest.TestCase):
    """What the window needs for each feature: its texts, and a rule for its f- class."""

    @staticmethod
    def texts():
        source = (ROOT / "static" / "i18n.js").read_text()
        de, en = source.split("\n  en: {", 1)
        keys = lambda part: set(re.findall(r"^    '([^']+)':", part, re.M))
        return keys(de), keys(en)

    def test_texts_in_both_languages(self):
        for keys in self.texts():
            for f in settings.feature_table():
                self.assertLessEqual({f"feat.{f['key']}", f"feat.{f['key']}Hint", f"feat.{f['group']}"}, keys)
            self.assertLessEqual({"feat.on", "feat.off", "feat.experimental", "feat.needs", "feat.refused",
                                  "feat.switchOff", "feat.keepChatsOffTitle", "feat.keepChatsOffText", "conn.offHint",
                                  "feat.unavailable", "notice.gitlabOff", "notice.enable", "notice.ok"}, keys)

    def test_each_class_has_its_rule(self):
        css = (ROOT / "static" / "app.css").read_text()
        ruled = set(re.findall(r'\[data-off~="(\w+)"\] \.f-(\w+)', css))
        self.assertTrue(all(a == b for a, b in ruled), ruled)
        self.assertLessEqual({a for a, _ in ruled}, set(settings.FEATURES))
        used = set()
        for name in ("app.js", "index.html"):
            used |= set(re.findall(r"\bf-([a-zA-Z]+)\b", (ROOT / "static" / name).read_text()))
        self.assertEqual(used - {a for a, _ in ruled}, set(), "an f- class without a rule in app.css")


if __name__ == "__main__":
    unittest.main()
