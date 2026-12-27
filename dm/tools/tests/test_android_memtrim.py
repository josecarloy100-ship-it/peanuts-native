"""Memory trim and the command memory cap (PEANUTS C14): when Android says the phone is running out of
memory, the file-backed pools' clean pages go back to the kernel instead of waiting for its own pressure;
and a game can cap the command memory the host lends it (dm/games/README.md's cmd_mem_cap_mb, issue #807's
counter).

- The C side is checked where it lives: the syntax checks against the baseline (no new errors) and the
  pieces below, each a hunk of the lost commit rebuilt from the additive files that survived byte-intact
  (input_android.c/.h, games/README.md) plus what the tracker recorded.
- game.py really generates the define: dm/games/game.py header <id> <out.h> carries DM_GAME_CMD_MEM_CAP_MB.
- The catalogue: DM_MEM_TRIM and DM_NVN_HOSTSEG_CAP_MB are in docs/env_switches.tsv (the scanner reads
  their getenv in the C).
"""
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
NXLAUNCH = REPO / 'android/app/src/main/cpp/nxlaunch.c'
INPUT_C = REPO / 'dm/host/android/input_android.c'
INPUT_H = REPO / 'dm/host/android/input_android.h'
VKAMEM = REPO / 'dm/gfx/vk_android/vka_mem.c'
HLE_NVN = REPO / 'dm/gfx/nvn/hle_nvn.c'
GAMES_README = REPO / 'dm/games/README.md'
NATIVE = REPO / 'android/app/src/main/java/dev/nxnative/android/Native.java'
ACTIVITY = REPO / 'android/app/src/main/java/dev/nxnative/android/GameActivity.java'
SWITCHES = REPO / 'docs/env_switches.tsv'


class TheTrimChain(unittest.TestCase):
    def test_the_system_s_pressure_reaches_the_pools(self):
        # the launcher's callbacks call the JNI, the JNI calls the host's entry point, weak: a host without one gives nothing back
        nx = NXLAUNCH.read_text(encoding='utf-8')
        self.assertIn('#pragma weak nxhost_mem_trim', nx)
        self.assertIn('Java_dev_nxnative_android_Native_memTrim(JNIEnv *env, jclass cls, jint level)', nx)
        self.assertIn('return nxhost_mem_trim ? nxhost_mem_trim(level) : 0;', nx)
        java = NATIVE.read_text(encoding='utf-8')
        self.assertIn('static native int memTrim(int level);', java)
        act = ACTIVITY.read_text(encoding='utf-8')
        i = act.index('public void onTrimMemory(int level)')
        self.assertIn('Native.memTrim(level);', act[i:i + 400])
        j = act.index('public void onLowMemory()')
        self.assertIn('Native.memTrim(android.content.ComponentCallbacks2.TRIM_MEMORY_COMPLETE);', act[j:j + 500])

    def test_the_host_gives_the_pages_back(self):
        ic = INPUT_C.read_text(encoding='utf-8')
        self.assertIn('__attribute__((weak)) int dm_gfx_mem_trim(int level);', ic)
        self.assertIn('int nxhost_mem_trim(int level) { return dm_gfx_mem_trim ? dm_gfx_mem_trim(level) : 0; }', ic)
        self.assertIn('NXHOST_API int nxhost_mem_trim(int level);', INPUT_H.read_text(encoding='utf-8'))
        vm = VKAMEM.read_text(encoding='utf-8')
        self.assertIn('int dm_gfx_mem_trim(int level) {', vm)
        # the level that acts: DM_MEM_TRIM, 15 by default, 0 never; under it nothing is dropped
        self.assertIn('getenv("DM_MEM_TRIM")', vm)
        self.assertIn('if (act <= 0 || level < act) return 0;', vm)
        # clean file pages: MADV_DONTNEED on the pieces still mapped from the file, under the table's lock
        self.assertIn('MADV_DONTNEED', vm)
        k = vm.index('int dm_gfx_mem_trim(int level) {')
        self.assertIn('pthread_mutex_lock(&g_fbmu);', vm[k:k + 900])

    def test_the_command_memory_cap(self):
        nv = HLE_NVN.read_text(encoding='utf-8')
        self.assertIn('static uint64_t hostseg_cap(void) {', nv)
        self.assertIn('#ifdef DM_GAME_CMD_MEM_CAP_MB', nv)
        self.assertIn('getenv("DM_NVN_HOSTSEG_CAP_MB")', nv)
        self.assertIn('#define HOSTSEG_CAP (hostseg_cap() << 20)', nv)
        # the abort still names the cap and the MB reached (two die() lines, both through the cached value)
        self.assertEqual(nv.count('(unsigned)hostseg_cap()'), 2)

    def test_game_py_generates_the_define(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / 'game_profile.h'
            r = subprocess.run(['python3', str(REPO / 'dm/games/game.py'), 'header', '0100000000010000', str(out)],
                               capture_output=True, text=True, cwd=str(REPO))
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            text = out.read_text(encoding='utf-8')
            self.assertIn('#define DM_GAME_CMD_MEM_CAP_MB 0', text)   # Odyssey's game.tsv does not set one: the host's 1024 MiB stands

    def test_the_docs_and_the_catalogue(self):
        doc = GAMES_README.read_text(encoding='utf-8')
        self.assertIn('`cmd_mem_cap_mb`', doc)
        self.assertIn('DM_NVN_HOSTSEG_CAP_MB', doc)
        sw = SWITCHES.read_text(encoding='utf-8')
        self.assertIn('\nDM_MEM_TRIM\t', sw)
        self.assertIn('\nDM_NVN_HOSTSEG_CAP_MB\t', sw)
        r = subprocess.run(['python3', str(REPO / 'dm/tools/env_switches.py'), '--check'], capture_output=True, text=True, cwd=str(REPO))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == '__main__':
    unittest.main()