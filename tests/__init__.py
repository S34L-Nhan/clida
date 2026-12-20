"""CLIDA's tests, standard library only. From the repository's folder:

    python3 -m unittest discover -s tests -t .

They never touch ~/.clida, ~/.claude or glab's config: all point to a fresh temporary folder, set
here before the first import of clida (its folders are fixed when it is imported). No real CLI runs.
"""

import atexit
import os
import shutil
import tempfile

ROOT = tempfile.mkdtemp(prefix="clida-tests-")
atexit.register(shutil.rmtree, ROOT, True)
os.environ["CLIDA_HOME"] = os.path.join(ROOT, "clida")
os.environ["CLAUDE_CONFIG_DIR"] = os.path.join(ROOT, "claude")
os.environ["GLAB_CONFIG_DIR"] = os.path.join(ROOT, "glab")  # no GitLab sign-in of the machine's

# "claude" is a stand-in that fails at once, so that no test can reach the real CLI and spend money,
# whatever it passes as the CLI ("claude"). A test that wants an answer brings its own script.
_BIN = os.path.join(ROOT, "bin")
os.makedirs(_BIN)
with open(os.path.join(_BIN, "claude"), "w") as _stub:
    _stub.write('#!/bin/sh\necho \'{"type":"result","is_error":true,"result":"no real CLI in the tests"}\'\nexit 1\n')
os.chmod(os.path.join(_BIN, "claude"), 0o755)
os.environ["PATH"] = _BIN + os.pathsep + os.environ.get("PATH", "")
