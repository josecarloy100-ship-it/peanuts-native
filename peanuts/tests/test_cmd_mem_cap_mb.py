"""The profile key cmd_mem_cap_mb (dm/games/README.md, issue #807): the ceiling in MiB on the command memory the host lends the game —
hle_nvn.c's hostseg_cap counts its segments and the #807 rooms against one counter. The game's game.tsv line sets the game's ceiling
(0 or absent: none, and the host's 1024 MiB stands); the player's own DM_NVN_HOSTSEG_CAP_MB line (64 to 65536) overrides it for a run.
The generic host reads the number from its runtime profile: game.py emits DM_GAME_CMD_MEM_CAP_MB, gen_runtime_profile.py encodes the
cmd_mem_cap_mb field, and game_profile_generic.h maps the macro to it.

Checked here: game.py's range check and macro, the generic host's runtime profile field (the profile.bin gen_runtime_profile.py writes,
read back through profile_rt.h, plus the generic header's mapping), and hostseg_cap itself, cut from hle_nvn.c and compiled with the
define set, absent, and the environment's override."""
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
GAME = ROOT / 'dm/games/game.py'
GEN = ROOT / 'dm/peanuts/profile/gen_runtime_profile.py'
GENH = ROOT / 'dm/peanuts/profile/game_profile_generic.h'
NVN = ROOT / 'dm/gfx/nvn/hle_nvn.c'
ID = '0100000000C4C400'   # not a real title: the synthetic profiles below are the only home of this id
TSV = ('title_id\t' + ID + '\nname\tTest\nprogram_id\t' + ID + '\nmodules\tmain\nromfs_marker\tromfs.img\n'
       'mem_reserve\t0x100000\nmem_alias\t0x100000\nmem_stack\t0x100000\napp_pool\t0x100000\n')


def header(rows=None, title=ID):
    """(exit code, output, the DM_GAME_CMD_MEM_CAP_MB line) of game.py header: a synthetic profile with these rows"""
    assert not (ROOT / 'dm/games' / title).exists(), f'{title} is a real title; pick another id'
    with tempfile.TemporaryDirectory() as d:
        env = dict(os.environ)
        Path(d, title).mkdir()
        (Path(d, title) / 'game.tsv').write_text(TSV + rows)
        env['DM_GAMES_DIR'] = d
        out = Path(d, 'game.h')
        r = subprocess.run([sys.executable, str(GAME), 'header', title, str(out)], env=env, capture_output=True, text=True)
        lines = [ln for ln in out.read_text().splitlines() if 'CMD_MEM_CAP' in ln] if out.exists() else []
    return r.returncode, (r.stderr + r.stdout).strip(), lines


class GameKey(unittest.TestCase):
    def test_unset_is_zero(self):
        self.assertEqual(header('')[::2], (0, ['#define DM_GAME_CMD_MEM_CAP_MB 0']))

    def test_valid(self):
        for v in ('0', '64', '512', '65536'):
            self.assertEqual(header(f'cmd_mem_cap_mb\t{v}\n')[::2], (0, [f'#define DM_GAME_CMD_MEM_CAP_MB {v}']), v)

    def test_rejected(self):
        for v in ('63', '65537', '-1', '0x200', '512 MB'):
            rc, out, _ = header(f'cmd_mem_cap_mb\t{v}\n')
            self.assertNotEqual(rc, 0, v)
            self.assertIn('cmd_mem_cap_mb must be 0 (not set) or 64 to 65536 MiB', out, v)


READ = r'''
#include "profile_rt.h"
#include <stdio.h>
int main(int argc, char **argv) {   // the field at its offset in the host's own struct, from a profile.bin the generator wrote
    static unsigned char b[sizeof(dm_game_profile_t)]; FILE *f = fopen(argv[1], "rb");
    if (!f || fread(b, 1, sizeof b, f) != sizeof b) return 2;
    printf("%u\n", ((const dm_game_profile_t *)b)->cmd_mem_cap_mb); return 0;
}
'''


