"""PEANUTS (N28) profile sharing: the text format a game's settings travel in — the head (# peanuts profile 1),
app/game/note rows, settings one a line; another app version's text is not one, a value keeps its own '=', a row
without a key or a value is left out, the map cannot rename the header.

ProfileShare on the JVM (javac -Xlint:all -Werror) — ProfileShareJvmTest (the spec, kept byte-intact) prints "ok".
The sharing UI itself was lost with the class; write/parse is the contract anything else reads.
"""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
APP = REPO / 'android/app'
SHARE = APP / 'src/main/java/dev/nxnative/android/ProfileShare.java'
TEST = APP / 'src/jvmtest/java/dev/nxnative/android/ProfileShareJvmTest.java'


class ProfileShareJvm(unittest.TestCase):
    @unittest.skipUnless(shutil.which('javac') and shutil.which('java'), 'no JDK')
    def test_the_format(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / 'classes'
            out.mkdir()
            r = subprocess.run(['javac', '-encoding', 'UTF-8', '-Xlint:all', '-Werror', '-d', str(out), str(SHARE), str(TEST)],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            r = subprocess.run(['java', '-cp', str(out), 'dev.nxnative.android.ProfileShareJvmTest'], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertNotIn('FAIL', r.stdout)
            self.assertTrue(r.stdout.strip().endswith('ok'), r.stdout)


if __name__ == '__main__':
    unittest.main()