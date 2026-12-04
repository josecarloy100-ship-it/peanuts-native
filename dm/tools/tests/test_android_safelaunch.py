"""Safe mode and its ladder (PEANUTS I70/I13): the crash loop's way out (android/README.md "When the game
stops unexpectedly").

- SafeMode and SafeLaunch on the JVM (javac -Xlint:all -Werror): the per-title death counter (files/safe-mode/<id>), the
  count's sentence, the ladder (rung per death past the third: cap off, + system driver, + nothing of the player's), the
  rung records (.rung tried, .fixed worked) and the words and intent extras of the safe start; SafeLaunchJvmTest is the
  spec (it also runs by hand: java -cp <classes> dev.nxnative.android.SafeLaunchJvmTest).
- The wiring: the crash notice counts the end and, at the limit, offers Safe mode (ExitWatch); MainActivity.launchSafe
  rides the rung into the start's intent (safe/safe_step) and the last rung's pack comes without mods (MainActivity's
  plain); GameActivity runs the rung's overrides for that one start and skips the player's lines at the last rung.
"""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
APP = REPO / 'android/app'
SAFE_MODE = APP / 'src/main/java/dev/nxnative/android/SafeMode.java'
SAFE_LAUNCH = APP / 'src/main/java/dev/nxnative/android/SafeLaunch.java'
TEST = APP / 'src/jvmtest/java/dev/nxnative/android/SafeLaunchJvmTest.java'
ACTIVITY = APP / 'src/main/java/dev/nxnative/android/GameActivity.java'
MAIN = APP / 'src/main/java/dev/nxnative/android/MainActivity.java'
EXIT = APP / 'src/main/java/dev/nxnative/android/ExitWatch.java'
MODS = APP / 'src/main/java/dev/peanuts/settings/ModsSection.java'
README = REPO / 'android/README.md'


class SafeLaunchJvm(unittest.TestCase):
    @unittest.skipUnless(shutil.which('javac') and shutil.which('java'), 'no JDK')
    def test_the_counter_ladder_and_words(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / 'classes'
            out.mkdir()
            r = subprocess.run(['javac', '-encoding', 'UTF-8', '-Xlint:all', '-Werror', '-d', str(out), str(SAFE_MODE), str(SAFE_LAUNCH), str(TEST)],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            r = subprocess.run(['java', '-cp', str(out), 'dev.nxnative.android.SafeLaunchJvmTest'], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertEqual(r.stdout.strip(), 'ok')


class SafeModeWiring(unittest.TestCase):
    def test_the_notice_counts_and_offers(self):
        src = EXIT.read_text(encoding='utf-8')
        # the end counts (a played run of a minute or more starts over), and at the limit the notice says what and offers the button
        self.assertIn('SafeMode.die(sCount,', src)
        self.assertIn('SafeMode.what(died, SafeMode.readFixed(sdir, sid))', src)
        self.assertIn('b.setNegativeButton("Safe mode"', src)
        # the question, then the one plainer start
        self.assertIn('SafeLaunch.ladderMessage(name, rung)', src)
        self.assertIn('a.launchSafe(id, rung)', src)
        # the rung that worked is remembered from the run's own record (safe=<rung>), once a minute in, and taken out of the tried record
        self.assertIn('SafeMode.takeRung(a.getFilesDir(), id)', src)
        self.assertIn('SafeMode.noteFixed(a.getFilesDir(), id, rung)', src)
        self.assertIn('"safe=" + safeRung', src)
        self.assertIn('noteSafePlayed(a, rec);', src)

    def test_the_launcher_rides_the_rung_into_one_start(self):
        src = MAIN.read_text(encoding='utf-8')
        self.assertIn('void launchSafe(String titleId, int rung)', src)
        self.assertIn('intent.putExtra(SafeLaunch.EXTRA, true); intent.putExtra(SafeLaunch.EXTRA_STEP, safeRung);', src)
        # the rung is spent on that start only, and the last rung's pack is the game's own, never a build with mods
        self.assertIn('safeRung = 0; safeTitle = null;', src)
        self.assertIn('boolean plain = safeRung >= SafeMode.RUNGS || withoutMods.remove(g0.gameDir)', src)
        self.assertIn('notBuilt[0] = true, plain);', src)
        # the safe start chose its driver already: no Turnip recommendation, no known-bad question
        i = src.index('private void start(Game g) {')
        self.assertIn('startWithDriver(g); return;', src[i:i + 400])

    def test_the_run_runs_its_rung_for_one_start(self):
        src = ACTIVITY.read_text(encoding='utf-8')
        # the transport, and the rung tried recorded for the next offer
        self.assertIn('getBooleanExtra(SafeLaunch.EXTRA, false)', src)
        self.assertIn('Math.max(1, getIntent().getIntExtra(SafeLaunch.EXTRA_STEP, SafeMode.RUNGS))', src)
        self.assertIn('SafeMode.noteRung(getFilesDir(), id, safeRung)', src)
        self.assertIn('ExitWatch.safeStart(safeRung);', src)
        # rung 1+: the game's own frame rate and no frame generation; rung 2+: the system's own driver
        self.assertIn('gameOwnedAtStart = safeRung >= 1 ||', src)
        self.assertIn('if (safeRung < 1) Lsfg.env(this, env);', src)
        self.assertIn('if (safeRung >= 2) env.add("DM_VK_DRIVER=system");', src)
        # the last rung: none of the player's lines
        self.assertIn('boolean noUserLines = safeRung >= SafeMode.RUNGS;', src)
        for line in ['guard(AdvancedSettings.lines(this, id, PROTECTED), "Advanced", false)',
                     'guard(userEnv(new File(files, "env.txt")), "env.txt", false)',
                     'guard(envLines(Prefs.gameEnv(this, id)), "the game\'s settings", false)']:
            j = src.index(line)
            self.assertIn('noUserLines ? List.<String>of() : ' + line, src[j - 60:j + len(line) + 10], line[:40])
        self.assertIn('if (!noUserLines) user.addAll(guard(userEnv(new File(files, "env-" + id + ".txt"))', src)

    def test_a_safe_start_never_runs_a_build_with_mods(self):
        src = MODS.read_text(encoding='utf-8')
        self.assertIn('Runnable notBuilt, boolean plain)', src)
        self.assertIn('return packToPlay(c, titleId, gameDir, packDir, notBuilt, false);', src)
        i = src.index('boolean plain)')
        self.assertIn('if (plain) return packDir;', src[i:i + 600])

    def test_the_readme_documents_safe_mode(self):
        doc = README.read_text(encoding='utf-8')
        self.assertIn('**Safe mode** (PEANUTS I70/I13)', doc)
        self.assertIn('files/safe-mode/<id>', doc)
        self.assertIn('test_android_safelaunch.py', doc)


if __name__ == '__main__':
    unittest.main()