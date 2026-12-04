"""PEANUTS (R60) tuning presets: TuningProfiles.bundle — four ready-made packages of a game's settings (the
Presets row of Game settings › Performance › Speed). Performance (60 fps, DRS 40 %, SGSR 1 or the stand-in's GSR 2,
vegetation off), Maximum performance (limiter off, DRS 30 %, bilinear, sharpening off), Balanced (DRS 50 %, Hold 60
on, vegetation on), Maximum quality (DRS 70 %, never off, Hold 60 on, vegetation on). Only the keys the game's
profile gates and its cap lists offer are written; a Resolution-preset game keeps its Upscaler and Dynamic
resolution rows; a null profile gets the cap and the present's modes alone; an out-of-range pick writes nothing.

TuningProfiles on the JVM (javac -Xlint:all -Werror) — TuningProfilesJvmTest (the spec, byte-intact) prints "ok";
the runner (test_android_tuning.py) also drives it against the real Profile parser, the real FrameRateCaps and the
README bullet that documents the row.
"""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
APP = REPO / 'android/app'
MAIN = APP / 'src/main/java/dev/nxnative/android'
TEST = APP / 'src/jvmtest/java/dev/nxnative/android/TuningProfilesJvmTest.java'

# The classes the spec's Profile needs, compiled as-is from the tree; BuildConfig (which Profile.parse names) gets
# the same stub test_android_res_presets.py uses — the JVM test never reads the profile table itself
STUB_BUILD_CONFIG = '''package dev.nxnative.android;
public final class BuildConfig {
    public static final String NX_PROFILES = "";
}
'''
SOURCES = [MAIN / 'TuningProfiles.java', MAIN / 'Profile.java', MAIN / 'FrameRateCaps.java', MAIN / 'DlssTune.java', TEST]


class TuningProfilesJvm(unittest.TestCase):
    @unittest.skipUnless(shutil.which('javac') and shutil.which('java'), 'no JDK')
    def test_the_four_packages(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / 'classes'
            out.mkdir()
            stub = Path(d) / 'stub'
            stub.mkdir()
            (stub / 'BuildConfig.java').write_text(STUB_BUILD_CONFIG, encoding='utf-8')
            r = subprocess.run(['javac', '-encoding', 'UTF-8', '-Xlint:all', '-Werror', '-d', str(out)] + [str(s) for s in SOURCES] + [str(stub / 'BuildConfig.java')],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr[:4000])
            r = subprocess.run(['java', '-cp', str(out), 'dev.nxnative.android.TuningProfilesJvmTest'], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertNotIn('FAIL', r.stdout)
            self.assertTrue(r.stdout.strip().endswith('ok'), r.stdout)


class TuningProfilesDocs(unittest.TestCase):
    def test_the_readme_documents_the_row(self):
        readme = (REPO / 'android/README.md').read_text(encoding='utf-8')
        self.assertIn('**Presets** (`TuningProfiles`', readme)
        for name in ('Performance', 'Maximum performance', 'Balanced', 'Maximum quality'):
            self.assertIn('**' + name + '**', readme)
        self.assertIn('test_android_tuning.py', readme)


if __name__ == '__main__':
    unittest.main()