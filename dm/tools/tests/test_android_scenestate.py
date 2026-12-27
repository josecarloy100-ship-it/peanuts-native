"""PEANUTS (N3) the scene state to the system: Android 13+ lets the app say whether the game is loading or in
gameplay, and the system's (and the makers' game modes') performance follows — more for a load, less interference
with gameplay. The host's half: vka_perf.c's present-gap detection (a present whose wall gap to the last is far
beyond the game's period — more than 4x it and more than 100 ms — is a menu, a load or a scene switch; the state
stays 1 for 1.5 s after the last one), exported as nxhost_scene_state; nxlaunch.c's weak JNI (Java_…_sceneState,
0 when this host has none); Native.sceneState() is how the launcher reads it.

Wiring test (the C side compiles against the stubs in the gcc recipe; the Java side has no android.jar here):
the JNI's chain, the detection's numbers, and the contract's words.
"""
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
NXL = REPO / 'android/app/src/main/cpp/nxlaunch.c'
NATIVE = REPO / 'android/app/src/main/java/dev/nxnative/android/Native.java'
PERF = REPO / 'dm/gfx/vk_android/vka_perf.c'


class SceneStateChain(unittest.TestCase):
    def test_the_jni_reads_the_host(self):
        src = NXL.read_text(encoding='utf-8')
        self.assertIn('#pragma weak nxhost_scene_state', src)
        self.assertIn('int nxhost_scene_state(void);', src)
        self.assertIn('Java_dev_nxnative_android_Native_sceneState', src)
        i = src.index('Java_dev_nxnative_android_Native_sceneState')
        self.assertIn('nxhost_scene_state ? nxhost_scene_state() : 0', src[i:i + 200])

    def test_the_launcher_can_call_it(self):
        src = NATIVE.read_text(encoding='utf-8')
        self.assertIn('static native int sceneState();', src)

    def test_the_host_detects_the_gap(self):
        src = PERF.read_text(encoding='utf-8')
        self.assertIn('int nxhost_scene_state(void) {', src)
        self.assertIn('g_scene_until', src)
        # the detection's numbers: more than 4x the period and more than 100 ms; the state lasts 1.5 s after the last
        self.assertIn('period_ns * 4', src)
        self.assertIn('100000000ll', src)
        self.assertIn('1500000000ll', src)
        # the detection runs per present, before the ADPF session's own early return inside vka_perf_frame (a game
        # without the session still has a scene state: vka_present_fill calls it at every present, unguarded)
        f = src.index('void vka_perf_frame(double period_s) {')
        i = src.index('gap_last', f)
        j = src.index('if (!avail()) return;', f)
        self.assertLess(i, j, 'the gap detection runs before the session guard')

    def test_the_state_is_clock_monotonic(self):
        src = PERF.read_text(encoding='utf-8')
        i = src.index('int nxhost_scene_state(void) {')
        self.assertIn('CLOCK_MONOTONIC', src[i:i + 400])


if __name__ == '__main__':
    unittest.main()