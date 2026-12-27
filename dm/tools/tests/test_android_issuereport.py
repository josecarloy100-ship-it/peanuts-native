"""PEANUTS (I35) issue report: what a player sends when a game misbehaves — the summary's lines (every one when all
is known, dropped when an argument is null or empty), the metrics from a frame-time ring (median, p95, 1% low; null
without samples; few frames: the median only; invalid samples ignored), and the new-issue URL's template and
encoded fields (spaces, newlines, ampersands; the model only when there is one).

IssueReport on the JVM (javac -Xlint:all -Werror) — IssueReportJvmTest (the spec, byte-intact) prints "ok"; the
runner (test_android_issuereport.py) drives it.
"""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
APP = REPO / 'android/app'
MAIN = APP / 'src/main/java/dev/nxnative/android'
TEST = APP / 'src/jvmtest/java/dev/nxnative/android/IssueReportJvmTest.java'


class IssueReportJvm(unittest.TestCase):
    @unittest.skipUnless(shutil.which('javac') and shutil.which('java'), 'no JDK')
    def test_the_summary_metrics_and_the_url(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / 'classes'
            out.mkdir()
            r = subprocess.run(['javac', '-encoding', 'UTF-8', '-Xlint:all', '-Werror', '-d', str(out), str(MAIN / 'IssueReport.java'), str(TEST)],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr[:4000])
            r = subprocess.run(['java', '-cp', str(out), 'dev.nxnative.android.IssueReportJvmTest'], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertNotIn('FAIL', r.stdout)
            self.assertTrue(r.stdout.strip().endswith('ok'), r.stdout)


if __name__ == '__main__':
    unittest.main()
