"""What whisper is told to expect: the built-in developer sentences, then the user's words."""

import unittest

from clida.voice import vocabulary as V


class Prompt(unittest.TestCase):
    def test_built_in_first_then_the_users_words_with_a_full_stop(self):
        text = V.prompt("WMS, VoiceCore")
        self.assertTrue(text.startswith(V.DEVELOPER[0]))
        self.assertTrue(text.endswith(" WMS, VoiceCore."), "a full stop: whisper goes on in capitals then")

    def test_only_the_users_words(self):
        self.assertEqual(V.prompt("WMS, VoiceCore", built_in=False), "WMS, VoiceCore.")
        self.assertEqual(V.prompt("", built_in=False), "")
        self.assertEqual(V.prompt(None, built_in=False), "")

    def test_no_words_of_the_user(self):
        self.assertEqual(V.prompt(""), " ".join(V.DEVELOPER))

    def test_words_once_however_written(self):
        self.assertEqual(V.prompt("Jira, jira,\n WMS ,,", built_in=False), "Jira, WMS.")
        self.assertEqual(V.prompt("Ende!", built_in=False), "Ende!", "no second mark")

    def test_built_in_sentences_are_no_list(self):
        # A long list of terms made whisper write lists: the built-in terms stand in sentences.
        for sentence in V.DEVELOPER:
            self.assertTrue(sentence.endswith("."), sentence)
            self.assertGreater(len(sentence.split()), 5, sentence)

    def test_the_users_words_win_when_it_is_too_long(self):
        many = ", ".join(f"Wort{n}" for n in range(60))  # about 470 characters
        text = V.prompt(many)
        self.assertLessEqual(len(text), V.BUDGET)
        self.assertTrue(text.endswith("Wort59."), "whisper keeps the last tokens: the user's words")
        self.assertIn("Wort0,", text)
        self.assertNotIn(V.DEVELOPER[0], text, "the built-in sentences gave way, from the first")
        self.assertIn(V.DEVELOPER[-1], text)
        longest = V.prompt("x" * 500)  # the most the setting holds
        self.assertTrue(longest.endswith("x" * 500 + "."))
        self.assertLessEqual(len(longest), V.BUDGET, "what built-in sentences still fit, no more")


if __name__ == "__main__":
    unittest.main()
