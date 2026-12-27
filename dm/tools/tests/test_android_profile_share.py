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


class SharingWiring(unittest.TestCase):
    """PEANUTS (N28): the sharing UI — the rows in the game's Advanced section, the export through the share sheet,
    the import through the system's file picker, applied to this game only, and a text of another app version or game
    reads as empty (ProfileShare.parse). The format itself is the JVM test above."""

    def setUp(self):
        self.ui = (APP / 'src/main/java/dev/nxnative/android/ProfileShareUi.java').read_text(encoding='utf-8')
        self.prefs = (APP / 'src/main/java/dev/nxnative/android/Prefs.java').read_text(encoding='utf-8')
        self.gs = (APP / 'src/main/java/dev/nxnative/android/GameSettings.java').read_text(encoding='utf-8')
        self.main = (APP / 'src/main/java/dev/nxnative/android/MainActivity.java').read_text(encoding='utf-8')

    def test_the_rows(self):
        self.assertIn('"Share profile"', self.gs)
        self.assertIn('"Import profile"', self.gs)
        self.assertIn('ProfileShareUi.share(a, g)', self.gs)
        self.assertIn('ProfileShareUi.importProfile(a, g)', self.gs)

    def test_the_export(self):
        self.assertIn('Prefs.exportProfile(a, g.titleId', self.ui)
        self.assertIn('Intent.ACTION_SEND', self.ui)
        self.assertIn('createChooser', self.ui)

    def test_the_import(self):
        self.assertIn('ACTION_OPEN_DOCUMENT', self.ui)
        self.assertIn('ProfileShare.parse(text, BuildConfig.VERSION_NAME)', self.ui)   # another app version reads as empty
        self.assertIn('Prefs.importProfile(a, g.titleId, parsed)', self.ui)
        self.assertIn('REQUEST_IMPORT', self.main)   # the pick's result reaches the page

    def test_the_prefs_side(self):
        self.assertIn('static String exportProfile(Context c, String titleId, String note)', self.prefs)
        self.assertIn('static int importProfile(Context c, String titleId', self.prefs)
        self.assertIn('GAME_SETTINGS', self.prefs)   # the known keys gate the import
        self.assertIn('BuildConfig.VERSION_NAME', self.prefs)   # the text names this app's version


if __name__ == '__main__':
    unittest.main()