@unittest.skipUnless(shutil.which('cc'), 'needs a C compiler')
class RuntimeProfile(unittest.TestCase):   # the generic host's profile.bin carries the value (gen_runtime_profile.py)
    def test_value(self):
        with tempfile.TemporaryDirectory() as d:
            c = Path(d, 'read.c'); c.write_text(READ)
            subprocess.run(['cc', '-std=gnu11', '-Wall', '-Werror', '-I', str(GEN.parent), '-o', str(Path(d, 'read')), str(c)], check=True)
            games = Path(d, 'games'); (games / ID).mkdir(parents=True)
            cases = (('512', 512), ('', 0))   # a synthetic title with the row, and one without it
            for rows, want in cases:
                (games / ID / 'game.tsv').write_text(TSV + (f'cmd_mem_cap_mb\t{rows}\n' if rows else ''))
                env = dict(os.environ, DM_GAMES_DIR=str(games))
                out = Path(d, f'p{want}.bin')
                subprocess.run([sys.executable, str(GEN), 'profile', ID, str(out)], check=True, capture_output=True, env=env)
                got = subprocess.run([str(Path(d, 'read')), str(out)], check=True, capture_output=True, text=True, env=env).stdout
                self.assertEqual(int(got), want, rows or 'absent')
            real = Path(d, 'real.bin')   # a real title (no row sets the key today): the schema accepts it, the field is 0
            subprocess.run([sys.executable, str(GEN), 'profile', '01007EF00011E000', str(real)], check=True, capture_output=True)
            got = subprocess.run([str(Path(d, 'read')), str(real)], check=True, capture_output=True, text=True).stdout
            self.assertEqual(int(got), 0)

    def test_generic_header_maps_it(self):
        text = GENH.read_text()
        self.assertIn('#define DM_GAME_CMD_MEM_CAP_MB (g_profile.cmd_mem_cap_mb)', text)


PRELUDE = r'''
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
'''

MAIN = r'''
int main(void) { printf("%llu\n", (unsigned long long)hostseg_cap()); return 0; }
'''


@unittest.skipUnless(shutil.which('cc'), 'needs a C compiler')
class HostCap(unittest.TestCase):   # hle_nvn.c's hostseg_cap as it is in the production file: the define is the game's ceiling, the environment wins, 1024 stands
    @classmethod
    def setUpClass(cls):
        import re
        src = NVN.read_text()
        m = re.search(r'static uint64_t g_hostseg_cap;\nstatic uint64_t hostseg_cap\(void\) \{.*?\n\}', src, re.S)
        assert m, 'g_hostseg_cap/hostseg_cap not found in hle_nvn.c'
        cls.fn = m[0]
        cls.tmp = tempfile.TemporaryDirectory()
        cls.bins = {}
        for prof in ('absent', '0', '512', '65536'):
            define = '' if prof == 'absent' else f'#define DM_GAME_CMD_MEM_CAP_MB {prof}\n'
            c = Path(cls.tmp.name, f'c{prof}.c')
            c.write_text(PRELUDE + define + cls.fn + '\n' + MAIN)
            b = Path(cls.tmp.name, f'c{prof}')
            subprocess.run(['cc', '-std=gnu11', '-Wall', '-Werror', '-o', str(b), str(c)], check=True)
            cls.bins[prof] = b

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def cap(self, prof, player=None):
        env = {k: v for k, v in os.environ.items() if k != 'DM_NVN_HOSTSEG_CAP_MB'}
        if player is not None: env['DM_NVN_HOSTSEG_CAP_MB'] = player
        return int(subprocess.run([str(self.bins[prof])], env=env, capture_output=True, text=True, check=True).stdout)

    def test_host_default(self):
        self.assertEqual(self.cap('absent'), 1024)   # no define: the host's ceiling, as before the key existed
        self.assertEqual(self.cap('0'), 1024)   # 0 = the game sets no ceiling

    def test_game_ceiling(self):
        self.assertEqual(self.cap('512'), 512)
        self.assertEqual(self.cap('65536'), 65536)

    def test_player_wins(self):
        self.assertEqual(self.cap('512', '256'), 256)
        self.assertEqual(self.cap('512', '64'), 64)
        self.assertEqual(self.cap('absent', '2048'), 2048)   # the run's line on a game without the row

    def test_player_out_of_range_ignored(self):
        for v in ('0', '63', '65537', '-5', '0x200'):
            self.assertEqual(self.cap('512', v), 512, v)   # hostseg_cap only takes 64 to 65536

    def test_player_empty_is_unset(self):
        self.assertEqual(self.cap('512', ''), 512)


if __name__ == '__main__':
    unittest.main()