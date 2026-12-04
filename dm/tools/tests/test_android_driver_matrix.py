"""The driver matrix (PEANUTS I36): per game, the driver every start used and how each run went
(android/README.md "The driver matrix") — a stop, or a start that ran a minute or more (Safe mode's rule),
counts a run for its driver; an end in its first moments counts an early death. The game's driver page says
the best; the record is only a note.

- DriverMatrix on the JVM (javac -Xlint:all -Werror): the record file (files/driver-matrix/<title ID>), the
  start's driver (launch), the end's note (note), the counts' words, and the best (fewest early deaths, a tie
  to the more runs, then to the name); DriverMatrixJvmTest is the spec (it also runs by hand: java -cp <classes>
  dev.nxnative.android.DriverMatrixJvmTest).
- The wiring: GameActivity records the driver each start runs with, ExitWatch notes how every run went (the
  stop, and the notice's end under Safe mode's minute rule), and the game's driver page says "Best here: …"
  (DriverPort.gameBest, read through reflection as the other package-private classes are).
"""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
APP = REPO / 'android/app'
MATRIX = APP / 'src/main/java/dev/nxnative/android/DriverMatrix.java'
TEST = APP / 'src/jvmtest/java/dev/nxnative/android/DriverMatrixJvmTest.java'
ACTIVITY = APP / 'src/main/java/dev/nxnative/android/GameActivity.java'
EXIT = APP / 'src/main/java/dev/nxnative/android/ExitWatch.java'
PORT = APP / 'src/main/java/dev/peanuts/ui/DriverPort.java'
PAGE = APP / 'src/main/java/dev/peanuts/ui/DriverActivity.java'
README = REPO / 'android/README.md'


class DriverMatrixJvm(unittest.TestCase):
    @unittest.skipUnless(shutil.which('javac') and shutil.which('java'), 'no JDK')
    def test_the_record_counts_and_the_best(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / 'classes'
            out.mkdir()
            r = subprocess.run(['javac', '-encoding', 'UTF-8', '-Xlint:all', '-Werror', '-d', str(out), str(MATRIX), str(TEST)],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            r = subprocess.run(['java', '-cp', str(out), 'dev.nxnative.android.DriverMatrixJvmTest'], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertEqual(r.stdout.strip(), 'ok')


class DriverMatrixWiring(unittest.TestCase):
    def test_the_start_records_its_driver(self):
        src = ACTIVITY.read_text(encoding='utf-8')
        self.assertIn('DriverMatrix.launch(getFilesDir(), id,', src)
        # safe mode's rung 2+ runs the system's driver, and that is what the matrix records
        i = src.index('DriverMatrix.launch(getFilesDir(), id,')
        self.assertIn('safeRung >= 2 ? null : GpuDriver.selected(this, id)', src[max(0, i - 300):i])
        self.assertIn('DriverMatrix.SYSTEM : md.label()', src[i:i + 200])

    def test_the_ends_count_runs_and_early_deaths(self):
        src = EXIT.read_text(encoding='utf-8')
        # a stop counts a run for the driver the start used
        self.assertIn('DriverMatrix.note(recordFile.getParentFile(), runId, true)', src)
        # the notice's end counts under Safe mode's minute rule (played), an early death below it
        self.assertIn('DriverMatrix.note(sdir, sid, played)', src)
        i = src.index('boolean played = log != null')
        self.assertIn('>= 60_000', src[i:i + 200])

    def test_the_driver_page_says_the_best(self):
        port = PORT.read_text(encoding='utf-8')
        self.assertIn('static String gameBest(Context c, String titleId)', port)
        self.assertIn('"Best here: " + best', port)
        page = PAGE.read_text(encoding='utf-8')
        self.assertIn('DriverPort.gameBest(this, gameTitleId)', page)
        i = page.index('DriverPort.gameBest(this, gameTitleId)')
        self.assertIn('PUi.small(this, bestHere)', page[i:i + 300])

    def test_the_readme_documents_the_matrix(self):
        doc = README.read_text(encoding='utf-8')
        self.assertIn('**The driver matrix** (I36)', doc)
        self.assertIn('files/driver-matrix/<title ID>', doc)
        self.assertIn('test_android_driver_matrix.py', doc)


if __name__ == '__main__':
    unittest.main()