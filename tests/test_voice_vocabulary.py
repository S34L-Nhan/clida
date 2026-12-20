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


WORDS = "committen, Commit, README, settings.py, Unit-Tests, WMS, Refaktoriere, VoiceCore, Pausenerkennung, CMake, NewEye"


class Terms(unittest.TestCase):
    def test_only_distinctive_words(self):
        # Camel case or a dot, underscore or digit, six or more long, of one piece: ordinary words,
        # acronyms and short ones are one letter from words of their own.
        self.assertEqual(V.terms(WORDS), ["settings.py", "VoiceCore", "NewEye"])
        self.assertEqual(V.terms("parse_config, GitLab, config2.py, Voice Core, foo-barBaz, voicecore, VoiceCore, VoiceCore"),
                         ["parse_config", "GitLab", "config2.py", "VoiceCore"])
        self.assertEqual(V.terms(""), [])
        self.assertEqual(V.terms(None), [])


class FixTerms(unittest.TestCase):
    def fixed(self, text, words=WORDS):
        return V.fix_terms(text, words)

    def test_a_letter_off(self):
        # As heard in the dictation test (2026-12-20): the vocabulary prompt alone did not do it.
        self.assertEqual(self.fixed("Refactor the VoiceCorr class."), "Refactor the VoiceCore class.")
        self.assertEqual(self.fixed("zwei Unit-Tests für den VoiceCor und"), "zwei Unit-Tests für den VoiceCore und")
        self.assertEqual(self.fixed("VoiceCorr,"), "VoiceCore,")
        self.assertEqual(self.fixed("öffne settings.pi und setting.py"), "öffne settings.py und settings.py")
        self.assertEqual(self.fixed("VoiecCore"), "VoiceCore", "two letters swapped")

    def test_its_spelling(self):
        self.assertEqual(self.fixed("der voicecore"), "der VoiceCore")

    def test_heard_in_two_words(self):
        self.assertEqual(self.fixed("der Voice Core läuft"), "der VoiceCore läuft")
        self.assertEqual(self.fixed("Voice-Core"), "VoiceCore")
        self.assertEqual(self.fixed("mit dem New Eye Mikrofon"), "mit dem NewEye Mikrofon")

    def test_in_a_compound(self):
        self.assertEqual(self.fixed("mit dem NewEy-Mikrofon"), "mit dem NewEye-Mikrofon")
        self.assertEqual(self.fixed("die VoiceCorr-Klasse"), "die VoiceCore-Klasse")
        self.assertEqual(self.fixed("die Voice-Core-Klasse"), "die VoiceCore-Klasse")

    def test_left_as_said(self):
        for text in ("des VoiceCores",  # an ending
                     "Commits und committe die Unit-Tests",  # ordinary words
                     "Voice Course", "a new eye exam", "voice core",  # not the term, or no name
                     "Ich höre die Voice. Core ist da",  # two sentences
                     "Make das mit CMake",  # short terms are not looked for
                     "die Datei settings.py.", "VoiceCore ist da",
                     "New-I-Mikrofon"):  # too far off
            self.assertEqual(self.fixed(text), text)

    def test_digits_must_agree(self):
        self.assertEqual(V.fix_terms("öffne config1.py", "config2.py"), "öffne config1.py")
        self.assertEqual(V.fix_terms("öffne config2.pi", "config2.py"), "öffne config2.py")

    def test_another_word_of_the_user_stays(self):
        self.assertEqual(V.fix_terms("VoiceCode und VoiceCore", "VoiceCore, VoiceCode"), "VoiceCode und VoiceCore")

    def test_no_terms(self):
        self.assertEqual(V.fix_terms("VoiceCorr", ""), "VoiceCorr")
        self.assertEqual(V.fix_terms("", WORDS), "")
