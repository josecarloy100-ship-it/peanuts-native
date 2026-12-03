"""The shell layer (PEANUTS I71): the vendor layer of the phone's shell — One UI, MIUI/HyperOS, ColorOS — named the way the
compatibility matrix and every game log's shell line need it.

- DeviceShell's pure half on the JVM (javac -Xlint:all -Werror): the real getprop texts of One UI, MIUI, ColorOS and a stock
  Pixel become the layer, the vendor, the model, the Android version, the known quirks and the log line; ShellLayerJvmTest is
  the spec (it also runs by hand: java -cp <classes> dev.nxnative.android.ShellLayerJvmTest).
- The wiring: GameActivity names the phone in every game's log with DeviceShell.shellLine(DeviceShell.phoneProps()), right
  after the device line, so a report says which row of the matrix it belongs to.
- The matrix: docs/compatibility.tsv parses — one row per (API level, vendor, shell, GPU) with the date it was last run.
- The docs: android/TESTING.md has its "Compatibility matrix" section pointing at the table.
"""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
APP = REPO / 'android/app'
SHELL = APP / 'src/main/java/dev/nxnative/android/DeviceShell.java'
TEST = APP / 'src/jvmtest/java/dev/nxnative/android/ShellLayerJvmTest.java'
ACTIVITY = APP / 'src/main/java/dev/nxnative/android/GameActivity.java'
MATRIX = REPO / 'docs/compatibility.tsv'
DOC = REPO / 'android/TESTING.md'


class ShellLayerJvm(unittest.TestCase):
    @unittest.skipUnless(shutil.which('javac') and shutil.which('java'), 'no JDK')
    def test_the_layer_names_one_ui_miui_coloros_and_stock(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / 'classes'
            out.mkdir()
            r = subprocess.run(['javac', '-encoding', 'UTF-8', '-Xlint:all', '-Werror', '-d', str(out), str(SHELL), str(TEST)],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            r = subprocess.run(['java', '-cp', str(out), 'dev.nxnative.android.ShellLayerJvmTest'], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertEqual(r.stdout.strip(), 'ok')


class ShellLayerWiring(unittest.TestCase):
    def test_the_game_log_names_the_shell(self):
        src = ACTIVITY.read_text(encoding='utf-8')
        self.assertIn('DeviceShell.shellLine(DeviceShell.phoneProps())', src)
        # right after the device line, so the two read together in the log
        i = src.index('Native.note("device "')
        j = src.index('DeviceShell.shellLine', i)
        self.assertLess(j - i, 400, 'the shell line belongs next to the device line')

    def test_the_matrix_parses(self):
        rows = [l for l in MATRIX.read_text(encoding='utf-8').split('\n') if l and not l.startswith('#')]
        self.assertGreaterEqual(len(rows), 8, 'the phones run so far, one row each')
        for row in rows:
            f = row.split('\t')
            self.assertEqual(len(f), 8, 'api, android, vendor, shell, gpu, driver, tested, known: ' + row[:60])
            self.assertTrue(f[0].isdigit(), 'the API level: ' + row[:40])
            self.assertTrue(f[6].startswith('20'), 'the date it was last run: ' + row[:40])

    def test_testing_md_documents_the_matrix(self):
        doc = DOC.read_text(encoding='utf-8')
        self.assertIn('## Compatibility matrix', doc)
        self.assertIn('docs/compatibility.tsv', doc)


if __name__ == '__main__':
    unittest.main()