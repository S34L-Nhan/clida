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
