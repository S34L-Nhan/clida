"""Which Jira links teach CLIDA a ticket prefix (transcripts._find_refs, jira_prefixes, refs_of)."""

import shutil
import unittest

from tests import support as S
from clida import STATE_DIR, transcripts

# Put together here, so this file's text names no Jira link itself (CLIDA reads chats that show it).
REAL, FAKE = "https://jira.example" + ".com", "https://j"
BROWSE = "/brow" + "se/"


class JiraHosts(unittest.TestCase):
    def setUp(self):
        S.reset()
        shutil.rmtree(STATE_DIR / "archive", ignore_errors=True)  # CLIDA's copies of other tests' chats

    def test_only_real_hosts(self):
        chat = S.sid()
        S.write(chat, [S.user(S.sid(), f"see {REAL}{BROWSE}TEST-5, {FAKE}{BROWSE}ABC-3 and ABC-4")])
        index = transcripts.Index()
        index.scan()
        infos = [info for info in index.everything() if info["id"] == chat]
        prefixes = transcripts.jira_prefixes(infos)
        self.assertEqual(prefixes, {"TEST": REAL})
        refs = transcripts.refs_of(infos, "TEST-6 later", prefixes)
        self.assertEqual(refs["tickets"], [["TEST-6", f"{REAL}{BROWSE}TEST-6"], ["TEST-5", f"{REAL}{BROWSE}TEST-5"]])


if __name__ == "__main__":
    unittest.main()
