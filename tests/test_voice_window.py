"""static/voice.js, the window's side of voice input, in Node with a stand-in for the DOM
(tests/js/voice_window.mjs): the button, the preview, the countdown, sending at once, the
calibration dialog. Skipped where there is no Node."""

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NODE = shutil.which("node")


@unittest.skipUnless(NODE, "Node runs the window's script")
class Window(unittest.TestCase):
    def test_voice_window(self):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder, True)
        voice = (ROOT / "static" / "voice.js").read_text(encoding="utf-8").replace("'/static/i18n.js'", "'./i18n.mjs'")
        (folder / "voice.mjs").write_text(voice, encoding="utf-8")
        shutil.copyfile(ROOT / "static" / "i18n.js", folder / "i18n.mjs")
        done = subprocess.run([NODE, str(ROOT / "tests" / "js" / "voice_window.mjs"), str(folder)],
                              capture_output=True, text=True, timeout=120)
        report = done.stdout + done.stderr
        self.assertEqual(done.returncode, 0, report[-4000:])
        self.assertIn("PASSED", done.stdout)
        self.assertNotIn("FAIL ", done.stdout)


if __name__ == "__main__":
    unittest.main()
