"""The memory warning (PEANUTS I56): a phone running a game with little RAM free is a phone whose game stutters
and whose Android kills things — when the free RAM is under an eighth of the total, or Android reports low memory,
the game's log gets a "[mem] …" line naming both numbers and saying to close background apps.

- MemPressure on the JVM (javac -Xlint:all -Werror) against stubs for the two Android types it reads (Context,
  ActivityManager): the numbers' rule (the bound is "under an eighth", not "at most"; a device that reports 0 gets
  no warning rather than a wrong one), the words, and check(null) never crashing; MemPressureJvmTest is the spec
  (it also runs by hand: java -cp <classes> dev.nxnative.android.MemPressureJvmTest).
- The wiring: GameActivity's start notes the warning in the game's log, next to the device's own line.
"""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
APP = REPO / 'android/app'
MEM = APP / 'src/main/java/dev/nxnative/android/MemPressure.java'
TEST = APP / 'src/jvmtest/java/dev/nxnative/android/MemPressureJvmTest.java'
ACTIVITY = APP / 'src/main/java/dev/nxnative/android/GameActivity.java'

STUB_CONTEXT = '''package android.content;
public class Context {
    public static final String ACTIVITY_SERVICE = "activity";
    public Object getSystemService(String name) { return null; }   // a stubbed system reports no memory
}
'''

STUB_AM = '''package android.app;
public class ActivityManager {
    public static class MemoryInfo { public long totalMem; public long availMem; public boolean lowMemory; }
    public void getMemoryInfo(MemoryInfo out) { out.totalMem = 0; out.availMem = 0; out.lowMemory = false; }
}
'''


class MemPressureJvm(unittest.TestCase):
    @unittest.skipUnless(shutil.which('javac') and shutil.which('java'), 'no JDK')
    def test_the_numbers_and_the_words(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            stubs = tmp / 'stubs'
            (stubs / 'android/content').mkdir(parents=True)
            (stubs / 'android/app').mkdir(parents=True)
            (stubs / 'android/content/Context.java').write_text(STUB_CONTEXT, encoding='utf-8')
            (stubs / 'android/app/ActivityManager.java').write_text(STUB_AM, encoding='utf-8')
            out = tmp / 'classes'
            out.mkdir()
            r = subprocess.run(['javac', '-encoding', 'UTF-8', '-Xlint:all', '-Werror', '-d', str(out),
                                str(stubs / 'android/content/Context.java'), str(stubs / 'android/app/ActivityManager.java'),
                                str(MEM), str(TEST)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            r = subprocess.run(['java', '-cp', str(out), 'dev.nxnative.android.MemPressureJvmTest'], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertNotIn('FAIL', r.stdout)
            self.assertTrue(r.stdout.strip().endswith('ok 6 checks'), r.stdout)


class MemPressureWiring(unittest.TestCase):
    def test_the_game_log_carries_the_warning(self):
        src = ACTIVITY.read_text(encoding='utf-8')
        self.assertIn('MemPressure.check(this)', src)
        i = src.index('MemPressure.check(this)')
        self.assertIn('Native.note(mem)', src[i:i + 400])
        # next to the device's own line, so a report reads the phone's RAM beside its shell layer
        j = src.index('DeviceShell.shellLine(DeviceShell.phoneProps())')
        self.assertLess(abs(i - j), 600, 'the memory line belongs next to the device line')


if __name__ == '__main__':
    unittest.main()